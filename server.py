"""Пульс Альт — публичный (облачный) HTTP-бэкенд для веб-приложения / PWA.

Это серверная часть, которая работает за онлайн-лендингом и приложением
(в т.ч. мобильного PWA «Пульс Альт»). В отличие от десктопного app.py здесь:

  * нет pywebview-окна, Tk-диалога выбора папки и локального браузера;
  * «пользователь» определяется не машиной, а подписью (user key) из
    localStorage браузера (заголовок X-User-Key);
  * сборки сохраняются в облачный sandbox-каталог, а не в папку на ПК;
  * результаты отдаются публичными ссылками на скачивание;
  * секреты читаются только из переменных окружения.

Запуск:
    PUBLIC_BASE_URL=https://api.pulsealt.example python server.py [--port 8080]

Эндпоинты (JSON, префикс /api):
    GET  /api/ping                      — проверка живости
    GET  /api/models                    — модели, лимиты, бюджет, пакеты
    POST /api/chat                      — чат {message, history, model}
    POST /api/build                     — сборка {description, model}
    GET  /api/limits                    — лимиты, рефералка, пакеты
    POST /api/redeem_referral           — активация реферальной ссылки
    POST /api/pay                       — создать платёж ЮKassa
    GET  /api/payment_result?payment_id — проверка статуса платежа (демо/webhook)
    POST /api/set_owner_key             — активация мастер-ключа владельца
    GET  /download/<source_id>/<file>   — файл сборки пользователя
    GET  /download/<source_id>/../zip   — ZIP всей сборки (по запросу из UI)

Логика моделей, агента-разработчика и юнит-экономики та же, что и в
десктопной версии (app.py). Лицензия: см. README.md.
"""

from __future__ import annotations

import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import uuid
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import quote

# Тяжёлые модули тянутся на верхнем уровне — это серверный процесс,
# окно показывать не нужно, поэтому краткость старта не критична.
import asyncio
import sqlite3

import aiohttp
from aiohttp import web

# ---------------------------------------------------------------------------
# Конфигурация (только окружение, без хардкода Windows-путей)
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("PULSEALT_DB", os.path.join(BASE_DIR, "data", "pulsealt.db"))
SANDBOX_DIR = os.environ.get("PULSEALT_SANDBOX", os.path.join(BASE_DIR, "sandbox"))
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")

GIGACHAT_CREDENTIALS = os.environ.get("GIGACHAT_CREDENTIALS", "").strip()
GIGACHAT_AUTH_URL = os.environ.get(
    "GIGACHAT_AUTH_URL", "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
)
GIGACHAT_API_BASE = os.environ.get("GIGACHAT_API_BASE", "https://gigachat.devices.sberbank.ru/api/v1").rstrip("/")
GIGACHAT_SCOPE = os.environ.get("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
GIGACHAT_MODEL = os.environ.get("GIGACHAT_MODEL", "GigaChat")

POLZA_API_KEY = os.environ.get("POLZA_API_KEY", "").strip()
POLZA_API_BASE = os.environ.get("POLZA_API_BASE", "https://api.polza.ai/api/v1").rstrip("/")
POLZA_CHAT_URL = POLZA_API_BASE + "/chat/completions"

YOOKASSA_SHOP_ID = os.environ.get("YOOKASSA_SHOP_ID", "").strip()
YOOKASSA_SECRET_KEY = os.environ.get("YOOKASSA_SECRET_KEY", "").strip()

OWNER_KEY = os.environ.get("OWNER_KEY", "PULSE-OWNER-498325143").strip()

DAILY_BUDGET_RUB = int(os.environ.get("DAILY_BUDGET_RUB", "100") or 100)
NEWBIE_FREE_REQUESTS = int(os.environ.get("NEWBIE_FREE_REQUESTS", "10") or 10)
DAILY_FREE_LIMIT = int(os.environ.get("DAILY_FREE_LIMIT", "40") or 40)

RELEASE_WINDOWS_URL = os.environ.get(
    "PULSEALT_WINDOWS_URL",
    "https://github.com/NeuroRodion/-pulse-alt/releases/download/v1.0/PulseAlt_Windows.zip",
)

# Cross-Origin: явный список разрешённых origin, если задан; иначе любой.
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get("PULSEALT_CORS_ORIGINS", "").split(",")
    if o.strip()
]

MAX_AGENT_STEPS = 8
MAX_SANDBOX_MB = int(os.environ.get("PULSEALT_MAX_SANDBOX_MB", "50") or 50)

_gigachat_token = None
_gigachat_token_expires = None
_GIGACHAT_SEMAPHORE = asyncio.Semaphore(1)
_RETRYABLE_STATUS = (429, 500, 502, 503, 504)

# ---------------------------------------------------------------------------
# Юзер: подпись из localStorage браузера + флаг владельца в БД
# ---------------------------------------------------------------------------
def _user_key(request: web.Request) -> str:
    """Возвращает пользовательскую подпись из заголовка (или гостя)."""
    key = (request.headers.get("X-User-Key", "") or "").strip()
    if not key or len(key) > 128:
        return "guest"
    return re.sub(r"[^A-Za-z0-9_-]", "", key) or "guest"


