"""Пульс Альт — десктопный клиент (локальное окно pywebview + облачный бэкенд).

Архитектура «клиент ↔ облако»:
  * Локально на ПК работают только операции с проектом:
      - выбор папки проекта (Tk-диалог),
      - чтение и правка файлов,
      - локальная сборка кода (агент-цикл) и запуск результата в браузере,
      - открытие готовых HTML-файлов и экспорт ZIP.
  * Все запросы к нейросетям (GigaChat, DeepSeek, Gemini), учёт лимитов,
    реферальная программа и оплата ЮKassa выполняются ЧЕРЕЗ облачный бэкенд
    (server.py) по адресу PULSEALT_API_BASE. На локальной машине НЕ хранится
    ни одного секретного ключа — только идентификатор клиента (не секрет),
    который передаётся в заголовке X-User-Key.

    Если сервер при запуске не может достучаться до облачного API, клиент
    всё равно открывается и показывает понятное сообщение «облако недоступно».

Запуск:
    python app.py                 # окно pywebview
    PULSEALT_API_BASE=... python app.py   # переопределить адрес облака

Локальные эндпоинты (aiohttp, 127.0.0.1):
    GET  /                        — UI приложения (index.html)
    POST /api/select_folder       — выбор папки проекта на этом ПК
    GET  /api/local_project       — текущая выбранная папка
    POST /api/list_files          — перечислить файлы папки
    POST /api/read_file           — прочитать файл
    POST /api/write_file          — записать/изменить файл
    POST /api/local_build         — сборка кода в выбранную папку (модели — облако)
    POST /api/open_browser        — запустить index.html в браузере
    POST /api/open_file           — открыть готовый HTML в браузере
    POST /api/export_zip          — упаковать папку в ZIP

Прокси на облачный бэкенд:
    GET  /api/ping /api/models /api/limits /api/payment_result
    POST /api/chat /api/build /api/redeem_referral /api/pay /api/set_owner_key
"""

import os
import re
import socket
import sys
import threading

# ---- Пути и база дистрибутива ----
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

WINDOW_BG_COLOR = "#07090F"

# Облачный бэкенд (единственное место, где указывается адрес; секретов здесь НЕТ).
CLOUD_API_BASE = os.environ.get(
    "PULSEALT_API_BASE", "https://bot-1797772602-2575-neurorodion-dev.bothost.tech"
).rstrip("/")

MAX_AGENT_STEPS = 8
REQUEST_RUB_RATE = 10.0

# Модельный диапазон совпадает с облачным сервером (id используются как есть).
MODELS = {
    "gigachat": {"id": "gigachat", "label": "🇷🇺 GigaChat · Базовый", "model": "GigaChat"},
    "deepseek": {"id": "deepseek", "label": "⚡ DeepSeek V4.1 Flash · Код", "model": "deepseek/deepseek-v4.1-flash-1214"},
    "gemini": {"id": "gemini", "label": "🧠 Gemini Helium · Профи", "model": "google/gemini-helium"},
}

APP_DATA = os.path.join(
    os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "PulseAlt"
)
_CMD_README = (
    "Проект сгенерирован ИИ-агентом «Пульс Альт».\n"
    "Запуск: pip install -r requirements.txt, затем запустите главный файл.\n"
    "Папка: {folder}\nСгенерировано: {date}\n"
)


def _resource_path(*names):
    if getattr(sys, "_MEIPASS", None):
        cand = os.path.join(sys._MEIPASS, *names)
        if os.path.exists(cand):
            return cand
    for cand in [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), *names),
        os.path.join(os.getcwd(), *names),
    ]:
        if os.path.exists(cand):
            return cand
    if getattr(sys, "_MEIPASS", None):
        return os.path.join(sys._MEIPASS, *names)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), *names)


# Специализированный системный промпт для селлеров маркетплейсов (WB / Ozon / Яндекс Маркет).
# Только клиентская подсказка для определения тематики; сам запрос уходит в облако.
_MARKETPLACE_SYSTEM = (
    "Ты — эксперт по карточкам товаров на маркетплейсах Wildberries, Ozon и Яндекс Маркет. "
    "По запросу селлера выдавай готовый к копированию, структурированный результат с чёткими "
    "разделами и заголовками. Используй прямое форматирование (заголовки, списки, таблицы через "
    "табуляцию), чтобы текст можно было сразу вставить в карточку или редактор."
).strip()


def _is_marketplace_request(text):
    """Определяет, относится ли запрос к продажам на маркетплейсах и карточкам товаров."""
    if not text:
        return False
    low = text.lower()
    markers = [
        "wb", "wildberries", "ozon", "яндекс маркет", "market", "карточка товара",
        "карточку товара", "карточки товар", "селлер", "продающий заголовок",
        "infographic", "инфографик", "юнит-эконом", "отзыв покупате", "характеристик",
        "маркетплейс", "скрытые слова", "продвижение карточки", "ключевые слова", "ключи для",
    ]
    return any(m in low for m in markers)


class _TkPicker:
    """Окно выбора папки в фоновом потоке."""

    def __init__(self):
        self.result = None
        self.done = threading.Event()

    def _run(self):
        try:
            import tkinter
            from tkinter import filedialog
            root = tkinter.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            folder = filedialog.askdirectory(title="Выберите папку проекта «Пульс Альт»")
            root.destroy()
            self.result = folder
        except Exception as exc:  # noqa: BLE001
            self.result = None
            print("Tk folder picker error:", exc)
        finally:
            self.done.set()

    def pick(self, timeout: float = 600.0):
        threading.Thread(target=self._run, daemon=True).start()
        self.done.wait(timeout)
        return self.result


def _client_key() -> str:
    """Устойчивый идентификатор клиента (НЕ секрет) для облачных лимитов/рефералки/оплаты."""
    try:
        os.makedirs(APP_DATA, exist_ok=True)
        p = os.path.join(APP_DATA, "client_key.txt")
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                key = f.read().strip()
            if key:
                return key
        import hashlib
        host = socket.gethostname() or "unknown"
        user = os.environ.get("USERNAME", os.path.expanduser("~"))
        key = "ck_" + hashlib.sha256((host + "|" + user).encode()).hexdigest()[:24]
        try:
            with open(p, "w", encoding="utf-8") as f:
                f.write(key)
        except Exception:  # noqa: BLE001
            pass
        return key
    except Exception:  # noqa: BLE001
        return "guest"


def _client_device_fp() -> str:
    """Устойчивый отпечаток устройства для X-Device-FP (сервер привязывает к нему квоту).

    Использует идентификатор клиента + имя машины, чтобы очистка localStorage
    или смена браузера не давали повторного стартового бонуса/дневной квоты.
    """
    try:
        import hashlib
        base = _client_key() + "|" + (socket.gethostname() or "unknown")
        return "f" + hashlib.sha256(base.encode()).hexdigest()[:20]
    except Exception:  # noqa: BLE001
        return "f0"


# ---------------------------------------------------------------------------
# Облачный прокси — ЕДИНСТВЕННЫЙ путь ко всем AI-запросам, лимитам, оплате.
# Секреты живут только на сервере; сюда попадает только идентификатор клиента.
# ---------------------------------------------------------------------------
async def _cloud_request(method: str, path: str, body=None, query=None):
    import asyncio
    import aiohttp

    url = CLOUD_API_BASE + path
    headers = {
        "Content-Type": "application/json",
        "X-User-Key": _client_key(),
        "X-Device-FP": _client_device_fp(),
        "Accept": "application/json",
    }
    timeout = aiohttp.ClientTimeout(total=300)
    async with aiohttp.ClientSession(timeout=timeout) as s:
        async with s.request(method, url, headers=headers, json=body, params=query or {}) as resp:
            try:
                payload = await resp.json(content_type=None)
            except Exception:  # noqa: BLE001
                text = await resp.text()
                payload = {"ok": False, "error": text[:500]}
            return payload, resp.status


async def _model_request(model_id: str, messages, temperature=0.4) -> str:
    """Запрос к модели ЧЕРЕЗ облачный бэкенд (без локальных ключей)."""
    if not messages:
        raise RuntimeError("Пустое сообщение")
    last = messages[-1]
    user_text = (last.get("content") or "").strip()
    history = messages[:-1] if len(messages) > 1 else []
    try:
        payload, _status = await _cloud_request(
            "POST", "/api/chat",
            {"message": user_text, "history": history, "model": model_id},
        )
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Облако недоступно: {exc}") from exc
    if not payload.get("ok"):
        raise RuntimeError(payload.get("error") or "Облачный бэкенд не ответил")
    return (payload.get("reply") or "").strip()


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