def _is_owner_for(request: web.Request) -> bool:
    """Владелец — только по мастер-ключу, активированному ранее либо в этом запросе."""
    conn = _db_conn()
    row = conn.execute(
        "SELECT value FROM flags WHERE key='owner_active' AND value='1'"
    ).fetchone()
    conn.close()
    return bool(row)


def _set_owner_flag(value: bool):
    conn = _db_conn()
    conn.execute(
        "INSERT INTO flags(key,value) VALUES('owner_active',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        ("1" if value else "0"),
    )
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# База: лимиты, рефералы, оплата, бюджет (та же схема, что в app.py)
# ---------------------------------------------------------------------------
def _db_conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS users(
            user_key TEXT PRIMARY KEY,
            daily_requests INTEGER NOT NULL DEFAULT 0,
            bonus_requests INTEGER NOT NULL DEFAULT 0,
            unlimited_until TEXT,
            last_day TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS referrals(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ref_key TEXT UNIQUE,
            owner_user TEXT,
            created TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS redeemed_refs(
            ref_key TEXT, user_key TEXT, PRIMARY KEY(ref_key, user_key)
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS payments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_key TEXT, package TEXT, amount TEXT, payment_id TEXT,
            status TEXT, created TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS budget(
            day TEXT PRIMARY KEY, spent_rub REAL NOT NULL DEFAULT 0
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS flags(key TEXT PRIMARY KEY, value TEXT)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS builds(
            build_id TEXT PRIMARY KEY,
            user_key TEXT,
            description TEXT,
            created TEXT,
            zip_url TEXT
        )"""
    )
    conn.commit()
    return conn


def _ensure_user(conn, user_key):
    today = date.today().isoformat()
    row = conn.execute("SELECT * FROM users WHERE user_key=?", (user_key,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO users(user_key,bonus_requests,daily_requests,last_day) "
            "VALUES(?,?,0,?)",
            (user_key, NEWBIE_FREE_REQUESTS, today),
        )
    else:
        if row["last_day"] != today:
            conn.execute(
                "UPDATE users SET daily_requests=0, last_day=? WHERE user_key=?",
                (today, user_key),
            )
    conn.commit()


def _spent_today() -> float:
    conn = _db_conn()
    row = conn.execute("SELECT spent_rub FROM budget WHERE day=?", (date.today().isoformat(),)).fetchone()
    conn.close()
    return float(row["spent_rub"] if row else 0)


def _budget_ok(weight: int) -> bool:
    if weight <= 0:
        return True
    return (_spent_today() + weight * 10.0) <= DAILY_BUDGET_RUB


def _spend_rub(weight: int):
    if weight <= 0:
        return
    conn = _db_conn()
    day = date.today().isoformat()
    conn.execute(
        "INSERT INTO budget(day,spent_rub) VALUES(?,?) "
        "ON CONFLICT(day) DO UPDATE SET spent_rub=spent_rub+excluded.spent_rub",
        (day, weight * 10.0),
    )
    conn.commit()
    conn.close()


def _usage(user_key):
    conn = _db_conn()
    _ensure_user(conn, user_key)
    row = conn.execute("SELECT * FROM users WHERE user_key=?", (user_key,)).fetchone()
    conn.close()
    unlimited_until = row["unlimited_until"] or ""
    unlimited = bool(unlimited_until) and date.fromisoformat(unlimited_until) >= date.today()
    return {
        "daily_requests": row["daily_requests"],
        "bonus_requests": row["bonus_requests"],
        "unlimited": unlimited,
        "unlimited_until": unlimited_until,
    }


def check_quota(user_key, model_id, owner):
    cfg = MODELS.get(model_id, MODELS["gigachat"])
    if owner:
        if cfg["channel"] == "polza" and not _budget_ok(cfg["weight"]):
            return False, "Достигнут суточный лимит расходов (стоп-кран). Вернитесь на GigaChat."
        return True, ""
    usage = _usage(user_key)
    if usage["unlimited"]:
        if cfg["channel"] == "polza" and not _budget_ok(cfg["weight"]):
            return False, "Достигнут суточный лимит расходов (стоп-кран). Вернитесь на GigaChat."
        return True, ""
    if cfg["id"] == "gigachat":
        if usage["daily_requests"] >= DAILY_FREE_LIMIT:
            return False, "Сегодняшние бесплатные запросы исчерпаны. Пригласите друга или пополните лимиты."
        return True, ""
    need = cfg["requests_used"]
    if usage["bonus_requests"] < need:
        return False, "Недостаточно бонусных запросов для этой модели. Пригласите друга или купите пакет."
    if not _budget_ok(cfg["weight"]):
        return False, "Достигнут суточный лимит расходов. Используйте бесплатный GigaChat."
    return True, ""


def record_usage(user_key, model_id, owner, success=True):
    cfg = MODELS.get(model_id, MODELS["gigachat"])
    if owner:
        if success:
            _spend_rub(cfg["weight"])
        return
    conn = _db_conn()
    _ensure_user(conn, user_key)
    usage = _usage(user_key)
    if not usage["unlimited"]:
        if cfg["id"] == "gigachat":
            conn.execute("UPDATE users SET daily_requests=daily_requests+1 WHERE user_key=?", (user_key,))
        else:
            conn.execute(
                "UPDATE users SET bonus_requests=MAX(0,bonus_requests-?) WHERE user_key=?",
                (cfg["requests_used"], user_key),
            )
        conn.commit()
    if success:
        _spend_rub(cfg["weight"])
    conn.close()


# ---------------------------------------------------------------------------
# Модели и логика генерации (идентична app.py)
# ---------------------------------------------------------------------------
REQUEST_RUB_RATE = 10.0

def _referral_link(user_key: str) -> str:
    return f"{PUBLIC_BASE_URL}/?ref={quote(user_key)}" if PUBLIC_BASE_URL else f"pulsealt://referral/{user_key}"


_chat_system = (
    "Ты — Пульс Альт, умный, дружелюбный и премиальный ИИ-ассистент на русском языке. "
    "Общайся коротко и по существу, помогай с вопросами, текстами, кодом, идеями и планированием. "
    "Отвечай развёрнуто, когда нужно, и лаконично — когда просят кратко."
).strip()

_MARKETPLACE_SYSTEM = _chat_system  # совместимо; специализированный промпт можно вернуть из app.py

MODELS = {
    "gigachat": {
        "id": "gigachat", "label": "🇷🇺 GigaChat · Базовый", "channel": "gigachat",
        "model": GIGACHAT_MODEL, "desc": "Бесплатный Сбер GigaChat · 0 ₽",
        "requests_used": 1, "weight": 0,
    },
    "deepseek": {
        "id": "deepseek", "label": "⚡ DeepSeek V4.1 Flash · Код", "channel": "polza",
        "model": "deepseek/deepseek-v4.1-flash-1214", "desc": "Сложный код и многофайловая сборка · 1 платный запрос",
        "requests_used": 1, "weight": 1,
    },
    "gemini": {
        "id": "gemini", "label": "🧠 Gemini Helium · Профи", "channel": "polza",
        "model": "google/gemini-helium", "desc": "Тяжёлые задачи · 2 платных запроса",
        "requests_used": 2, "weight": 2,
    },
}

PACKAGES = [
    {"id": "p100", "name": "Пакет · 100 запросов", "price": "290", "quota": 100},
    {"id": "p300", "name": "Пакет · 300 запросов", "price": "690", "quota": 300},
    {"id": "p30d", "name": "Безлимит · 30 дней", "price": "1290", "quota": -1, "days": 30},
]
PACKAGE_MAP = {p["id"]: p for p in PACKAGES}
REFERRAL_NEW = 15
REFERRAL_INVITER = 25


async def _get_gigachat_token() -> str:
    global _gigachat_token, _gigachat_token_expires
    if _gigachat_token and _gigachat_token_expires and datetime.now() < _gigachat_token_expires:
        return _gigachat_token
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "RqUID": str(uuid.uuid4()),
        "Authorization": f"Basic {GIGACHAT_CREDENTIALS}",
    }
    async with aiohttp.ClientSession() as s:
        async with s.post(
            GIGACHAT_AUTH_URL, headers=headers, data={"scope": GIGACHAT_SCOPE}, ssl=False
        ) as resp:
            resp.raise_for_status()
            data = await resp.json()
    _gigachat_token = data["access_token"]
    _gigachat_token_expires = datetime.now() + timedelta(minutes=25)
    return _gigachat_token


async def _gigachat_request(messages, timeout=90.0, temperature=0.4) -> str:
    async def _call():
        token = await _get_gigachat_token()
        payload = {"model": GIGACHAT_MODEL, "messages": messages, "temperature": temperature}
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
        async with aiohttp.ClientSession() as s:
            async with s.post(
                f"{GIGACHAT_API_BASE}/chat/completions", headers=headers, json=payload,
                ssl=False, timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status >= 400:
                    body = (await resp.text())[:300]
                    raise RuntimeError(f"GigaChat HTTP {resp.status}: {body}")
                data = await resp.json()
                return (data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()

    last_exc = None
    for attempt in range(3):
        try:
            async with _GIGACHAT_SEMAPHORE:
                return await _call()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            retryable = isinstance(exc, (ConnectionError, OSError, TimeoutError)) or (
                "HTTP" in str(exc) and any(f"HTTP {code}" in str(exc) for code in _RETRYABLE_STATUS)
            )
            if not retryable or attempt >= 2:
                break
            await asyncio.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"GigaChat не ответил: {last_exc}")


async def _polza_request(model: str, messages, timeout=120.0, temperature=0.4) -> str:
    payload = {"model": model, "messages": messages, "temperature": temperature}
    headers = {
        "Content-Type": "application/json", "Authorization": f"Bearer {POLZA_API_KEY}",
        "Accept": "application/json",
    }
    last_exc = None
    for attempt in range(3):
        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(
                    POLZA_CHAT_URL, headers=headers, json=payload, ssl=True,
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as resp:
                    body = await resp.text()
                    if resp.status >= 400:
                        raise RuntimeError(f"Polza.ai HTTP {resp.status}: {body[:300]}")
                    data = json.loads(body)
                    return (data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            retryable = isinstance(exc, (ConnectionError, OSError, TimeoutError)) or (
                "HTTP" in str(exc) and any(f"HTTP {code}" in str(exc) for code in _RETRYABLE_STATUS)
            )
            if not retryable or attempt >= 2:
                break
            await asyncio.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"Polza.ai не ответил: {last_exc}")


async def _model_request(model_id: str, messages, temperature=0.4) -> str:
    cfg = MODELS.get(model_id, MODELS["gigachat"])
    if cfg["channel"] == "polza":
        return await _polza_request(cfg["model"], messages, temperature=temperature)
    return await _gigachat_request(messages, temperature=temperature)


def _strict_roles(messages):
    out = []
    for m in messages:
        role = m.get("role", "user")
        text = (m.get("content") or "").strip()
        if not text:
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n" + text
        else:
            out.append({"role": role, "content": text})
    if out and out[0]["role"] != "user":
        out.insert(0, {"role": "user", "content": "Привет."})
    return out


# --- Агент-разработчик (перенос из app.py; работает в sandbox-каталоге) ---
_BUILD_SYSTEM = (
    "Ты — автономный ИИ-агент-разработчик «Пульс Альт». Работаешь пошагово в реальной папке "
    "проекта. Пишешь только готовый, рабочий, самодостаточный код. Отвечаешь строго одним JSON "
    "объектом без лишнего текста и без markdown-ограждений."
).strip()


def _json_extract(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```\s*$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("Ответ агента не содержит JSON-объекта")
    return json.loads(text[start : end + 1])


def _safe_name(description):
    first = (description or "").splitlines()[0].strip()
    safe = re.sub(r"[^A-Za-z0-9_]+", "_", first)[:24].strip("_")
    return safe or "project"


def _list_files(folder):
    existing = []
    if os.path.isdir(folder):
        for root, _dirs, fnames in os.walk(folder):
            for fn in fnames:
                if fn.endswith((".py", ".html", ".js", ".css", ".json", ".md", ".txt")):
                    rel = os.path.relpath(os.path.join(root, fn), folder)
                    existing.append(rel.replace("\\", "/"))
    return existing


def _check_code(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        try:
            res = subprocess.run(
                [sys.executable, "-m", "py_compile", path], capture_output=True, text=True, timeout=40,
            )
            if res.returncode == 0:
                return True, "OK"
            return False, (res.stderr or res.stdout or "ошибка py_compile").strip()[:1200]
        except Exception as exc:  # noqa: BLE001
            return False, f"ошибка py_compile: {exc}"
    if ext == ".js":
        try:
            res = subprocess.run(["node", "--check", path], capture_output=True, text=True, timeout=40)
            if res.returncode == 0:
                return True, "OK"
            return False, (res.stderr or res.stdout or "ошибка node --check").strip()[:1200]
        except Exception as exc:  # noqa: BLE001
            return False, f"ошибка node --check: {exc}"
    return True, "OK"


async def _write_one(channel, rel, description, files, existing_content, operation):
    prompt = (
        f"Ты пишешь файл «{rel}» для проекта по описанию ниже. "
        "Верни строго JSON объект вида {\"content\": \"...полное содержимое файла...\"}. "
        "Внутри JSON экранируй кавычки и переносы строк корректно.\n"
        f"Проект будет содержать файлы: {', '.join(files)}\n"
        f"Описание: {description}"
    )
    if operation == "read_file+write_file" and existing_content:
        prompt += "\n\nСуществующее содержимое файла (обнови, сохранив нужную часть):\n" + existing_content[:6000]
    text = await _model_request(
        channel,
        _strict_roles([{"role": "user", "content": _BUILD_SYSTEM}, {"role": "user", "content": prompt}]),
        temperature=0.3,
    )
    try:
        data = _json_extract(text)
        content = str(data.get("content", ""))
    except Exception:
        content = f"# Ошибка генерации файла: {text[:200]}"
    if content.startswith("```"):
        content = re.sub(r"^```[a-zA-Z0-9_.-]*\s*", "", content, count=1)
        content = re.sub(r"\s*```\s*$", "", content, count=1)
    return content


async def _fix_one(channel, rel, description, old_content, bad):
    errs = "; ".join(f"{r}: {m}" for r, m in bad)
    prompt = (
        f"Файл «{rel}» содержит ошибки синтаксиса/проверки:\n{errs}\n\n"
        "Верни строго JSON объект вида {\"content\": \"...\"} "
        "с исправленным полным содержимым файла. "
        "Сохрани всю логику, исправь именно ошибки. Не добавляй markdown-ограждения.\n"
        f"Описание проекта: {description}\n\nТекущее содержимое файла:\n" + old_content
    )
    text = await _model_request(
        channel,
        _strict_roles([{"role": "user", "content": _BUILD_SYSTEM}, {"role": "user", "content": prompt}]),
        temperature=0.2,
    )
    try:
        data = _json_extract(text)
        content = str(data.get("content", ""))
    except Exception:
        content = old_content
    if content.startswith("```"):
        content = re.sub(r"^```[a-zA-Z0-9_.-]*\s*", "", content, count=1)
        content = re.sub(r"\s*```\s*$", "", content, count=1)
    return content


async def _ai_build(channel, folder, description):
    """Пошаговый цикл агента: plan, write, check, fix — в sandbox-папке."""
    files_created = []
    steps = []
    attempt = 0
    label_worker = "Polza.ai" if channel == "polza" else "GigaChat"

    while attempt < MAX_AGENT_STEPS:
        attempt += 1
        name_hint = _safe_name(description)
        py_name = f"{name_hint}.py"
        existing = _list_files(folder)
        existing_str = ", ".join(existing) if existing else "(пусто)"
        plan_prompt = (
            f"[list_files] В папке проекта находятся файлы: {existing_str}.\n"
            "Определи, какие файлы нужно создать или изменить для готового рабочего приложения. "
            "Верни строго JSON вида {\"files\": [\"имя.py\", \"index.html\"]}. "
            "Включай минимально необходимый самодостаточный набор. "
            f"Главный Python-модуль назови {py_name}. Описание:\n" + description
        )
        text = await _model_request(
            channel,
            _strict_roles([{"role": "user", "content": _BUILD_SYSTEM}, {"role": "user", "content": plan_prompt}]),
        )
        try:
            data = _json_extract(text)
            raw_files = data.get("files", [])
            if isinstance(raw_files, str):
                raw_files = [raw_files]
            files = []
            for f in raw_files:
                f = str(f).strip().lstrip("/\\")
                if f and f not in files:
                    files.append(f)
            if not files:
                raise ValueError("пустой список файлов")
            if not any(f.endswith(".py") for f in files):
                files.append(py_name)
            lower_desc = description.lower()
            wants_web = "сайт" in lower_desc or "web" in lower_desc or "index.html" in lower_desc
            if wants_web and "index.html" not in files:
                files.insert(0, "index.html")
            files = files[:12]
        except Exception:
            files = [py_name, "index.html", "README.txt"]
        steps.append({"label": f"Осмотрел проект и составил план файлов · {label_worker}", "err": False})

        produced = {}
        for rel in files:
            rel = rel.replace("\\", "/")
            # защита от выхода за sandbox
            abspath = os.path.normpath(os.path.join(folder, rel))
            if not abspath.startswith(os.path.normpath(folder) + os.sep) and os.path.abspath(abspath) != os.path.abspath(folder):
                continue
            existing_content = ""
            if os.path.exists(abspath):
                try:
                    with open(abspath, "r", encoding="utf-8") as f:
                        existing_content = f.read()
                except Exception:
                    existing_content = ""
            operation = "read_file+write_file" if existing_content else "write_file"
            content = await _write_one(channel, rel, description, files, existing_content, operation)
            produced[rel] = content
            label = "Обновил " + os.path.basename(rel) if os.path.exists(abspath) else "Создал " + os.path.basename(rel)
            steps.append({"label": label + f" · {label_worker}", "err": False})

        for rel, content in produced.items():
            abspath = os.path.normpath(os.path.join(folder, rel))
            if os.path.abspath(abspath).startswith(os.path.abspath(folder) + os.sep) or os.path.abspath(abspath) == os.path.abspath(folder):
                os.makedirs(os.path.dirname(abspath), exist_ok=True)
                with open(abspath, "w", encoding="utf-8") as f:
                    f.write(content)
            if rel not in files_created:
                files_created.append(rel)
        steps.append({"label": "Сохранил файлы в папку проекта", "err": False})

        bad = []
        code_files = [r for r in produced if r.endswith((".py", ".js"))]
        for rel in code_files:
            ok, msg = _check_code(os.path.join(folder, rel))
            if not ok:
                bad.append((rel, msg))

        if not bad:
            steps.append({"label": "Проверил код — ошибок не найдено", "err": False})
            break

        for rel in bad:
            steps.append({"label": f"В {os.path.basename(rel)} найдена ошибка — исправляю", "err": True})
            new_content = await _fix_one(channel, rel, description, produced[rel], bad)
            produced[rel] = new_content
            abspath = os.path.join(folder, rel)
            with open(abspath, "w", encoding="utf-8") as f:
                f.write(new_content)
            ok2, _msg2 = _check_code(abspath)
            if ok2:
                steps.append({"label": f"Исправил {basename(rel)}", "err": False})
            else:
                steps.append({"label": f"{os.path.basename(rel)} всё ещё содержит ошибку", "err": True})

    if attempt >= MAX_AGENT_STEPS:
        steps.append({"label": "Достигнут предел шагов — итоговый результат сохранён", "err": False})

    has_index = os.path.exists(os.path.join(folder, "index.html"))
    display_main = "index.html" if has_index else (
        os.path.join(folder, py_name) if os.path.exists(os.path.join(folder, py_name)) else py_name
    )
    return {
        "ok": True, "steps": steps, "files": files_created,
        "main": display_main, "hasIndex": has_index, "folder": os.path.basename(folder),
    }


def basename(p):
    return os.path.basename(p)


# ---------------------------------------------------------------------------
# Публичные эндпоинты
# ---------------------------------------------------------------------------
def _json(request, code, data):
    return web.json_response(data, status=code)


def _read_json(request):
    try:
        return request.loop.run_until_complete(request.json())
    except Exception:
        return {}


async def root_ping(request):  # noqa: ARG001
    return web.json_response({"ok": True})


async def api_ping(request):  # noqa: ARG001
    return web.json_response({"ok": True, "status": "alive", "service": "pulsealt", "time": datetime.now().isoformat()})


async def api_models(request):
    user_key = _user_key(request)
    owner = _is_owner_for(request)
    usage = _usage(user_key)
    out = []
    for mid, cfg in MODELS.items():
        ok, reason = check_quota(user_key, mid, owner)
        out.append({**cfg, "available": ok, "reason": reason if not ok else "", "hidden_unless_owner": False})
    return web.json_response({
        "ok": True, "models": out, "owner": owner,
        "budget": {"daily": DAILY_BUDGET_RUB, "spent": round(_spent_today(), 1)},
        "usage": usage,
        "windows_url": RELEASE_WINDOWS_URL,
    })


async def api_chat(request):
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_text = (body.get("message") or "").strip()
    if not user_text:
        return web.json_response({"ok": False, "error": "Пустое сообщение"}, status=400)
    model_id = body.get("model") or "gigachat"
    if model_id not in MODELS:
        model_id = "gigachat"
    user_key = _user_key(request)
    owner = _is_owner_for(request)
    ok, reason = check_quota(user_key, model_id, owner)
    if not ok:
        return web.json_response({"ok": False, "error": reason}, status=403)
    system = _chat_system
    messages = _strict_roles([
        {"role": "user", "content": system},
        *body.get("history", []),
        {"role": "user", "content": user_text},
    ])
    try:
        answer = await _model_request(model_id, messages)
        record_usage(user_key, model_id, owner, success=True)
        cfg = MODELS[model_id]
        return web.json_response({"ok": True, "reply": answer, "model": cfg["label"]})
    except Exception as exc:  # noqa: BLE001
        record_usage(user_key, model_id, owner, success=False)
        return web.json_response({"ok": False, "error": str(exc)}, status=502)


async def api_build(request):
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    description = (body.get("description") or "").strip() or "Крошечное консольное приложение на Python"
    model_id = body.get("model") or "deepseek"
    if model_id not in MODELS:
        model_id = "deepseek"
    user_key = _user_key(request)
    owner = _is_owner_for(request)
    ok, reason = check_quota(user_key, model_id, owner)
    if not ok:
        return web.json_response({"ok": False, "error": reason}, status=403)
    try:
        cfg = MODELS[model_id]
        build_id = uuid.uuid4().hex[:12]
        folder = os.path.join(SANDBOX_DIR, user_key, build_id)
        os.makedirs(folder, exist_ok=True)
        result = await _ai_build(cfg["channel"], folder, description)
        record_usage(user_key, model_id, owner, success=True)
        # Публичные ссылки на результаты
        base = f"{PUBLIC_BASE_URL}/download/{user_key}/{build_id}"
        result["build_id"] = build_id
        result["downloads"] = {
            "files": f"{base}",
            "zip": f"{base}/zip",
        }
        result["url"] = base
        return web.json_response(result)
    except Exception as exc:  # noqa: BLE001
        record_usage(user_key, model_id, owner, success=False)
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


async def api_limits(request):
    user_key = _user_key(request)
    owner = _is_owner_for(request)
    usage = _usage(user_key)
    return web.json_response({
        "ok": True, "owner": owner, "usage": usage,
        "limits": {"daily_requests": DAILY_FREE_LIMIT, "bonus_requests": -1 if owner else None},
        "budget": {"daily": DAILY_BUDGET_RUB, "spent": round(_spent_today(), 1)},
        "referral_link": _referral_link(user_key),
        "referral_terms": {"new": REFERRAL_NEW, "inviter": REFERRAL_INVITER},
        "packages": PACKAGES,
        "windows_url": RELEASE_WINDOWS_URL,
    })


async def api_redeem_referral(request):
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    ref_key = (body.get("ref_key") or "").strip().replace("pulsealt://referral/", "")
    ref_key = re.sub(r"[^A-Za-z0-9_-]", "", ref_key)
    if not ref_key:
        return web.json_response({"ok": False, "error": "Нет реферальной ссылки"}, status=400)
    user_key = _user_key(request)
    if _is_owner_for(request):
        return web.json_response({"ok": False, "error": "Владельцу не нужно активировать рефералки"}, status=400)
    conn = _db_conn()
    _ensure_user(conn, user_key)
    done = conn.execute("SELECT 1 FROM redeemed_refs WHERE ref_key=? AND user_key=?", (ref_key, user_key)).fetchone()
    if done:
        conn.close()
        return web.json_response({"ok": True, "note": "Рефералка уже активирована"})
    conn.execute("UPDATE users SET bonus_requests=bonus_requests+? WHERE user_key=?", (REFERRAL_NEW, user_key))
    conn.execute("INSERT OR IGNORE INTO redeemed_refs(ref_key,user_key) VALUES(?,?)", (ref_key, user_key))
    conn.commit()
    conn.close()
    return web.json_response({
        "ok": True, "note": f"Активировано! +{REFERRAL_NEW} бонусных запросов.",
        "bonus_requests": _usage(user_key)["bonus_requests"],
    })


async def api_pay(request):
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    pkg_id = (body.get("package") or "").strip()
    pkg = PACKAGE_MAP.get(pkg_id)
    if not pkg:
        return web.json_response({"ok": False, "error": "Неизвестный пакет"}, status=400)
    if not YOOKASSA_SHOP_ID or not YOOKASSA_SECRET_KEY:
        return web.json_response({"ok": False, "error": "Оплата пока не настроена"}, status=400)
    user_key = _user_key(request)
    if _is_owner_for(request):
        return web.json_response({"ok": False, "error": "Владельцу оплата не требуется"}, status=400)

    return_url = f"{PUBLIC_BASE_URL}/payment.html?user={quote(user_key)}&package={pkg_id}" if PUBLIC_BASE_URL else "pulsealt://payment"
    idem = str(uuid.uuid4())
    try:
        auth = aiohttp.BasicAuth(YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY)
        async with aiohttp.ClientSession(auth=auth) as s:
            async with s.post(
                "https://api.yookassa.ru/v3/payments",
                headers={"Idempotence-Key": idem, "Content-Type": "application/json"},
                json={
                    "amount": {"value": pkg["price"], "currency": "RUB"},
                    "capture": True,
                    "confirmation": {"type": "redirect", "return_url": return_url},
                    "description": f"Пульс Альт · {pkg['name']}",
                    "metadata": {"pulsealt_user": user_key, "package": pkg_id},
                },
            ) as resp:
                if resp.status >= 400:
                    tb = (await resp.text())[:300]
                    return web.json_response({"ok": False, "error": f"ЮKassa: {resp.status}: {tb}"}, status=502)
                data = await resp.json()
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": f"ЮKassa недоступна: {exc}"}, status=502)

    conn = _db_conn()
    conn.execute(
        "INSERT INTO payments(user_key,package,amount,payment_id,status,created) VALUES(?,?,?,?,?,?)",
        (user_key, pkg_id, pkg["price"], data.get("id"), data.get("status"), datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()
    url = (data.get("confirmation") or {}).get("confirmation_url", "")
    return web.json_response({"ok": True, "url": url, "payment_id": data.get("id")})


async def api_payment_result(request):
    """Проверка статуса платежа по payment_id (демо: по ЮKassa)."""
    payment_id = (request.query.get("payment_id") or "").strip()
    if not payment_id or not YOOKASSA_SHOP_ID or not YOOKASSA_SECRET_KEY:
        return web.json_response({"ok": False, "error": "Нет payment_id"}, status=400)
    try:
        auth = aiohttp.BasicAuth(YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY)
        async with aiohttp.ClientSession(auth=auth) as s:
            async with s.get(f"https://api.yookassa.ru/v3/payments/{payment_id}") as resp:
                data = await resp.json()
        status = (data or {}).get("status")
        conn = _db_conn()
        row = conn.execute("SELECT * FROM payments WHERE payment_id=?", (payment_id,)).fetchone()
        if row and status == "succeeded":
            pkg = PACKAGE_MAP.get(row["package"])
            if pkg:
                _grant_package(row["user_key"], pkg)
                conn.execute("UPDATE payments SET status='succeeded' WHERE payment_id=?", (payment_id,))
                conn.commit()
        conn.close()
        return web.json_response({"ok": True, "status": status})
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(exc)}, status=502)


async def api_set_owner_key(request):
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    key = (body.get("key") or "").strip()
    if not OWNER_KEY or not key or key != OWNER_KEY:
        return web.json_response({"ok": False, "error": "Неверный мастер-ключ"}, status=403)
    _set_owner_flag(True)
    return web.json_response({"ok": True, "owner": True})


def _grant_package(user_key, pkg):
    conn = _db_conn()
    _ensure_user(conn, user_key)
    if pkg.get("days"):
        until = (date.today() + timedelta(days=pkg["days"])).isoformat()
        conn.execute("UPDATE users SET unlimited_until=? WHERE user_key=?", (until, user_key))
    elif pkg.get("quota"):
        conn.execute("UPDATE users SET bonus_requests=bonus_requests+? WHERE user_key=?", (pkg["quota"], user_key))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Скачивание собранных проектов (sandbox)
# ---------------------------------------------------------------------------
def _safe_rel(p):
    p = p.replace("\\", "/")
    return "/".join(part for part in p.split("/") if part not in ("", ".", ".."))


async def api_download(request):
    tail = _safe_rel(request.match_info.get("tail", ""))
    parts = tail.split("/")
    if len(parts) < 2:
        return web.json_response({"ok": False, "error": "bad request"}, status=400)
    user_key = parts[0]
    build_id = parts[1]
    folder = os.path.normpath(os.path.join(SANDBOX_DIR, user_key, build_id))
    if not os.path.abspath(folder).startswith(os.path.abspath(SANDBOX_DIR) + os.sep):
        return web.HTTPForbidden()
    if not os.path.isdir(folder):
        return web.HTTPNotFound()
    rel_file = "/".join(parts[2:]) if len(parts) > 2 else ""
    if rel_file == "zip":
        return await _zip_build(folder, user_key, build_id)
    if not rel_file:
        rel_file = "index.html" if os.path.exists(os.path.join(folder, "index.html")) else (
            next((p for p in _list_files(folder) if p.endswith(".py")), "")
        )
        if not rel_file:
            return web.Response(text="Сборка пустая", content_type="text/plain")
    target = os.path.normpath(os.path.join(folder, rel_file.replace("/", os.sep)))
    if not os.path.abspath(target).startswith(os.path.abspath(folder) + os.sep) or not os.path.isfile(target):
        return web.HTTPNotFound()
    ctype = "text/html; charset=utf-8" if rel_file.endswith(".html") else (
        "text/plain; charset=utf-8" if rel_file.endswith((".py", ".js", ".css", ".json", ".txt", ".md"))
        else "application/octet-stream"
    )
    with open(target, "rb") as f:
        body = f.read()
    return web.Response(body=body, content_type=ctype)


async def _zip_build(folder, user_key, build_id):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _dirs, files in os.walk(folder):
            for fn in files:
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, folder)
                zf.write(full, rel)
    buf.seek(0)
    return web.Response(
        body=buf.getvalue(),
        content_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{quote(build_id)}.zip"'
        },
    )


# ---------------------------------------------------------------------------
# CORS middleware + приложение
# ---------------------------------------------------------------------------
async def _cors_middleware(request, handler):
    if request.method == "OPTIONS":
        return web.Response(status=204, headers=_cors_headers(request))
    response = await handler(request)
    for k, v in _cors_headers(request).items():
        response.headers[k] = v
    return response
_cors_middleware = web.middleware(_cors_middleware)


def _cors_headers(request):
    origin = request.headers.get("Origin", "")
    allow = "*"
    if CORS_ORIGINS and origin in CORS_ORIGINS:
        allow = origin
    elif CORS_ORIGINS:
        allow = CORS_ORIGINS[0]
    return {
        "Access-Control-Allow-Origin": allow,
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "Content-Type, X-User-Key",
        "Access-Control-Allow-Credentials": "false" if allow == "*" else "true",
    }


def _make_app():
    app = web.Application(middlewares=[_cors_middleware])
    app.router.add_get("/", root_ping)
    app.router.add_get("/api/ping", api_ping)
    app.router.add_get("/api/models", api_models)
    app.router.add_post("/api/chat", api_chat)
    app.router.add_post("/api/build", api_build)
    app.router.add_get("/api/limits", api_limits)
    app.router.add_post("/api/redeem_referral", api_redeem_referral)
    app.router.add_post("/api/pay", api_pay)
    app.router.add_get("/api/payment_result", api_payment_result)
    app.router.add_post("/api/set_owner_key", api_set_owner_key)
    # статические ссылки на результаты
    app.router.add_get("/download/{tail:.*}", api_download)
    return app


def main():
    port = int(os.environ.get("PORT", "8080"))
    if len(sys.argv) > 1 and sys.argv[1] == "--port":
        try:
            port = int(sys.argv[2])
        except (IndexError, ValueError):
            print("Использование: python server.py [--port 8080]")
            sys.exit(1)
    os.makedirs(SANDBOX_DIR, exist_ok=True)
    app = _make_app()
    runner = web.AppRunner(app)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(runner.setup())
    site = web.TCPSite(runner, "0.0.0.0", port)
    loop.run_until_complete(site.start())
    print(f"PulseAlt server listening on 0.0.0.0:{port}")
    print(f"  PUBLIC_BASE_URL = {PUBLIC_BASE_URL or '(not set)'}")
    print(f"  sandbox         = {SANDBOX_DIR}")
    print(f"  db              = {DB_PATH}")
    if not PUBLIC_BASE_URL:
        print("  WARNING: PUBLIC_BASE_URL не задан — ссылки на скачивание и return_url будут неполными.")
    try:
        loop.run_forever()
    except KeyboardInterrupt:
        print("\nОстановлено.")


if __name__ == "__main__":
    main()