# ---------------------------------------------------------------------------
# Агент-разработчик: локальная сборка в выбранную папку (модели — облако)
# ---------------------------------------------------------------------------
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
    import json
    return json.loads(text[start:end + 1])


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
    import subprocess
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        try:
            res = subprocess.run(
                [sys.executable, "-m", "py_compile", path],
                capture_output=True, text=True, timeout=40,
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


async def _write_one(model_id, rel, description, files, existing_content, operation):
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
        model_id,
        _strict_roles([{"role": "user", "content": _BUILD_SYSTEM}, {"role": "user", "content": prompt}]),
        temperature=0.3,
    )
    try:
        data = _json_extract(text)
        content = str(data.get("content", ""))
    except Exception:  # noqa: BLE001
        content = f"# Ошибка генерации файла: {text[:200]}"
    if content.startswith("```"):
        content = re.sub(r"^```[a-zA-Z0-9_.-]*\s*", "", content, count=1)
        content = re.sub(r"\s*```\s*$", "", content, count=1)
    return content


async def _fix_one(model_id, rel, description, old_content, bad):
    errs = "; ".join(f"{r}: {m}" for r, m in bad)
    prompt = (
        f"Файл «{rel}» содержит ошибки синтаксиса/проверки:\n{errs}\n\n"
        "Верни строго JSON объект вида {\"content\": \"...\"} "
        "с исправленным полным содержимым файла. "
        "Сохрани всю логику, исправь именно ошибки. Не добавляй markdown-ограждения.\n"
        f"Описание проекта: {description}\n\nТекущее содержимое файла:\n" + old_content
    )
    text = await _model_request(
        model_id,
        _strict_roles([{"role": "user", "content": _BUILD_SYSTEM}, {"role": "user", "content": prompt}]),
        temperature=0.2,
    )
    try:
        data = _json_extract(text)
        content = str(data.get("content", ""))
    except Exception:  # noqa: BLE001
        content = old_content
    if content.startswith("```"):
        content = re.sub(r"^```[a-zA-Z0-9_.-]*\s*", "", content, count=1)
        content = re.sub(r"\s*```\s*$", "", content, count=1)
    return content


async def _ai_build(model_id, folder, description):
    import asyncio
    files_created = []
    steps = []
    attempt = 0
    label_worker = "облако"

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
            model_id,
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
        except Exception:  # noqa: BLE001
            files = [py_name, "index.html", "README.txt"]
        steps.append({"label": f"Осмотрел проект и составил план файлов · {label_worker}", "err": False})

        produced = {}
        for rel in files:
            abspath = os.path.join(folder, rel)
            existing_content = ""
            if os.path.exists(abspath):
                try:
                    with open(abspath, "r", encoding="utf-8") as f:
                        existing_content = f.read()
                except Exception:  # noqa: BLE001
                    existing_content = ""
            operation = "read_file+write_file" if existing_content else "write_file"
            content = await _write_one(model_id, rel, description, files, existing_content, operation)
            produced[rel] = content
            label = f"Обновил {os.path.basename(rel)}" if os.path.exists(abspath) else f"Создал {os.path.basename(rel)}"
            steps.append({"label": label + f" · {label_worker}", "err": False})

        for rel, content in produced.items():
            abspath = os.path.join(folder, rel)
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
            new_content = await _fix_one(model_id, rel, description, produced[rel], bad)
            produced[rel] = new_content
            abspath = os.path.join(folder, rel)
            with open(abspath, "w", encoding="utf-8") as f:
                f.write(new_content)
            ok2, _msg2 = _check_code(abspath)
            if ok2:
                steps.append({"label": f"Исправил {os.path.basename(rel)}", "err": False})
            else:
                steps.append({"label": f"{os.path.basename(rel)} всё ещё содержит ошибку", "err": True})

    if attempt >= MAX_AGENT_STEPS:
        steps.append({"label": "Достигнут предел шагов — итоговый результат сохранён", "err": False})

    has_index = os.path.exists(os.path.join(folder, "index.html"))
    display_main = "index.html" if has_index else (os.path.join(folder, py_name) if os.path.exists(os.path.join(folder, py_name)) else py_name)
    return {
        "ok": True, "steps": steps, "files": files_created,
        "main": display_main, "hasIndex": has_index, "folder": folder,
    }


def _marketplace_card_files(folder, description, body_text):
    """Сохраняет готовую карточку товара по описанию в выбранной папке."""
    from html import escape as esc_
    title = _safe_name(description) or "kartochka"
    base = os.path.join(folder, f"{title}_kartochka")
    txt_path = base + ".txt"
    html_path = base + ".html"

    def _markup_body(body_text):
        esc = body_text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines = []
        for raw in esc.splitlines():
            s = raw.rstrip()
            if not s:
                continue
            if s.startswith("### "):
                lines.append(f"<h3>{s[4:]}</h3>")
            elif s.startswith("## "):
                lines.append(f"<h2>{s[2:]}</h2>")
            elif s.startswith("# "):
                lines.append(f"<h2>{s[2:]}</h2>")
            elif s.startswith("* ") or s.startswith("- "):
                lines.append(f"<li>{s[2:]}</li>")
            else:
                lines.append(f"<p>{s}</p>")
        return "".join(lines)

    html = (
        "<!DOCTYPE html><html lang='ru'><head><meta charset='UTF-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Карточка товара · " + esc_(title) + "</title>"
        "<style>"
        "body{background:#0B0E16;color:#E8ECF5;font-family:'Inter','Segoe UI',sans-serif;"
        "margin:0;padding:34px 20px;} .wrap{max-width:760px;margin:0 auto;}"
        "h1{font-size:24px;background:linear-gradient(90deg,#3B82F6,#6366F1);"
        "-webkit-background-clip:text;background-clip:text;color:transparent;margin-bottom:4px;}"
        ".sub{color:#8A94AB;font-size:13px;margin-bottom:24px;} .block{background:#0f1320;"
        "border:1px solid rgba(255,255,255,.07);border-radius:14px;padding:16px 18px;margin:12px 0;}"
        "h2{color:#93c5fd;font-size:15px;margin:0 0 6px;} h3{color:#FBBF24;font-size:13px;margin:8px 0 4px;}"
        "p{font-size:14px;line-height:1.6;color:#E8ECF5;} li{font-size:14px;line-height:1.6;margin-left:18px;}"
        ".note{color:#8A94AB;font-size:12px;margin-top:18px;}"
        "</style></head><body><div class='wrap'>"
        "<h1>🛍️ Карточка товара</h1><div class='sub'>Пульс Альт · Маркетплейсы (WB / Ozon / Яндекс Маркет)</div>"
        + _markup_body(body_text) +
        "</div></body></html>"
    )

    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("Карточка товара · Пульс Альт (WB / Ozon / Яндекс Маркет)\n" + "-" * 60 + "\n" + body_text)
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    return [os.path.basename(txt_path), os.path.basename(html_path)]


async def _generate_card_text(model_id, description):
    prompt = (
        "Составь полную готовую карточку товара по описанию селлера ниже. "
        "Выдай текст строго по разделам с заголовками: "
        "## Продающий заголовок, ## SEO-описание, ## Инфографика (5 слайдов), "
        "## Таблица характеристик, ## Юнит-экономика, ## Ответы на отзывы. "
        "Каждый раздел начинай на новой строке заголовком. Используй списки с «* ».\n\n"
        "Описание товара:\n" + description
    )
    return await _model_request(
        model_id,
        _strict_roles([{"role": "user", "content": _MARKETPLACE_SYSTEM}, {"role": "user", "content": prompt}]),
        temperature=0.3,
    )


# ---------------------------------------------------------------------------
# Локальные эндпоинты (проект-операции на этом ПК)
# ---------------------------------------------------------------------------
_shared_folder = {"path": None}


async def api_select_folder(request):  # noqa: ARG001
    import asyncio
    picker = _TkPicker()
    folder = await asyncio.to_thread(picker.pick)
    if folder:
        _shared_folder["path"] = folder
    return web.json_response({"ok": bool(folder), "folder": folder or None})


async def api_local_project(request):  # noqa: ARG001
    return web.json_response({"ok": True, "folder": _shared_folder["path"]})


async def api_list_files(request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    folder = body.get("folder") or _shared_folder["path"]
    if not folder or not os.path.isdir(folder):
        return web.json_response({"ok": False, "error": "Не выбрана папка проекта"}, status=400)
    return web.json_response({"ok": True, "files": _list_files(folder)})


async def api_read_file(request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    folder = body.get("folder") or _shared_folder["path"]
    fname = (body.get("file") or "").strip().replace("\\", "/")
    if not folder or not fname:
        return web.json_response({"ok": False, "error": "Не указаны папка или файл"}, status=400)
    full = os.path.normpath(os.path.join(folder, fname))
    if not os.path.abspath(full).startswith(os.path.abspath(folder) + os.sep) or not os.path.isfile(full):
        return web.json_response({"ok": False, "error": "Файл не найден или вне папки проекта"}, status=400)
    try:
        with open(full, "r", encoding="utf-8") as f:
            return web.json_response({"ok": True, "content": f.read()})
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


async def api_write_file(request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    folder = body.get("folder") or _shared_folder["path"]
    fname = (body.get("file") or "").strip().replace("\\", "/")
    content = body.get("content")
    if content is None or not folder or not fname:
        return web.json_response({"ok": False, "error": "Не указаны папка, файл или содержимое"}, status=400)
    full = os.path.normpath(os.path.join(folder, fname))
    if not os.path.abspath(full).startswith(os.path.abspath(folder) + os.sep):
        return web.json_response({"ok": False, "error": "Путь вне папки проекта"}, status=400)
    try:
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(content)
        return web.json_response({"ok": True, "file": fname})
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


async def api_local_build(request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    folder = body.get("folder") or _shared_folder["path"]
    description = (body.get("description") or "").strip() or "Крошечное консольное приложение на Python"
    model_id = body.get("model") or "deepseek"
    if model_id not in MODELS:
        model_id = "deepseek"
    if not folder or not os.path.isdir(folder):
        return web.json_response({"ok": False, "error": "Не выбрана папка проекта"}, status=400)
    try:
        if _is_marketplace_request(description):
            text = await _generate_card_text(model_id, description)
            files_saved = _marketplace_card_files(folder, description, text or "Товар не описан — укажите данные для генерации карточки.")
            return web.json_response({
                "ok": True,
                "steps": [{"label": "Сгенерировал карточку товара по промпту · облако", "err": False}],
                "files": files_saved, "main": files_saved[-1], "hasIndex": False, "folder": folder,
            })
        result = await _ai_build(model_id, folder, description)
        return web.json_response(result)
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


async def api_open_browser(request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    folder = body.get("folder") or _shared_folder["path"]
    index = os.path.join(folder, "index.html") if folder else ""
    if not index or not os.path.exists(index):
        return web.json_response({"ok": False, "error": "index.html не найден в папке проекта"}, status=400)
    serv_port = _find_free_port()
    handler = _DirectoryHandler(index)
    _start_local_http(serv_port, handler)
    import webbrowser
    webbrowser.open(f"http://127.0.0.1:{serv_port}/")
    return web.json_response({"ok": True, "url": f"http://127.0.0.1:{serv_port}/"})


async def api_open_file(request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    folder = body.get("folder") or _shared_folder["path"]
    fname = (body.get("file") or "").strip()
    if not folder or not fname:
        return web.json_response({"ok": False, "error": "Не указаны папка или файл"}, status=400)
    fname = os.path.basename(fname)
    full = os.path.join(folder, fname)
    if not os.path.exists(full) or not fname.lower().endswith(".html"):
        return web.json_response({"ok": False, "error": "HTML-файл не найден"}, status=400)
    serv_port = _find_free_port()
    handler = _FileHandler(full)
    _start_local_http(serv_port, handler)
    import webbrowser
    webbrowser.open(f"http://127.0.0.1:{serv_port}/")
    return web.json_response({"ok": True, "url": f"http://127.0.0.1:{serv_port}/"})


async def api_export_zip(request):
    import zipfile
    from datetime import datetime
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    folder = body.get("folder") or _shared_folder["path"]
    if not folder or not os.path.isdir(folder):
        return web.json_response({"ok": False, "error": "Не выбрана папка проекта"}, status=400)
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(desktop):
        desktop = os.path.split(folder)[0]
    base = os.path.basename(folder.rstrip("/\\")) or "project"
    zip_path = os.path.join(desktop, f"{base}.zip")
    try:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            has_readme = False
            for root, _dirs, files in os.walk(folder):
                for fn in files:
                    full = os.path.join(root, fn)
                    rel = os.path.relpath(full, folder)
                    zf.write(full, rel)
                    if rel.lower() == "readme.txt":
                        has_readme = True
            if not has_readme:
                readme_text = (
                    "Проект сгенерирован ИИ-агентом «Пульс Альт».\n\n"
                    f"Папка: {folder}\nСгенерировано: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n"
                    "Запуск: pip install -r requirements.txt, затем запустите главный файл.\n"
                )
                zf.writestr("README.txt", readme_text)
        return web.json_response({"ok": True, "path": zip_path})
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


class _DirectoryHandler:
    def __init__(self, index_path):
        self._index = index_path

    async def handle(self, request):
        tail = request.match_info.get("tail", "")
        root = os.path.dirname(self._index)
        if tail in ("", "index.html"):
            file_path = self._index
        else:
            file_path = os.path.join(root, tail)
            if not os.path.isfile(file_path):
                raise web.HTTPNotFound()
        with open(file_path, "rb") as f:
            data = f.read()
        ctype = "text/html"
        charset = "utf-8"
        if tail.endswith(".js"):
            ctype = "application/javascript"
        elif tail.endswith(".css"):
            ctype = "text/css"
        return web.Response(body=data, content_type=ctype, charset=charset)

    def __call__(self, request):
        return self.handle(request)


class _FileHandler:
    """Отдаёт один готовый HTML-файл (карточка товара и т.п.) по корневому пути."""

    def __init__(self, path):
        self._path = path

    async def __call__(self, request):  # noqa: ARG002
        with open(self._path, "r", encoding="utf-8") as f:
            data = f.read()
        return web.Response(text=data, content_type="text/html", charset="utf-8")


def _start_local_http(port, handler):
    def _run(port_, handler_):
        import asyncio as _aio
        app = web.Application()
        if isinstance(handler_, _DirectoryHandler):
            app.router.add_get("/", handler_)
            app.router.add_get("/{tail:.*}", handler_)
        else:
            app.router.add_get("/", handler_)
        runner = web.AppRunner(app)
        loop = _aio.new_event_loop()
        _aio.set_event_loop(loop)
        loop.run_until_complete(runner.setup())
        site = web.TCPSite(runner, "127.0.0.1", port_)
        loop.run_until_complete(site.start())
        loop.run_forever()

    threading.Thread(target=_run, args=(port, handler), daemon=True).start()


# ---------------------------------------------------------------------------
# Прокси на облачный бэкенд (chat / models / build / limits / referrall / pay)
# ---------------------------------------------------------------------------
async def proxy_chat(request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    payload, status = await _cloud_request("POST", "/api/chat", body)
    return web.json_response(payload, status=status)


async def proxy_models(request):  # noqa: ARG001
    payload, status = await _cloud_request("GET", "/api/models")
    return web.json_response(payload, status=status)


async def proxy_build(request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    payload, status = await _cloud_request("POST", "/api/build", body)
    return web.json_response(payload, status=status)


async def proxy_limits(request):  # noqa: ARG001
    payload, status = await _cloud_request("GET", "/api/limits")
    return web.json_response(payload, status=status)


async def proxy_redeem_referral(request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    payload, status = await _cloud_request("POST", "/api/redeem_referral", body)
    return web.json_response(payload, status=status)


async def proxy_pay(request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    payload, status = await _cloud_request("POST", "/api/pay", body)
    return web.json_response(payload, status=status)


async def proxy_payment_result(request):
    payload, status = await _cloud_request("GET", "/api/payment_result", query=dict(request.query))
    return web.json_response(payload, status=status)


async def proxy_set_owner_key(request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    payload, status = await _cloud_request("POST", "/api/set_owner_key", body)
    return web.json_response(payload, status=status)


async def api_index(request):  # noqa: ARG001
    # UI приложения — app/index.html (тот же файл, что публикуется на gh-pages в /app/).
    path = _resource_path("app", "index.html")
    if not os.path.exists(path):
        path = _resource_path("index.html")
    with open(path, "r", encoding="utf-8") as f:
        html = f.read()
    # Десктопный клиент: весь /api/* идёт через ЛОКАЛЬНЫЙ сервер (прокси на облако для
    # сетевых операций, локально — операции с папкой). Подставляем десктопный конфиг,
    # не изменяя опубликованный PWA-файл index.html в репозитории.
    desktop_cfg = (
        "window.PULSEALT_DESKTOP=true;"
        "window.PULSEALT_API_BASE='';"
        "window.PULSEALT_CLOUD_BASE='"
        + CLOUD_API_BASE
        + "';"
    )
    marker = "window.PULSEALT_API_BASE="
    if marker in html:
        html = html.replace(marker, desktop_cfg + marker, 1)
    return web.Response(text=html, content_type="text/html; charset=utf-8")


async def api_ping(request):  # noqa: ARG001
    return web.json_response({"ok": True, "status": "alive", "mode": "desktop-cloud"})


def _find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _make_app():
    app = web.Application()
    app.router.add_get("/", api_index)
    app.router.add_get("/api/ping", api_ping)
    app.router.add_get("/api/index", api_index)
    # Локальные операции с проектом
    app.router.add_post("/api/select_folder", api_select_folder)
    app.router.add_get("/api/local_project", api_local_project)
    app.router.add_post("/api/list_files", api_list_files)
    app.router.add_post("/api/read_file", api_read_file)
    app.router.add_post("/api/write_file", api_write_file)
    app.router.add_post("/api/local_build", api_local_build)
    app.router.add_post("/api/open_browser", api_open_browser)
    app.router.add_post("/api/open_file", api_open_file)
    app.router.add_post("/api/export_zip", api_export_zip)
    # Прокси на облачный бэкенд
    app.router.add_post("/api/chat", proxy_chat)
    app.router.add_get("/api/models", proxy_models)
    app.router.add_post("/api/build", proxy_build)
    app.router.add_get("/api/limits", proxy_limits)
    app.router.add_post("/api/redeem_referral", proxy_redeem_referral)
    app.router.add_post("/api/pay", proxy_pay)
    app.router.add_get("/api/payment_result", proxy_payment_result)
    app.router.add_post("/api/set_owner_key", proxy_set_owner_key)
    return app


_heavy_import_done = threading.Event()


def _import_heavy_once():
    global asyncio, aiohttp, web, json  # noqa: PLW0603
    if _heavy_import_done.is_set():
        return
    import asyncio
    import json
    import aiohttp
    from aiohttp import web
    _heavy_import_done.set()


def _cloud_mode() -> bool:
    """Облачный режим: нет дисплея (нет DISPLAY) или pywebview не установлен."""
    no_display = "DISPLAY" not in os.environ
    if getattr(sys, "frozen", False):
        return no_display
    try:
        import webview  # noqa: F401
    except Exception:  # noqa: BLE001
        return True
    return no_display


def _run_cloud_server():
    """Запускает облачный сервер из server.py на порту PORT (по умолчанию 8080)."""
    port = os.environ.get("PORT", "8080")
    server = os.path.join(os.path.dirname(os.path.abspath(__file__)), "server.py")
    print(f"Облачный режим: запускаю {server} на порту {port}")
    if not os.path.exists(server):
        print(f"Ошибка: {server} не найден")
        sys.exit(1)
    sys.argv = [server, "--port", str(port)]
    try:
        import runpy
        runpy.run_path(server, run_name="__main__")
    except SystemExit as exc:
        sys.exit(exc.code)


def main():
    if _cloud_mode():
        _run_cloud_server()
        return

    import asyncio
    from aiohttp import web as _web
    global web  # noqa: PLW0603
    web = _web
    import webview

    port = _find_free_port()
    url = f"http://127.0.0.1:{port}"

    def _start_server():
        _import_heavy_once()
        ready = threading.Event()

        def _run_server():
            global web  # noqa: PLW0603
            app = _make_app()
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            runner = web.AppRunner(app)
            loop.run_until_complete(runner.setup())
            site = web.TCPSite(runner, "127.0.0.1", port)
            loop.run_until_complete(site.start())
            ready.set()
            loop.run_forever()

        threading.Thread(target=_run_server, daemon=True).start()
        ready.wait(timeout=15.0)

    threading.Thread(target=_start_server, daemon=True).start()

    window = webview.create_window(
        "Пульс Альт",
        url,
        width=1280,
        height=820,
        min_size=(980, 640),
        background_color=WINDOW_BG_COLOR,
    )
    webview.start(debug=False)


if __name__ == "__main__":
    main()