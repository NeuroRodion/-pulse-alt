"""Пульс Альт — публичный (облачный) HTTP-бэкенд для веб-приложения / PWA.

Server-Authoritative. Все счётчики запросов, остаток кредитов, статус тарифа
и реферальные бонусы живут только в SQLite на сервере и списываются внутри
транзакций. Клиент передаёт только идентификаторы (X-User-Key, X-Device-FP),
а не лимиты — сервер не доверяет клиенту ни на рубль.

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
    GET  /api/payment_result?payment_id — проверка статуса платежа (подтверждено)
    POST /api/set_owner_key             — активация мастер-ключа владельца
    GET  /api/chat/profile/check?username — публичная проверка @username (факт + имя)
    POST /api/chat/profile/set_username   — первый вход: задать @username и имя
    POST /api/profile/update              — редактирование профиля: display_name, bio, username, avatar_b64
    GET  /api/pro/status                  — статус PRO по @username
    POST /api/pro/pay                     — оформление PRO/пакета ЮKassa по @username
    GET  /api/pro/payment_result?payment_id — проверка чека ЮKassa (is_pro после succeeded)
    GET  /api/admin/activity              — Панель создателя: живая лента (X-Owner-Key)
    POST /api/admin/moderate              — Панель создателя: модерация/удаление спама
    GET  /download/<source_id>/<file>   — файл сборки пользователя
    GET  /download/<source_id>/../zip   — ZIP всей сборки (по запросу из UI)
    POST /api/chat_public               — пост в общий чат
    GET  /api/chat_public               — лента общего чата (с пагинацией)
    GET  /api/search_people             — поиск людей по нику/коду PA-XXXX
    POST /api/friends/add               — добавить в друзья
    GET  /api/friends                   — список друзей
    POST /api/dm                        — личное сообщение другу (PA-XXXX)
    GET  /api/dm?sender=...             — переписка с другом
    GET  /api/reviews                   — лента отзывов (лучшие сверху)
    POST /api/reviews                   — отправить отзыв (1–5 звёзд)

Логика моделей, агента-разработчика и юнит-экономики та же, что и в
десктопной версии (app.py). Лицензия: см. README.md.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import ipaddress
import io
import json
import os
import random
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from html import escape as html_escape
from urllib.parse import quote, urlparse
import urllib.error
import urllib.request
from html import unescape as html_unescape

# Тяжёлые модули тянутся на верхнем уровне — это серверный процесс.
import asyncio
import sqlite3

import aiohttp
from aiohttp import web

# ---------------------------------------------------------------------------
# Конфигурация (только окружение, без хардкода Windows-путей)
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _migrate_legacy_db(target_path: str, legacy_path: str) -> None:
    """Переносит прежнюю базу pulsealt.db в altsvyaz.db, чтобы аккаунты не терялись."""
    try:
        if os.path.abspath(target_path) == os.path.abspath(legacy_path):
            return
        if os.path.exists(legacy_path) and not os.path.exists(target_path):
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            os.replace(legacy_path, target_path)
            for suffix in ("-wal", "-shm"):
                if os.path.exists(legacy_path + suffix):
                    try:
                        os.replace(legacy_path + suffix, target_path + suffix)
                    except OSError:
                        pass
    except OSError:
        pass


def _resolve_db_path() -> str:
    """Постоянный каталог для SQLite: /data/altsvyaz.db (если есть /data),
    иначе /app/data/altsvyaz.db (Bothost volume), иначе ./data/altsvyaz.db."""
    env_db = (os.environ.get("PULSEALT_DB") or "").strip()
    if env_db:
        return env_db
    candidates = []
    if os.path.isdir("/data"):
        candidates.append("/data")
    if os.path.isdir("/app") or os.environ.get("PULSEALT_FORCE_APP_DATA") == "1":
        candidates.append("/app/data")
    for d in candidates:
        try:
            os.makedirs(d, exist_ok=True)
            if os.access(d, os.W_OK):
                target = os.path.join(d, "altsvyaz.db")
                _migrate_legacy_db(target, os.path.join(d, "pulsealt.db"))
                return target
        except OSError:
            pass
    local_dir = os.path.join(BASE_DIR, "data")
    try:
        os.makedirs(local_dir, exist_ok=True)
    except OSError:
        pass
    target = os.path.join(local_dir, "altsvyaz.db")
    _migrate_legacy_db(target, os.path.join(local_dir, "pulsealt.db"))
    return target


DB_PATH = _resolve_db_path()
SANDBOX_DIR = os.environ.get("PULSEALT_SANDBOX", os.path.join(BASE_DIR, "sandbox"))
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
SITE_URL = os.environ.get("ALTSVYAZ_SITE_URL", "https://neurorodion.github.io/altsvyaz").rstrip("/")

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

# Сервисный ключ для MAX-бота (бесплатное AUTH-подтверждение входа/регистрации).
# MAX-бот и облачный сервер — разные процессы с раздельными БД, поэтому бот
# обращается к серверу с этим секретом, чтобы получить 4-значный код и сообщить
# max_user_id для безопасной привязки (защита от мультиаккаунтов).
AUTH_BOT_KEY = os.environ.get("AUTH_BOT_KEY", "altsvyaz-max-auth-2026").strip()
AUTH_CODE_TTL_MIN = int(os.environ.get("AUTH_CODE_TTL_MIN", "10") or 10)

# Регистрация/вход по Email или @username и паролю (PBKDF2-SHA256).
# Бан IP на 15 минут после 5 неверных попыток пароля.
PASSWORD_MAX_ATTEMPTS = int(os.environ.get("PASSWORD_MAX_ATTEMPTS", "5") or 5)
PASSWORD_BAN_MINUTES = int(os.environ.get("PASSWORD_BAN_MINUTES", "15") or 15)
SESSION_DAYS = int(os.environ.get("SESSION_DAYS", "90") or 90)
PBKDF2_ITERATIONS = int(os.environ.get("PBKDF2_ITERATIONS", "200000") or 200000)

# Анти-DDoS in-memory щит (до обращения к SQLite): временный бан IP на 30 минут
# при >60 запросов с одного адреса за 10 секунд.
DDOS_WINDOW_SEC = int(os.environ.get("DDOS_WINDOW_SEC", "10") or 10)
DDOS_MAX_REQUESTS = int(os.environ.get("DDOS_MAX_REQUESTS", "60") or 60)
DDOS_BAN_MINUTES = int(os.environ.get("DDOS_BAN_MINUTES", "30") or 30)
# Анти-флуд в общем чате: не чаще 1 сообщения в 2 секунды.
CHAT_MIN_INTERVAL_SEC = float(os.environ.get("CHAT_MIN_INTERVAL_SEC", "2.0") or 2.0)

# Суточный предохранитель расходов на платные (Polza) запросы в рублях.
DAILY_BUDGET_RUB = int(os.environ.get("DAILY_BUDGET_RUB", "15") or 15)
NEWBIE_FREE_REQUESTS = int(os.environ.get("NEWBIE_FREE_REQUESTS", "10") or 10)
DAILY_FREE_LIMIT = int(os.environ.get("DAILY_FREE_LIMIT", "40") or 40)

# Ограничитель длины ответа (токенов) на каждый платный/бесплатный вызов.
MAX_TOKENS = int(os.environ.get("MAX_TOKENS", "1500") or 1500)

# Жёсткий лимит на входящее тело запроса (64 КБ).
CLIENT_MAX_SIZE = int(os.environ.get("CLIENT_MAX_SIZE", "65536") or 65536)

# Анти-фрод реферальной программы.
MAX_ACTIVATED_REFERRALS_PER_DAY = int(os.environ.get("MAX_REFERRALS_PER_DAY", "5") or 5)
MAX_ACCOUNTS_PER_IP_DAY = int(os.environ.get("MAX_ACCOUNTS_PER_IP_DAY", "2") or 2)
REFERRAL_ACTIVATION_THRESHOLD = int(os.environ.get("REFERRAL_MIN_REQUESTS", "2") or 2)

# Бан IP при N неверных OWNER_KEY (hmac.compare_digest).
OWNER_KEY_MAX_ATTEMPTS = int(os.environ.get("OWNER_KEY_MAX_ATTEMPTS", "5") or 5)
OWNER_KEY_BAN_MINUTES = int(os.environ.get("OWNER_KEY_BAN_MINUTES", "15") or 15)

# Rate limiting по IP и X-User-Key.
RATE_WINDOW_SEC = int(os.environ.get("RATE_WINDOW_SEC", "5") or 5)
RATE_MAX_PER_IP = int(os.environ.get("RATE_MAX_PER_IP", "20") or 20)
RATE_MAX_PER_KEY = int(os.environ.get("RATE_MAX_PER_KEY", "40") or 40)

# Мягкий антиспам сообщений: не более 15 сообщений за 10 секунд на пользователя.
MSG_FLOOD_WINDOW_SEC = int(os.environ.get("MSG_FLOOD_WINDOW_SEC", "10") or 10)
MSG_FLOOD_MAX = int(os.environ.get("MSG_FLOOD_MAX", "15") or 15)
_MSG_FLOOD = defaultdict(deque)

RELEASE_WINDOWS_URL = os.environ.get(
    "PULSEALT_WINDOWS_URL",
    "https://github.com/NeuroRodion/-pulse-alt/releases/download/v1.0/PulseAlt_Windows.zip",
)
RELEASE_APK_URL = os.environ.get(
    "PULSEALT_APK_URL",
    "https://github.com/NeuroRodion/-pulse-alt/releases/download/v1.1/PulseAlt.apk",
)

# Cross-Origin: явный список разрешённых origin, если задан; иначе любой.
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get("PULSEALT_CORS_ORIGINS", "").split(",")
    if o.strip()
]

# Соль для хеширования IP (персональные данные не хранятся в открытом виде).
IP_SALT = os.environ.get("PULSEALT_IP_SALT", "pulsealt-ip-v1").strip()

# ---------------------------------------------------------------------------
# Шифрование сообщений AES-256-GCM (личные и общие сообщения).
# Ключ берётся из CHAT_ENC_KEY (минимум 32 символа), иначе используется стойкий
# ключ по умолчанию, стабильный для конкретной БД (производный от DB_PATH).
# ---------------------------------------------------------------------------
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM as _AESGCM
    _CRYPTO_OK = True
except Exception:  # noqa: BLE001
    _CRYPTO_OK = False


def _chat_enc_key() -> bytes:
    """32-байтовый ключ AES-256 из CHAT_ENC_KEY (SHA-256) или производный ключ."""
    enc = (os.environ.get("CHAT_ENC_KEY") or "").strip()
    if len(enc) >= 32:
        return hashlib.sha256(enc.encode("utf-8")).digest()
    # Устойчивый ключ по умолчанию, привязанный к пути БД (не публичный секрет,
    # но стабилен между перезапусками; в проде задавайте CHAT_ENC_KEY).
    return hashlib.sha256(("altsvyaz-chat-key-v1|" + os.path.abspath(DB_PATH)).encode()).digest()


_CHAT_KEY = _chat_enc_key()


def _msg_encrypt(plain_text: str) -> str:
    """Шифрует текст сообщения AES-256-GCM с уникальным nonce.
    Формат хранимого значения: base64(nonce || ciphertext || tag)."""
    if not plain_text:
        return ""
    data = plain_text.encode("utf-8")
    if _CRYPTO_OK:
        nonce = os.urandom(12)
        ct = _AESGCM(_CHAT_KEY).encrypt(nonce, data, None)
        return base64.b64encode(nonce + ct).decode("ascii")
    # Фолбэк без cryptography (не рекомендуется): кодировка + маркер, без шифрования.
    return "plain:" + base64.b64encode(data).decode("ascii")


def _msg_decrypt(stored: str) -> str:
    """Расшифровывает сообщение. Старые открытые тексты и фолбэк возвращаются обратно."""
    if not stored:
        return ""
    # Личные сообщения, зашифрованные на устройстве (e2ee:v1:/e2ee:v2:), сервер не может
    # и не должен расшифровывать — отдаём шифротекст как есть.
    if stored.startswith(("e2ee:v1:", "e2ee:v2:")):
        return stored
    if stored.startswith("plain:"):
        try:
            return base64.b64decode(stored[6:]).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            return ""
    if _CRYPTO_OK:
        try:
            raw = base64.b64decode(stored)
            nonce, ct = raw[:12], raw[12:]
            return _AESGCM(_CHAT_KEY).decrypt(nonce, ct, None).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            # Не расшифровалось (сменился ключ) — отдаём заглушку, не падаем.
            return "🔒 Зашифрованное сообщение"
    return stored


# Финальная миграция существующих открытых сообщений в шифрованные (single-run).
_MSG_ENC_MIGRATED = False
def _migrate_messages_to_encryption(conn):
    """Однократно переписывает открытые тексты community_messages в шифрованные."""
    global _MSG_ENC_MIGRATED  # noqa: PLW0603
    if _MSG_ENC_MIGRATED or not _CRYPTO_OK:
        return
    try:
        rows = conn.execute(
            "SELECT id, text FROM community_messages WHERE text IS NOT NULL AND text != '' "
            "AND text NOT LIKE 'plain:%' AND text NOT LIKE 'e2ee:v1:%' AND text NOT LIKE 'e2ee:v2:%' "
            "AND length(text) < 4000"
        ).fetchall()
        for r in rows:
            s = r["text"] or ""
            if s.startswith("plain:") or s.startswith("e2ee:v1:") or s.startswith("e2ee:v2:") or s.startswith("data:"):
                continue
            # Открытые старые сообщения (например ISO-даты не имеют; это всегда текст).
            enc = _msg_encrypt(s)
            conn.execute("UPDATE community_messages SET text=? WHERE id=?", (enc, r["id"]))
        conn.commit()
        _MSG_ENC_MIGRATED = True
    except Exception:  # noqa: BLE001
        pass


MAX_AGENT_STEPS = 8
MAX_SANDBOX_MB = int(os.environ.get("PULSEALT_MAX_SANDBOX_MB", "50") or 50)

_gigachat_token = None
_gigachat_token_expires = None
_GIGACHAT_SEMAPHORE = asyncio.Semaphore(1)
_RETRYABLE_STATUS = (429, 500, 502, 503, 504)

# Процессные блокировки (aiohttp однопоточный event loop; SQLite используем
# с кратковременными транзакциями через блокировку).
_DB_LOCK = threading.RLock()

# In-memory rate limiter.
_RATE_IP = defaultdict(lambda: deque(maxlen=RATE_MAX_PER_IP))
_RATE_KEY = defaultdict(lambda: deque(maxlen=RATE_MAX_PER_KEY))

# In-memory анти-DDoS щит (до SQLite) и анти-флуд общего чата.
_DDOS_IP = defaultdict(lambda: deque(maxlen=DDOS_MAX_REQUESTS + 1))
_DDOS_BANNED = {}            # ip -> until_epoch
_CHAT_LAST = defaultdict(float)  # user_key -> last public-chat post epoch

# ---------------------------------------------------------------------------
# Сеть / отпечаток устройства / идентификация (Server-Authoritative)
# ---------------------------------------------------------------------------
def _client_ip(request: web.Request) -> str:
    """Реальный IP клиента с учётом X-Forwarded-For от доверенного прокси."""
    xff = request.headers.get("X-Forwarded-For", "")
    if xff:
        first = xff.split(",")[0].strip()
        if first and "@" not in first:
            return first
    transport = getattr(request, "transport", None)
    if transport:
        peername = transport.get_extra_info("peername")
        if peername:
            return peername[0] or "0.0.0.0"
    return "127.0.0.1"


def _ip_hash(ip: str) -> str:
    return hashlib.sha256((IP_SALT + "|" + ip).encode()).hexdigest()[:20]


def _ip_subnet(ip: str) -> str:
    """Подсеть /24 для IPv4 и /48 для IPv6 (используется в анти-фрод)."""
    try:
        addr = ipaddress.ip_address(ip)
        if addr.version == 4:
            return str(ipaddress.ip_network(f"{ip}/24", strict=False))
        return str(ipaddress.ip_network(f"{ip}/48", strict=False))
    except Exception:  # noqa: BLE001
        return "unknown"


def _device_fp(request: web.Request) -> str:
    fp = (request.headers.get("X-Device-FP", "") or "").strip()
    if not fp or len(fp) > 128:
        return ""
    return re.sub(r"[^A-Za-z0-9_.-]", "", fp) or ""


def _user_key(request: web.Request) -> str:
    key = (request.headers.get("X-User-Key", "") or "").strip()
    if not key or len(key) > 128:
        return "guest"
    return re.sub(r"[^A-Za-z0-9_-]", "", key) or "guest"


def _resolve_identity(request: web.Request):
    """Возвращает (canonical_user_key, device_fp, ip_hash).

    Если известен X-Device-FP, новый user_key привязывается к уже известному
    каноническому ключу устройства — так очистка localStorage / смена браузера
    НЕ даёт повторный стартовый бонус или новую дневную квоту (восстанавливается
    старый остаток лимитов).
    """
    raw_key = _user_key(request)
    device_fp = _device_fp(request)
    ip = _client_ip(request)
    ip_hash = _ip_hash(ip)

    conn = _db_conn()
    try:
        device_row = None
        if device_fp:
            device_row = conn.execute(
                "SELECT user_key FROM devices WHERE device_fp=? LIMIT 1", (device_fp,)
            ).fetchone()
        if device_row:
            canonical = device_row["user_key"]
            # Привязываем текущий raw_key как alias устройства, если отличается.
            if raw_key != canonical:
                conn.execute(
                    "INSERT OR IGNORE INTO device_aliases(alias, user_key, device_fp, ip_hash, seen_at) "
                    "VALUES(?,?,?,?,?)",
                    (raw_key, canonical, device_fp, ip_hash, datetime.now().isoformat()),
                )
                conn.commit()
            return canonical, device_fp, ip_hash

        # Новое устройство: регистрируем канонический ключ.
        if device_fp and raw_key != "guest":
            conn.execute(
                "INSERT OR IGNORE INTO devices(device_fp, user_key, ip_hash, ip_subnet, first_seen) "
                "VALUES(?,?,?,?,?)",
                (device_fp, raw_key, ip_hash, _ip_subnet(ip), datetime.now().isoformat()),
            )
            conn.commit()
        return raw_key, device_fp, ip_hash
    finally:
        conn.close()


def _allocate_new_account_key(conn, proposed_key: str, username: str) -> str:
    """Возвращает чистый user_key для нового аккаунта.

    Новый аккаунт не должен переиспользовать строку профиля другого аккаунта
    (общее устройство / старый алиас), иначе он наследует is_verified/is_creator
    и чужие данные. Если proposed_key уже занят другим @username — выдаём новый.
    """
    proposed = (proposed_key or "").strip()
    uname = (username or "").strip().lower()
    if proposed and proposed != "guest":
        try:
            row = conn.execute(
                "SELECT username, is_verified, is_creator FROM chat_profiles WHERE user_key=?",
                (proposed,),
            ).fetchone()
        except sqlite3.Error:
            row = None
        if row is None:
            return proposed
        existing = (row["username"] or "").strip().lower()
        if not existing or existing == uname:
            return proposed
    for _ in range(12):
        candidate = "u_" + uuid.uuid4().hex[:16]
        try:
            taken = conn.execute(
                "SELECT 1 FROM chat_profiles WHERE user_key=? LIMIT 1", (candidate,)
            ).fetchone()
        except sqlite3.Error:
            taken = None
        if taken is None:
            return candidate
    return "u_" + uuid.uuid4().hex


# ---------------------------------------------------------------------------
# База: Eдиная схема (лимиты, устройства, рефералы, оплата, бюджет, чат, отзывы)
# ---------------------------------------------------------------------------
# Автомиграция: старая база Bothost (/app/data/pulsealt.db) создавалась до
# появления новых колонок (username, PRO-поля, пароль, баны, stealth и т.д.).
# CREATE TABLE IF NOT EXISTS не добавляет колонок в уже существующую таблицу,
# поэтому проверяем текущие колонки через PRAGMA table_info и безопасно
# добавляем недостающие через ALTER TABLE ADD COLUMN (в try/except).
# Главный аккаунт создателя АльтСвязь (синяя галочка только у него, у
# официальной «Поддержки», канала «АльтСвязь · Новости» и одобренных модерацией).
CREATOR_USERNAMES = frozenset({"rids_2026"})

# Справочник медийных личностей: при совпадении имени пользователю
# предлагается автоматическая проверка подлинности (needs_auto_verify).
PUBLIC_FIGURES_REGISTRY = (
    "Иван Ургант",
    "Ксения Собчак",
    "Олег Тиньков",
    "Артемий Лебедев",
    "Хабиб Нурмагомедов",
    "Алла Пугачёва",
    "Филипп Киркоров",
    "Сергей Шнуров",
    "Ольга Бузова",
    "Анастасия Ивлеева",
    "Егор Крид",
    "Тимати",
    "Никита Михалков",
    "Андрей Малахов",
    "Максим Галкин",
    "Павел Дуров",
    "Илья Варламов",
    "Александр Овечкин",
    "Данила Козловский",
    "Константин Хабенский",
)

_PUBLIC_FIGURES_NORM = frozenset(
    re.sub(r"\s+", " ", n.strip().lower().replace("ё", "е"))
    for n in PUBLIC_FIGURES_REGISTRY
)

_MIGRATION_COLUMNS = {
    # Публичный ключ устройства для сквозного шифрования личных переписок (E2EE).
    "users": [
        ("public_key", "TEXT DEFAULT ''"),
        ("encrypted_key_backup", "TEXT DEFAULT ''"),
    ],
    "support_chat": [
        ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
        ("user_key", "TEXT"),
        ("username", "TEXT"),
        ("display_name", "TEXT"),
        ("sender", "TEXT"),
        ("text", "TEXT"),
        ("created", "TEXT"),
        ("ts", "REAL DEFAULT 0"),
        ("is_read", "INTEGER DEFAULT 0"),
        ("read_by_user", "INTEGER DEFAULT 0"),
        ("read_by_owner", "INTEGER DEFAULT 0"),
    ],
    "chat_profiles": [
        ("username", "TEXT"),
        ("display_name", "TEXT"),
        ("nickname", "TEXT"),
        ("friend_code", "TEXT"),
        ("avatar", "TEXT"),
        ("avatar_color", "TEXT"),
        ("bio", "TEXT"),
        ("mood_status", "TEXT DEFAULT ''"),
        ("interests", "TEXT DEFAULT ''"),
        ("created", "TEXT"),
        ("last_seen", "INTEGER DEFAULT 0"),
        ("created_at", "INTEGER DEFAULT 0"),
        ("updated_at", "INTEGER DEFAULT 0"),
        ("is_pro", "INTEGER DEFAULT 0"),
        ("pro_until", "INTEGER DEFAULT 0"),
        ("stealth_mode", "INTEGER DEFAULT 0"),
        ("hide_photo_from_strangers", "INTEGER DEFAULT 0"),
        ("deny_strangers_calls", "INTEGER DEFAULT 0"),
        ("max_user_id", "TEXT"),
        ("password_hash", "TEXT"),
        ("password_salt", "TEXT"),
        ("recovery_hint", "TEXT"),
        ("is_banned", "INTEGER DEFAULT 0"),
        ("email", "TEXT"),
        ("avatar_b64", "TEXT"),
        ("security_fingerprint", "TEXT"),
        ("last_seen_at", "INTEGER DEFAULT 0"),
        ("last_seen_ts", "REAL DEFAULT 0"),
        ("is_online", "INTEGER DEFAULT 0"),
        ("battery_pct", "INTEGER DEFAULT -1"),
        ("is_verified", "INTEGER DEFAULT 0"),
        ("is_creator", "INTEGER DEFAULT 0"),
        ("verified_by_creator", "INTEGER DEFAULT 0"),
        ("verify_code", "TEXT DEFAULT ''"),
        ("dm_privacy", "TEXT DEFAULT 'all'"),
        ("notify_new_logins", "INTEGER DEFAULT 1"),
        ("recovery_code", "TEXT DEFAULT ''"),
        # Защита от подмены возраста (18+): метка «возраст < 18 указан» и
        # ручная разблокировка создателем (POST /api/admin/age-unblock).
        ("age_underage_flagged", "INTEGER DEFAULT 0"),
        ("age_verified_by_admin", "INTEGER DEFAULT 0"),
        ("age_flagged_at", "TEXT DEFAULT ''"),
        ("age_flagged_device", "TEXT DEFAULT ''"),
    ],
    "auth_sessions": [
        ("token", "TEXT PRIMARY KEY"),
        ("user_key", "TEXT NOT NULL"),
        ("username", "TEXT"),
        ("email", "TEXT"),
        ("created", "TEXT"),
        ("expires", "TEXT"),
        ("revoked", "INTEGER NOT NULL DEFAULT 0"),
        ("device_fp", "TEXT"),
        ("device_model", "TEXT"),
        ("device_os", "TEXT"),
        ("ip", "TEXT"),
        ("city", "TEXT"),
        ("last_active", "REAL DEFAULT 0"),
    ],
    # Официальный канал обновлений «СфераЧат · Новости».
    "official_posts": [
        ("text", "TEXT"),
        ("created_at", "INTEGER DEFAULT 0"),
        ("attachment_b64", "TEXT"),
        ("attachment_type", "TEXT DEFAULT 'text'"),
    ],
    # Истории (Stories) на 24 часа: старые базы могли создаваться без аватарки.
    "stories": [
        ("id", "INTEGER"),
        ("user_id", "TEXT"),
        ("username", "TEXT"),
        ("display_name", "TEXT"),
        ("avatar_b64", "TEXT"),
        ("image_b64", "TEXT"),
        ("caption", "TEXT"),
        ("created_at", "TEXT"),
        ("expires_at", "TEXT"),
        ("privacy", "TEXT DEFAULT 'public'"),
    ],
    # Пользовательские каналы и их посты.
    "channels": [
        ("id", "INTEGER"),
        ("owner_key", "TEXT"),
        ("title", "TEXT"),
        ("description", "TEXT"),
        ("created_at", "INTEGER DEFAULT 0"),
    ],
    "channel_posts": [
        ("id", "INTEGER"),
        ("channel_id", "INTEGER"),
        ("text", "TEXT"),
        ("created_at", "INTEGER DEFAULT 0"),
    ],
    "users": [
        ("public_key", "TEXT DEFAULT ''"),
        ("encrypted_key_backup", "TEXT DEFAULT ''"),
        ("user_key", "TEXT"),
        ("nickname", "TEXT"),
        ("daily_requests", "INTEGER NOT NULL DEFAULT 0"),
        ("bonus_requests", "INTEGER NOT NULL DEFAULT 0"),
        ("paid_credits", "INTEGER NOT NULL DEFAULT 0"),
        ("unlimited_until", "TEXT"),
        ("last_day", "TEXT"),
        ("created", "TEXT"),
        ("is_verified", "INTEGER NOT NULL DEFAULT 0"),
        ("verify_code", "TEXT DEFAULT ''"),
        ("avatar_b64", "TEXT"),
        ("dm_privacy", "TEXT DEFAULT 'all'"),
        ("bio", "TEXT DEFAULT ''"),
        ("mood_status", "TEXT DEFAULT ''"),
        ("interests", "TEXT DEFAULT ''"),
    ],
    "auth_codes": [
        ("code", "TEXT"),
        ("user_key", "TEXT"),
        ("expires", "TEXT"),
        ("created", "TEXT"),
    ],
    "max_bindings": [
        ("max_user_id", "INTEGER"),
        ("user_key", "TEXT NOT NULL"),
        ("created", "TEXT"),
    ],
    "activity_logs": [
        ("id", "INTEGER"),
        ("event_type", "TEXT"),
        ("username", "TEXT"),
        ("display_name", "TEXT"),
        ("detail", "TEXT"),
        ("ip_hash", "TEXT"),
        ("ref", "TEXT"),
        ("created", "TEXT"),
    ],
    "support_tickets": [
        ("id", "INTEGER"),
        ("user_key", "TEXT"),
        ("username", "TEXT"),
        ("display_name", "TEXT"),
        ("topic", "TEXT"),
        ("text", "TEXT"),
        ("answer", "TEXT"),
        ("answered_at", "TEXT"),
        ("ts", "REAL DEFAULT 0"),
        ("created", "TEXT"),
    ],
    "chat_reports": [
        ("id", "INTEGER"),
        ("reporter_key", "TEXT"),
        ("message_id", "INTEGER"),
        ("target_key", "TEXT"),
        ("target_nick", "TEXT"),
        ("channel", "TEXT"),
        ("text", "TEXT"),
        ("reason", "TEXT"),
        ("status", "TEXT"),
        ("created", "TEXT"),
    ],
    "chat_friends": [
        ("user_key", "TEXT NOT NULL"),
        ("friend_key", "TEXT NOT NULL"),
    ],
    # Сообщения чата (общий чат и личка) хранятся в community_messages.
    # Таблицы chat_messages в схеме нет; ниже все колонки этой таблицы,
    # чтобы старая база (если такая создавалась под другим именем) дополнялась.
    "community_messages": [
        ("id", "INTEGER"),
        ("user_key", "TEXT"),
        ("sender_nick", "TEXT"),
        ("to_key", "TEXT"),
        ("text", "TEXT"),
        ("created", "TEXT"),
        ("attachment_b64", "TEXT"),
        ("attachment_type", "TEXT DEFAULT 'text'"),
        ("duration_ms", "INTEGER DEFAULT 0"),
        # Сгорающие сообщения (таймер ttl_sec, expires_at — unix-время удаления) и реакции.
        ("ttl_sec", "INTEGER DEFAULT 0"),
        ("expires_at", "REAL DEFAULT 0"),
        ("reaction", "TEXT DEFAULT ''"),
        ("reaction_by", "TEXT DEFAULT ''"),
        # Удаление сообщений: deleted=1 — удалено для всех, hidden_for — ",key1,key2,",
        # кому сообщение скрыто («Удалить только у себя»).
        ("deleted", "INTEGER DEFAULT 0"),
        ("hidden_for", "TEXT DEFAULT ''"),
    ],
    "official_posts": [
        ("text", "TEXT"),
        ("created_at", "INTEGER DEFAULT 0"),
        ("attachment_b64", "TEXT"),
        ("attachment_type", "TEXT DEFAULT 'text'"),
        ("deleted", "INTEGER DEFAULT 0"),
        ("hidden_for", "TEXT DEFAULT ''"),
    ],
    "channel_posts": [
        ("channel_id", "INTEGER"),
        ("text", "TEXT"),
        ("created_at", "INTEGER DEFAULT 0"),
        ("deleted", "INTEGER DEFAULT 0"),
        ("hidden_for", "TEXT DEFAULT ''"),
    ],
    "dating_profiles": [
        ("interests", "TEXT DEFAULT ''"),
    ],
}


def _run_migrations(conn):
    """Добавляет недостающие колонки в существующие таблицы старой базы."""
    # Актуальные аватарки пользователей (base64 JPEG): единый источник для /api/me и /api/auth/quick.
    try:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS user_avatars(
                user_key TEXT PRIMARY KEY,
                avatar_b64 TEXT,
                updated_at INTEGER DEFAULT 0
            )"""
        )
    except sqlite3.Error:
        pass
    for table, cols in _MIGRATION_COLUMNS.items():
        try:
            existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        except sqlite3.Error:
            continue
        for name, ddl in cols:
            if name in existing:
                continue
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
            except sqlite3.Error:
                # Колонка уже добавлена конкурентным процессом или ALTER
                # недопустим для данной схемы — пропускаем.
                pass
    # Гарантированно добавляем public_key в users (на случай старой базы,
    # восстановленной из облачного бэкапа, где колонки ещё нет).
    try:
        conn.execute("ALTER TABLE users ADD COLUMN public_key TEXT DEFAULT ''")
    except sqlite3.Error:
        pass
    # Уникальный индекс @username (только для непустых значений).
    try:
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_chat_profiles_username "
            "ON chat_profiles(username) WHERE username IS NOT NULL AND username != ''"
        )
    except sqlite3.Error:
        pass
    # Создатели и официальные аккаунты подтверждаются автоматически.
    try:
        placeholders = ",".join("?" for _ in CREATOR_USERNAMES)
        conn.execute(
            f"UPDATE chat_profiles SET is_verified=1 WHERE LOWER(username) IN ({placeholders})",
            tuple(CREATOR_USERNAMES),
        )
    except sqlite3.Error:
        pass
    # Флаг создателя жёстко привязан только к главному @username @rids_2026.
    try:
        ph_cr = ",".join("?" for _ in CREATOR_USERNAMES)
        conn.execute(
            f"UPDATE chat_profiles SET is_creator = CASE "
            f"WHEN LOWER(COALESCE(username,'')) IN ({ph_cr}) THEN 1 ELSE 0 END",
            tuple(CREATOR_USERNAMES),
        )
    except sqlite3.Error:
        pass
    # Синяя галочка остаётся только у главного создателя (@rids_2026) и
    # одобренных через модерацию заявок verification_requests (status='approved').
    # У обычных и новых пользователей — строго 0 (никаких привязок по устройству/алиасам).
    try:
        keep_keys = set()
        for row in conn.execute(
            "SELECT user_key, username, display_name, nickname, is_creator, verified_by_creator FROM chat_profiles"
        ).fetchall():
            uk = (row["user_key"] or "").strip()
            if not uk:
                continue
            if _is_creator_profile_row(row):
                keep_keys.add(uk)
                continue
            try:
                if int(row["verified_by_creator"] or 0) == 1:
                    keep_keys.add(uk)
            except (KeyError, TypeError, ValueError):
                pass
        try:
            has_vr = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='verification_requests'"
            ).fetchone() is not None
            if has_vr:
                for row in conn.execute(
                    "SELECT user_key FROM verification_requests WHERE status='approved'"
                ).fetchall():
                    uk = (row["user_key"] or "").strip()
                    if uk:
                        keep_keys.add(uk)
        except sqlite3.Error:
            pass
        if keep_keys:
            ph = ",".join("?" for _ in keep_keys)
            args = tuple(keep_keys)
            conn.execute(f"UPDATE chat_profiles SET is_verified=0 WHERE user_key NOT IN ({ph})", args)
            try:
                conn.execute(f"UPDATE users SET is_verified=0 WHERE user_key NOT IN ({ph})", args)
            except sqlite3.Error:
                pass
            conn.execute(f"UPDATE chat_profiles SET is_verified=1 WHERE user_key IN ({ph})", args)
            try:
                conn.execute(f"UPDATE users SET is_verified=1 WHERE user_key IN ({ph})", args)
            except sqlite3.Error:
                pass
        else:
            conn.execute("UPDATE chat_profiles SET is_verified=0")
            try:
                conn.execute("UPDATE users SET is_verified=0")
            except sqlite3.Error:
                pass
    except sqlite3.Error:
        pass
    # Полная очистка технических пустых записей (Пользователь-UEST / guest / без username).
    try:
        _cleanup_technical_records(conn)
    except Exception:  # noqa: BLE001
        pass
    try:
        conn.commit()
    except sqlite3.Error:
        pass


def _cleanup_technical_records(conn):
    """Удаляет технические пустые записи (guest / Пользователь-UEST / без username)
    из users, chat_profiles, channel_subscribers и room_members."""
    try:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()}
    except sqlite3.Error:
        return
    bad_keys = set()
    # 1) Профили: guest, Пользователь-XXXX и любые записи без @username.
    if "chat_profiles" in tables:
        try:
            rows = conn.execute(
                "SELECT user_key, nickname, display_name, username FROM chat_profiles"
            ).fetchall()
        except sqlite3.Error:
            rows = []
        for r in rows:
            uk = (r["user_key"] or "").strip()
            uname = (r["username"] or "").strip()
            nick = (r["nickname"] or r["display_name"] or "").strip()
            low_uk = uk.lower()
            low_nick = nick.lower()
            is_guest = (not uk) or low_uk == "guest" or low_uk.startswith("guest") or low_uk.endswith("uest")
            is_tech_nick = (
                low_nick == "guest" or low_nick == "гость"
                or low_nick.startswith("пользователь-") or not nick
            )
            if is_guest or (not uname and is_tech_nick) or (not uname and uk and not is_verified_key(conn, uk)):
                bad_keys.add(uk)
    # 2) users: guest / Пользователь-XXXX / пустые никнеймы, если нет профиля с @username.
    if "users" in tables:
        try:
            keep = set()
            if "chat_profiles" in tables:
                for r in conn.execute(
                    "SELECT user_key FROM chat_profiles WHERE TRIM(COALESCE(username,'')) != ''"
                ).fetchall():
                    keep.add((r["user_key"] or "").strip())
            for r in conn.execute("SELECT user_key, nickname FROM users").fetchall():
                uk = (r["user_key"] or "").strip()
                nick = (r["nickname"] or "").strip()
                low_uk = uk.lower()
                low_nick = nick.lower()
                if uk in keep or uk in bad_keys:
                    if uk in bad_keys:
                        pass
                    continue
                if (not uk or low_uk == "guest" or low_uk.startswith("guest")
                        or low_uk.endswith("uest") or low_nick == "guest"
                        or low_nick == "гость" or low_nick.startswith("пользователь-")
                        or not nick):
                    bad_keys.add(uk)
        except sqlite3.Error:
            pass
    if not bad_keys:
        return
    for table in ("chat_profiles", "users", "user_avatars",
                  "channel_subscribers", "room_members", "devices",
                  "device_aliases", "auth_sessions"):
        if table not in tables:
            continue
        try:
            cols = [c[1] for c in conn.execute(f"PRAGMA table_info({table})").fetchall()]
            key_col = "user_key" if "user_key" in cols else ("subscriber_key" if "subscriber_key" in cols else "")
            if not key_col:
                continue
            for uk in bad_keys:
                if not uk:
                    conn.execute(f"DELETE FROM {table} WHERE {key_col} IS NULL OR TRIM({key_col}) = ''")
                else:
                    conn.execute(f"DELETE FROM {table} WHERE {key_col}=?", (uk,))
        except sqlite3.Error:
            continue


def is_verified_key(conn, user_key):
    """Подтверждён ли профиль (синяя галочка) — защита от удаления реальных аккаунтов."""
    try:
        row = conn.execute(
            "SELECT is_verified FROM chat_profiles WHERE user_key=?", (user_key,)
        ).fetchone()
        return bool(row and row["is_verified"])
    except sqlite3.Error:
        return False


def _db_conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    # Турбо-режим SQLite под тысячи пользователей
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA cache_size=-64000")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    with _DB_LOCK:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS users(
                user_key TEXT PRIMARY KEY,
                nickname TEXT,
                daily_requests INTEGER NOT NULL DEFAULT 0,
                bonus_requests INTEGER NOT NULL DEFAULT 0,
                paid_credits INTEGER NOT NULL DEFAULT 0,
                unlimited_until TEXT,
                last_day TEXT,
                created TEXT,
                is_verified INTEGER NOT NULL DEFAULT 0,
                verify_code TEXT DEFAULT '',
                public_key TEXT DEFAULT '',
                dm_privacy TEXT DEFAULT 'all',
                bio TEXT DEFAULT '',
                mood_status TEXT DEFAULT '',
                interests TEXT DEFAULT ''
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS devices(
                device_fp TEXT PRIMARY KEY,
                user_key TEXT NOT NULL,
                ip_hash TEXT,
                ip_subnet TEXT,
                first_seen TEXT
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS device_aliases(
                alias TEXT PRIMARY KEY,
                user_key TEXT NOT NULL,
                device_fp TEXT,
                ip_hash TEXT,
                seen_at TEXT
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
        # Отложенная активация реферала: помнит устройство+IP приглашённого.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS referral_activations(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ref_key TEXT,
                invitee_key TEXT,
                inviter_key TEXT,
                device_fp TEXT,
                ip_subnet TEXT,
                state TEXT NOT NULL DEFAULT 'pending',  -- pending|ready|activated|rejected
                meaningful_requests INTEGER NOT NULL DEFAULT 0,
                activated_at TEXT,
                rejected_reason TEXT
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_refact_inviter
                ON referral_activations(inviter_key, state)"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_refact_invitee
                ON referral_activations(invitee_key, ref_key)"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS payments(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_key TEXT, package TEXT, amount TEXT, payment_id TEXT,
                status TEXT, created TEXT
            )"""
        )
        # Защита от дублей подтверждённых платежей (идемпотентность выдачи кредитов).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS processed_payments(
                payment_id TEXT PRIMARY KEY,
                user_key TEXT,
                package TEXT,
                amount TEXT,
                applied_at TEXT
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
        # Чат и Друзья
        conn.execute(
            """CREATE TABLE IF NOT EXISTS chat_profiles(
                user_key TEXT PRIMARY KEY,
                username TEXT UNIQUE,
                display_name TEXT,
                nickname TEXT,
                friend_code TEXT UNIQUE,
                avatar TEXT,
                created TEXT,
                security_fingerprint TEXT,
                last_seen_at INTEGER DEFAULT 0,
                last_seen_ts REAL DEFAULT 0,
                battery_pct INTEGER DEFAULT -1,
                is_verified INTEGER DEFAULT 0,
                is_creator INTEGER DEFAULT 0,
                verified_by_creator INTEGER DEFAULT 0,
                verify_code TEXT DEFAULT '',
                dm_privacy TEXT DEFAULT 'all',
                notify_new_logins INTEGER DEFAULT 1,
                recovery_code TEXT DEFAULT '',
                bio TEXT DEFAULT '',
                mood_status TEXT DEFAULT '',
                interests TEXT DEFAULT '',
                stealth_mode INTEGER DEFAULT 0,
                hide_photo_from_strangers INTEGER DEFAULT 0,
                deny_strangers_calls INTEGER DEFAULT 0
            )"""
        )
        # Оповещения о входе с нового устройства (push + баннер в приложении).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS login_alerts(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_key TEXT,
                device TEXT,
                os TEXT,
                ip TEXT,
                city TEXT,
                created_at REAL DEFAULT 0,
                is_read INTEGER DEFAULT 0
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_login_alerts_user
                ON login_alerts(user_key, is_read, id)"""
        )
        # Заявки на официальную синюю галочку (профиль или канал).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS verification_requests(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_key TEXT NOT NULL,
                username TEXT DEFAULT '',
                display_name TEXT DEFAULT '',
                target_type TEXT DEFAULT 'profile',
                target_name TEXT DEFAULT '',
                category TEXT DEFAULT '',
                link TEXT DEFAULT '',
                comment TEXT DEFAULT '',
                status TEXT DEFAULT 'pending',
                reject_reason TEXT DEFAULT '',
                reviewed_by TEXT DEFAULT '',
                telegram_username TEXT DEFAULT '',
                created_at REAL DEFAULT 0,
                reviewed_at REAL DEFAULT 0
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_verification_requests_user
                ON verification_requests(user_key, id)"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_verification_requests_status
                ON verification_requests(status, id)"""
        )
        # Знакомства 18+: анкеты пользователей.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS dating_profiles(
                user_key TEXT PRIMARY KEY,
                username TEXT,
                display_name TEXT,
                age INTEGER,
                gender TEXT,
                city TEXT,
                goal TEXT,
                bio TEXT,
                avatar_b64 TEXT,
                is_active INTEGER DEFAULT 1,
                updated_at INTEGER
            )"""
        )
        # Технические таблицы подписчиков каналов и участников комнат
        # (нужны для гарантированной очистки гостевых записей).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS channel_subscribers(
                channel_id INTEGER,
                user_key TEXT,
                PRIMARY KEY(channel_id, user_key)
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS room_members(
                room_key TEXT,
                user_key TEXT,
                PRIMARY KEY(room_key, user_key)
            )"""
        )
        # PRO-подписка: is_pro + paid_credits привязываются к @username профиля.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS pro_subscriptions(
                username TEXT PRIMARY KEY,
                user_key TEXT,
                plan TEXT,
                is_pro INTEGER NOT NULL DEFAULT 0,
                unlimited_until TEXT,
                created TEXT
            )"""
        )
        # Лента активности для Панели создателя.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS activity_logs(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT,
                username TEXT,
                display_name TEXT,
                detail TEXT,
                ip_hash TEXT,
                ref TEXT,
                created TEXT
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_activity_created
                ON activity_logs(id)"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS chat_friends(
                user_key TEXT, friend_key TEXT, PRIMARY KEY(user_key, friend_key)
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS community_messages(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_key TEXT,
                sender_nick TEXT,
                to_key TEXT,             -- NULL = общий чат, иначе личка
                text TEXT,
                created TEXT
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_cm_public
                ON community_messages(to_key, id)"""
        )
        # Отзывы
        conn.execute(
            """CREATE TABLE IF NOT EXISTS app_reviews(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_key TEXT,
                nickname TEXT,
                stars INTEGER NOT NULL,
                text TEXT,
                verified INTEGER NOT NULL DEFAULT 0,
                created TEXT
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS ip_usage(
                day TEXT, ip_hash TEXT, user_key TEXT,
                PRIMARY KEY(day, ip_hash, user_key)
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS owner_attempts(
                ip_hash TEXT PRIMARY KEY, failed INTEGER NOT NULL DEFAULT 0, until TEXT
            )"""
        )
        # Неверные попытки пароля (бан IP на 15 мин после 5 попыток).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS auth_attempts(
                ip_hash TEXT PRIMARY KEY, failed INTEGER NOT NULL DEFAULT 0, until TEXT
            )"""
        )
        # Модерация: жалобы на сообщения (общий чат и личка) → Панель создателя.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS chat_reports(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reporter_key TEXT,
                message_id INTEGER,
                target_key TEXT,
                target_nick TEXT,
                channel TEXT,           -- public | dm
                text TEXT,
                reason TEXT,
                status TEXT NOT NULL DEFAULT 'open',  -- open|resolved|dismissed
                created TEXT
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_reports_status
                ON chat_reports(status, id)"""
        )
        # Поддержка: обращения пользователей и ответы создателя.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS support_tickets(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_key TEXT,
                username TEXT,
                display_name TEXT,
                topic TEXT,
                text TEXT,
                answer TEXT,
                answered_at TEXT,
                created TEXT
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_support_user
                ON support_tickets(user_key, id)"""
        )
        # Живой чат «Помощь и поддержка»
        conn.execute(
            """CREATE TABLE IF NOT EXISTS support_chat(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_key TEXT,
                username TEXT,
                display_name TEXT,
                sender TEXT,
                text TEXT,
                ts REAL DEFAULT 0,
                is_read INTEGER DEFAULT 0,
                created TEXT
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_support_chat_user
                ON support_chat(user_key, id)"""
        )
        # Бесплатное AUTH-подтверждение входа через MAX-бота.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS auth_codes(
                code TEXT PRIMARY KEY,
                user_key TEXT,
                expires TEXT,
                created TEXT
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS max_bindings(
                max_user_id INTEGER PRIMARY KEY,
                user_key TEXT NOT NULL,
                created TEXT
            )"""
        )
        # Постоянные пользовательские сессии (Email/@username + пароль).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS auth_sessions(
                token TEXT PRIMARY KEY,
                user_key TEXT NOT NULL,
                username TEXT,
                email TEXT,
                created TEXT,
                expires TEXT,
                revoked INTEGER NOT NULL DEFAULT 0,
                device_fp TEXT,
                device_model TEXT,
                device_os TEXT,
                ip TEXT,
                city TEXT,
                last_active REAL DEFAULT 0
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_auth_sessions_user
                ON auth_sessions(user_key)"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS daily_activated_referrals(
                day TEXT PRIMARY KEY, count INTEGER NOT NULL DEFAULT 0
            )"""
        )
        # Официальный канал обновлений «СфераЧат · Новости».
        conn.execute(
            """CREATE TABLE IF NOT EXISTS official_posts(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT,
                created_at INTEGER DEFAULT 0,
                attachment_b64 TEXT,
                attachment_type TEXT DEFAULT 'text'
            )"""
        )
        # Пользовательские каналы («Создать канал»).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS channels(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_key TEXT,
                title TEXT,
                description TEXT,
                created_at INTEGER DEFAULT 0
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS channel_posts(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_id INTEGER,
                text TEXT,
                created_at INTEGER DEFAULT 0
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_channel_posts_channel
                ON channel_posts(channel_id, id)"""
        )
        # Истории (Stories) на 24 часа: кружки в ленте чатов + полноэкранный просмотр.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS stories(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT,
                username TEXT,
                display_name TEXT,
                avatar_b64 TEXT,
                image_b64 TEXT,
                caption TEXT,
                created_at TEXT,
                expires_at TEXT,
                privacy TEXT DEFAULT 'public'
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_stories_expires
                ON stories(expires_at, id)"""
        )
        # Подключение новых устройств по 6-значному коду.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS device_link_codes(
                code TEXT PRIMARY KEY,
                owner_key TEXT NOT NULL,
                created_at TEXT,
                expires_at REAL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                attempts INTEGER NOT NULL DEFAULT 0,
                consumed_by TEXT DEFAULT '',
                consumed_at TEXT DEFAULT ''
            )"""
        )
        # Симпатия «Знакомства 18+»: взаимные лайки между анкетами.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS dating_likes(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_key TEXT NOT NULL,
                target_key TEXT NOT NULL,
                created TEXT,
                UNIQUE(user_key, target_key)
            )"""
        )
        conn.execute(
            """CREATE INDEX IF NOT EXISTS idx_dating_likes_target
                ON dating_likes(target_key, user_key)"""
        )
        # Подробная карточка профиля (mood/bio/interests) для /api/me и /api/user/profile.
        # (колонки mood_status и interests уже добавлены в chat_profiles/users через миграции)
        # Индексы для тысяч пользователей
        try:
            for ddl in (
                "CREATE INDEX IF NOT EXISTS idx_users_created ON users(created)",
                "CREATE INDEX IF NOT EXISTS idx_cm_user ON community_messages(user_key, id)",
                "CREATE INDEX IF NOT EXISTS idx_cm_to_key ON community_messages(to_key, id)",
                "CREATE INDEX IF NOT EXISTS idx_cm_created ON community_messages(created)",
                "CREATE INDEX IF NOT EXISTS idx_official_posts_created ON official_posts(created_at, id)",
                "CREATE INDEX IF NOT EXISTS idx_stories_user ON stories(user_id, expires_at)",
            ):
                conn.execute(ddl)
        except sqlite3.Error:
            pass
        # Автомиграция старой базы Bothost: добавление недостающих колонок.
        _run_migrations(conn)
        try:
            conn.execute("ALTER TABLE users ADD COLUMN public_key TEXT DEFAULT ''")
        except sqlite3.Error:
            pass
        try:
            conn.execute("ALTER TABLE users ADD COLUMN encrypted_key_backup TEXT DEFAULT ''")
        except sqlite3.Error:
            pass
        conn.commit()
    return conn


# Стартовая автомиграция: гарантированно выполняем _run_migrations() при
# импорте модуля (запуске server.py / bot.py), чтобы любая точка входа
# сразу работала со свежей схемой, даже если ни один обработчик ещё не
# создал соединение через _db_conn().
def _run_startup_migrations():
    cleaned = False
    try:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            _run_migrations(conn)
            _migrate_messages_to_encryption(conn)
            cleaned = True
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass
    # Очищенную от технических записей БД сразу сохраняем в облачный бэкап.
    if cleaned:
        try:
            threading.Thread(target=sync_db_to_github, name="altsvyaz-startup-clean-sync",
                             daemon=True).start()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# Облачный бэкап и восстановление базы.
# При запуске пустого контейнера (Bothost) база автоматически подтягивается
# из GitHub (репозиторий/Gist) — возвращаются все аккаунты, пароли, аватарки,
# галочки и переписки. Telegram-канал используется как дополнительная копия
# (отправка снимка файлом в чат BACKUP_TG_CHAT_ID).
# ---------------------------------------------------------------------------
BACKUP_TG_BOT_TOKEN = os.environ.get("BACKUP_TG_BOT_TOKEN", "").strip()
BACKUP_TG_CHAT_ID = os.environ.get("BACKUP_TG_CHAT_ID", "").strip()
GH_BACKUP_TOKEN = os.environ.get("GH_BACKUP_TOKEN", "").strip()
# Приватный репозиторий вечного хранения базы (аккаунты, пароли, аватарки, посты, чаты).
GH_BACKUP_REPO = os.environ.get("GH_BACKUP_REPO", "NeuroRodion/altsvyaz-db-backup").strip()
GH_BACKUP_PATH = os.environ.get("GH_BACKUP_PATH", "backup/pulsealt.db.gz").strip()
GH_GIST_ID = os.environ.get("GH_GIST_ID", "").strip()
# Автосохранение каждые 5 минут.
BACKUP_INTERVAL_SEC = int(os.environ.get("BACKUP_INTERVAL_SEC", "300") or 300)

_BACKUP_LOCK = threading.Lock()
_BACKUP_STATE = {"last": 0.0, "last_ok": 0.0, "last_error": "", "count": 0}
_BACKUP_ENABLED = bool(GH_BACKUP_TOKEN or (BACKUP_TG_BOT_TOKEN and BACKUP_TG_CHAT_ID))


def _backup_paths() -> list:
    return [DB_PATH, DB_PATH + "-wal", DB_PATH + "-shm"]


def _db_is_empty() -> bool:
    """Правда, если в базе нет ни одного профиля/пользователя."""
    try:
        if not os.path.exists(DB_PATH):
            return True
        conn = sqlite3.connect(DB_PATH, timeout=10)
        try:
            try:
                n1 = conn.execute("SELECT COUNT(*) FROM chat_profiles").fetchone()[0]
            except sqlite3.Error:
                n1 = 0
            try:
                n2 = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            except sqlite3.Error:
                n2 = 0
            return (n1 + n2) == 0
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return True


def _snapshot_db_bytes() -> bytes:
    """Консистентный снимок SQLite через backup API (включая WAL-изменения)."""
    tmp_dir = tempfile.mkdtemp(prefix="pulsealt-backup-")
    tmp_path = os.path.join(tmp_dir, "snapshot.db")
    src = sqlite3.connect(DB_PATH, timeout=15)
    try:
        dst = sqlite3.connect(tmp_path)
        try:
            with _DB_LOCK:
                src.backup(dst)
            dst.commit()
        finally:
            dst.close()
    finally:
        src.close()
    try:
        with open(tmp_path, "rb") as f:
            data = f.read()
    finally:
        try:
            os.remove(tmp_path)
            os.rmdir(tmp_dir)
        except OSError:
            pass
    return data


def _restore_db_bytes(data: bytes) -> bool:
    """Атомарно заменяет локальную БД снимком из облака."""
    if not data or len(data) < 100 or not data.startswith(b"SQLite format 3\x00"):
        return False
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    tmp_path = DB_PATH + ".restore.tmp"
    with open(tmp_path, "wb") as f:
        f.write(data)
    with _DB_LOCK:
        for p in _backup_paths():
            try:
                if os.path.exists(p):
                    os.remove(p)
            except OSError:
                pass
        os.replace(tmp_path, DB_PATH)
    return True


def _gh_api(method: str, url: str, payload=None, raw_accept: bool = False, timeout: int = 25):
    headers = {
        "Authorization": "Bearer " + GH_BACKUP_TOKEN,
        "Accept": "application/vnd.github.raw" if raw_accept else "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "AltSvyazBackup/1.0",
    }
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _snapshot_db_gz() -> bytes:
    """Консистентный gzip-снимок SQLite (sqlite3.Connection.backup() + gzip)."""
    return gzip.compress(_snapshot_db_bytes(), compresslevel=6)


def _gh_put_backup(gz_bytes: bytes) -> bool:
    """Загружает gzip-снимок БД в приватный GitHub-репозиторий (Contents API)."""
    if not GH_BACKUP_TOKEN:
        return False
    b64_text = base64.b64encode(gz_bytes).decode("ascii")
    if GH_GIST_ID:
        _gh_api("PATCH", f"https://api.github.com/gists/{GH_GIST_ID}", {
            "files": {GH_BACKUP_PATH: {"content": b64_text}},
        })
        return True
    url = f"https://api.github.com/repos/{GH_BACKUP_REPO}/contents/{quote(GH_BACKUP_PATH)}"
    sha = ""
    try:
        meta = json.loads(_gh_api("GET", url).decode("utf-8"))
        sha = meta.get("sha") or ""
    except urllib.error.HTTPError as e:
        if e.code not in (403, 404):
            raise
    except Exception:  # noqa: BLE001
        pass
    payload = {"message": "pulsealt db backup " + datetime.now().isoformat(timespec="seconds"),
               "content": b64_text}
    if sha:
        payload["sha"] = sha
    _gh_api("PUT", url, payload)
    return True


def _gh_get_backup() -> bytes:
    """Скачивает gzip-снимок БД из GitHub и возвращает байты SQLite."""
    if not GH_BACKUP_TOKEN:
        return b""
    try:
        if GH_GIST_ID:
            meta = json.loads(_gh_api("GET", f"https://api.github.com/gists/{GH_GIST_ID}").decode("utf-8"))
            files = meta.get("files") or {}
            f = files.get(GH_BACKUP_PATH) or files.get(os.path.basename(GH_BACKUP_PATH)) or {}
            content = f.get("content") or ""
            if not content and f.get("raw_url"):
                content = _gh_api("GET", f["raw_url"]).decode("utf-8", "ignore")
            raw = base64.b64decode(content.strip()) if content.strip() else b""
        else:
            url = f"https://api.github.com/repos/{GH_BACKUP_REPO}/contents/{quote(GH_BACKUP_PATH)}"
            raw = _gh_api("GET", url, raw_accept=True)
        if raw[:2] == b"\x1f\x8b":
            try:
                return gzip.decompress(raw)
            except Exception:  # noqa: BLE001
                return b""
        if raw[:16] == b"SQLite format 3\x00":
            return raw
        text = raw.decode("utf-8", "ignore").strip()
        if text:
            try:
                return base64.b64decode(text)
            except Exception:  # noqa: BLE001
                return b""
        return b""
    except Exception as exc:  # noqa: BLE001
        _BACKUP_STATE["last_error"] = f"gh_get: {exc}"
        return b""


def _tg_send_backup(data: bytes) -> bool:
    if not (BACKUP_TG_BOT_TOKEN and BACKUP_TG_CHAT_ID):
        return False
    boundary = "----AltSvyazBackup" + uuid.uuid4().hex
    parts = []
    def _field(name, value):
        parts.append((f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n").encode())
    _field("chat_id", BACKUP_TG_CHAT_ID)
    _field("caption", "Бэкап БД pulsealt " + datetime.now().strftime("%Y-%m-%d %H:%M"))
    parts.append((
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"document\"; filename=\"pulsealt.db\"\r\n"
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    body = b"".join(parts)
    url = f"https://api.telegram.org/bot{BACKUP_TG_BOT_TOKEN}/sendDocument"
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=40) as resp:
        return resp.status == 200


def upload_backup_now(force: bool = False) -> bool:
    """Отправляет свежий снимок БД в облако (GitHub и/или Telegram)."""
    if not _BACKUP_ENABLED:
        return False
    if not _BACKUP_LOCK.acquire(blocking=False):
        return False
    try:
        now = time.time()
        if not force and now - _BACKUP_STATE["last_ok"] < 60:
            return False
        _BACKUP_STATE["last"] = now
        data = _snapshot_db_bytes()
        gz_data = gzip.compress(data, compresslevel=6)
        ok = False
        try:
            if _gh_put_backup(gz_data):
                ok = True
        except Exception as exc:  # noqa: BLE001
            _BACKUP_STATE["last_error"] = f"gh_put: {exc}"
        try:
            if _tg_send_backup(data):
                ok = True
        except Exception as exc:  # noqa: BLE001
            _BACKUP_STATE["last_error"] = f"tg: {exc}"
        if ok:
            _BACKUP_STATE["last_ok"] = now
            _BACKUP_STATE["count"] += 1
        return ok
    except Exception as exc:  # noqa: BLE001
        _BACKUP_STATE["last_error"] = str(exc)
        return False
    finally:
        _BACKUP_LOCK.release()


def schedule_backup(delay: float = 0.0):
    """Фоновый бэкап после значимых событий (регистрация и т.п.)."""
    if not _BACKUP_ENABLED:
        return
    def _run():
        try:
            if delay > 0:
                time.sleep(delay)
            upload_backup_now(force=True)
        except Exception:  # noqa: BLE001
            pass
    try:
        threading.Thread(target=_run, name="pulsealt-backup", daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


def sync_db_to_github():
    """Немедленная синхронизация БД с GitHub-бэкапом (запускается в фоне)."""
    try:
        upload_backup_now(force=True)
    except Exception:  # noqa: BLE001
        pass


def restore_from_cloud_if_needed(force: bool = False) -> bool:
    """Если локальная БД пуста — восстанавливает её из облачного бэкапа."""
    if not GH_BACKUP_TOKEN:
        return False
    if not force and not _db_is_empty():
        return False
    data = _gh_get_backup()
    if not data:
        return False
    try:
        if _restore_db_bytes(data):
            print("  backup          = restored from cloud", flush=True)
            # Сразу после восстановления старой базы из облака прогоняем
            # миграции, чтобы public_key (и все колонки _MIGRATION_COLUMNS)
            # гарантированно существовали до любого SELECT.
            try:
                conn = sqlite3.connect(DB_PATH, check_same_thread=False)
                conn.row_factory = sqlite3.Row
                try:
                    _run_migrations(conn)
                finally:
                    conn.close()
            except Exception:  # noqa: BLE001
                pass
            return True
    except Exception as exc:  # noqa: BLE001
        _BACKUP_STATE["last_error"] = f"restore: {exc}"
    return False


def _backup_loop():
    while True:
        try:
            if _BACKUP_ENABLED:
                upload_backup_now(force=False)
        except Exception:  # noqa: BLE001
            pass
        time.sleep(max(60, BACKUP_INTERVAL_SEC))


# Автовосстановление на старте пустого контейнера ДО миграций.
try:
    restore_from_cloud_if_needed(force=False)
except Exception:  # noqa: BLE001
    pass

_run_startup_migrations()

if _BACKUP_ENABLED:
    try:
        threading.Thread(target=_backup_loop, name="pulsealt-backup-loop", daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


def _db_execute_with_migration_retry(conn, fn):
    """Выполняет fn() и, если схема устарела ('no such column'), принудительно
    прогоняет _run_migrations(conn) и повторяет запрос. Защита для точек входа,
    работающих со старыми базами, где колонки (например, username) ещё не созданы."""
    try:
        return fn()
    except sqlite3.OperationalError as e:
        if "no such column" not in str(e):
            raise
        _run_migrations(conn)
        return fn()


def _ensure_user(conn, user_key, nickname=None):
    today = date.today().isoformat()
    now = datetime.now().isoformat()
    row = conn.execute("SELECT * FROM users WHERE user_key=?", (user_key,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO users(user_key,nickname,bonus_requests,daily_requests,last_day,created) "
            "VALUES(?,?,?,0,?,?)",
            (user_key, nickname or _default_nick(user_key), NEWBIE_FREE_REQUESTS, today, now),
        )
    else:
        if row["last_day"] != today:
            conn.execute(
                "UPDATE users SET daily_requests=0, last_day=? WHERE user_key=?",
                (today, user_key),
            )
    conn.commit()


def _default_nick(user_key: str) -> str:
    return "Пользователь-" + user_key[-4:].upper() if len(user_key) >= 4 else "Гость"


def _friend_code(user_key: str) -> str:
    """Код PA-XXXX (последние символы ключа, верхний регистр)."""
    tail = user_key[-6:] if len(user_key) >= 6 else user_key
    digits = re.sub(r"[^A-Z0-9]", "", tail.upper())
    # Всегда ровно 4 символа: дополняем нулями слева при нехватке.
    padded = (digits[-4:]).rjust(4, "0")
    return "PA-" + padded


_SECURITY_FP_ALPHABET = "0123456789"
def _security_fingerprint(conn, user_key: str) -> str:
    """8-значный код безопасности диалога (Security Fingerprint) для защиты
    от подмены собеседника. Детерминирован от user_key; константа для профиля."""
    profile = conn.execute(
        "SELECT security_fingerprint FROM chat_profiles WHERE user_key=?", (user_key,)
    ).fetchone()
    if profile and profile["security_fingerprint"]:
        return str(profile["security_fingerprint"])
    h = hashlib.sha256(("altsvyaz-fp|" + user_key).encode()).hexdigest()
    digits = re.sub(r"[^0-9]", "", h)
    fp = (digits or "00000000")[:8]
    fp = fp.ljust(8, "0")
    try:
        conn.execute(
            "UPDATE chat_profiles SET security_fingerprint=? WHERE user_key=?",
            (fp, user_key),
        )
        conn.commit()
    except Exception:  # noqa: BLE001
        pass
    return fp


_FRIEND_CODE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _random_friend_code() -> str:
    """Случайный friend_code вида PA-XXXX (A-Z0-9, равномерный)."""
    return "PA-" + "".join(random.choice(_FRIEND_CODE_ALPHABET) for _ in range(4))


def _unique_friend_code(conn, user_key: str) -> str:
    """Гарантирует уникальный friend_code для столбца UNIQUE в SQLite.

    Сначала пробует детерминированный код из user_key; при коллизии генерирует
    случайный код и повторяет, пока не найдёт незанятый. Вызывать под _DB_LOCK.
    """
    candidate = _friend_code(user_key)
    taken = conn.execute(
        "SELECT 1 FROM chat_profiles WHERE friend_code=? LIMIT 1", (candidate,)
    ).fetchone()
    if taken is None:
        return candidate
    for _ in range(200):
        candidate = _random_friend_code()
        taken = conn.execute(
            "SELECT 1 FROM chat_profiles WHERE friend_code=? LIMIT 1", (candidate,)
        ).fetchone()
        if taken is None:
            return candidate
    # Практически недостижимо при 36^4 ≈ 1 679 616 кодах, но избегаем бесконечного цикла.
    raise RuntimeError("Не удалось сгенерировать уникальный friend_code")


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
    with _DB_LOCK:
        conn.execute(
            "INSERT INTO flags(key,value) VALUES('owner_active',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ("1" if value else "0"),
        )
        conn.commit()
        conn.close()


# ---------------------------------------------------------------------------
# Бюджет (Stop-кран) — суточный предохранитель реальных расходов
# ---------------------------------------------------------------------------
def _spent_today() -> float:
    conn = _db_conn()
    row = conn.execute("SELECT spent_rub FROM budget WHERE day=?", (date.today().isoformat(),)).fetchone()
    conn.close()
    return float(row["spent_rub"] if row else 0) / 10.0


def _budget_ok(weight: int) -> bool:
    if weight <= 0:
        return True
    return (_spent_today() + weight * REQUEST_RUB_RATE) <= DAILY_BUDGET_RUB


def _spend_rub(weight: int):
    if weight <= 0:
        return
    conn = _db_conn()
    with _DB_LOCK:
        day = date.today().isoformat()
        conn.execute(
            "INSERT INTO budget(day,spent_rub) VALUES(?,?) "
            "ON CONFLICT(day) DO UPDATE SET spent_rub=spent_rub+excluded.spent_rub",
            (day, weight * REQUEST_RUB_RATE),
        )
        conn.commit()
        conn.close()


# ---------------------------------------------------------------------------
# Никнеймы и профили чата
# ---------------------------------------------------------------------------
def _ensure_profile(conn, user_key):
    def _do():
        row = conn.execute("SELECT * FROM chat_profiles WHERE user_key=?", (user_key,)).fetchone()
        if row is None:
            with _DB_LOCK:
                # Повторная проверка под блокировкой: параллельный поток мог успеть создать профиль.
                row = conn.execute("SELECT * FROM chat_profiles WHERE user_key=?", (user_key,)).fetchone()
                if row is None:
                    conn.execute(
                        "INSERT INTO chat_profiles(user_key,nickname,friend_code,created) VALUES(?,?,?,?)",
                        (user_key, _default_nick(user_key), _unique_friend_code(conn, user_key),
                         datetime.now().isoformat()),
                    )
                    conn.commit()
        row = conn.execute("SELECT * FROM chat_profiles WHERE user_key=?", (user_key,)).fetchone()
        try:
            _ensure_verify_code(conn, user_key)
            row = conn.execute("SELECT * FROM chat_profiles WHERE user_key=?", (user_key,)).fetchone()
        except Exception:  # noqa: BLE001
            pass
        return row
    return _db_execute_with_migration_retry(conn, _do)


# ---------------------------------------------------------------------------
# Автоматическая проверка личности (синяя галочка) — без ручной модерации
# ---------------------------------------------------------------------------
def _norm_person_name(name) -> str:
    s = str(name or "").strip().lower().replace("ё", "е")
    return re.sub(r"\s+", " ", s)


def _is_public_figure(name) -> bool:
    return _norm_person_name(name) in _PUBLIC_FIGURES_NORM


def _gen_verify_code() -> str:
    """Уникальный формат проверочного кода: ALTSVYAZ-XXXX (4 цифры)."""
    return f"ALTSVYAZ-{random.randint(0, 9999):04d}"


def _ensure_verify_code(conn, user_key):
    """Гарантирует уникальный проверочный код и авто-галочку для создателей."""
    def _do():
        row = conn.execute(
            "SELECT is_verified, verify_code, username FROM chat_profiles WHERE user_key=?",
            (user_key,),
        ).fetchone()
        if row is None:
            return "", 0
        code = (row["verify_code"] or "").strip().upper()
        verified = int(row["is_verified"] or 0)
        username = (row["username"] or "").strip().lower()
        if username in CREATOR_USERNAMES and not verified:
            verified = 1
            conn.execute("UPDATE chat_profiles SET is_verified=1 WHERE user_key=?", (user_key,))
            try:
                conn.execute("UPDATE users SET is_verified=1 WHERE user_key=?", (user_key,))
            except sqlite3.Error:
                pass
            conn.commit()
        if not code:
            for _ in range(200):
                cand = _gen_verify_code()
                taken = conn.execute(
                    "SELECT 1 FROM chat_profiles WHERE verify_code=? AND user_key!=?",
                    (cand, user_key),
                ).fetchone()
                if taken is None:
                    code = cand
                    break
            if code:
                conn.execute("UPDATE chat_profiles SET verify_code=? WHERE user_key=?", (code, user_key))
                conn.commit()
        return code, verified
    return _db_execute_with_migration_retry(conn, _do)


def _verification_fields(conn, user_key, display_name):
    """Поля проверки личности для ответов регистрации/входа/профиля."""
    try:
        code, verified = _ensure_verify_code(conn, user_key)
    except Exception:  # noqa: BLE001
        code, verified = "", 0
    try:
        is_creator = bool(_is_creator_user_key(conn, user_key))
    except Exception:  # noqa: BLE001
        is_creator = False
    return {
        "is_verified": bool(verified),
        "verified": bool(verified),
        "is_creator": is_creator,
        "verify_code": code,
        "needs_auto_verify": bool(_is_public_figure(display_name) and not verified),
    }


def _safe_public_url(url: str) -> str:
    """Валидирует внешнюю ссылку и отсекает локальные/приватные адреса (SSRF)."""
    url = (url or "").strip()
    if not url:
        raise ValueError("Укажите ссылку на официальную страницу")
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Ссылка должна начинаться с http:// или https://")
    host = parsed.hostname or ""
    if not host:
        raise ValueError("Некорректная ссылка")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise ValueError("Не удалось открыть ссылку: сайт не найден")
    if not infos:
        raise ValueError("Не удалось открыть ссылку: сайт не найден")
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            raise ValueError("Некорректный адрес ссылки")
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified):
            raise ValueError("Ссылка ведёт на недоступный адрес")
    return url


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: A002
        safe = _safe_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, safe)


def _fetch_public_page(url: str) -> str:
    """Безопасный HTTP GET (timeout=6 с, лимит 2 МБ) для проверки страницы."""
    safe_url = _safe_public_url(url)
    req = urllib.request.Request(safe_url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; AltSvyazVerification/1.0)",
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "ru,en;q=0.8",
    })
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    with opener.open(req, timeout=6) as resp:
        raw = resp.read(2 * 1024 * 1024)
        charset = resp.headers.get_content_charset() or "utf-8"
    try:
        return raw.decode(charset, errors="ignore")
    except LookupError:
        return raw.decode("utf-8", errors="ignore")


# ---------------------------------------------------------------------------
# @username / отображаемое имя / PRO (АльтСвязь)
# ---------------------------------------------------------------------------
_USERNAME_RE = re.compile(r"^[a-z0-9_]{4,20}$")
# Быстрый вход: более мягкий ник (3–24, a-z0-9_.) — без обязательного Email и MAX.
_QUICK_USERNAME_RE = re.compile(r"^[a-z0-9_.]{3,24}$")


def _log_activity(event_type, username, display_name, detail, ip_hash="", ref=""):
    """Живая лента для Панели создателя."""
    try:
        conn = _db_conn()
        with _DB_LOCK:
            conn.execute(
                "INSERT INTO activity_logs(event_type,username,display_name,detail,ip_hash,ref,created) "
                "VALUES(?,?,?,?,?,?,?)",
                (event_type, username or "", display_name or "", detail or "", ip_hash,
                 ref or "", datetime.now().isoformat()),
            )
            conn.commit()
            conn.close()
    except Exception:  # noqa: BLE001
        pass


def _username_valid(username):
    return bool(username) and bool(_USERNAME_RE.match(username))


def _username_taken(username):
    conn = _db_conn()
    try:
        row = _db_execute_with_migration_retry(
            conn, lambda: conn.execute(
                "SELECT 1 FROM chat_profiles WHERE username=?", (username,)
            ).fetchone()
        )
        return bool(row)
    finally:
        conn.close()


def _set_profile_identity(user_key, username, display_name):
    """Привязывает уникальный @username и отображаемое имя к профилю."""
    username = (username or "").strip().lower()
    display_name = (display_name or "").strip()
    if not _username_valid(username):
        return False, "Username должен быть 4–20 символов: латиница a-z, цифры 0-9 или _"
    if _username_taken(username):
        return False, "Этот @username уже занят"
    conn = _db_conn()
    with _DB_LOCK:
        # Гарантируем существование профиля перед обновлением
        _ensure_profile(conn, user_key)
        row = _db_execute_with_migration_retry(
            conn, lambda: conn.execute(
                "SELECT username FROM chat_profiles WHERE user_key=?", (user_key,)
            ).fetchone()
        )
        if row and row["username"] and row["username"] != username:
            conn.close()
            return False, "Username уже установлен и не подлежит изменению"
        # Синхронно пишем данные сразу в обе колонки username и nickname,
        # чтобы старые и новые запросы поиска видели аккаунт одинаково.
        effective_name = display_name or username
        _db_execute_with_migration_retry(
            conn, lambda: conn.execute(
                "UPDATE chat_profiles SET username=?, display_name=?, nickname=? WHERE user_key=?",
                (username, effective_name, effective_name, user_key),
            )
        )
        conn.commit()
        conn.close()
    _log_activity("register", username, display_name or username, "Регистрация @username")
    return True, "Профиль сохранён"


def _grant_pro_by_username(username, plan):
    """По @username включает is_pro=1 (+ при необходимости paid_credits)."""
    username = (username or "").strip().lower()
    if not username:
        return False
    conn = _db_conn()
    with _DB_LOCK:
        plan_id = (plan or {}).get("id") or ""
        days = int((plan or {}).get("days") or 30)
        until = (date.today() + timedelta(days=days)).isoformat()
        conn.execute(
            "INSERT INTO pro_subscriptions(username,user_key,plan,is_pro,unlimited_until,created) "
            "VALUES(?,?,?,1,?,?) "
            "ON CONFLICT(username) DO UPDATE SET plan=excluded.plan, is_pro=1, "
            "unlimited_until=excluded.unlimited_until",
            (username, "", plan_id, until, datetime.now().isoformat()),
        )
        rows = conn.execute(
            "SELECT user_key FROM chat_profiles WHERE username=?", (username,)
        ).fetchall()
        if not rows:
            conn.close()
            return False
        user_key = rows[0]["user_key"]
        # is_pro=1 сразу и в профиле, и в подписке — мессенджер видит статус мгновенно.
        conn.execute("UPDATE chat_profiles SET is_pro=1 WHERE username=?", (username,))
        conn.execute("UPDATE pro_subscriptions SET user_key=? WHERE username=?", (user_key, username))
        # дополнительно начисляем paid_credits на users (исходная логика ЮKassa)
        if plan and plan.get("extra_credits"):
            _ensure_user(conn, user_key)
            conn.execute("UPDATE users SET paid_credits=paid_credits+? WHERE user_key=?",
                         (plan["extra_credits"], user_key))
        conn.commit()
        profile = conn.execute(
            "SELECT display_name,username FROM chat_profiles WHERE username=?", (username,)
        ).fetchone()
        conn.close()
    _log_activity("pro_activate", username, (profile["display_name"] if profile else "") or username,
                  f"Активация Премиума · {plan.get('label') if plan else ''}")
    return True


def _grant_pro_by_user_key(user_key, plan):
    """Включает is_pro=1 профилю по user_key из сессии/устройства.

    Используется webhook-ом ЮKassa, когда оплата привязана к активному
    профилю (ID из сессии). Если у профиля уже есть @username — активируем
    и подписку по username; иначе помечаем chat_profiles.is_pro=1 напрямую.
    """
    user_key = (user_key or "").strip()
    if not user_key or user_key == "guest":
        return False
    conn = _db_conn()
    try:
        prow = conn.execute(
            "SELECT username FROM chat_profiles WHERE user_key=?", (user_key,)
        ).fetchone()
        username = (prow["username"] if prow else "") or ""
        username = username.strip().lower().lstrip("@")
        if username:
            conn.execute("UPDATE chat_profiles SET is_pro=1 WHERE user_key=?", (user_key,))
            conn.commit()
            conn.close()
            _grant_pro_by_username(username, plan)
            conn = _db_conn()
            conn.execute("UPDATE pro_subscriptions SET user_key=? WHERE username=?", (user_key, username))
            conn.commit()
            return True
        cur = conn.execute("UPDATE chat_profiles SET is_pro=1 WHERE user_key=?", (user_key,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# Юнит-экономика
# ---------------------------------------------------------------------------
def _usage(user_key, conn=None):
    own = conn is None
    conn = conn or _db_conn()
    _ensure_user(conn, user_key)
    row = conn.execute("SELECT * FROM users WHERE user_key=?", (user_key,)).fetchone()
    if own:
        conn.close()
    unlimited_until = row["unlimited_until"] or ""
    unlimited = bool(unlimited_until) and date.fromisoformat(unlimited_until) >= date.today()
    return {
        "daily_requests": row["daily_requests"],
        "bonus_requests": row["bonus_requests"],
        "paid_credits": row["paid_credits"],
        "unlimited": unlimited,
        "unlimited_until": unlimited_until,
    }


def check_quota(user_key, model_id, owner):
    cfg = MODELS.get(model_id, MODELS["gigachat"])
    conn = _db_conn()
    usage = _usage(user_key, conn=conn)
    if owner:
        return True, ""
    if usage["unlimited"]:
        return True, ""
    if cfg["id"] == "gigachat":
        if usage["daily_requests"] >= DAILY_FREE_LIMIT:
            conn.close()
            return False, "Сегодняшние бесплатные запросы исчерпаны. Вернитесь завтра или пригласите друга."
        conn.close()
        return True, ""
    # Платный канал (Polza): нужен реально оплаченный тариф.
    need = cfg["requests_used"]
    if usage["paid_credits"] >= need:
        conn.close()
        return True, ""
    conn.close()
    return False, "Модель платная. Пополните баланс (ЮKassa) или используйте бесплатный GigaChat."


def _record_usage(user_key, model_id, success=True):
    cfg = MODELS.get(model_id, MODELS["gigachat"])
    conn = _db_conn()
    with _DB_LOCK:
        _ensure_user(conn, user_key)
        row = conn.execute("SELECT * FROM users WHERE user_key=?", (user_key,)).fetchone()
        unlimited = bool(row["unlimited_until"]) and date.fromisoformat(row["unlimited_until"]) >= date.today()
        if cfg["id"] == "gigachat":
            if not unlimited:
                conn.execute(
                    "UPDATE users SET daily_requests=daily_requests+1 WHERE user_key=?", (user_key,)
                )
        else:
            if not unlimited:
                conn.execute(
                    "UPDATE users SET paid_credits=MAX(0,paid_credits-?) WHERE user_key=?",
                    (cfg["requests_used"], user_key),
                )
        conn.commit()
    if success:
        _spend_rub(cfg["weight"])
    conn.close()


def actualize_referral(invitee_key):
    """Отложенная активация: начисляет бонус пригласившему, только когда
    приглашённый реально совершил минимум N осмысленных запросов."""
    conn = _db_conn()
    with _DB_LOCK:
        rows = conn.execute(
            "SELECT * FROM referral_activations WHERE invitee_key=? AND state='pending'",
            (invitee_key,),
        ).fetchall()
        for ra in rows:
            counter = conn.execute(
                "SELECT COUNT(*) AS c FROM users u "
                "WHERE u.user_key=? AND (u.daily_requests + u.bonus_requests + u.paid_credits)>=?",
                (invitee_key, REFERRAL_ACTIVATION_THRESHOLD),
            ).fetchone()["c"]
            giga_rows = conn.execute(
                "SELECT daily_requests FROM users WHERE user_key=?", (invitee_key,)
            ).fetchone()
            meaningful = (giga_rows and giga_rows["daily_requests"] or 0)
            if meaningful >= REFERRAL_ACTIVATION_THRESHOLD or counter:
                today = date.today().isoformat()
                act_count = conn.execute(
                    "SELECT count FROM daily_activated_referrals WHERE day=?",
                    (today,),
                ).fetchone()
                if act_count and (int(act_count["count"]) >= MAX_ACTIVATED_REFERRALS_PER_DAY):
                    conn.execute(
                        "UPDATE referral_activations SET state='rejected', rejected_reason='Дневной лимит активаций' "
                        "WHERE id=?", (ra["id"],),
                    )
                    continue
                # Начисляем бонус пригласившему.
                conn.execute(
                    "UPDATE users SET bonus_requests=bonus_requests+? WHERE user_key=?",
                    (REFERRAL_INVITER, ra["inviter_key"]),
                )
                conn.execute(
                    "INSERT INTO daily_activated_referrals(day,count) VALUES(?,1) "
                    "ON CONFLICT(day) DO UPDATE SET count=count+1",
                    (today,),
                )
                conn.execute(
                    "UPDATE referral_activations SET state='activated', activated_at=? WHERE id=?",
                    (datetime.now().isoformat(), ra["id"]),
                )
        conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Модели и логика генерации (идентична app.py, но строго server-authoritative)
# ---------------------------------------------------------------------------
REQUEST_RUB_RATE = 10.0


def _referral_link(user_key: str) -> str:
    return f"{PUBLIC_BASE_URL}/?ref={quote(user_key)}" if PUBLIC_BASE_URL else f"pulsealt://referral/{user_key}"


_chat_system = (
    "Ты — Пульс Альт, умный, дружелюбный и премиальный ИИ-ассистент на русском языке. "
    "Общайся коротко и по существу, помогай с вопросами, текстами, кодом, идеями и планированием. "
    "Отвечай развёрнуто, когда нужно, и лаконично — когда просят кратко."
).strip()

_MARKETPLACE_SYSTEM = _chat_system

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

# --- Тарифы PRO «АльтСвязь» (оформление по @username через ЮKassa) ---
ALTSVYAZ_PRO_PACKAGES = {
    # PRO 30 дней — базовая подписка (199 ₽)
    "pro30": {
        "id": "pro30", "label": "👑 PRO · 30 дней", "price": "199",
        "days": 30, "extra_credits": 0, "desc": "Золотой бейдж, Невидимка, DeepSeek/Gemini",
        "tier": "premium", "period": "1m",
    },
    # ИИ-Максимум — расширенный (490 ₽): PRO + большой пакет платных запросов
    "promax": {
        "id": "promax", "label": "🚀 ИИ-Максимум", "price": "490",
        "days": 30, "extra_credits": 200, "desc": "Весь PRO + 200 платных ИИ-запросов",
        "tier": "premium_plus", "period": "1m",
    },
    # «АльтСвязь Премиум» — 12 / 3 / 1 месяц
    "premium_12": {
        "id": "premium_12", "label": "👑 Премиум · 12 мес.", "price": "1790",
        "days": 365, "extra_credits": 0, "desc": "Все возможности Премиум на 12 месяцев",
        "tier": "premium", "period": "12m",
    },
    "premium_3": {
        "id": "premium_3", "label": "👑 Премиум · 3 мес.", "price": "590",
        "days": 90, "extra_credits": 0, "desc": "Все возможности Премиум на 3 месяца",
        "tier": "premium", "period": "3m",
    },
    "premium_1": {
        "id": "premium_1", "label": "👑 Премиум · 1 мес.", "price": "249",
        "days": 30, "extra_credits": 0, "desc": "Все возможности Премиум на 1 месяц",
        "tier": "premium", "period": "1m",
    },
    # «АльтСвязь Премиум+» — 12 / 3 / 1 месяц
    "premium_plus_12": {
        "id": "premium_plus_12", "label": "👑 Премиум+ · 12 мес.", "price": "2990",
        "days": 365, "extra_credits": 2400, "desc": "Премиум + расширенный ИИ на 12 месяцев",
        "tier": "premium_plus", "period": "12m",
    },
    "premium_plus_3": {
        "id": "premium_plus_3", "label": "👑 Премиум+ · 3 мес.", "price": "990",
        "days": 90, "extra_credits": 600, "desc": "Премиум + расширенный ИИ на 3 месяца",
        "tier": "premium_plus", "period": "3m",
    },
    "premium_plus_1": {
        "id": "premium_plus_1", "label": "👑 Премиум+ · 1 мес.", "price": "399",
        "days": 30, "extra_credits": 200, "desc": "Премиум + расширенный ИИ на 1 месяц",
        "tier": "premium_plus", "period": "1m",
    },
}
ALTSVYAZ_PRO_MAP = ALTSVYAZ_PRO_PACKAGES


async def _get_gigachat_token() -> str:
    global _gigachat_token, _gigachat_token_expires  # noqa: PLW0603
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
        payload = {
            "model": GIGACHAT_MODEL, "messages": messages, "temperature": temperature,
            "max_tokens": MAX_TOKENS,
        }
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
    """Вызов платного Polza.ai. ФИЗИЧЕСКИ разрешён только для owner-ключ или
    реально оплаченного аккаунта; дополнительно ограничен max_tokens и бюджетом."""
    payload = {
        "model": model, "messages": messages, "temperature": temperature,
        "max_tokens": MAX_TOKENS,
    }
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


def _polza_allowed(user_key, owner) -> tuple:
    """Жёсткая проверка права на платный (Polza) канал."""
    if owner:
        return True, ""
    conn = _db_conn()
    row = conn.execute("SELECT * FROM users WHERE user_key=?", (user_key,)).fetchone()
    conn.close()
    if row is None:
        return False, "Аккаунт не найден"
    paid = int(row["paid_credits"] or 0)
    unlimited = bool(row["unlimited_until"]) and date.fromisoformat(row["unlimited_until"]) >= date.today()
    if paid > 0 or unlimited:
        return True, ""
    return False, "Платный канал доступен только после реальной оплаты через ЮKassa"


async def _model_request(model_id: str, messages, temperature=0.4, owner=False, user_key="guest"):
    cfg = MODELS.get(model_id, MODELS["gigachat"])
    if cfg["channel"] == "polza":
        ok, _reason = _polza_allowed(user_key, owner)
        if not ok:
            raise PermissionError(_reason)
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


# --- Агент-разработчик ---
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


async def _write_one(channel, rel, description, files, existing_content, operation, owner=False, user_key="guest"):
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
        temperature=0.3, owner=owner, user_key=user_key,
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


async def _fix_one(channel, rel, description, old_content, bad, owner=False, user_key="guest"):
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
        temperature=0.2, owner=owner, user_key=user_key,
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


async def _ai_build(channel, folder, description, owner=False, user_key="guest"):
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
            owner=owner, user_key=user_key,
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
            rel = rel.replace("\\", "/")
            abspath = os.path.normpath(os.path.join(folder, rel))
            if not abspath.startswith(os.path.normpath(folder) + os.sep) and os.path.abspath(abspath) != os.path.abspath(folder):
                continue
            existing_content = ""
            if os.path.exists(abspath):
                try:
                    with open(abspath, "r", encoding="utf-8") as f:
                        existing_content = f.read()
                except Exception:  # noqa: BLE001
                    existing_content = ""
            operation = "read_file+write_file" if existing_content else "write_file"
            content = await _write_one(channel, rel, description, files, existing_content, operation,
                                       owner=owner, user_key=user_key)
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
            new_content = await _fix_one(channel, rel, description, produced[rel], bad,
                                         owner=owner, user_key=user_key)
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
# Rate limiting и XSS-безопасность
# ---------------------------------------------------------------------------
def _ddos_banned_ip(request: web.Request) -> str:
    """Возвращает сообщение о временном бане или '' если IP чист.

    In-memory анти-DDoS щит: считается число запросов за DDOS_WINDOW_SEC.
    Если больше DDOS_MAX_REQUESTS — IP банится на DDOS_BAN_MINUTES.
    Работает до любого обращения к SQLite, без I/O.
    """
    ip = _client_ip(request)
    now = time.time()
    until = _DDOS_BANNED.get(ip)
    if until is not None:
        if now < until:
            return "Слишком много запросов. Подождите несколько минут."
        _DDOS_BANNED.pop(ip, None)
    dq = _DDOS_IP[ip]
    while dq and now - dq[0] > DDOS_WINDOW_SEC:
        dq.popleft()
    if len(dq) >= DDOS_MAX_REQUESTS:
        _DDOS_BANNED[ip] = now + DDOS_BAN_MINUTES * 60
        return "Слишком много запросов. IP временно заблокирован."
    dq.append(now)
    return ""


def _record_chat_flood(user_key: str) -> bool:  # noqa: ARG001
    """Отключено: жёсткий rate-limit оставлен только на входе/регистрации."""
    return True


def _record_msg_flood(user_key: str) -> bool:  # noqa: ARG001
    """Отключено: рабочие маршруты сообщений/звонков не должны давать 429."""
    return True


def _purge_expired_stories() -> int:
    """Автоочистка просроченных историй (expires_at < now)."""
    now = datetime.now().isoformat()
    conn = _db_conn()
    try:
        cur = conn.execute("DELETE FROM stories WHERE expires_at < ?", (now,))
        conn.commit()
        return cur.rowcount or 0
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


# Жёсткий rate-limit только на входе и регистрации. Все рабочие маршруты
# реального времени (звонки, typing, dm, chats, messages, ws, ping, профиль)
# никогда не попадают под «слишком много попыток».
AUTH_RATE_LIMIT_PATHS = (
    "/api/auth/login",
    "/api/auth/register",
    "/api/auth/quick",
)


def _is_auth_rate_limited_path(request: web.Request) -> bool:
    try:
        path = (request.path or "").rstrip("/")
    except Exception:  # noqa: BLE001
        return False
    return path in AUTH_RATE_LIMIT_PATHS


def _rate_limited(request: web.Request) -> str:
    if not _is_auth_rate_limited_path(request):
        return ""
    now = time.time()
    ip = _client_ip(request)
    key = _user_key(request)
    ip_dq = _RATE_IP[ip]
    while ip_dq and now - ip_dq[0] > RATE_WINDOW_SEC:
        ip_dq.popleft()
    if len(ip_dq) >= RATE_MAX_PER_IP:
        return "Слишком много запросов (IP)"
    ip_dq.append(now)
    if key != "guest":
        key_dq = _RATE_KEY[key]
        while key_dq and now - key_dq[0] > RATE_WINDOW_SEC:
            key_dq.popleft()
        if len(key_dq) >= RATE_MAX_PER_KEY:
            return "Слишком много запросов (ключ)"
        key_dq.append(now)
    return ""


def _owner_banned_ip(request) -> bool:
    ip_hash = _ip_hash(_client_ip(request))
    conn = _db_conn()
    row = conn.execute("SELECT until FROM owner_attempts WHERE ip_hash=?", (ip_hash,)).fetchone()
    conn.close()
    if not row or not row["until"]:
        return False
    try:
        until = datetime.fromisoformat(row["until"])
        return datetime.now() < until
    except Exception:  # noqa: BLE001
        return False


def _record_owner_failure(request) -> int:
    ip_hash = _ip_hash(_client_ip(request))
    conn = _db_conn()
    with _DB_LOCK:
        row = conn.execute("SELECT failed FROM owner_attempts WHERE ip_hash=?", (ip_hash,)).fetchone()
        failed = (int(row["failed"]) if row else 0) + 1
        until = (datetime.now() + timedelta(minutes=OWNER_KEY_BAN_MINUTES)).isoformat()
        conn.execute(
            "INSERT INTO owner_attempts(ip_hash,failed,until) VALUES(?,?,?) "
            "ON CONFLICT(ip_hash) DO UPDATE SET failed=?, until=?",
            (ip_hash, failed, until, failed, until),
        )
        conn.commit()
        conn.close()
    return failed


def _clear_owner_failures(request):
    ip_hash = _ip_hash(_client_ip(request))
    conn = _db_conn()
    conn.execute("DELETE FROM owner_attempts WHERE ip_hash=?", (ip_hash,))
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# Публичные эндпоинты
# ---------------------------------------------------------------------------
def _json(request, code, data):
    return web.json_response(data, status=code)


def _read_json(request):
    try:
        return request.loop.run_until_complete(request.json())
    except Exception:  # noqa: BLE001
        return {}


async def root_ping(request):  # noqa: ARG001
    return web.json_response({"ok": True})


async def api_ping(request):  # noqa: ARG001
    return web.json_response({"ok": True, "status": "alive", "service": "pulsealt", "time": datetime.now().isoformat()})


async def api_models(request):
    user_key, _fp, _ip = _resolve_identity(request)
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
        "apk_url": RELEASE_APK_URL,
    })


def _is_meaningful_request(text: str) -> bool:
    t = (text or "").strip().lower()
    if len(t) < 3:
        return False
    non_meaningful = {"привет", "хай", "hello", "hi", "тест", "test", "сосиска", "ку"}
    return t not in non_meaningful and not (len(t) <= 6 and t.isalpha())


async def api_chat(request):
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_text = (body.get("message") or "").strip()
    if not user_text:
        return web.json_response({"ok": False, "error": "Пустое сообщение"}, status=400)
    if len(user_text) > 4000:
        return web.json_response({"ok": False, "error": "Сообщение слишком длинное"}, status=400)
    model_id = body.get("model") or "gigachat"
    if model_id not in MODELS:
        model_id = "gigachat"
    user_key, _fp, _ip = _resolve_identity(request)
    owner = _is_owner_for(request)

    if model_id != "gigachat" and not owner:
        ok_paid, reason_paid = _polza_allowed(user_key, owner)
        if not ok_paid:
            return web.json_response({"ok": False, "error": reason_paid}, status=403)

    ok, reason = check_quota(user_key, model_id, owner)
    if not ok:
        return web.json_response({"ok": False, "error": reason}, status=403)
    system = _chat_system
    messages = _strict_roles([
        {"role": "user", "content": system},
        *body.get("history", [])[-16:],
        {"role": "user", "content": user_text},
    ])
    try:
        answer = await _model_request(model_id, messages, owner=owner, user_key=user_key)
        _record_usage(user_key, model_id, success=True)
        actualize_referral(user_key)
        cfg = MODELS[model_id]
        _log_activity("ai_request", "", "", f"ИИ-запрос · {cfg['label']}", ip_hash=_ip_hash(_client_ip(request)), ref="ai")
        return web.json_response({"ok": True, "reply": answer, "model": cfg["label"]})
    except PermissionError as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(exc)}, status=403)
    except Exception as exc:  # noqa: BLE001
        _record_usage(user_key, model_id, success=False)
        return web.json_response({"ok": False, "error": str(exc)}, status=502)


async def api_build(request):
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    description = (body.get("description") or "").strip() or "Крошечное консольное приложение на Python"
    model_id = body.get("model") or "deepseek"
    if model_id not in MODELS:
        model_id = "deepseek"
    user_key, _fp, _ip = _resolve_identity(request)
    owner = _is_owner_for(request)

    if model_id != "gigachat" and not owner:
        ok_paid, reason_paid = _polza_allowed(user_key, owner)
        if not ok_paid:
            return web.json_response({"ok": False, "error": reason_paid}, status=403)

    ok, reason = check_quota(user_key, model_id, owner)
    if not ok:
        return web.json_response({"ok": False, "error": reason}, status=403)
    try:
        cfg = MODELS[model_id]
        build_id = uuid.uuid4().hex[:12]
        folder = os.path.join(SANDBOX_DIR, user_key, build_id)
        os.makedirs(folder, exist_ok=True)
        result = await _ai_build(cfg["channel"], folder, description, owner=owner, user_key=user_key)
        _record_usage(user_key, model_id, success=True)
        actualize_referral(user_key)
        base = f"{PUBLIC_BASE_URL}/download/{user_key}/{build_id}" if PUBLIC_BASE_URL else ""
        result["build_id"] = build_id
        result["downloads"] = {
            "files": f"{base}",
            "zip": f"{base}/zip",
        }
        result["url"] = base
        return web.json_response(result)
    except PermissionError as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(exc)}, status=403)
    except Exception as exc:  # noqa: BLE001
        _record_usage(user_key, model_id, success=False)
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


async def api_limits(request):
    user_key, _fp, _ip = _resolve_identity(request)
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
        "apk_url": RELEASE_APK_URL,
    })


async def api_redeem_referral(request):
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    ref_key = (body.get("ref_key") or "").strip().replace("pulsealt://referral/", "")
    ref_key = re.sub(r"[^A-Za-z0-9_-]", "", ref_key)
    if not ref_key:
        return web.json_response({"ok": False, "error": "Нет реферальной ссылки"}, status=400)
    user_key, device_fp, ip_hash = _resolve_identity(request)
    ip = _client_ip(request)
    ip_subnet = _ip_subnet(ip)
    if _is_owner_for(request):
        return web.json_response({"ok": False, "error": "Владельцу не нужно активировать рефералки"}, status=400)

    conn = _db_conn()
    with _DB_LOCK:
        # 1) Самореферал: device_fp или подсеть IP приглашённого не совпадают с пригласившим.
        inviter_row = conn.execute(
            "SELECT owner_user FROM referrals WHERE ref_key=?", (ref_key,)
        ).fetchone()
        if not inviter_row:
            conn.close()
            return web.json_response({"ok": False, "error": "Реферальная ссылка не найдена"}, status=400)
        inviter_key = inviter_row["owner_user"]

        if inviter_key == user_key:
            conn.close()
            return web.json_response({"ok": False, "error": "Нельзя активировать собственную реферальную ссылку"}, status=400)

        # 2) Совпадение устройства приглашённого с устройством пригласившего.
        inviter_devices = conn.execute(
            "SELECT device_fp, ip_subnet FROM devices WHERE user_key=?", (inviter_key,)
        ).fetchall()
        inviter_fps = {d["device_fp"] for d in inviter_devices if d["device_fp"]}
        if device_fp and device_fp in inviter_fps:
            conn.execute(
                "INSERT OR IGNORE INTO referral_activations(ref_key,invitee_key,inviter_key,device_fp,ip_subnet,state,rejected_reason) "
                "VALUES(?,?,?,?,?,?,?)",
                (ref_key, user_key, inviter_key, device_fp, ip_subnet, "rejected", "Совпадение устройства"),
            )
            conn.commit()
            conn.close()
            return web.json_response({"ok": False, "error": "Рефералки с одного устройства запрещены"}, status=400)

        # 3) Совпадение подсети IP: подсеть приглашённого не совпадает с подсетью
        #    устройства пригласившего (защита от накрутки через одну сеть).
        inviter_nets = {d["ip_subnet"] for d in inviter_devices if d["ip_subnet"]}
        if ip_subnet and ip_subnet in inviter_nets:
            conn.execute(
                "INSERT OR IGNORE INTO referral_activations(ref_key,invitee_key,inviter_key,device_fp,ip_subnet,state,rejected_reason) "
                "VALUES(?,?,?,?,?,?,?)",
                (ref_key, user_key, inviter_key, device_fp, ip_subnet, "rejected", "Совпадение подсети пригласившего"),
            )
            conn.commit()
            conn.close()
            return web.json_response({"ok": False, "error": "Рефералка отклонена (совпадение сети). Накрутка запрещена"}, status=400)
        # Также отклоняем, если приглашённый уже активировал рефералку с этой подсети ранее.
        same_net = conn.execute(
            "SELECT 1 FROM referral_activations WHERE ref_key=? AND ip_subnet=?",
            (ref_key, ip_subnet),
        ).fetchone()
        if same_net:
            conn.execute(
                "INSERT OR IGNORE INTO referral_activations(ref_key,invitee_key,inviter_key,device_fp,ip_subnet,state,rejected_reason) "
                "VALUES(?,?,?,?,?,?,?)",
                (ref_key, user_key, inviter_key, device_fp, ip_subnet, "rejected", "Совпадение подсети"),
            )
            conn.commit()
            conn.close()
            return web.json_response({"ok": False, "error": "Рефералка отклонена (совпадение сети). Накрутка запрещена"}, status=400)

        # 4) Лимит «максимум 2 новых аккаунта с одного IP в сутки».
        today = date.today().isoformat()
        ip_count = conn.execute(
            "SELECT COUNT(*) AS c FROM ip_usage WHERE day=? AND ip_hash=?", (today, ip_hash)
        ).fetchone()["c"]
        if ip_count >= MAX_ACCOUNTS_PER_IP_DAY:
            conn.close()
            return web.json_response({"ok": False, "error": "Достигнут лимит новых аккаунтов с этого IP на сегодня"}, status=400)
        conn.execute(
            "INSERT OR IGNORE INTO ip_usage(day,ip_hash,user_key) VALUES(?,?,?)",
            (today, ip_hash, user_key),
        )

        # 5) Повторная активация.
        done = conn.execute(
            "SELECT 1 FROM redeemed_refs WHERE ref_key=? AND user_key=?", (ref_key, user_key)
        ).fetchone()
        if done:
            conn.close()
            return web.json_response({"ok": True, "note": "Рефералка уже активирована"})

        # 6) Начисляем бонус приглашённому сразу, пригласившему — отложенно (actualize_referral).
        conn.execute("UPDATE users SET bonus_requests=bonus_requests+? WHERE user_key=?", (REFERRAL_NEW, user_key))
        conn.execute("INSERT OR IGNORE INTO redeemed_refs(ref_key,user_key) VALUES(?,?)", (ref_key, user_key))
        conn.execute(
            "INSERT OR IGNORE INTO referral_activations(ref_key,invitee_key,inviter_key,device_fp,ip_subnet,state) "
            "VALUES(?,?,?,?,?,'pending')",
            (ref_key, user_key, inviter_key, device_fp, ip_subnet),
        )
        # Регистрируем устройство приглашённого и новую подсеть.
        if device_fp:
            conn.execute(
                "INSERT OR IGNORE INTO devices(device_fp,user_key,ip_hash,ip_subnet,first_seen) VALUES(?,?,?,?,?)",
                (device_fp, user_key, ip_hash, ip_subnet, datetime.now().isoformat()),
            )
        conn.commit()
    conn.close()

    return web.json_response({
        "ok": True, "note": f"+{REFERRAL_NEW} бонусных запросов. Бонус пригласившему активируется после 2 реальных запросов.",
        "bonus_requests": _usage(user_key)["bonus_requests"],
    })


async def api_pay(request):
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    pkg_id = (body.get("package") or "").strip()
    pkg = PACKAGE_MAP.get(pkg_id)
    if not pkg:
        return web.json_response({"ok": False, "error": "Неизвестный пакет"}, status=400)
    if not YOOKASSA_SHOP_ID or not YOOKASSA_SECRET_KEY:
        return web.json_response({"ok": False, "error": "Оплата пока не настроена"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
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
    """Проверка статуса платежа по ЮKassa + защита от дублей processed_payments.

    Кредиты/подписка выдаются ТОЛЬКО по статусу succeeded, подтверждённому
    контрольным запросом к api.yookassa.ru/v3/payments/{payment_id}.
    """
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
        # Защита от повторной обработки уже подтверждённого платежа.
        processed = conn.execute(
            "SELECT 1 FROM processed_payments WHERE payment_id=?", (payment_id,)
        ).fetchone()

        row = conn.execute("SELECT * FROM payments WHERE payment_id=?", (payment_id,)).fetchone()
        if row and status == "succeeded" and not processed:
            pkg = PACKAGE_MAP.get(row["package"])
            if pkg:
                _grant_package(row["user_key"], pkg)
                conn.execute("UPDATE payments SET status='succeeded' WHERE payment_id=?", (payment_id,))
                conn.execute(
                    "INSERT OR IGNORE INTO processed_payments(payment_id,user_key,package,amount,applied_at) "
                    "VALUES(?,?,?,?,?)",
                    (payment_id, row["user_key"], row["package"], row["amount"], datetime.now().isoformat()),
                )
                conn.commit()
        conn.close()
        return web.json_response({"ok": True, "status": status, "already_processed": bool(processed)})
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(exc)}, status=502)


async def api_set_owner_key(request):
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    if _owner_banned_ip(request):
        return web.json_response({"ok": False, "error": "IP временно заблокирован (много неверных попыток)"}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    key = (body.get("key") or "").strip()
    if not OWNER_KEY or not key:
        failed = _record_owner_failure(request)
        return web.json_response({"ok": False, "error": "Неверный мастер-ключ"}, status=403)
    if not hmac.compare_digest(key, OWNER_KEY):
        failed = _record_owner_failure(request)
        if failed >= OWNER_KEY_MAX_ATTEMPTS:
            return web.json_response({"ok": False, "error": "IP заблокирован на 15 минут"}, status=403)
        return web.json_response({"ok": False, "error": "Неверный мастер-ключ"}, status=403)
    _clear_owner_failures(request)
    _set_owner_flag(True)
    return web.json_response({"ok": True, "owner": True})


def _grant_package(user_key, pkg):
    conn = _db_conn()
    with _DB_LOCK:
        _ensure_user(conn, user_key)
        if pkg.get("days"):
            until = (date.today() + timedelta(days=pkg["days"])).isoformat()
            conn.execute("UPDATE users SET unlimited_until=? WHERE user_key=?", (until, user_key))
        elif pkg.get("quota"):
            conn.execute("UPDATE users SET paid_credits=paid_credits+? WHERE user_key=?", (pkg["quota"], user_key))
        conn.commit()
        conn.close()


# ---------------------------------------------------------------------------
# Чат и Друзья
# ---------------------------------------------------------------------------
_typing_state = {}  # user_key -> (chat_key, timestamp)
_TYPING_TTL_SEC = 4.0


def _typing_set(user_key, chat_key):
    if not user_key or user_key == "guest":
        return
    _typing_state[user_key] = (chat_key, time.time())


def _typing_clear(user_key):
    _typing_state.pop(user_key, None)


def _typing_active(user_key, chat_key):
    entry = _typing_state.get(user_key)
    if not entry:
        return False
    ck, ts = entry
    if time.time() - ts > _TYPING_TTL_SEC:
        _typing_state.pop(user_key, None)
        return False
    return ck == (chat_key or "")


# Строгий таймаут онлайн-статуса: пользователь «в сети» ТОЛЬКО если держит
# открытый WebSocket ИЛИ прислал POST /api/users/heartbeat не более 25 секунд назад.
ONLINE_WINDOW_SEC = 25
_PRESENCE_TOUCH = {}
_SESSION_CACHE = {}
_GEO_CACHE = {}


def _plural_ru(n, one, few, many):
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not (12 <= n % 100 <= 14):
        return few
    return many


def _is_online(last_seen_at, stealth):
    try:
        if int(stealth or 0):
            return False
        if float(last_seen_at or 0) <= 0:
            return False
        return (time.time() - float(last_seen_at)) <= ONLINE_WINDOW_SEC
    except Exception:
        return False


def _gender_was(gender):
    """«была» / «был» по полу (female -> была, male -> был, иначе «был(а)»)."""
    g = str(gender or "").strip().lower()
    if g in ("female", "ж", "f", "girl", "девушка"):
        return "была"
    if g in ("male", "м", "m", "boy", "парень"):
        return "был"
    return "был(а)"


def _short_offline_label(ts, gender=""):
    """Короткая естественная подпись офлайн-статуса без слова «в сети».

      * < 1 мин  -> «была только что» / «был только что»
      * < 60 мин -> «была 5 мин назад» / «был 5 мин назад»
      * < 24 ч   -> «была 2 ч назад» / «был 2 ч назад»
      * < 48 ч   -> «была вчера в HH:mm»
      * иначе    -> «была давно» / «был давно»
    """
    was = _gender_was(gender)
    try:
        ts = float(ts or 0)
    except Exception:
        ts = 0.0
    if ts <= 0:
        return f"{was} давно"
    diff = max(0.0, time.time() - ts)
    if diff < 60:
        return f"{was} только что"
    if diff < 3600:
        minutes = max(1, int(diff // 60))
        return f"{was} {minutes} мин назад"
    if diff < 24 * 3600:
        hours = max(1, int(diff // 3600))
        return f"{was} {hours} ч назад"
    try:
        dt = datetime.fromtimestamp(ts)
        if diff < 48 * 3600:
            return f"{was} вчера в " + dt.strftime("%H:%M")
    except Exception:
        pass
    return f"{was} давно"


def _online_label_for(last_seen_ts, stealth=False, gender=""):
    """Возвращает (is_online, online_label, ts) по last_seen_ts.

    is_online = (now - last_seen_ts <= 25 секунд, ONLINE_WINDOW_SEC).
    Иначе — короткая подпись: «только что», «5 мин назад», «2 ч назад»,
    «вчера в HH:mm» (с учётом пола gender, иначе «был(а)»).
    """
    try:
        ts = float(last_seen_ts or 0)
    except Exception:
        ts = 0.0
    now = time.time()
    if ts <= 0:
        return False, _short_offline_label(0, gender), ts
    diff = max(0.0, now - ts)
    hidden = bool(int(stealth or 0))
    if diff <= ONLINE_WINDOW_SEC and not hidden:
        return True, "в сети", ts
    if hidden:
        return False, _short_offline_label(ts, gender), ts
    return False, _short_offline_label(ts, gender), ts


def _touch_presence(user_key, ts=None, force=False):
    """Обновляет last_seen_ts пользователя (с троттлингом 10 сек)."""
    if not user_key or user_key == "guest":
        return
    now = time.time()
    if ts is None:
        ts = now
        if not force and (now - _PRESENCE_TOUCH.get(user_key, 0.0)) < 10.0:
            return
    _PRESENCE_TOUCH[user_key] = now
    try:
        conn = _db_conn()
        try:
            cur = conn.execute(
                "UPDATE chat_profiles SET last_seen_ts=? WHERE user_key=?",
                (float(ts), user_key),
            )
            if cur.rowcount == 0:
                try:
                    _ensure_profile(conn, user_key)
                    conn.execute(
                        "UPDATE chat_profiles SET last_seen_ts=? WHERE user_key=?",
                        (float(ts), user_key),
                    )
                except Exception:  # noqa: BLE001
                    pass
            conn.commit()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass


def _presence_touch_from_request(request):
    """Обновляет last_seen_ts только при явном foreground-пинге приложения.

    Фоновый опрос уведомлений (личные диалоги, поддержка и т.п.) не должен
    держать пользователя вечно «в сети».
    """
    try:
        if request.path not in ("/api/presence/ping", "/api/chat/ping"):
            return
        token = _session_token_from_request(request)
        uk = _session_user_key(token) if token else ""
        if not uk:
            uk = _user_key(request)
        _touch_presence(uk)
    except Exception:  # noqa: BLE001
        pass


def _session_token_from_request(request):
    token = (request.headers.get("X-Session-Token") or "").strip()
    if not token:
        auth = (request.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
    return token


def _session_user_key(token, touch=False):
    """Возвращает user_key по действующему session_token (или '')."""
    if not token or len(token) > 256:
        return ""
    th = _session_token_hash(token)
    now = time.time()
    cached = _SESSION_CACHE.get(th)
    if cached and (now - cached[1] < 30) and not touch:
        return cached[0]
    try:
        conn = _db_conn()
        try:
            row = conn.execute(
                "SELECT user_key, expires, revoked FROM auth_sessions WHERE token=?", (th,)
            ).fetchone()
            if not row or int(row["revoked"] or 0):
                _SESSION_CACHE[th] = ("", now)
                return ""
            exp = row["expires"] or ""
            if exp:
                try:
                    if datetime.fromisoformat(exp) < datetime.now():
                        _SESSION_CACHE[th] = ("", now)
                        return ""
                except Exception:  # noqa: BLE001
                    pass
            if touch:
                try:
                    conn.execute("UPDATE auth_sessions SET last_active=? WHERE token=?", (now, th))
                    conn.commit()
                except sqlite3.Error:
                    pass
            uk = row["user_key"] or ""
            _SESSION_CACHE[th] = (uk, now)
            return uk
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return ""


def _geo_city_for_ip(ip):
    """Город по IP (best-effort, кэш в памяти; не критично при сбое)."""
    ip = (ip or "").strip()
    if not ip:
        return ""
    try:
        addr = ipaddress.ip_address(ip)
        if addr.is_private or addr.is_loopback or addr.is_link_local:
            return "Локальная сеть"
    except Exception:  # noqa: BLE001
        return ""
    if ip in _GEO_CACHE:
        return _GEO_CACHE[ip]
    city = ""
    try:
        req = urllib.request.Request(
            f"http://ip-api.com/json/{quote(ip)}?fields=city,country&lang=ru",
            headers={"User-Agent": "AltSvyaz/1.0"},
        )
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            data = json.loads(resp.read().decode("utf-8", "ignore"))
        city = (data.get("city") or "").strip()
        country = (data.get("country") or "").strip()
        if city and country:
            city = f"{city}, {country}"
        elif not city:
            city = country
    except Exception:  # noqa: BLE001
        city = ""
    _GEO_CACHE[ip] = city
    return city


def _offline_label_for(ts):
    """Точный статус офлайн: «был(а) в сети в HH:mm» (локальное время сервера)."""
    try:
        ts = float(ts or 0)
    except Exception:  # noqa: BLE001
        return "был(а) недавно"
    if ts <= 0:
        return "был(а) недавно"
    diff = max(0.0, time.time() - ts)
    try:
        dt = datetime.fromtimestamp(ts)
    except Exception:  # noqa: BLE001
        return "был(а) недавно"
    if diff < 24 * 3600:
        return "был(а) в сети в " + dt.strftime("%H:%M")
    if diff < 48 * 3600:
        return "был(а) вчера в " + dt.strftime("%H:%M")
    return "был(а) " + dt.strftime("%d.%m в %H:%M")


def _status_for(conn, user_key, chat_key, requester_user_key=None):
    """Возвращает {is_online, online_label, last_seen_ts, last_seen_at, is_typing, battery_pct}.

    Онлайн определяется явным флагом is_online (heartbeat каждые 15 сек, пока приложение
    на экране) + свежестью last_seen_ts. При сворачивании/разрыве соединения флаг
    сбрасывается мгновенно, а last_seen_ts хранит точное время ухода.
    """
    empty = {
        "is_online": False, "online_label": "был(а) давно", "last_seen_at": 0,
        "last_seen_ts": 0.0, "is_typing": False, "battery_pct": -1, "gender": "",
    }
    try:
        row = conn.execute(
            "SELECT * FROM chat_profiles WHERE user_key=?",
            (user_key,),
        ).fetchone()
    except Exception:
        return empty
    if row is None:
        return empty
    keys = row.keys()
    last_seen = int(row["last_seen_at"] or 0) if "last_seen_at" in keys else 0
    try:
        last_seen_ts = float(row["last_seen_ts"] or 0) if "last_seen_ts" in keys else 0.0
    except Exception:
        last_seen_ts = 0.0
    effective_ts = last_seen_ts if last_seen_ts > 0 else float(last_seen or 0)
    battery = int(row["battery_pct"] or -1) if "battery_pct" in keys else -1
    stealth = int(row["stealth_mode"] or 0) if "stealth_mode" in keys else 0
    # «Режим невидимки» (АльтСвязь PRO): статус и время захода скрыты от других,
    # но только пока подписка/права создателя активны.
    if stealth and requester_user_key != user_key:
        try:
            if not _privacy_pro_active(conn, user_key):
                stealth = 0
        except Exception:  # noqa: BLE001
            pass
    flag_online = bool(int(row["is_online"] or 0)) if "is_online" in keys else False
    has_ws = bool(_WS_CLIENTS.get(user_key))
    # Если last_seen_ts пустой: для онлайн-пользователя подставляем текущее время,
    # для остальных — дату создания профиля (created_at / created), чтобы клиент
    # не показывал ложное «был(а) давно».
    if effective_ts <= 0:
        if flag_online or has_ws:
            effective_ts = time.time()
        else:
            created_fallback = 0.0
            if "created_at" in keys:
                try:
                    created_fallback = float(row["created_at"] or 0)
                    if created_fallback > 1e11:
                        created_fallback /= 1000.0
                except (TypeError, ValueError):
                    created_fallback = 0.0
            if created_fallback <= 0 and "created" in keys and row["created"]:
                try:
                    created_fallback = datetime.fromisoformat(str(row["created"])).timestamp()
                except Exception:  # noqa: BLE001
                    created_fallback = 0.0
            if created_fallback > 0:
                effective_ts = created_fallback
    # Пол собеседника для короткой подписи («была 5 мин назад» / «был 5 мин назад» / «был(а)»).
    gender = ""
    try:
        grow = conn.execute(
            "SELECT gender FROM dating_profiles WHERE user_key=? LIMIT 1", (user_key,)
        ).fetchone()
        if grow and grow["gender"]:
            gender = str(grow["gender"]).strip()
    except Exception:  # noqa: BLE001
        gender = ""
    # Строгий онлайн: открытый WebSocket ИЛИ heartbeat/POST не старше 25 секунд.
    fresh = effective_ts > 0 and (time.time() - effective_ts) <= ONLINE_WINDOW_SEC
    hidden_stealth = bool(stealth) and requester_user_key != user_key
    if hidden_stealth:
        # Невидимка: не раскрываем ни «в сети», ни время последнего захода.
        online, label, ts_out = False, "не в сети", 0.0
    elif has_ws or (flag_online and fresh):
        online, label, ts_out = True, "в сети", effective_ts
    else:
        online, label, ts_out = False, _short_offline_label(effective_ts, gender), effective_ts
    is_typing = False
    if chat_key and not hidden_stealth:
        is_typing = _typing_active(user_key, chat_key)
    return {
        "is_online": online,
        "online_label": label,
        "last_seen_at": 0 if hidden_stealth else last_seen,
        "last_seen_ts": ts_out,
        "is_typing": is_typing,
        "battery_pct": battery if (not hidden_stealth and requester_user_key != user_key) else -1,
        "gender": gender,
    }


def _mark_online_state(user_key, online, ts=None):
    """Явно выставляет флаг присутствия is_online и точное время last_seen_ts."""
    if not user_key or user_key == "guest":
        return
    now = float(ts) if ts is not None else time.time()
    try:
        conn = _db_conn()
        try:
            _ensure_profile(conn, user_key)
            conn.execute(
                "UPDATE chat_profiles SET is_online=?, last_seen_ts=?, last_seen_at=? WHERE user_key=?",
                (1 if online else 0, now, int(now), user_key),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass
    _PRESENCE_TOUCH[user_key] = now if online else 0.0


def _norm_friend_code(code: str) -> str:
    c = (code or "").strip().upper()
    m = re.match(r"^PA-?([A-Z0-9]{4})$", c)
    return ("PA-" + m.group(1)) if m else ""


def _find_profile_row(conn, ref: str):
    """Ищет профиль по @username, user_key, коду PA-XXXX или старому алиасу устройства.

    Возвращает строку chat_profiles (реальный @username и все поля) либо None.
    """
    ref = (ref or "").strip()
    if not ref:
        return None
    try:
        uname = ref.lstrip("@").strip().lower()
        if uname:
            row = conn.execute(
                "SELECT * FROM chat_profiles WHERE LOWER(username)=? LIMIT 1", (uname,)
            ).fetchone()
            if row is not None:
                return row
        row = conn.execute(
            "SELECT * FROM chat_profiles WHERE user_key=? LIMIT 1", (ref,)
        ).fetchone()
        if row is not None:
            return row
        code = _norm_friend_code(ref)
        if code:
            row = conn.execute(
                "SELECT * FROM chat_profiles WHERE friend_code=? LIMIT 1", (code,)
            ).fetchone()
            if row is not None:
                return row
        try:
            alias = conn.execute(
                "SELECT user_key FROM device_aliases WHERE alias=? LIMIT 1", (ref,)
            ).fetchone()
            if alias and alias["user_key"]:
                row = conn.execute(
                    "SELECT * FROM chat_profiles WHERE user_key=? LIMIT 1",
                    (alias["user_key"],),
                ).fetchone()
                if row is not None:
                    return row
        except sqlite3.Error:
            pass
    except sqlite3.Error:
        return None
    return None



def _public_key_for(conn, user_key):
    """Возвращает опубликованный публичный ключ E2EE устройства пользователя (или '')."""
    try:
        row = conn.execute("SELECT public_key FROM users WHERE user_key=?", (user_key,)).fetchone()
    except Exception:  # noqa: BLE001
        return ""
    if not row or not row["public_key"]:
        return ""
    return str(row["public_key"]).strip()


def _encrypted_key_backup_for(conn, user_key):
    """Зашифрованный мастер-ключом из пароля бэкап приватного ключа E2EE (или '')."""
    try:
        row = conn.execute(
            "SELECT encrypted_key_backup FROM users WHERE user_key=?", (user_key,)
        ).fetchone()
    except Exception:  # noqa: BLE001
        return ""
    if not row or not row["encrypted_key_backup"]:
        return ""
    return str(row["encrypted_key_backup"]).strip()


def _save_encrypted_key_backup(conn, user_key, value):
    """Сохраняет бэкап приватного ключа E2EE (PBKDF2-SHA256 -> AES-256-GCM) в users."""
    val = (value or "").strip()
    if not val or len(val) > 4096 or user_key in ("", "guest"):
        return False
    try:
        conn.execute(
            "INSERT OR IGNORE INTO users(user_key, created) VALUES(?,?)",
            (user_key, datetime.now().isoformat()),
        )
        conn.execute(
            "UPDATE users SET encrypted_key_backup=? WHERE user_key=?", (val, user_key)
        )
        conn.commit()
        return True
    except Exception:  # noqa: BLE001
        return False


def _public_keys_map(conn, user_keys):
    """Пакетно подтягивает public_key из таблицы users: {user_key: public_key}."""
    keys = [k for k in dict.fromkeys(user_keys) if k]
    if not keys:
        return {}
    out = {}
    try:
        placeholders = ",".join("?" for _ in keys)
        rows = conn.execute(
            f"SELECT user_key, public_key FROM users WHERE user_key IN ({placeholders})",
            tuple(keys),
        ).fetchall()
        for r in rows:
            pk = (r["public_key"] or "").strip()
            if pk:
                out[r["user_key"]] = pk
    except Exception:  # noqa: BLE001
        pass
    return out


def _avatar_b64_for(conn, user_key):
    """Возвращает base64-строку JPEG аватара профиля (или пустую).

    Основной источник — таблица user_avatars; для совместимости читаем также
    chat_profiles.avatar_b64 и users.avatar_b64.
    """
    raw = None
    for sql in (
        "SELECT avatar_b64 FROM user_avatars WHERE user_key=?",
        "SELECT avatar_b64 FROM chat_profiles WHERE user_key=?",
        "SELECT avatar_b64 FROM users WHERE user_key=?",
    ):
        try:
            row = conn.execute(sql, (user_key,)).fetchone()
        except Exception:  # noqa: BLE001
            continue
        if row and row["avatar_b64"]:
            raw = row["avatar_b64"]
            break
    if not raw:
        return ""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="ignore")
    raw = str(raw).strip()
    if raw.startswith("data:") and "," in raw:
        raw = raw.partition(",")[2].strip()
    try:
        base64.b64decode(raw, validate=True)
        return raw
    except Exception:
        try:
            return base64.b64encode(raw.encode("utf-8")).decode("ascii")
        except Exception:
            return ""


def _store_user_avatar(conn, user_key, raw):
    """Сохраняет аватар (сырые байты JPEG) в chat_profiles, user_avatars и users."""
    if raw is None:
        return
    try:
        conn.execute("UPDATE chat_profiles SET avatar_b64=? WHERE user_key=?", (raw, user_key))
    except sqlite3.Error:
        pass
    try:
        b64 = base64.b64encode(raw).decode("ascii")
    except Exception:  # noqa: BLE001
        b64 = ""
    if not b64:
        return
    try:
        conn.execute(
            "INSERT INTO user_avatars(user_key, avatar_b64, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(user_key) DO UPDATE SET avatar_b64=excluded.avatar_b64, "
            "updated_at=excluded.updated_at",
            (user_key, b64, int(time.time())),
        )
    except sqlite3.Error:
        pass
    try:
        conn.execute("UPDATE users SET avatar_b64=? WHERE user_key=?", (b64, user_key))
    except sqlite3.Error:
        pass


def _story_visible_to(conn, viewer_key, author_key):
    """Приватная история видна автору и тем, у кого с ним есть диалог/контакт."""
    if not viewer_key or viewer_key == "guest":
        return False
    if viewer_key == author_key:
        return True
    try:
        if _has_messages_for(conn, viewer_key, author_key):
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        row = conn.execute(
            "SELECT 1 FROM chat_friends WHERE (user_key=? AND friend_key=?) "
            "OR (user_key=? AND friend_key=?) LIMIT 1",
            (viewer_key, author_key, author_key, viewer_key),
        ).fetchone()
        return bool(row)
    except sqlite3.Error:
        return False


def _has_messages_for(conn, user_key, other_key):
    """Есть ли хотя бы одно личное сообщение между user_key и other_key."""
    try:
        row = conn.execute(
            "SELECT 1 FROM community_messages WHERE "
            "(user_key=? AND to_key=?) OR (user_key=? AND to_key=?) LIMIT 1",
            (user_key, other_key, other_key, user_key),
        ).fetchone()
        return row is not None
    except Exception:
        return False


def _is_contact_for(conn, user_key, other_key) -> bool:
    """Знакомый ли собеседник: есть переписка или контакт в chat_friends."""
    a = (user_key or "").strip()
    b = (other_key or "").strip()
    if not a or not b or a == "guest" or b == "guest":
        return False
    if a == b:
        return True
    try:
        if _has_messages_for(conn, a, b):
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        row = conn.execute(
            "SELECT 1 FROM chat_friends WHERE (user_key=? AND friend_key=?) "
            "OR (user_key=? AND friend_key=?) LIMIT 1",
            (a, b, b, a),
        ).fetchone()
        return row is not None
    except sqlite3.Error:
        return False


def _privacy_flag(conn, user_key, column: str) -> bool:
    """Читает булев флаг приватности из chat_profiles (0 при отсутствии колонки)."""
    if column not in ("stealth_mode", "hide_photo_from_strangers", "deny_strangers_calls"):
        return False
    try:
        row = conn.execute(
            f"SELECT {column} FROM chat_profiles WHERE user_key=?", (user_key,)
        ).fetchone()
        return bool(row and int(row[column] or 0))
    except Exception:  # noqa: BLE001
        return False


def _avatar_b64_for_viewer(conn, target_key, viewer_key):
    """Аватар для конкретного зрителя: PRO-флаг скрывает фото от посторонних."""
    try:
        if (viewer_key or "") != (target_key or "") and _privacy_flag(
            conn, target_key, "hide_photo_from_strangers"
        ):
            if not _is_contact_for(conn, viewer_key, target_key):
                return ""
    except Exception:  # noqa: BLE001
        pass
    return _avatar_b64_for(conn, target_key)

def _is_creator_user_key(conn, user_key):
    """Создатель ли пользователь (строго по @rids_2026 / is_creator=1)."""
    if not user_key:
        return False
    try:
        row = conn.execute(
            "SELECT username, display_name, nickname, is_creator FROM chat_profiles WHERE user_key=?",
            (user_key,),
        ).fetchone()
        return _is_creator_profile_row(row)
    except Exception:  # noqa: BLE001
        return False


def _new_recovery_code() -> str:
    """Резервный код вида ALT-XXXX-XXXX (без похожих символов)."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    def _chunk() -> str:
        return "".join(random.choice(alphabet) for _ in range(4))
    return f"ALT-{_chunk()}-{_chunk()}"


def _ensure_recovery_code(conn, user_key) -> str:
    """Возвращает сохранённый резервный код пользователя, создавая его при отсутствии."""
    try:
        row = conn.execute(
            "SELECT recovery_code FROM chat_profiles WHERE user_key=?", (user_key,)
        ).fetchone()
        code = ((row["recovery_code"] if row else "") or "").strip()
        if code:
            return code
        for _ in range(12):
            candidate = _new_recovery_code()
            exists = conn.execute(
                "SELECT 1 FROM chat_profiles WHERE recovery_code=? LIMIT 1", (candidate,)
            ).fetchone()
            if exists:
                continue
            conn.execute(
                "UPDATE chat_profiles SET recovery_code=? WHERE user_key=?",
                (candidate, user_key),
            )
            conn.commit()
            return candidate
    except sqlite3.Error:
        pass
    return ""


def _dm_privacy_for(conn, user_key: str) -> str:
    """Настройка «Кто может писать мне»: all | contacts | nobody."""
    try:
        row = conn.execute(
            "SELECT dm_privacy FROM chat_profiles WHERE user_key=?", (user_key,)
        ).fetchone()
        val = ((row["dm_privacy"] if row else "") or "all").strip().lower()
        return val if val in ("all", "contacts", "nobody") else "all"
    except sqlite3.Error:
        return "all"


def _notify_new_logins_for(conn, user_key: str) -> bool:
    try:
        row = conn.execute(
            "SELECT notify_new_logins FROM chat_profiles WHERE user_key=?", (user_key,)
        ).fetchone()
        if row is None:
            return True
        return bool(int(row["notify_new_logins"] if row["notify_new_logins"] is not None else 1))
    except sqlite3.Error:
        return True


def _device_label_from_request(request) -> tuple:
    """(device, os, ip, city) для оповещения о новом входе."""
    device = (request.headers.get("X-Device-Model") or "").strip()[:120]
    os_name = (request.headers.get("X-Device-OS") or "").strip()[:80]
    ua = (request.headers.get("User-Agent") or "").strip()
    if not device and "Windows" in ua:
        device = "Компьютер"
    if not os_name and "Windows" in ua:
        os_name = "Windows"
    if not os_name and "Android" in ua:
        os_name = "Android"
    if not os_name and "iPhone" in ua:
        os_name = "iOS"
    if not device and "Android" in ua:
        device = "Android-устройство"
    if not device and "iPhone" in ua:
        device = "iPhone"
    if not device:
        device = "Неизвестное устройство"
    ip = _client_ip(request)
    city = (request.headers.get("X-City") or "").strip()[:120] or _geo_city_for_ip(ip)
    return device or "Устройство", os_name or "—", ip, city


def _is_new_login_device(conn, user_key: str, request) -> bool:
    """Новое ли устройство для пользователя (по X-Device-Key / X-Device-FP / User-Agent)."""
    try:
        keys = [
            (request.headers.get("X-Device-Key") or "").strip(),
            (request.headers.get("X-Device-FP") or "").strip(),
            (request.headers.get("X-Device-Id") or "").strip(),
        ]
        for k in keys:
            if not k:
                continue
            row = conn.execute(
                "SELECT 1 FROM auth_sessions WHERE user_key=? AND revoked=0 AND device_fp=? LIMIT 1",
                (user_key, k),
            ).fetchone()
            if row:
                return False
            row = conn.execute(
                "SELECT 1 FROM devices WHERE user_key=? AND device_fp=? LIMIT 1",
                (user_key, k),
            ).fetchone()
            if row:
                return False
            return True
        ua = (request.headers.get("User-Agent") or "").strip()[:200]
        if ua:
            row = conn.execute(
                "SELECT 1 FROM auth_sessions WHERE user_key=? AND revoked=0 AND device_os=? LIMIT 1",
                (user_key, ua[:80]),
            ).fetchone()
            if not row:
                row = conn.execute(
                    "SELECT 1 FROM login_alerts WHERE user_key=? AND os=? LIMIT 1",
                    (user_key, _device_label_from_request(request)[1]),
                ).fetchone()
            if row:
                return False
            return True
    except sqlite3.Error:
        return False
    return False


def _record_login_alert_if_needed(conn, user_key: str, request) -> bool:
    """Записывает оповещение о входе с нового устройства, если оно включено."""
    try:
        if not user_key or user_key == "guest":
            return False
        if not _notify_new_logins_for(conn, user_key):
            return False
        # На первое устройство пользователя (нет ни одной сессии/устройства) не алертим.
        has_any = conn.execute(
            "SELECT 1 FROM auth_sessions WHERE user_key=? LIMIT 1", (user_key,)
        ).fetchone()
        if not has_any:
            return False
        if not _is_new_login_device(conn, user_key, request):
            return False
        device, os_name, ip, city = _device_label_from_request(request)
        conn.execute(
            "INSERT INTO login_alerts(user_key,device,os,ip,city,created_at,is_read) "
            "VALUES(?,?,?,?,?,?,0)",
            (user_key, device, os_name, ip[:80], city[:120], time.time()),
        )
        conn.commit()
        return True
    except sqlite3.Error:
        return False


def _is_autogenerated_account(nick: str, username: str) -> bool:
    """Пустой автосгенерированный аккаунт вида "Пользователь-XXXX" без @username."""
    n = (nick or "").strip()
    return n.startswith("Пользователь-") and not (username or "").strip()


def _should_hide_account(nick: str, username: str, has_conv: bool, query: str, code: str = "") -> bool:
    """Скрывает пустые авто-аккаунты, если с ними нет переписки и не введён точный тег."""
    if not _is_autogenerated_account(nick, username):
        return False
    if has_conv:
        return False
    q = (query or "").strip().lower().lstrip("@")
    if not q:
        return True
    return not (q == (code or "").lower() or q == (username or "").lower() or q == (nick or "").strip().lower())


def _norm_search(q: str) -> str:
    """Нормализует строку поиска людей: без учёта регистра, без ведущего '@'."""
    s = (q or "").strip()
    if s.startswith("@"):
        s = s[1:].lstrip()
    return s.lower()


# Ограничение размера вложения в base64: видео-кружочки (до 30 сек) крупнее
# фото/голосовых, поэтому для attachment_type='video_note' действует отдельный лимит.
MAX_ATTACHMENT_B64 = 180000
MAX_VIDEO_NOTE_B64 = 4000000


def _send_msg(user_key, to_key, text, attachment_b64=None, attachment_type=None, duration_ms=0, ttl_sec=0):
    # Храним текст в зашифрованном виде (AES-256-GCM); XSS-экранирование выполняется
    # ровно один раз при отдаче сообщений наружу (в геттерах).
    # Личные сообщения E2EE (e2ee:v1:/e2ee:v2:) уже зашифрованы на устройстве — храним их
    # как есть (только шифротекст), без серверного шифрования и без обрезки.
    text = (text or "").strip()
    if text.startswith(("e2ee:v1:", "e2ee:v2:")):
        text = text[:20000]
    else:
        text = text[:3000]
    attachment_type = (attachment_type or "text").strip().lower()
    if attachment_type not in ("text", "image", "audio", "video_note"):
        attachment_type = "text"
    att_limit = MAX_VIDEO_NOTE_B64 if attachment_type == "video_note" else MAX_ATTACHMENT_B64
    attachment_b64 = (attachment_b64 or "").strip()[:att_limit]
    if attachment_type == "text":
        attachment_b64 = ""
    if attachment_type != "text" and not attachment_b64:
        attachment_type = "text"
    if not text and not attachment_b64:
        return None
    if text.startswith(("e2ee:v1:", "e2ee:v2:")):
        enc = text
    else:
        enc = _msg_encrypt(text) if text else ""
    # Сгорающее сообщение: ttl_sec (10 / 60 и т.п.) → expires_at = unix-время удаления.
    try:
        ttl_sec = int(ttl_sec or 0)
    except (TypeError, ValueError):
        ttl_sec = 0
    if ttl_sec < 0:
        ttl_sec = 0
    if ttl_sec > 86400:
        ttl_sec = 86400
    expires_at = (time.time() + ttl_sec) if ttl_sec > 0 else 0.0
    conn = _db_conn()
    try:
        _run_migrations(conn)
    except Exception:  # noqa: BLE001
        pass
    sender = _ensure_profile(conn, user_key)
    _migrate_messages_to_encryption(conn)
    conn.execute(
        "INSERT INTO community_messages(user_key,sender_nick,to_key,text,attachment_b64,attachment_type,"
        "duration_ms,created,ttl_sec,expires_at,reaction,reaction_by) VALUES(?,?,?,?,?,?,?,?,?,?,'','')",
        (user_key, sender["nickname"], to_key, enc, attachment_b64, attachment_type,
         int(duration_ms or 0), datetime.now().isoformat(), ttl_sec, expires_at),
    )
    conn.commit()
    msg_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    conn.close()
    _typing_clear(user_key)
    return {"id": msg_id, "user_key": user_key, "sender_nick": html_escape(sender["nickname"]),
            "text": text, "attachment_b64": attachment_b64, "attachment_type": attachment_type,
            "duration_ms": int(duration_ms or 0), "ttl_sec": ttl_sec, "expires_at": expires_at,
            "reaction": "", "reaction_by": ""}


# ---------------------------------------------------------------------------
# Модерация (жалобы) и поддержка — АльтСвязь
# ---------------------------------------------------------------------------
def _lookup_message(msg_id: int):
    """Возвращает строку community_messages по id + флаг канала (текст расшифрован)."""
    conn = _db_conn()
    row = conn.execute(
        "SELECT id,user_key,sender_nick,to_key,text,created FROM community_messages WHERE id=?",
        (msg_id,),
    ).fetchone()
    conn.close()
    if row is None:
        return None
    d = dict(row)
    d["text"] = _msg_decrypt(d.get("text") or "")
    return sqlite3.Row(d)


async def api_chat_public_post(request):
    """Пост в общий чат."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    text = (body.get("text") or "").strip()
    attachment_type = (body.get("attachment_type") or "text").strip().lower()
    if attachment_type not in ("image", "audio", "video_note"):
        attachment_type = "text"
    att_limit = MAX_VIDEO_NOTE_B64 if attachment_type == "video_note" else MAX_ATTACHMENT_B64
    attachment_b64 = (body.get("attachment_b64") or "").strip()[:att_limit]
    try:
        duration_ms = int(body.get("duration_ms") or 0)
    except (TypeError, ValueError):  # noqa: BLE001
        duration_ms = 0
    if len(text) > 3000:
        return web.json_response({"ok": False, "error": "Слишком длинное сообщение"}, status=400)
    if not text and not attachment_b64:
        return web.json_response({"ok": False, "error": "Пустое сообщение"}, status=400)
    if attachment_type != "text" and not attachment_b64:
        return web.json_response({"ok": False, "error": "Нет файла вложения"}, status=400)
    # Мягкий антиспам: не более 15 сообщений за 10 секунд на пользователя.
    if not _record_msg_flood(user_key):
        return web.json_response({"ok": False, "error": "Слишком много сообщений. Подождите несколько секунд."}, status=429)
    # Анти-флуд общего чата: не чаще 1 сообщения в CHAT_MIN_INTERVAL_SEC.
    if not _record_chat_flood(user_key):
        return web.json_response({"ok": False, "error": "Слишком часто. Подождите пару секунд."}, status=429)
    msg = _send_msg(user_key, None, text, attachment_b64, attachment_type, duration_ms)
    if not msg:
        return web.json_response({"ok": False, "error": "Некорректное сообщение"}, status=400)
    return web.json_response({"ok": True, "message": msg})


async def api_chat_report(request):
    """Долгое нажатие на чужое сообщение: «Пожаловаться / Заблокировать».

    Тело: {message_id, channel: 'public'|'dm', reason?: '🚫 Заблокировать сообщение'|...}
    Записывает жалобу в chat_reports → видна в «Панели создателя».
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    try:
        msg_id = int(body.get("message_id") or 0)
    except (TypeError, ValueError):  # noqa: BLE001
        msg_id = 0
    if msg_id <= 0:
        return web.json_response({"ok": False, "error": "Нет ID сообщения"}, status=400)
    row = _lookup_message(msg_id)
    if not row:
        return web.json_response({"ok": False, "error": "Сообщение не найдено"}, status=404)
    if row["user_key"] == user_key:
        return web.json_response({"ok": False, "error": "Нельзя пожаловаться на своё сообщение"}, status=400)
    channel = (body.get("channel") or "public").strip()
    if channel != "dm":
        channel = "public"
    reason = (body.get("reason") or "🚫 Заблокировать сообщение").strip()[:200]
    conn = _db_conn()
    conn.execute(
        "INSERT INTO chat_reports(reporter_key,message_id,target_key,target_nick,channel,text,reason,status,created) "
        "VALUES(?,?,?,?,?,?,?,'open',?)",
        (user_key, msg_id, row["user_key"], row["sender_nick"], channel, row["text"][:500], reason,
         datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()
    _log_activity("report", row["sender_nick"], "", f"Жалоба на сообщение #{msg_id} ({channel}) · {reason}",
                  ip_hash=_ip, ref="report")
    return web.json_response({"ok": True, "note": "Жалоба отправлена создателю. Спасибо!"})


async def api_support_send(request):
    """Форма обращения в поддержку (из Профиля). Историю ответов даёт api_support_history."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    topic = (body.get("topic") or "").strip()[:60]
    text = (body.get("text") or "").strip()
    if not topic:
        return web.json_response({"ok": False, "error": "Выберите тему обращения"}, status=400)
    if not text or len(text) > 4000:
        return web.json_response({"ok": False, "error": "Введите текст обращения"}, status=400)
    conn = _db_conn()
    profile = _ensure_profile(conn, user_key)
    conn.execute(
        "INSERT INTO support_tickets(user_key,username,display_name,topic,text,ts,created) VALUES(?,?,?,?,?,?,?)",
        (user_key, profile["username"] or "", profile["display_name"] or profile["nickname"], topic, text,
         time.time(), datetime.now().isoformat()),
    )
    ticket_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    conn.commit()
    conn.close()
    _log_activity("support", profile["username"] or "", profile["display_name"] or profile["nickname"],
                  f"Новое обращение #{ticket_id} · {topic}", ip_hash=_ip, ref="support")
    return web.json_response({"ok": True, "ticket_id": ticket_id, "note": "Обращение отправлено. Ответ появится здесь."})


async def api_support_history(request):
    """История обращений пользователя и ответы создателя."""
    user_key, _fp, _ip = _resolve_identity(request)
    conn = _db_conn()
    rows = conn.execute(
        "SELECT id,topic,text,answer,answered_at,created FROM support_tickets "
        "WHERE user_key=? ORDER BY id DESC LIMIT 50",
        (user_key,),
    ).fetchall()
    conn.close()
    return web.json_response({"ok": True, "tickets": [
        {
            "id": r["id"], "topic": r["topic"], "text": html_escape(r["text"]),
            "answer": r["answer"] or "", "answered": bool(r["answer"]),
            "answered_at": r["answered_at"] or "", "created": r["created"],
        }
        for r in rows
    ]})


# ---------------------------------------------------------------------------
# Живой чат «Помощь и поддержка» (/api/support/messages)
# ---------------------------------------------------------------------------
_SUPPORT_TOPICS = (
    "Как получить синюю галочку?",
    "Проблема с отправкой фото/ГС",
    "Вопрос по аккаунту",
    "Предложить идею",
)


def _support_is_owner(request, username: str = "") -> bool:
    """Создатель (Родион / rod... / rid...) или владелец мастер-ключа."""
    try:
        if _admin_authorized(request):
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        if _is_owner_for(request):
            return True
    except Exception:  # noqa: BLE001
        pass
    u = (username or "").strip().lower()
    if u:
        if u in CREATOR_USERNAMES:
            return True
    owner_key = (request.headers.get("X-Owner-Key") or "").strip()
    if owner_key and OWNER_KEY and hmac.compare_digest(owner_key, OWNER_KEY):
        return True
    return False


def _support_ts(r) -> float:
    """Единая метка времени обращения: колонка ts или разбор created."""
    try:
        ts = float(r["ts"] or 0)
    except Exception:
        ts = 0.0
    if ts > 0:
        return ts
    try:
        return datetime.fromisoformat(str(r["created"] or "")).timestamp()
    except Exception:
        return 0.0


def _support_row_out(r, unread_count: int = 0) -> dict:
    keys = r.keys()
    return {
        "id": r["id"],
        "user_key": r["user_key"] or "",
        "username": r["username"] or "",
        "display_name": r["display_name"] or "",
        "sender": r["sender"] or "user",
        "text": html_escape(r["text"] or ""),
        "ts": _support_ts(r),
        "is_read": int(r["is_read"] or 0) if "is_read" in keys else 0,
        "unread_count": int(unread_count or 0),
        "created": r["created"] or "",
    }


def _start_github_sync():
    try:
        threading.Thread(target=sync_db_to_github, name="altsvyaz-gh-sync", daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


_SUPPORT_SELECT = "SELECT id,user_key,username,display_name,sender,text,ts,is_read,created FROM support_chat"


def _support_unread_map(conn):
    try:
        rows = conn.execute(
            "SELECT user_key, COUNT(*) AS c FROM support_chat "
            "WHERE sender='user' AND COALESCE(is_read,0)=0 GROUP BY user_key"
        ).fetchall()
        return {r["user_key"]: int(r["c"] or 0) for r in rows}
    except sqlite3.Error:
        return {}


async def api_support_messages_get(request):
    """Живой диалог поддержки: пользователь видит свою переписку,
    создатель (_admin_authorized) — все обращения, ts DESC, с unread_count."""
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    is_owner = False
    display_name = ""
    unread_map = {}
    total_unread = 0
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        _ensure_profile(conn, user_key)
        prow = conn.execute("SELECT username, display_name, nickname FROM chat_profiles WHERE user_key=?", (user_key,)).fetchone()
        username = (prow["username"] or "") if prow else ""
        display_name = (prow["display_name"] or prow["nickname"] or "") if prow else ""
        is_owner = _admin_authorized(request) or _support_is_owner(request, username)
        if is_owner:
            unread_map = _support_unread_map(conn)
            total_unread = sum(unread_map.values())
            rows = conn.execute(
                _SUPPORT_SELECT + " ORDER BY COALESCE(ts,0) DESC, id DESC LIMIT 500"
            ).fetchall()
        else:
            rows = conn.execute(
                _SUPPORT_SELECT + " WHERE user_key=? ORDER BY COALESCE(ts,0) ASC, id ASC LIMIT 200",
                (user_key,),
            ).fetchall()
            try:
                total_unread = int(conn.execute(
                    "SELECT COUNT(*) AS c FROM support_chat WHERE user_key=? AND sender='support' AND COALESCE(is_read,0)=0",
                    (user_key,),
                ).fetchone()["c"] or 0)
            except sqlite3.Error:
                total_unread = 0
    finally:
        conn.close()
    messages = [
        _support_row_out(r, unread_map.get(r["user_key"], 0) if is_owner else 0)
        for r in rows
    ]
    return web.json_response({
        "ok": True,
        "messages": messages,
        "is_owner": bool(is_owner),
        "unread_count": int(total_unread),
        "display_name": display_name,
    })


async def api_support_messages_post(request):
    """Отправка сообщения в живой чат поддержки (тема в 1 клик или свободный текст).
    Сохраняет обращение user_key/username/display_name/sender/text/ts/is_read=0
    и сразу запускает sync_db_to_github() в фоне."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    text = (body.get("text") or "").strip()[:4000]
    if not text:
        return web.json_response({"ok": False, "error": "Введите сообщение"}, status=400)
    if not _record_msg_flood(user_key):
        return web.json_response({"ok": False, "error": "Слишком много сообщений. Подождите несколько секунд."}, status=429)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        _ensure_profile(conn, user_key)
        prow = conn.execute("SELECT username, display_name, nickname FROM chat_profiles WHERE user_key=?", (user_key,)).fetchone()
        username = (prow["username"] or "") if prow else ""
        display_name = (prow["display_name"] or prow["nickname"] or "") if prow else ""
        is_owner = _admin_authorized(request) or _support_is_owner(request, username)
        sender = "support" if is_owner else "user"
        target_user_key = user_key
        if is_owner:
            # создатель отвечает на обращение: передаёт user_key получателя в теле
            target_user_key = (body.get("user_key") or "").strip() or user_key
            if target_user_key != user_key:
                trow = conn.execute(
                    "SELECT username, display_name, nickname FROM chat_profiles WHERE user_key=?",
                    (target_user_key,),
                ).fetchone()
                if trow:
                    username = trow["username"] or ""
                    display_name = trow["display_name"] or trow["nickname"] or ""
        now_ms = time.time()
        now = datetime.now().isoformat()
        is_read = 1 if is_owner else 0
        conn.execute(
            "INSERT INTO support_chat(user_key,username,display_name,sender,text,ts,is_read,created) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (target_user_key, username, display_name, sender, text, now_ms, is_read, now),
        )
        msg_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        if is_owner:
            conn.execute(
                "UPDATE support_chat SET is_read=1 WHERE user_key=? AND sender='user'",
                (target_user_key,),
            )
        conn.commit()
    finally:
        conn.close()
    _start_github_sync()
    return web.json_response({"ok": True, "message": {
        "id": msg_id, "user_key": target_user_key, "username": username,
        "display_name": display_name, "sender": sender, "text": html_escape(text),
        "ts": now_ms, "is_read": is_read, "unread_count": 0, "created": now,
    }})


async def api_support_delete(request):
    """Удаление обращения пользователя из поддержки (только создатель).

    Принимает target_user_key / username (и display_name как подсказку).
    Удаляет все записи пользователя из support_chat и support_tickets
    и сразу запускает sync_db_to_github() в фоне.
    """
    if not _admin_authorized(request):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    target = (body.get("target_user_key") or body.get("user_key") or "").strip()
    username_hint = str(body.get("username") or "").strip().lstrip("@")
    display_hint = str(body.get("display_name") or body.get("nick") or "").strip()

    conn = _db_conn()
    keys = set()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        if target and target != "guest":
            keys.add(target)
        if username_hint:
            for table in ("support_chat", "support_tickets", "chat_profiles"):
                try:
                    for r in conn.execute(
                        f"SELECT DISTINCT user_key FROM {table} "
                        "WHERE LOWER(username)=LOWER(?) AND user_key IS NOT NULL "
                        "AND TRIM(user_key) != '' AND user_key != 'guest'",
                        (username_hint,),
                    ).fetchall():
                        keys.add(r["user_key"])
                except sqlite3.Error:
                    pass
        if display_hint:
            for table in ("support_chat", "support_tickets"):
                try:
                    for r in conn.execute(
                        f"SELECT DISTINCT user_key FROM {table} "
                        "WHERE LOWER(display_name)=LOWER(?) AND user_key IS NOT NULL "
                        "AND TRIM(user_key) != '' AND user_key != 'guest'",
                        (display_hint,),
                    ).fetchall():
                        keys.add(r["user_key"])
                except sqlite3.Error:
                    pass
            try:
                for r in conn.execute(
                    "SELECT user_key FROM chat_profiles "
                    "WHERE (LOWER(display_name)=LOWER(?) OR LOWER(nickname)=LOWER(?)) "
                    "AND user_key IS NOT NULL AND TRIM(user_key) != ''",
                    (display_hint, display_hint),
                ).fetchall():
                    keys.add(r["user_key"])
            except sqlite3.Error:
                pass
        keys.discard("")
        keys.discard("guest")
        if not keys:
            return web.json_response({"ok": False, "error": "Не указан target_user_key"}, status=400)
        deleted_messages = 0
        deleted_tickets = 0
        with _DB_LOCK:
            for uk in keys:
                try:
                    cur = conn.execute("DELETE FROM support_chat WHERE user_key=?", (uk,))
                    deleted_messages += max(int(cur.rowcount or 0), 0)
                except sqlite3.Error:
                    pass
                try:
                    cur = conn.execute("DELETE FROM support_tickets WHERE user_key=?", (uk,))
                    deleted_tickets += max(int(cur.rowcount or 0), 0)
                except sqlite3.Error:
                    pass
            conn.commit()
    finally:
        conn.close()
    _start_github_sync()
    return web.json_response({
        "ok": True,
        "deleted_keys": sorted(keys),
        "deleted_messages": deleted_messages,
        "deleted_tickets": deleted_tickets,
        "note": "Обращение удалено",
    })


async def api_support_reply(request):
    """Ответ создателя на обращение конкретного target_user_key.
    Сохраняет sender='support' и сбрасывает unread_count пользователя."""
    if not _admin_authorized(request):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    target_user_key = (body.get("target_user_key") or body.get("user_key") or "").strip()
    text = (body.get("text") or "").strip()[:4000]
    if not target_user_key or target_user_key == "guest":
        return web.json_response({"ok": False, "error": "Не указан target_user_key"}, status=400)
    if not text:
        return web.json_response({"ok": False, "error": "Введите текст ответа"}, status=400)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        _ensure_profile(conn, target_user_key)
        trow = conn.execute(
            "SELECT username, display_name, nickname FROM chat_profiles WHERE user_key=?",
            (target_user_key,),
        ).fetchone()
        username = (trow["username"] or "") if trow else ""
        display_name = (trow["display_name"] or trow["nickname"] or "") if trow else ""
        now_ms = time.time()
        now = datetime.now().isoformat()
        conn.execute(
            "INSERT INTO support_chat(user_key,username,display_name,sender,text,ts,is_read,created) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (target_user_key, username, display_name, "support", text, now_ms, 1, now),
        )
        msg_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        # Сбрасываем unread_count: все обращения пользователя считаются прочитанными.
        conn.execute(
            "UPDATE support_chat SET is_read=1 WHERE user_key=? AND sender='user'",
            (target_user_key,),
        )
        conn.commit()
    finally:
        conn.close()
    _start_github_sync()
    return web.json_response({"ok": True, "unread_count": 0, "message": {
        "id": msg_id, "user_key": target_user_key, "username": username,
        "display_name": display_name, "sender": "support", "text": html_escape(text),
        "ts": now_ms, "is_read": 1, "unread_count": 0, "created": now,
    }})


async def api_support_tickets_get(request):
    """Обращения из формы поддержки. Создатель (_admin_authorized) видит все
    обращения с unread_count, отсортированные по самым свежим (ts DESC)."""
    user_key, _fp, _ip = _resolve_identity(request)
    is_owner = False
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        is_owner = _admin_authorized(request)
        if not is_owner and user_key and user_key != "guest":
            prow = conn.execute("SELECT username FROM chat_profiles WHERE user_key=?", (user_key,)).fetchone()
            is_owner = _support_is_owner(request, (prow["username"] or "") if prow else "")
        unread_map = _support_unread_map(conn)
        base = ("SELECT id,user_key,username,display_name,topic,text,answer,answered_at,ts,created "
                "FROM support_tickets ")
        if is_owner:
            rows = conn.execute(base + "ORDER BY COALESCE(ts,0) DESC, id DESC LIMIT 300").fetchall()
        else:
            rows = conn.execute(
                base + "WHERE user_key=? ORDER BY COALESCE(ts,0) DESC, id DESC LIMIT 100",
                (user_key,),
            ).fetchall()
    finally:
        conn.close()
    tickets = []
    for r in rows:
        try:
            ts = float(r["ts"] or 0)
        except Exception:
            ts = 0.0
        if ts <= 0:
            try:
                ts = datetime.fromisoformat(str(r["created"] or "")).timestamp()
            except Exception:
                ts = 0.0
        ukey = r["user_key"] or ""
        tickets.append({
            "id": r["id"], "user_key": ukey, "username": r["username"] or "",
            "display_name": r["display_name"] or "", "topic": r["topic"] or "",
            "text": html_escape(r["text"] or ""), "answer": r["answer"] or "",
            "answered": bool(r["answer"]), "answered_at": r["answered_at"] or "",
            "ts": ts, "unread_count": int(unread_map.get(ukey, 0)) if is_owner else 0,
            "created": r["created"] or "",
        })
    return web.json_response({
        "ok": True, "tickets": tickets, "is_owner": bool(is_owner),
        "unread_count": sum(t["unread_count"] for t in tickets),
    })


# --- Панель создателя: обращения в поддержку ---
async def api_admin_support_list(request):
    owner_key = (request.headers.get("X-Owner-Key") or "").strip()
    if not owner_key or not OWNER_KEY or not hmac.compare_digest(owner_key, OWNER_KEY):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    conn = _db_conn()
    rows = conn.execute(
        "SELECT id,user_key,username,display_name,topic,text,answer,answered_at,created "
        "FROM support_tickets ORDER BY (answer IS NULL OR answer='') DESC, id DESC LIMIT 100"
    ).fetchall()
    conn.close()
    return web.json_response({"ok": True, "tickets": [
        {
            "id": r["id"], "user_key": r["user_key"], "username": r["username"],
            "display_name": r["display_name"], "topic": r["topic"],
            "text": html_escape(r["text"]), "answer": r["answer"] or "",
            "answered": bool(r["answer"]), "answered_at": r["answered_at"] or "", "created": r["created"],
        }
        for r in rows
    ]})


async def api_admin_support_answer(request):
    """Создатель отвечает на обращение в 1 клик (телt: ticket_id, answer)."""
    owner_key = (request.headers.get("X-Owner-Key") or "").strip()
    if not owner_key or not OWNER_KEY or not hmac.compare_digest(owner_key, OWNER_KEY):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    try:
        ticket_id = int(body.get("ticket_id") or 0)
    except (TypeError, ValueError):  # noqa: BLE001
        ticket_id = 0
    answer = (body.get("answer") or "").strip()
    if ticket_id <= 0 or not answer:
        return web.json_response({"ok": False, "error": "Нужен ticket_id и текст ответа"}, status=400)
    conn = _db_conn()
    conn.execute(
        "UPDATE support_tickets SET answer=?, answered_at=? WHERE id=?",
        (answer, datetime.now().isoformat(), ticket_id),
    )
    conn.commit()
    conn.close()
    _log_activity("support_answer", "", "", f"Ответ создателя на обращение #{ticket_id}", ip_hash="", ref="support")
    return web.json_response({"ok": True, "note": "Ответ сохранён"})


async def api_admin_user_verify(request):
    """POST /api/admin/user/verify — создатель выдаёт/снимает «синюю галочку» (is_verified).

    Тело: {target_user_key, username?, display_name?, verified: true|false}.
    """
    if not _admin_authorized(request):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    target = (body.get("target_user_key") or body.get("user_key") or "").strip()
    username_hint = str(body.get("username") or "").strip().lstrip("@").lower()
    display_hint = str(body.get("display_name") or body.get("nick") or body.get("nickname") or "").strip()
    want_verified = bool(body.get("verified", True))

    conn = _db_conn()
    keys = set()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        if target and target != "guest":
            keys.add(target)
        if username_hint:
            for r in conn.execute(
                "SELECT user_key FROM chat_profiles WHERE LOWER(username)=LOWER(?) AND user_key IS NOT NULL AND TRIM(user_key) != ''",
                (username_hint,),
            ).fetchall():
                keys.add(r["user_key"])
        if not keys and display_hint:
            for r in conn.execute(
                "SELECT user_key FROM chat_profiles WHERE (LOWER(display_name)=LOWER(?) OR LOWER(nickname)=LOWER(?)) "
                "AND user_key IS NOT NULL AND TRIM(user_key) != ''",
                (display_hint, display_hint),
            ).fetchall():
                keys.add(r["user_key"])
        keys.discard("guest")
        keys = {k for k in keys if k}
        if not keys:
            return web.json_response({"ok": False, "error": "Пользователь не найден"}, status=400)
        updated = []
        for uk in keys:
            conn.execute(
                "UPDATE chat_profiles SET is_verified=?, verified_by_creator=? WHERE user_key=?",
                (1 if want_verified else 0, 1 if want_verified else 0, uk),
            )
            try:
                conn.execute("UPDATE users SET is_verified=? WHERE user_key=?", (1 if want_verified else 0, uk))
            except sqlite3.Error:
                pass
            updated.append(uk)
        conn.commit()
    finally:
        conn.close()
    _log_activity(
        "admin_verify" if want_verified else "admin_unverify",
        "", "",
        f"Создатель: галочка {'выдана' if want_verified else 'снята'} — {len(updated)} поз.",
        ip_hash="", ref="support",
    )
    return web.json_response({
        "ok": True,
        "verified": want_verified,
        "updated": updated,
        "note": "Галочка выдана" if want_verified else "Галочка снята",
    })


# ---------------------------------------------------------------------------
# Регистрация и вход по Email / @username и паролю (PBKDF2-SHA256)
# ---------------------------------------------------------------------------
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _gen_password_salt() -> str:
    return uuid.uuid4().hex


def _hash_password(password: str, salt: str) -> str:
    """PBKDF2-SHA256 с случайной солью. Возвращает hex-строку hash."""
    dk = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS
    )
    return dk.hex()


def _gen_session_token() -> str:
    return uuid.uuid4().hex + uuid.uuid4().hex


def _session_token_hash(token: str) -> str:
    """Хэш SHA-256 session_token (сам токен в БД в открытом виде не храним)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _issue_session(user_key: str, username: str, email: str, request=None,
                   device_model: str = "", device_os: str = "") -> str:
    token = _gen_session_token()
    token_hash = _session_token_hash(token)
    ip = ""
    city = ""
    device_fp = ""
    if request is not None:
        ip = _client_ip(request)
        device_fp = _device_fp(request)
        device_model = (request.headers.get("X-Device-Model") or "").strip()[:120] or device_model
        device_os = (request.headers.get("X-Device-OS") or "").strip()[:80] or device_os
        city = (request.headers.get("X-City") or "").strip()[:120] or _geo_city_for_ip(ip)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        conn.execute(
            "INSERT INTO auth_sessions(token,user_key,username,email,created,expires,revoked,"
            "device_fp,device_model,device_os,ip,city,last_active) VALUES(?,?,?,?,?,?,0,?,?,?,?,?,?)",
            (token_hash, user_key, username or "", email or "",
             datetime.now().isoformat(),
             (datetime.now() + timedelta(days=SESSION_DAYS)).isoformat(),
             device_fp, device_model[:120], device_os[:80], ip[:80], city[:120], time.time()),
        )
        conn.commit()
    finally:
        conn.close()
    return token


def _bind_device_to_user(request, user_key: str):
    """Привязывает X-Device-FP к профилю, чтобы вход с любого устройства
    всегда возвращал сохранённый аккаунт (а не новую пустую личность)."""
    if request is None or not user_key or user_key == "guest":
        return
    fp = _device_fp(request)
    if not fp:
        return
    ip = _client_ip(request)
    try:
        conn = _db_conn()
        try:
            conn.execute(
                "INSERT INTO devices(device_fp, user_key, ip_hash, ip_subnet, first_seen) "
                "VALUES(?,?,?,?,?) ON CONFLICT(device_fp) DO UPDATE SET user_key=excluded.user_key",
                (fp, user_key, _ip_hash(ip), _ip_subnet(ip), datetime.now().isoformat()),
            )
            conn.execute(
                "INSERT OR IGNORE INTO device_aliases(alias, user_key, device_fp, ip_hash, seen_at) "
                "VALUES(?,?,?,?,?)",
                (_user_key(request), user_key, fp, _ip_hash(ip), datetime.now().isoformat()),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass


def _login_attempt_banned(request) -> bool:
    ip_hash = _ip_hash(_client_ip(request))
    conn = _db_conn()
    row = conn.execute("SELECT until FROM auth_attempts WHERE ip_hash=?", (ip_hash,)).fetchone()
    conn.close()
    if not row or not row["until"]:
        return False
    try:
        return datetime.now() < datetime.fromisoformat(row["until"])
    except Exception:  # noqa: BLE001
        return False


def _record_login_failure(request) -> int:
    ip_hash = _ip_hash(_client_ip(request))
    conn = _db_conn()
    with _DB_LOCK:
        row = conn.execute("SELECT failed FROM auth_attempts WHERE ip_hash=?", (ip_hash,)).fetchone()
        failed = (int(row["failed"]) if row else 0) + 1
        until = (datetime.now() + timedelta(minutes=PASSWORD_BAN_MINUTES)).isoformat()
        conn.execute(
            "INSERT INTO auth_attempts(ip_hash,failed,until) VALUES(?,?,?) "
            "ON CONFLICT(ip_hash) DO UPDATE SET failed=?, until=?",
            (ip_hash, failed, until, failed, until),
        )
        conn.commit()
        conn.close()
    return failed


def _clear_login_failures(request):
    ip_hash = _ip_hash(_client_ip(request))
    conn = _db_conn()
    conn.execute("DELETE FROM auth_attempts WHERE ip_hash=?", (ip_hash,))
    conn.commit()
    conn.close()


def _profile_payload(conn, user_key):
    """Безопасное публичное представление профиля для клиента."""
    profile = _ensure_profile(conn, user_key)
    username = profile["username"] or ""
    display = profile["display_name"] or profile["nickname"] or username
    is_pro = False
    if username:
        pro = conn.execute(
            "SELECT is_pro, unlimited_until FROM pro_subscriptions WHERE username=?",
            (username,),
        ).fetchone()
        if pro and pro["is_pro"]:
            until = pro["unlimited_until"] or ""
            is_pro = (not until) or (date.fromisoformat(until) >= date.today())
    vfields = _verification_fields(conn, user_key, display)
    st = _status_for(conn, user_key, "", user_key)
    return {
        "user_key": user_key,
        "username": username,
        "display_name": display,
        "bio": (profile["bio"] or "") if "bio" in profile.keys() else "",
        "email": profile["email"] or "",
        "is_pro": is_pro,
        "is_online": st["is_online"],
        "online_label": st["online_label"],
        "last_seen_ts": st["last_seen_ts"],
        **vfields,
    }


# ---------------------------------------------------------------------------
# Бесплатное AUTH-подтверждение входа/регистрации через MAX-бота (Альт ID)
# ---------------------------------------------------------------------------
def _auth_key_valid(key: str) -> bool:
    return bool(key) and bool(AUTH_BOT_KEY) and hmac.compare_digest(key, AUTH_BOT_KEY)


def _gen_auth_code(user_key: str) -> str:
    code = f"{random.randint(0, 9999):04d}"
    conn = _db_conn()
    with _DB_LOCK:
        conn.execute(
            "INSERT INTO auth_codes(code,user_key,expires,created) VALUES(?,?,?,?)",
            (code, user_key, (datetime.now() + timedelta(minutes=AUTH_CODE_TTL_MIN)).isoformat(),
             datetime.now().isoformat()),
        )
        conn.execute("DELETE FROM auth_codes WHERE expires < ?", (datetime.now().isoformat(),))
        conn.commit()
    conn.close()
    return code


async def api_auth_request(request):
    """Приложение просит новый AUTH-код и получает deep-ссылку на нашего MAX-бота
    (0 ₽ вместо СМС). Код хранится на сервере и ждёт ввода пользователя."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    code = _gen_auth_code(user_key)
    # MAX deep-link на нашего бота с префиксом AUTH-<code>. Имя бота в env/генераторе.
    max_username = os.environ.get("MAX_BOT_USERNAME", "").strip() or "aicompanion_bot"
    start = quote(f"AUTH-{user_key}-{code}")
    max_link = f"https://max.ru/{max_username}?start={start}"
    return web.json_response({"ok": True, "code": code, "max_link": max_link, "ttl_min": AUTH_CODE_TTL_MIN})


async def api_auth_bot_fetch(request):
    """MAX-бот запрашивает активный код по user_key (служебный, X-Auth-Key)."""
    key = (request.headers.get("X-Auth-Key") or "").strip()
    if not _auth_key_valid(key):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    user_key = (request.query.get("user_key") or "").strip()
    if not user_key:
        return web.json_response({"ok": False, "error": "Нет user_key"}, status=400)
    conn = _db_conn()
    row = conn.execute(
        "SELECT code FROM auth_codes WHERE user_key=? AND expires>=? ORDER BY created DESC LIMIT 1",
        (user_key, datetime.now().isoformat()),
    ).fetchone()
    conn.close()
    if not row:
        return web.json_response({"ok": False, "error": "Нет активного кода"}, status=404)
    return web.json_response({"ok": True, "code": row["code"]})


async def api_auth_confirm(request):
    """Пользователь вводит 4-значный код из MAX. Сервер проверяет и (опционально)
    принимает привязку max_user_id от бота, затем выдаёт постоянную сессию."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    code = (body.get("code") or "").strip()
    if not re.fullmatch(r"\d{4}", code):
        return web.json_response({"ok": False, "error": "Код — ровно 4 цифры"}, status=400)
    conn = _db_conn()
    row = conn.execute(
        "SELECT code,user_key,expires FROM auth_codes WHERE code=? AND expires>=?",
        (code, datetime.now().isoformat()),
    ).fetchone()
    if not row or row["user_key"] != user_key:
        conn.close()
        return web.json_response({"ok": False, "error": "Неверный или истёкший код"}, status=400)
    # Привязка max_user_id (если бот уже сообщил его через /api/auth/bind).
    max_user_id = (body.get("max_user_id") or "").strip()
    bind = max_user_id if max_user_id.isdigit() else ""
    if bind:
        existing = conn.execute(
            "SELECT user_key FROM max_bindings WHERE max_user_id=?", (int(bind),)
        ).fetchone()
        # Защита от мультиаккаунтов: один MAX-аккаунт = один аккаунт АльтСвязь.
        if existing and existing["user_key"] != user_key:
            conn.close()
            return web.json_response({"ok": False, "error": "Этот MAX-аккаунт уже привязан к другому профилю"}, status=403)
        conn.execute(
            "INSERT INTO max_bindings(max_user_id,user_key,created) VALUES(?,?,?) "
            "ON CONFLICT(max_user_id) DO UPDATE SET user_key=excluded.user_key",
            (int(bind), user_key, datetime.now().isoformat()),
        )
    conn.execute("DELETE FROM auth_codes WHERE code=? OR (user_key=? AND expires>=?)",
                 (code, user_key, datetime.now().isoformat()))
    conn.commit()
    conn.close()
    _ensure_user(_db_conn(), user_key)
    _log_activity("auth_verify", "", "", "Вход подтверждён через MAX (0 ₽)", ip_hash=_ip, ref="auth")
    return web.json_response({
        "ok": True, "verified": True, "user_key": user_key,
        "note": "Аккаунт подтверждён через Альт ID. Сессия постоянная.",
    })


async def api_auth_bind(request):
    """MAX-бот после отправки кода привязывает max_user_id<->user_key (служебный)."""
    key = (request.headers.get("X-Auth-Key") or "").strip()
    if not _auth_key_valid(key):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key = (body.get("user_key") or "").strip()
    max_user_id = int(body.get("max_user_id") or 0)
    if not user_key or max_user_id <= 0:
        return web.json_response({"ok": False, "error": "Нужны user_key и max_user_id"}, status=400)
    conn = _db_conn()
    existing = conn.execute(
        "SELECT user_key FROM max_bindings WHERE max_user_id=?", (max_user_id,)
    ).fetchone()
    conn.close()
    if existing and existing["user_key"] != user_key:
        return web.json_response({"ok": False, "error": "MAX-аккаунт уже привязан к другому профилю"}, status=403)
    conn = _db_conn()
    conn.execute(
        "INSERT INTO max_bindings(max_user_id,user_key,created) VALUES(?,?,?) "
        "ON CONFLICT(max_user_id) DO UPDATE SET user_key=excluded.user_key",
        (max_user_id, user_key, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()
    return web.json_response({"ok": True, "note": "Привязка сохранена"})


async def api_auth_register(request):
    """Регистрация: Имя, @username, Email, Пароль. Хеширует пароль PBKDF2-SHA256
    и сразу выдаёт постоянный session_token."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    if _login_attempt_banned(request):
        return web.json_response({"ok": False, "error": "Слишком много попыток. Подождите 15 минут."}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, ip_hash = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)

    name = (body.get("name") or "").strip()
    username = (body.get("username") or "").strip().lower()
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""

    if not name:
        return web.json_response({"ok": False, "error": "Введите имя"}, status=400)
    if not _username_valid(username):
        return web.json_response({"ok": False, "error": "Некорректный @username (4–20, a-z0-9_)"}, status=400)
    if not _EMAIL_RE.match(email):
        return web.json_response({"ok": False, "error": "Некорректный email"}, status=400)
    if len(password) < 6:
        return web.json_response({"ok": False, "error": "Пароль минимум 6 символов"}, status=400)

    conn = _db_conn()
    try:
        _run_migrations(conn)
    except Exception:  # noqa: BLE001
        pass
    # Проверки на занятость.
    taken = conn.execute("SELECT 1 FROM chat_profiles WHERE username=?", (username,)).fetchone()
    if taken:
        conn.close()
        return web.json_response({"ok": False, "error": "Этот @username уже занят"}, status=400)
    email_taken = conn.execute("SELECT 1 FROM chat_profiles WHERE email=?", (email,)).fetchone()
    if email_taken:
        conn.close()
        return web.json_response({"ok": False, "error": "Этот email уже зарегистрирован"}, status=400)

    salt = _gen_password_salt()
    p_hash = _hash_password(password, salt)
    key_backup_in = (body.get("encrypted_key_backup") or "").strip()
    with _DB_LOCK:
        # Новый аккаунт получает собственный чистый user_key и строго
        # is_verified=0, is_creator=0 (никакого наследования по устройству/алиасам).
        user_key = _allocate_new_account_key(conn, user_key, username)
        _ensure_profile(conn, user_key)
        _ensure_user(conn, user_key, name)
        is_main_creator = 1 if username in CREATOR_USERNAMES else 0
        conn.execute(
            "UPDATE chat_profiles SET username=?, display_name=?, nickname=?, email=?, "
            "password_hash=?, password_salt=?, is_banned=0, is_verified=?, is_creator=?, "
            "verified_by_creator=0, verify_code='' WHERE user_key=?",
            (username, name, name, email, p_hash, salt, is_main_creator, is_main_creator, user_key),
        )
        try:
            conn.execute("UPDATE users SET is_verified=0 WHERE user_key=?", (user_key,))
        except sqlite3.Error:
            pass
        conn.commit()
    if key_backup_in:
        _save_encrypted_key_backup(conn, user_key, key_backup_in)
    conn.close()

    _bind_device_to_user(request, user_key)
    _touch_presence(user_key, force=True)
    token = _issue_session(user_key, username, email, request=request)
    _log_activity("register", username, name, "Регистрация по Email/паролю", ip_hash=ip_hash, ref="auth")
    _clear_login_failures(request)
    schedule_backup(delay=0.0)
    vconn = _db_conn()
    vfields = _verification_fields(vconn, user_key, name)
    recovery_code = _ensure_recovery_code(vconn, user_key)
    key_backup_out = _encrypted_key_backup_for(vconn, user_key)
    av = _avatar_b64_for(vconn, user_key)
    reg_invisible = _privacy_flag(vconn, user_key, "stealth_mode")
    reg_hide_photo = _privacy_flag(vconn, user_key, "hide_photo_from_strangers")
    reg_deny_calls = _privacy_flag(vconn, user_key, "deny_strangers_calls")
    vconn.close()
    return web.json_response({
        "ok": True,
        "session_token": token,
        "token": token,
        "user_key": user_key,
        "username": username,
        "display_name": name,
        "email": email,
        "avatar": av,
        "avatar_b64": av,
        "avatar_url": ("data:image/jpeg;base64," + av) if av else "",
        "is_pro": False,
        "invisible": reg_invisible,
        "hide_photo_from_strangers": reg_hide_photo,
        "deny_strangers_calls": reg_deny_calls,
        "recovery_code": recovery_code,
        "encrypted_key_backup": key_backup_out,
        **vfields,
        "note": "Аккаунт создан",
    })


async def api_auth_login(request):
    """Вход по Email или @username + паролю. Бан IP на 15 минут после
    PASSWORD_MAX_ATTEMPTS неверных попыток."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    if _login_attempt_banned(request):
        return web.json_response({"ok": False, "error": "Слишком много неверных попыток. Подождите 15 минут."}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, ip_hash = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)

    login = (body.get("login") or "").strip().lower()
    password = body.get("password") or ""
    if not login or not password:
        return web.json_response({"ok": False, "error": "Введите логин и пароль"}, status=400)

    conn = _db_conn()
    if "@" in login:
        row = conn.execute(
            "SELECT * FROM chat_profiles WHERE email=?", (login,)
        ).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM chat_profiles WHERE username=?", (login,)
        ).fetchone()
    conn.close()

    if not row:
        failed = _record_login_failure(request)
        if failed >= PASSWORD_MAX_ATTEMPTS:
            return web.json_response({"ok": False, "error": "IP заблокирован на 15 минут"}, status=403)
        return web.json_response({"ok": False, "error": "Аккаунт не найден"}, status=400)

    profile_user_key = row["user_key"]
    r_hash = row["password_hash"] or ""
    r_salt = row["password_salt"] or ""
    if not r_hash or not r_salt:
        return web.json_response({"ok": False, "error": "У этого аккаунта нет пароля. Создайте новый."}, status=400)

    # Постоянная проверка хеша пароля.
    if not hmac.compare_digest(_hash_password(password, r_salt), r_hash):
        failed = _record_login_failure(request)
        if failed >= PASSWORD_MAX_ATTEMPTS:
            return web.json_response({"ok": False, "error": "Слишком много неверных попыток. IP заблокирован на 15 минут."}, status=403)
        return web.json_response({"ok": False, "error": "Неверный пароль"}, status=400)

    _clear_login_failures(request)

    # Сессия выдаётся от имени найденного профиля (не от текущего устройства).
    _bind_device_to_user(request, profile_user_key)
    conn = _db_conn()
    if _is_new_login_device(conn, profile_user_key, request):
        _record_login_alert_if_needed(conn, profile_user_key, request)
    conn.close()
    _touch_presence(profile_user_key, force=True)
    token = _issue_session(profile_user_key, row["username"] or "", row["email"] or "", request=request)
    payload = _profile_payload(_db_conn(), profile_user_key)
    conn = _db_conn()
    _ensure_profile(conn, profile_user_key)
    conn.execute("UPDATE chat_profiles SET last_seen_ts=? WHERE user_key=?", (time.time(), profile_user_key))
    conn.commit()
    av = _avatar_b64_for(conn, profile_user_key)
    recovery_code = _ensure_recovery_code(conn, profile_user_key)
    notify_new_logins = _notify_new_logins_for(conn, profile_user_key)
    dm_privacy = _dm_privacy_for(conn, profile_user_key)
    key_backup_in = (body.get("encrypted_key_backup") or "").strip()
    if key_backup_in:
        _save_encrypted_key_backup(conn, profile_user_key, key_backup_in)
    payload["session_token"] = token
    payload["token"] = token
    payload["avatar"] = av
    payload["avatar_b64"] = av
    payload["avatar_url"] = ("data:image/jpeg;base64," + av) if av else ""
    payload["recovery_code"] = recovery_code
    payload["encrypted_key_backup"] = _encrypted_key_backup_for(conn, profile_user_key)
    payload["notify_new_logins"] = notify_new_logins
    payload["dm_privacy"] = dm_privacy
    payload["invisible"] = _privacy_flag(conn, profile_user_key, "stealth_mode")
    payload["hide_photo_from_strangers"] = _privacy_flag(conn, profile_user_key, "hide_photo_from_strangers")
    payload["deny_strangers_calls"] = _privacy_flag(conn, profile_user_key, "deny_strangers_calls")
    payload["ok"] = True
    payload["note"] = "Вход выполнен"
    conn.close()
    _log_activity("login", row["username"] or "", payload["display_name"], "Вход по Email/паролю",
                  ip_hash=ip_hash, ref="auth")
    return web.json_response(payload)


async def api_auth_quick(request):
    """Единый вход / автоматическая регистрация в 1 шаг (без Email и кодов MAX).

    Принимает username (3–24, a-z0-9_.), password (>=4) и необязательный
    display_name. Если профиль с таким @username ещё не существует — создаёт
    новый (PBKDF2-SHA256) и возвращает созданную сессию. Если существует —
    проверяет пароль через hmac.compare_digest.
    """
    # Гарантируем свежую схему chat_profiles на каждом запросе.
    try:
        conn = _db_conn()
    except Exception as e:  # noqa: BLE001
        return web.json_response({"ok": False, "error": f"Ошибка сервера: {e}"}, status=500)
    try:
        _run_migrations(conn)
        conn.commit()
    except Exception as e:  # noqa: BLE001
        conn.close()
        return web.json_response({"ok": False, "error": f"Ошибка сервера: {e}"}, status=500)

    try:
        rate_err = _rate_limited(request)
        if rate_err:
            return web.json_response({"ok": False, "error": rate_err}, status=429)
        if _login_attempt_banned(request):
            return web.json_response(
                {"ok": False, "error": "Слишком много неверных попыток. Подождите 15 минут."},
                status=403)
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)

        # Жёсткая возрастная проверка 18+: младше 18 лет — отказ сразу.
        age_raw = body.get("age")
        if age_raw is not None and str(age_raw).strip() != "":
            try:
                age_val = int(age_raw)
            except (TypeError, ValueError):
                return web.json_response({"ok": False, "error": "Некорректный возраст"}, status=400)
            if age_val < 18:
                # Возраст < 18 указан при входе/регистрации — навсегда фиксируем метку.
                try:
                    fuk, ffp, _fip = _resolve_identity(request)
                    fconn = _db_conn()
                    try:
                        try:
                            _run_migrations(fconn)
                        except Exception:  # noqa: BLE001
                            pass
                        _flag_underage(fconn, fuk, ffp)
                    finally:
                        fconn.close()
                except Exception:  # noqa: BLE001
                    pass
                return web.json_response(
                    {"ok": False, "age_underage_flagged": True,
                     "error": "Доступ разрешён только пользователям старше 18 лет"},
                    status=403,
                )

        username = (body.get("username") or "").strip().lower()
        # Очистка @ и пробелов: " @Rodion_Dev " -> "rodion_dev"
        username = re.sub(r"^@+", "", username)
        username = re.sub(r"\s+", "", username)
        password = body.get("password") or ""
        display_name = (body.get("display_name") or "").strip()
        if not display_name:
            display_name = username

        if not _QUICK_USERNAME_RE.match(username):
            return web.json_response(
                {"ok": False, "error": "Никнейм: 3–24 символа, латиница a-z, цифры 0-9, _ или ."},
                status=400)
        if len(password) < 4:
            return web.json_response(
                {"ok": False, "error": "Пароль минимум 4 символа"}, status=400)

        user_key, _fp, ip_hash = _resolve_identity(request)
        if user_key == "guest":
            return web.json_response({"ok": False, "error": "Не удалось распознать устройство"},
                                     status=400)

        with _DB_LOCK:
            row = conn.execute(
                "SELECT * FROM chat_profiles WHERE username=?", (username,)
            ).fetchone()

            if row is None:
                # ---- Автоматическая регистрация ----
                # Чистый новый аккаунт: не переиспользуем чужой профиль с общего
                # устройства/алиаса и жёстко обнуляем is_verified/is_creator.
                user_key = _allocate_new_account_key(conn, user_key, username)
                salt = _gen_password_salt()
                p_hash = _hash_password(password, salt)
                _ensure_profile(conn, user_key)
                _ensure_user(conn, user_key, display_name)
                is_main_creator = 1 if username in CREATOR_USERNAMES else 0
                conn.execute(
                    "UPDATE chat_profiles SET username=?, display_name=?, nickname=?, email=?, "
                    "password_hash=?, password_salt=?, is_banned=0, is_verified=?, is_creator=?, "
                    "verified_by_creator=0, verify_code='', is_pro=is_pro "
                    "WHERE user_key=?",
                    (username, display_name, display_name, username, p_hash, salt,
                     is_main_creator, is_main_creator, user_key),
                )
                try:
                    conn.execute("UPDATE users SET is_verified=0 WHERE user_key=?", (user_key,))
                except sqlite3.Error:
                    pass
                conn.execute("UPDATE chat_profiles SET last_seen_ts=? WHERE user_key=?", (time.time(), user_key))
                conn.commit()
                key_backup_in = (body.get("encrypted_key_backup") or "").strip()
                if key_backup_in:
                    _save_encrypted_key_backup(conn, user_key, key_backup_in)
                _bind_device_to_user(request, user_key)
                token = _issue_session(user_key, username, username, request=request)
                _PRESENCE_TOUCH[user_key] = time.time()
                _log_activity("register", username, display_name,
                              "Регистрация (быстрый вход)", ip_hash=ip_hash, ref="auth")
                _clear_login_failures(request)
                # Автосохранение всей базы сразу после регистрации любого нового аккаунта.
                schedule_backup(delay=0.0)
                vfields = _verification_fields(conn, user_key, display_name)
                recovery_code = _ensure_recovery_code(conn, user_key)
                # Принудительная фиксация транзакции: новый аккаунт записан на диск
                # до ответа клиенту и не пропадёт после перезапуска сервера.
                conn.commit()
                av = _avatar_b64_for(conn, user_key)
                key_backup_out = _encrypted_key_backup_for(conn, user_key)
                return web.json_response({
                    "ok": True,
                    "created": True,
                    "user_key": user_key,
                    "session_token": token,
                    "token": token,
                    "username": username,
                    "display_name": display_name,
                    "email": username + "@altsvyaz.local",
                    "avatar": av,
                    "avatar_b64": av,
                    "avatar_url": ("data:image/jpeg;base64," + av) if av else "",
                    "is_pro": False,
                    "recovery_code": recovery_code,
                    "encrypted_key_backup": key_backup_out,
                    **vfields,
                    "profile": {"username": username, "display_name": display_name,
                                "nickname": display_name, "is_pro": False, "is_banned": False,
                                "avatar": av, "avatar_b64": av, **vfields},
                })

            # ---- Вход по существующему профилю ----
            if row["is_banned"]:
                return web.json_response({"ok": False, "error": "Аккаунт заблокирован"}, status=403)

            r_hash = row["password_hash"] or ""
            r_salt = row["password_salt"] or ""
            if not r_hash or not r_salt:
                return web.json_response(
                    {"ok": False, "error": "У этого ника нет пароля. Создайте новый ник."},
                    status=400)
            if not hmac.compare_digest(_hash_password(password, r_salt), r_hash):
                _record_login_failure(request)
                return web.json_response(
                    {"ok": False, "error": "Этот ник уже занят или введён неверный пароль"},
                    status=401)

            _clear_login_failures(request)
            profile_user_key = row["user_key"]
            # Привязываем это устройство к сохранённому профилю, чтобы вход
            # с любого смартфона всегда возвращал тот же аккаунт и переписку.
            _bind_device_to_user(request, profile_user_key)
            if _is_new_login_device(conn, profile_user_key, request):
                _record_login_alert_if_needed(conn, profile_user_key, request)
            conn.execute("UPDATE chat_profiles SET last_seen_ts=? WHERE user_key=?",
                         (time.time(), profile_user_key))
            conn.commit()
            key_backup_in = (body.get("encrypted_key_backup") or "").strip()
            if key_backup_in:
                _save_encrypted_key_backup(conn, profile_user_key, key_backup_in)
            token = _issue_session(profile_user_key, username, row["email"] or "", request=request)
            _PRESENCE_TOUCH[profile_user_key] = time.time()
            is_pro = bool(row["is_pro"]) if "is_pro" in row.keys() else False
            pro = conn.execute(
                "SELECT is_pro, unlimited_until FROM pro_subscriptions WHERE username=?",
                (username,),
            ).fetchone()
            if pro and pro["is_pro"]:
                until = pro["unlimited_until"] or ""
                is_pro = is_pro or (not until) or (date.fromisoformat(until) >= date.today())
            display = row["display_name"] or row["nickname"] or username
            _log_activity("login", username, display,
                          "Вход (быстрый)", ip_hash=ip_hash, ref="auth")
            vfields = _verification_fields(conn, profile_user_key, display)
            recovery_code = _ensure_recovery_code(conn, profile_user_key)
            conn.commit()
            av = _avatar_b64_for(conn, profile_user_key)
            key_backup_out = _encrypted_key_backup_for(conn, profile_user_key)
            return web.json_response({
                "ok": True,
                "created": False,
                "user_key": profile_user_key,
                "session_token": token,
                "token": token,
                "username": username,
                "display_name": display,
                "email": row["email"] or "",
                "avatar": av,
                "avatar_b64": av,
                "avatar_url": ("data:image/jpeg;base64," + av) if av else "",
                "is_pro": is_pro,
                "invisible": _privacy_flag(conn, profile_user_key, "stealth_mode"),
                "hide_photo_from_strangers": _privacy_flag(conn, profile_user_key, "hide_photo_from_strangers"),
                "deny_strangers_calls": _privacy_flag(conn, profile_user_key, "deny_strangers_calls"),
                "recovery_code": recovery_code,
                "encrypted_key_backup": key_backup_out,
                **vfields,
                "profile": {"username": username, "display_name": display, "nickname": display,
                            "is_pro": is_pro, "is_banned": bool(row["is_banned"]),
                            "avatar": av, "avatar_b64": av, **vfields},
            })
    except Exception as e:  # noqa: BLE001
        return web.json_response({"ok": False, "error": f"Ошибка сервера: {e}"}, status=500)
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


async def api_chat_public_get(request):
    user_key, _fp, _ip = _resolve_identity(request)
    _ensure_profile(_db_conn(), user_key)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        # Стартовое приветствие сообщества: если в общем чате ещё нет сообщений.
        try:
            has_any = conn.execute(
                "SELECT 1 FROM community_messages WHERE to_key IS NULL LIMIT 1"
            ).fetchone()
            if not has_any:
                welcome_text = (
                    "👋 Добро пожаловать в общий чат сообщества АльтСвязь! "
                    "Делитесь впечатлениями, задавайте вопросы и знакомьтесь."
                )
                conn.execute(
                    "INSERT INTO community_messages(user_key,sender_nick,to_key,text,"
                    "attachment_b64,attachment_type,duration_ms,created) VALUES(?,?,?,?,?,?,?,?)",
                    ("community", "АльтСвязь · Сообщество", None, _msg_encrypt(welcome_text),
                     "", "text", 0, datetime.now().isoformat()),
                )
                conn.commit()
        except sqlite3.Error:
            pass
        rows = conn.execute(
            "SELECT id,user_key,sender_nick,to_key,text,created,attachment_b64,attachment_type,duration_ms FROM community_messages "
            "WHERE to_key IS NULL AND COALESCE(deleted,0)=0 "
            "AND instr(COALESCE(hidden_for,''), ',' || ? || ',') = 0 "
            "ORDER BY id DESC LIMIT 60",
            (user_key,),
        ).fetchall()
        my_status = _status_for(conn, user_key, "public", user_key)
        sender_ids = {r["user_key"] for r in rows if r["user_key"] != user_key}
        online_map = {}
        for uid in sender_ids:
            online_map[uid] = _status_for(conn, uid, "public", user_key)
    finally:
        conn.close()
    out = [{
        "id": r["id"], "user_key": r["user_key"], "nick": html_escape(r["sender_nick"]),
        "text": html_escape(_msg_decrypt(r["text"])), "created": r["created"],
        "mine": r["user_key"] == user_key,
        "is_typing": online_map.get(r["user_key"], {}).get("is_typing", False),
        "attachment_b64": (r["attachment_b64"] or ""),
        "attachment_type": (r["attachment_type"] or "text"),
        "duration_ms": int(r["duration_ms"] or 0),
    } for r in reversed(rows)]
    return web.json_response({
        "ok": True, "messages": out,
        "you": my_status,
        "typing": [
            {"user_key": uid, **online_map[uid]} for uid in sender_ids if online_map[uid].get("is_typing")
        ],
    })


async def api_search_people(request):
    user_key = _user_key(request)
    q = (request.query.get("q") or "").strip()
    conn = _db_conn()
    rows = []
    if q:
        code = _norm_friend_code(q)
        like = f"%{_norm_search(q)}%"
        if code:
            rows = conn.execute(
                "SELECT user_key,nickname,username,display_name,friend_code,is_verified FROM chat_profiles "
                "WHERE friend_code=? LIMIT 20",
                (code,),
            ).fetchall()
        elif like != "%%":
            # Поиск без учёта регистра по @username, никнейму и отображаемому имени.
            # Нормализация (в т.ч. отсечение ведущего @) выполнена в Python.
            rows = conn.execute(
                "SELECT user_key,nickname,username,display_name,friend_code,is_verified FROM chat_profiles "
                "WHERE LOWER(username) LIKE ? OR LOWER(nickname) LIKE ? "
                "OR LOWER(display_name) LIKE ? OR friend_code LIKE ? LIMIT 20",
                (like, like, like, like),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT user_key,nickname,username,display_name,friend_code,is_verified FROM chat_profiles LIMIT 30"
            ).fetchall()
    else:
        rows = conn.execute(
            "SELECT user_key,nickname,username,display_name,friend_code,is_verified FROM chat_profiles LIMIT 30"
        ).fetchall()
    # Online-статусы для всех найденных людей.
    status_map = {}
    for r in rows:
        status_map[r["user_key"]] = _status_for(conn, r["user_key"], "", user_key)
    conn.close()
    out = []
    for r in rows:
        av = _avatar_b64_for_viewer(conn, r["user_key"], user_key)
        has_conv = _has_messages_for(conn, user_key, r["user_key"]) if user_key != "guest" else False
        if _should_hide_account((r["nickname"] or r["display_name"] or ""), (r["username"] or ""), has_conv, q, r["friend_code"]):
            continue
        out.append({
            "user_key": r["user_key"],
            "nick": html_escape(r["nickname"] or r["display_name"] or r["username"] or ""),
            "username": r["username"] or "",
            "display_name": html_escape(r["display_name"] or r["nickname"] or r["username"] or ""),
            "code": r["friend_code"], "is_friend": False,
            "is_online": status_map.get(r["user_key"], {}).get("is_online", False),
            "online_label": status_map.get(r["user_key"], {}).get("online_label", ""),
            "last_seen_at": status_map.get(r["user_key"], {}).get("last_seen_at", 0),
            "last_seen_ts": status_map.get(r["user_key"], {}).get("last_seen_ts", 0),
            "is_typing": status_map.get(r["user_key"], {}).get("is_typing", False),
            "battery_pct": status_map.get(r["user_key"], {}).get("battery_pct", -1),
            "verified": bool(r["is_verified"]),
            "is_verified": bool(r["is_verified"]),
            "avatar_url": ("data:image/jpeg;base64," + av) if av else "",
            "has_conversation": _has_messages_for(conn, user_key, r["user_key"]) if user_key != "guest" else False,
        })
    if user_key != "guest":
        conn2 = _db_conn()
        friend_keys = {f["friend_key"] for f in conn2.execute(
            "SELECT friend_key FROM chat_friends WHERE user_key=?", (user_key,)
        ).fetchall()}
        conn2.close()
        for o in out:
            o["is_friend"] = o["user_key"] in friend_keys and o["user_key"] != user_key
    return web.json_response({"ok": True, "people": out})


async def api_friends_add(request):
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    code = _norm_friend_code(body.get("code") or "")
    if not code:
        return web.json_response({"ok": False, "error": "Неверный код друга (формат PA-XXXX)"}, status=400)
    conn = _db_conn()
    friend = conn.execute(
        "SELECT user_key,nickname FROM chat_profiles WHERE friend_code=?", (code,)
    ).fetchone()
    if not friend:
        # Попытка по коду чужого/несуществующего профиля — отклоняем молча.
        conn.close()
        return web.json_response({"ok": False, "error": "Пользователь с таким кодом не найден"}, status=404)
    if friend["user_key"] == user_key:
        conn.close()
        return web.json_response({"ok": False, "error": "Нельзя добавить себя в друзья"}, status=400)
    conn.execute(
        "INSERT OR IGNORE INTO chat_friends(user_key,friend_key) VALUES(?,?)",
        (user_key, friend["user_key"]),
    )
    conn.commit()
    conn.close()
    return web.json_response({"ok": True, "friend": {"user_key": friend["user_key"], "nick": html_escape(friend["nickname"]), "code": code}})


def _dedup_people_rows(rows):
    """Убирает пустые профили (без username) и дубли по username.strip().lower(),
    оставляя строго одну самую свежую запись (по last_seen_ts/last_seen_at/created)."""
    best = {}
    order = []
    for r in rows:
        keys = r.keys()
        username = (r["username"] or "").strip()
        if not username:
            continue
        key = username.lower()
        try:
            freshness = float(r["last_seen_ts"] or 0) if "last_seen_ts" in keys else 0.0
        except Exception:
            freshness = 0.0
        try:
            freshness = max(freshness, float(r["last_seen_at"] or 0) if "last_seen_at" in keys else 0.0)
        except Exception:
            pass
        try:
            freshness = max(freshness, float(r["updated_at"] or 0) if "updated_at" in keys else 0.0)
        except Exception:
            pass
        row_key = (freshness, int(r["user_key"] is not None), id(r))
        if key not in best:
            best[key] = (freshness, r)
            order.append(key)
        elif freshness > best[key][0]:
            best[key] = (freshness, r)
    return [best[k][1] for k in order]


async def api_chat_people(request):
    """Активные личные диалоги: друзья с перепиской + друзья, добавленные пользователем."""
    user_key = _user_key(request)
    conn = _db_conn()
    _ensure_profile(conn, user_key)
    rows = conn.execute(
        "SELECT pf.user_key, pf.nickname, pf.username, pf.display_name, pf.friend_code, pf.is_verified, "
        "pf.last_seen_ts, pf.last_seen_at, pf.updated_at, pf.created FROM chat_friends f "
        "JOIN chat_profiles pf ON pf.user_key=f.friend_key WHERE f.user_key=?",
        (user_key,),
    ).fetchall()
    rows = _dedup_people_rows(rows)
    out = []
    for r in rows:
        # В списке чатов — только реальные переписки (есть хотя бы 1 сообщение).
        # Посторонние зарегистрированные люди находятся только через поиск.
        has_conv = _has_messages_for(conn, user_key, r["user_key"]) if user_key != "guest" else False
        if not has_conv:
            continue
        if _should_hide_account((r["nickname"] or r["display_name"] or ""), (r["username"] or ""), has_conv, "", r["friend_code"]):
            continue
        st = _status_for(conn, r["user_key"], "", user_key)
        av = _avatar_b64_for_viewer(conn, r["user_key"], user_key)
        out.append({
            "user_key": r["user_key"],
            "nick": html_escape(r["nickname"] or r["display_name"] or r["username"] or ""),
            "username": r["username"] or "",
            "display_name": html_escape(r["display_name"] or r["nickname"] or r["username"] or ""),
            "code": r["friend_code"],
            "public_key": _public_key_for(conn, r["user_key"]),
            "is_online": st.get("is_online", False),
            "online_label": st.get("online_label", ""),
            "last_seen_at": st.get("last_seen_at", 0),
            "last_seen_ts": st.get("last_seen_ts", 0),
            "is_typing": st.get("is_typing", False),
            "battery_pct": st.get("battery_pct", -1),
            "verified": bool(r["is_verified"]),
            "is_verified": bool(r["is_verified"]),
            "is_creator": _is_creator_profile_row(r),
            "avatar_url": ("data:image/jpeg;base64," + av) if av else "",
            "has_conversation": True,
        })
    conn.close()
    return web.json_response({"ok": True, "people": out})


OFFICIAL_CHANNEL_TITLE = "АльтСвязь · Новости"
OFFICIAL_CHANNEL_QUERY_MARKERS = ("альтсвяз", "новост", "altsvyaz")


def _is_official_channel_query(q: str) -> bool:
    """Запрос относится к официальному каналу «АльтСвязь · Новости»."""
    norm = re.sub(r"[\s@]+", "", (q or "").strip().lower().replace("ё", "е"))
    if not norm:
        return False
    return any(marker in norm for marker in OFFICIAL_CHANNEL_QUERY_MARKERS)


def _official_channel_subscriber_count(conn) -> int:
    """Число реальных подписчиков официального канала без аккаунта создателя."""
    try:
        hidden = set(_creator_user_keys(conn))
    except Exception:  # noqa: BLE001
        hidden = set()
    try:
        rows = conn.execute(
            "SELECT user_key FROM channel_subscribers WHERE channel_id=0"
        ).fetchall()
    except sqlite3.Error:
        return 0
    return sum(1 for r in rows if (r["user_key"] or "") not in hidden)


def _official_channel_info(conn, user_key: str) -> dict:
    """Официальный канал: подписан ли текущий пользователь и число подписчиков."""
    subscribed = False
    subscribers = 0
    try:
        is_creator_req = bool(_is_creator_user_key(conn, user_key))
    except Exception:  # noqa: BLE001
        is_creator_req = False
    try:
        if user_key and user_key != "guest":
            subscribed = conn.execute(
                "SELECT 1 FROM channel_subscribers WHERE channel_id=0 AND user_key=? LIMIT 1",
                (user_key,),
            ).fetchone() is not None
        subscribers = _official_channel_subscriber_count(conn)
    except sqlite3.Error:
        pass
    is_creator = is_creator_req
    if is_creator:
        # Создатель не отображается как подписчик официального канала.
        subscribed = False
    return {
        "id": "official",
        "title": OFFICIAL_CHANNEL_TITLE,
        "subtitle": "Официальный канал обновлений",
        "verified": True,
        "is_verified": True,
        "subscribed": subscribed,
        "subscribers": subscribers,
        "is_creator": is_creator,
    }


async def api_chat_search(request):
    """Поиск людей по имени или @username (с аватарами) + официальный канал."""
    user_key, _fp, _ip = _resolve_identity(request)
    q = (request.query.get("q") or "").strip().lstrip("@").strip()
    conn = _db_conn()
    rows = []
    # Людей показываем только по поисковому запросу, а не всем списком сразу.
    if not q:
        conn.close()
        return web.json_response({"ok": True, "people": [], "channel": None})
    try:
        _run_migrations(conn)
    except Exception:  # noqa: BLE001
        pass
    channel_info = _official_channel_info(conn, user_key) if _is_official_channel_query(q) else None
    try:
        rows = _search_accounts_rows(conn, q, user_key) if len(q.lstrip("@").strip()) >= 2 else []
        if not rows:
            # Точное совпадение по другу-коду PA-XXXX.
            code = _norm_friend_code(q)
            if code:
                rows = _search_accounts_rows(conn, code, user_key)
    except Exception:  # noqa: BLE001
        rows = []
    status_map = {}
    for r in rows:
        status_map[r["user_key"]] = _status_for(conn, r["user_key"], "", user_key)
    out = []
    for r in rows[:80]:
        uk = r["user_key"]
        av = _avatar_b64_for_viewer(conn, uk, user_key)
        st = status_map.get(uk, {})
        has_conv = _has_messages_for(conn, user_key, uk) if user_key != "guest" else False
        out.append({
            "user_key": uk,
            "nick": html_escape(r["nickname"] or r["display_name"] or r["username"] or ""),
            "username": r["username"] or "",
            "display_name": html_escape(r["display_name"] or r["nickname"] or r["username"] or ""),
            "code": r["friend_code"] or "",
            "public_key": _public_key_for(conn, uk),
            "is_online": st.get("is_online", False),
            "online_label": st.get("online_label", ""),
            "last_seen_at": st.get("last_seen_at", 0),
            "last_seen_ts": st.get("last_seen_ts", 0),
            "is_typing": st.get("is_typing", False),
            "battery_pct": st.get("battery_pct", -1),
            "verified": bool(r.get("is_verified")),
            "is_verified": bool(r.get("is_verified")),
            "avatar_url": ("data:image/jpeg;base64," + av) if av else "",
            "has_conversation": has_conv,
        })
    conn.close()
    return web.json_response({"ok": True, "people": out, "channel": channel_info})


async def api_friends_list(request):
    user_key, _fp, _ip = _resolve_identity(request)
    conn = _db_conn()
    _ensure_profile(conn, user_key)
    rows = conn.execute(
        "SELECT pf.user_key, pf.nickname, pf.friend_code, pf.is_verified FROM chat_friends f "
        "JOIN chat_profiles pf ON pf.user_key=f.friend_key WHERE f.user_key=?",
        (user_key,),
    ).fetchall()
    out = []
    for r in rows:
        st = _status_for(conn, r["user_key"], "", user_key)
        av = _avatar_b64_for_viewer(conn, r["user_key"], user_key)
        out.append({
            "user_key": r["user_key"], "nick": html_escape(r["nickname"]), "code": r["friend_code"],
            "public_key": _public_key_for(conn, r["user_key"]),
            "is_online": st["is_online"], "online_label": st.get("online_label", ""),
            "last_seen_at": st["last_seen_at"], "last_seen_ts": st.get("last_seen_ts", 0),
            "is_typing": st["is_typing"], "battery_pct": st["battery_pct"],
            "verified": bool(r["is_verified"]), "is_verified": bool(r["is_verified"]),
            "avatar_url": ("data:image/jpeg;base64," + av) if av else "",
            "has_conversation": _has_messages_for(conn, user_key, r["user_key"]),
        })
    conn.close()
    return web.json_response({"ok": True, "friends": out})


def _account_exists_in_users(conn, user_key) -> bool:
    """Есть ли аккаунт с таким user_key в таблице users (не удалён ли он)."""
    uk = (user_key or "").strip()
    if not uk:
        return False
    try:
        row = conn.execute(
            "SELECT 1 FROM users WHERE user_key=? LIMIT 1", (uk,)
        ).fetchone()
        return row is not None
    except sqlite3.Error:
        return True


async def api_chats(request):
    """GET /api/chats — список чатов пользователя.

    Возвращает ТОЛЬКО системные чаты («Поддержка», «Избранное») и реальные
    переписки (есть хотя бы 1 сообщение между пользователями). Посторонние
    зарегистрированные люди сюда не попадают — они находятся через поиск
    (/api/users/search) и появляются в чатах после первого сообщения.
    Удалённые аккаунты (нет в таблице users) в список чатов не возвращаются.
    """
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        # Друзья могут быть записаны старым user_key/алиасом устройства —
        # резолвим каждый профиль по username / user_key / device_aliases.
        friend_refs = conn.execute(
            "SELECT friend_key FROM chat_friends WHERE user_key=?", (user_key,)
        ).fetchall()
        resolved_rows = []
        for fr in friend_refs:
            prof = _find_profile_row(conn, fr["friend_key"] or "")
            if prof is not None:
                resolved_rows.append(prof)
        rows = _dedup_people_rows(resolved_rows)
        now_ts = time.time()
        conversations = []
        for r in rows:
            fk = r["user_key"]
            if not _account_exists_in_users(conn, fk):
                continue
            if not _has_messages_for(conn, user_key, fk):
                continue
            last = conn.execute(
                "SELECT id, user_key, text, created, attachment_type FROM community_messages "
                "WHERE ((user_key=? AND to_key=?) OR (user_key=? AND to_key=?)) "
                "AND (expires_at IS NULL OR expires_at = 0 OR expires_at > ?) "
                "ORDER BY id DESC LIMIT 1",
                (user_key, fk, fk, user_key, now_ts),
            ).fetchone()
            if last is None:
                continue
            st = _status_for(conn, fk, r["friend_code"] or "", user_key)
            av = _avatar_b64_for_viewer(conn, fk, user_key)
            real_username = (r["username"] or "").strip()
            if real_username.upper().startswith("PA-"):
                real_username = ""
            conversations.append({
                "id": fk,
                "type": "user",
                "user_key": fk,
                "code": r["friend_code"] or "",
                "username": real_username,
                "title": html_escape(r["display_name"] or r["nickname"] or real_username or ""),
                "nick": html_escape(r["nickname"] or r["display_name"] or real_username or ""),
                "is_online": st.get("is_online", False),
                "online_label": st.get("online_label", ""),
                "last_seen_at": st.get("last_seen_at", 0),
                "last_seen_ts": st.get("last_seen_ts", 0),
                "gender": st.get("gender", ""),
                "verified": bool(r["is_verified"]),
                "is_verified": bool(r["is_verified"]),
                "is_creator": _is_creator_profile_row(r),
                "avatar_url": ("data:image/jpeg;base64," + av) if av else "",
                "last_message": {
                    "id": last["id"],
                    "text": html_escape(_msg_decrypt(last["text"] or "")) if last["text"] else "",
                    "mine": bool(last["user_key"] == user_key),
                    "created": last["created"] or "",
                    "attachment_type": last["attachment_type"] or "text",
                },
                "unread": 0,
            })
        conversations.sort(key=lambda t: float(t.get("last_seen_ts") or 0), reverse=True)
        support_unread = 0
        try:
            sr = conn.execute(
                "SELECT COUNT(*) AS c FROM support_chat WHERE user_key=? AND sender='support' "
                "AND COALESCE(is_read,0)=0",
                (user_key,),
            ).fetchone()
            support_unread = int(sr["c"] or 0) if sr else 0
        except sqlite3.Error:
            support_unread = 0
        last_fav = None
        try:
            last_fav = conn.execute(
                "SELECT id, text, created FROM community_messages "
                "WHERE user_key=? AND to_key=? ORDER BY id DESC LIMIT 1",
                (user_key, user_key),
            ).fetchone()
        except sqlite3.Error:
            last_fav = None
        # Официальный канал попадает в общий список чатов ТОЛЬКО подписанным
        # (добровольная подписка POST /api/channel/subscribe) и владельцу (is_creator == 1).
        channel_chat = None
        try:
            off = _official_channel_info(conn, user_key)
            if off.get("subscribed") or off.get("is_creator"):
                channel_chat = {
                    "id": "channel",
                    "type": "channel",
                    "title": off["title"],
                    "subtitle": "Официальный канал обновлений",
                    "verified": True,
                    "is_verified": True,
                    "is_creator": bool(off.get("is_creator")),
                    "subscribed": bool(off.get("subscribed")),
                    "subscribers": int(off.get("subscribers") or 0),
                    "pinned": False,
                    "unread": 0,
                }
        except Exception:  # noqa: BLE001
            channel_chat = None
    finally:
        conn.close()
    system_chats = [
        {
            "id": "support", "type": "support", "title": "Поддержка",
            "subtitle": "Официальная поддержка АльтСвязь",
            "verified": True, "unread": support_unread, "pinned": True,
        },
        {
            "id": "favorites", "type": "favorites", "title": "Избранное",
            "subtitle": (html_escape(_msg_decrypt(last_fav["text"] or "")) if last_fav and last_fav["text"] else "Заметки, фото и файлы"),
            "pinned": True, "last_message": {
                "id": last_fav["id"], "text": html_escape(_msg_decrypt(last_fav["text"] or "")) if last_fav and last_fav["text"] else "",
                "created": last_fav["created"] if last_fav else "",
            } if last_fav else None,
        },
    ]
    all_chats = system_chats + ([channel_chat] if channel_chat else []) + conversations
    return web.json_response({
        "ok": True,
        "chats": all_chats,
        "system": system_chats,
        "official_channel": channel_chat,
        "conversations": conversations,
        "count": len(all_chats),
    })


async def api_dm_get_peer(request):
    """GET /api/messages/{peer_id} — история диалога с пользователем (алиас /api/dm)."""
    peer_id = (request.match_info.get("peer_id") or "").strip()
    url = request.rel_url.with_query({"code": peer_id})
    return await api_dm_get(request.clone(rel_url=url))


async def api_dm_post(request):
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    raw_code = (body.get("code") or body.get("peer_id") or body.get("to")
                or body.get("user_key") or body.get("username") or "").strip()
    code = _norm_friend_code(raw_code)
    text = (body.get("text") or "").strip()
    attachment_type = (body.get("attachment_type") or "text").strip().lower()
    if attachment_type not in ("image", "audio", "video_note"):
        attachment_type = "text"
    att_limit = MAX_VIDEO_NOTE_B64 if attachment_type == "video_note" else MAX_ATTACHMENT_B64
    attachment_b64 = (body.get("attachment_b64") or "").strip()[:att_limit]
    try:
        duration_ms = int(body.get("duration_ms") or 0)
    except (TypeError, ValueError):  # noqa: BLE001
        duration_ms = 0
    # Сгорающие сообщения: ttl_sec = 10 (10 сек) или 60 (1 минута); 0 — обычное сообщение.
    try:
        ttl_sec = int(body.get("ttl_sec") or 0)
    except (TypeError, ValueError):  # noqa: BLE001
        ttl_sec = 0
    if ttl_sec not in (0, 10, 60):
        ttl_sec = 0
    if not code and not raw_code:
        return web.json_response({"ok": False, "error": "Нужен код друга"}, status=400)
    if not text and not attachment_b64:
        return web.json_response({"ok": False, "error": "Нужен текст или вложение"}, status=400)
    # Если у собеседника ещё нет E2EE-ключа, клиент присылает обычный текст:
    # _send_msg шифрует его при хранении (AES-256-GCM) и отдаёт расшифрованным.
    # Сообщения с префиксом e2ee:v1:/e2ee:v2: хранятся как есть (сквозное шифрование).
    if len(text) > 20000:
        return web.json_response({"ok": False, "error": "Слишком длинное сообщение"}, status=400)
    if attachment_type != "text" and not attachment_b64:
        return web.json_response({"ok": False, "error": "Нет файла вложения"}, status=400)
    if not _record_msg_flood(user_key):
        return web.json_response({"ok": False, "error": "Слишком много сообщений. Подождите несколько секунд."}, status=429)
    conn = _db_conn()
    friend = None
    try:
        friend = _find_profile_row(conn, code) if code else None
        if not friend and raw_code:
            friend = _find_profile_row(conn, raw_code)
        if not friend:
            return web.json_response({"ok": False, "error": "Получатель не найден"}, status=404)
        peer_key = friend["user_key"]
        is_self = peer_key == user_key
        privacy_blocked = False
        if not is_self and not _is_creator_user_key(conn, user_key):
            recipient_privacy = _dm_privacy_for(conn, peer_key)
            if recipient_privacy == "nobody":
                privacy_blocked = True
            elif recipient_privacy == "contacts" and not _has_messages_for(conn, user_key, peer_key):
                privacy_blocked = True
        if privacy_blocked:
            return web.json_response(
                {"ok": False, "error": "Пользователь ограничил круг лиц, которые могут ему писать"},
                status=403,
            )
        if not is_self:
            # Любой пользователь может написать найденному через поиск собеседнику.
            # После первого сообщения пара появляется в списке чатов у обоих.
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO chat_friends(user_key, friend_key) VALUES(?,?)",
                    (user_key, peer_key),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO chat_friends(user_key, friend_key) VALUES(?,?)",
                    (peer_key, user_key),
                )
                conn.commit()
            except sqlite3.Error:
                pass
    finally:
        conn.close()
    # Самому себе: user_key записи = to_key (оба равны собственному ключу).
    msg = _send_msg(
        peer_key if is_self else user_key, peer_key, text,
        attachment_b64, attachment_type, duration_ms, ttl_sec=ttl_sec,
    )
    # Мгновенная WebSocket-рассылка обоим участникам диалога.
    _ws_notify_dm(peer_key, user_key, msg)
    # Отправка сообщения означает конец набора текста: вместе с new_message
    # сразу шлём получателю typing_stop, чтобы «печатает...» гасло мгновенно
    # без 4-секундного зависания (и без ожидания TTL _typing_state).
    try:
        if not is_self:
            _typing_clear(user_key)
            stop_username = _profile_username_for_key(user_key)
            stop_targets = {peer_key}
            try:
                stop_targets.update(_call_identity_keys(peer_key))
            except Exception:  # noqa: BLE001
                pass
            _ws_broadcast(sorted(stop_targets), {
                "type": "typing_stop",
                "from_key": user_key,
                "from_username": stop_username,
                "peer": peer_key,
            })
    except Exception:  # noqa: BLE001
        pass
    return web.json_response({"ok": True, "message": msg})


async def api_dm_get(request):
    user_key, _fp, _ip = _resolve_identity(request)
    raw_code = (request.query.get("code") or "").strip()
    code = _norm_friend_code(raw_code)
    if not code and not raw_code:
        return web.json_response({"ok": False, "error": "Нет кода друга"}, status=400)
    conn = _db_conn()
    try:
        _run_migrations(conn)
    except Exception:  # noqa: BLE001
        pass
    _migrate_messages_to_encryption(conn)
    # Автоудаление сгорающих сообщений: удаляем из БД всё, чей таймер истёк.
    now_ts = time.time()
    try:
        conn.execute(
            "DELETE FROM community_messages WHERE expires_at IS NOT NULL AND expires_at > 0 AND expires_at <= ?",
            (now_ts,),
        )
        conn.commit()
    except sqlite3.Error:
        pass
    friend = None
    # Ищем по @username, user_key, коду PA-XXXX и старым алиасам устройства.
    if code:
        friend = _find_profile_row(conn, code)
    if not friend and raw_code:
        friend = _find_profile_row(conn, raw_code)
    if not friend:
        conn.close()
        return web.json_response({"ok": False, "error": "Друг не найден"}, status=404)
    try:
        since_id = int(request.query.get("since_id") or 0)
    except (TypeError, ValueError):
        since_id = 0
    if since_id > 0:
        rows = conn.execute(
            "SELECT id,user_key,sender_nick,to_key,text,created,attachment_b64,attachment_type,duration_ms,"
            "ttl_sec,expires_at,reaction,reaction_by FROM community_messages "
            "WHERE ((user_key=? AND to_key=?) OR (user_key=? AND to_key=?)) "
            "AND id > ? AND COALESCE(deleted,0)=0 "
            "AND instr(COALESCE(hidden_for,''), ',' || ? || ',') = 0 "
            "AND (expires_at IS NULL OR expires_at = 0 OR expires_at > ?) "
            "ORDER BY id ASC LIMIT 80",
            (user_key, friend["user_key"], friend["user_key"], user_key, since_id, user_key, now_ts),
        ).fetchall()
        rows = list(reversed(rows))
    else:
        rows = conn.execute(
            "SELECT id,user_key,sender_nick,to_key,text,created,attachment_b64,attachment_type,duration_ms,"
            "ttl_sec,expires_at,reaction,reaction_by FROM community_messages "
            "WHERE ((user_key=? AND to_key=?) OR (user_key=? AND to_key=?)) "
            "AND COALESCE(deleted,0)=0 "
            "AND instr(COALESCE(hidden_for,''), ',' || ? || ',') = 0 "
            "AND (expires_at IS NULL OR expires_at = 0 OR expires_at > ?) ORDER BY id DESC LIMIT 80",
            (user_key, friend["user_key"], friend["user_key"], user_key, user_key, now_ts),
        ).fetchall()
    my_fp = _security_fingerprint(conn, user_key)
    friend_fp = _security_fingerprint(conn, friend["user_key"])
    peer_username = (friend["username"] or "").strip()
    if peer_username.upper().startswith("PA-"):
        peer_username = ""
    peer_status = _status_for(conn, friend["user_key"], friend["friend_code"], user_key)
    my_status = _status_for(conn, user_key, friend["friend_code"], friend["user_key"])
    peer_public_key = _public_key_for(conn, friend["user_key"])
    peer_avatar = _avatar_b64_for_viewer(conn, friend["user_key"], user_key)
    conn.close()
    out = [{
        "id": r["id"], "user_key": r["user_key"], "nick": html_escape(r["sender_nick"]),
        "text": html_escape(_msg_decrypt(r["text"])) if r["text"] else "",
        "created": r["created"], "mine": r["user_key"] == user_key,
        "attachment_b64": (r["attachment_b64"] or ""),
        "attachment_type": (r["attachment_type"] or "text"),
        "duration_ms": int(r["duration_ms"] or 0),
        "ttl_sec": int(r["ttl_sec"] or 0) if "ttl_sec" in r.keys() else 0,
        "expires_at": float(r["expires_at"] or 0) if "expires_at" in r.keys() else 0.0,
        "reaction": (r["reaction"] or "") if "reaction" in r.keys() else "",
        "reaction_by": (r["reaction_by"] or "") if "reaction_by" in r.keys() else "",
    } for r in reversed(rows)]
    return web.json_response({
        "ok": True, "messages": out,
        "peer_typing": bool(peer_status.get("is_typing", False)),
        "security": {
            "fingerprint": my_fp, "peer_fingerprint": friend_fp,
            "encrypted": _CRYPTO_OK,
            "note": "Переписка защищена шифрованием AES-256. Никому не передавайте коды подтверждения.",
        },
        "peer": {
            "user_key": friend["user_key"],
            "username": peer_username,
            "is_creator": _is_creator_profile_row(friend),
            "verified": bool(friend["is_verified"]),
            "is_verified": bool(friend["is_verified"]),
            "is_online": peer_status["is_online"],
            "online_label": peer_status.get("online_label", ""),
            "last_seen_at": peer_status["last_seen_at"],
            "last_seen_ts": peer_status.get("last_seen_ts", 0),
            "gender": peer_status.get("gender", ""),
            "is_typing": peer_status["is_typing"],
            "peer_typing": bool(peer_status["is_typing"]),
            "battery_pct": peer_status["battery_pct"],
            "public_key": peer_public_key,
            "avatar_url": ("data:image/jpeg;base64," + peer_avatar) if peer_avatar else "",
        },
        "you": {
            "user_key": user_key,
            "is_online": my_status["is_online"],
            "online_label": my_status.get("online_label", ""),
            "last_seen_at": my_status["last_seen_at"],
            "last_seen_ts": my_status.get("last_seen_ts", 0),
            "is_typing": my_status["is_typing"],
            "battery_pct": my_status["battery_pct"],
        },
    })


async def api_dm_react(request):
    """POST /api/dm/react — реакция на сообщение (❤️ / 🔥 / 👍 / 😂).

    Тело: {message_id: int, emoji: "❤️"}. Повторная реакция тем же эмодзи снимает её;
    другой эмодзи заменяет предыдущую. Реакция видна обоим участникам диалога.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    try:
        msg_id = int(body.get("message_id") or body.get("id") or 0)
    except (TypeError, ValueError):  # noqa: BLE001
        msg_id = 0
    emoji = str(body.get("emoji") or body.get("reaction") or "").strip()
    allowed = ("❤️", "🔥", "👍", "😂", "❤", "❤️‍🔥")
    if emoji in ("❤", "❤️‍🔥"):
        emoji = "❤️"
    if emoji and emoji not in allowed:
        return web.json_response({"ok": False, "error": "Недопустимая реакция"}, status=400)
    if not msg_id:
        return web.json_response({"ok": False, "error": "Не указан message_id"}, status=400)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        row = conn.execute(
            "SELECT id, user_key, to_key, reaction, reaction_by, expires_at FROM community_messages WHERE id=?",
            (msg_id,),
        ).fetchone()
        if not row:
            conn.close()
            return web.json_response({"ok": False, "error": "Сообщение не найдено"}, status=404)
        # Реагировать может только участник диалога.
        owner = row["user_key"] or ""
        target = row["to_key"] or ""
        if user_key not in (owner, target):
            conn.close()
            return web.json_response({"ok": False, "error": "Нет доступа к сообщению"}, status=403)
        try:
            if float(row["expires_at"] or 0) > 0 and float(row["expires_at"]) <= time.time():
                conn.execute("DELETE FROM community_messages WHERE id=?", (msg_id,))
                conn.commit()
                conn.close()
                return web.json_response({"ok": False, "error": "Сообщение уже сгорело"}, status=404)
        except (TypeError, ValueError):
            pass
        prev = row["reaction"] or ""
        prev_by = row["reaction_by"] or ""
        # Повторный тап того же пользователя тем же эмодзи — снимаем реакцию.
        if prev == emoji and prev_by == user_key:
            new_reaction, new_by = "", ""
        else:
            new_reaction, new_by = emoji, user_key
        conn.execute(
            "UPDATE community_messages SET reaction=?, reaction_by=? WHERE id=?",
            (new_reaction, new_by, msg_id),
        )
        conn.commit()
    finally:
        conn.close()
    return web.json_response({
        "ok": True, "message_id": msg_id,
        "reaction": new_reaction, "reaction_by": new_by,
    })


def _hidden_mark(conn, table, msg_id, user_key) -> bool:
    """Скрывает сообщение только для одного пользователя (scope=self).

    Колонка hidden_for хранит список ключей в формате ",key1,key2," — такой
    формат точно фильтруется через instr(..., ',key,') без ложных совпадений.
    """
    if not user_key:
        return False
    row = conn.execute(
        f"SELECT COALESCE(hidden_for,'') AS hidden_for FROM {table} WHERE id=?",
        (msg_id,),
    ).fetchone()
    if not row:
        return False
    parts = [p for p in (row["hidden_for"] or "").split(",") if p]
    if user_key not in parts:
        parts.append(user_key)
        hf = "," + ",".join(parts) + ","
        conn.execute(f"UPDATE {table} SET hidden_for=? WHERE id=?", (hf, msg_id))
        conn.commit()
    return True


async def api_message_delete(request):
    """POST /api/messages/delete — удаление сообщения для всех или только у себя.

    Тело: {message_id: int, room: "dm"|"channel"|"public"|"userchannel:<id>",
           peer?: "<код/ключ собеседника>", scope: "all"|"self"}.
    Авторизация: Bearer-токен сессии, X-Session-Token, X-User-Key или user_key.

    scope="all"  — запись помечается deleted=1 и удалённое сообщение сразу уходит
                   WebSocket-событием message_deleted участникам (у собеседника
                   баббл исчезает мгновенно). Доступно отправителю сообщения,
                   владельцу пользовательского канала (owner_key) и создателю
                   официального канала (is_creator / мастер-ключ).
    scope="self" — сообщение скрывается только для текущего пользователя
                   (hidden_for) и больше не отдаётся ему в истории.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    # Авторизация: Bearer / X-Session-Token, иначе X-User-Key / user_key.
    token = _session_token_from_request(request)
    user_key = _session_user_key(token) if token else ""
    if not user_key:
        user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    try:
        msg_id = int(body.get("message_id") or body.get("id") or 0)
    except (TypeError, ValueError):  # noqa: BLE001
        msg_id = 0
    if msg_id <= 0:
        return web.json_response({"ok": False, "error": "Не указан message_id"}, status=400)
    scope = str(body.get("scope") or "all").strip().lower()
    if scope not in ("all", "self"):
        scope = "all"
    room = str(body.get("room") or "").strip().lower()
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass

        # --- Пользовательский канал: room = "userchannel:<id>" ---
        if room.startswith("userchannel:"):
            try:
                ch_id = int(room.split(":", 1)[1])
            except (TypeError, ValueError):  # noqa: BLE001
                ch_id = 0
            row = conn.execute(
                "SELECT id, channel_id FROM channel_posts WHERE id=?", (msg_id,)
            ).fetchone()
            if not row:
                return web.json_response({"ok": False, "error": "Сообщение не найдено"}, status=404)
            ch = conn.execute(
                "SELECT owner_key FROM channels WHERE id=?",
                (ch_id or int(row["channel_id"] or 0),),
            ).fetchone()
            is_owner = bool(ch and (ch["owner_key"] or "") == user_key)
            if scope == "all":
                if not is_owner:
                    return web.json_response(
                        {"ok": False, "error": "Удалить для всех может только владелец канала"}, status=403)
                conn.execute("UPDATE channel_posts SET deleted=1 WHERE id=?", (msg_id,))
                conn.commit()
            else:
                _hidden_mark(conn, "channel_posts", msg_id, user_key)
            payload = {"type": "message_deleted", "message_id": msg_id, "room": room,
                       "scope": scope, "by": user_key}
            _ws_broadcast(list(_WS_CLIENTS.keys()) if scope == "all" else [user_key], payload)
            return web.json_response({"ok": True, "message_id": msg_id, "scope": scope, "room": room})

        # --- Официальный канал «АльтСвязь · Новости»: room = "channel" ---
        if room == "channel":
            row = conn.execute(
                "SELECT id FROM official_posts WHERE id=? AND COALESCE(deleted,0)=0", (msg_id,)
            ).fetchone()
            if not row:
                return web.json_response({"ok": False, "error": "Пост не найден"}, status=404)
            if scope == "all":
                allowed = False
                try:
                    allowed = bool(
                        _can_publish_channel(request) or _is_creator_user_key(conn, user_key)
                    )
                except Exception:  # noqa: BLE001
                    allowed = False
                if not allowed:
                    return web.json_response(
                        {"ok": False, "error": "Удалить пост в канале может только владелец канала"}, status=403)
                conn.execute("UPDATE official_posts SET deleted=1 WHERE id=?", (msg_id,))
                conn.commit()
            else:
                _hidden_mark(conn, "official_posts", msg_id, user_key)
            payload = {"type": "message_deleted", "message_id": msg_id, "room": "channel",
                       "scope": scope, "by": user_key}
            _ws_broadcast(list(_WS_CLIENTS.keys()) if scope == "all" else [user_key], payload)
            return web.json_response({"ok": True, "message_id": msg_id, "scope": scope, "room": "channel"})

        # --- Сообщение из community_messages: общий чат или личка / «Избранное» ---
        row = conn.execute(
            "SELECT id, user_key, to_key FROM community_messages WHERE id=?", (msg_id,)
        ).fetchone()
        if not row:
            return web.json_response({"ok": False, "error": "Сообщение не найдено"}, status=404)
        owner_key = row["user_key"] or ""
        target_key = row["to_key"] or ""
        is_public = not target_key
        if is_public and room != "public":
            # Клиент не указал room для общего чата — определяем по to_key.
            room = "public"
        if not is_public and user_key not in (owner_key, target_key):
            return web.json_response({"ok": False, "error": "Нет доступа к сообщению"}, status=403)
        if scope == "all":
            can_all = (owner_key == user_key)
            if not can_all and is_public:
                try:
                    can_all = bool(_is_creator_user_key(conn, user_key))
                except Exception:  # noqa: BLE001
                    can_all = False
            if not can_all:
                return web.json_response(
                    {"ok": False, "error": "Удалить для всех можно только своё сообщение"}, status=403)
            conn.execute("UPDATE community_messages SET deleted=1 WHERE id=?", (msg_id,))
            conn.commit()
        else:
            _hidden_mark(conn, "community_messages", msg_id, user_key)
        payload = {"type": "message_deleted", "message_id": msg_id,
                   "room": "public" if is_public else "dm", "scope": scope, "by": user_key}
        if is_public:
            targets = list(_WS_CLIENTS.keys()) if scope == "all" else [user_key]
        else:
            targets = [owner_key, target_key, user_key] if scope == "all" else [user_key]
        _ws_broadcast(targets, payload)
        return web.json_response({
            "ok": True, "message_id": msg_id, "scope": scope,
            "room": "public" if is_public else "dm",
        })
    finally:
        conn.close()


async def api_dm_typing(request):
    """POST /api/dm/typing — живой индикатор «✍️ печатает...» (TTL 4 сек).

    Тело: {code: "<friend_code или user_key собеседника>"}.
    """
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    raw_code = str(body.get("code") or body.get("to") or "").strip()
    code = _norm_friend_code(raw_code) or raw_code
    if not code:
        return web.json_response({"ok": False, "error": "Не указан собеседник"}, status=400)
    # chat_key = код диалога, по которому собеседник читает переписку:
    # для обычного диалога это friend_code, для «Избранного» — user_key.
    _typing_set(user_key, code)
    # Мгновенное WebSocket-уведомление собеседника: «печатает...».
    try:
        tconn = _db_conn()
        try:
            trow = _find_profile_row(tconn, code)
            from_row = tconn.execute(
                "SELECT username FROM chat_profiles WHERE user_key=? LIMIT 1", (user_key,)
            ).fetchone()
            from_username = (from_row["username"] or "").strip().lstrip("@") if from_row else ""
        finally:
            tconn.close()
        if trow and trow["user_key"] and trow["user_key"] != user_key:
            peer_key = trow["user_key"]
            _ws_broadcast(sorted(_call_identity_keys(peer_key) | {peer_key}), {
                "type": "typing",
                "from": user_key,
                "from_key": user_key,
                "from_username": from_username,
                "peer": peer_key,
            })
    except Exception:  # noqa: BLE001
        pass
    return web.json_response({"ok": True, "typing": True, "ttl_sec": _TYPING_TTL_SEC})


async def api_dm_threads(request):
    """GET /api/dm/threads — список личных диалогов с последним сообщением,
    онлайн-статусом и полем peer_typing (печатает ли собеседник прямо сейчас)."""
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        rows = conn.execute(
            "SELECT pf.user_key, pf.nickname, pf.username, pf.display_name, pf.friend_code, "
            "pf.is_verified, pf.last_seen_ts, pf.last_seen_at, pf.avatar_b64 "
            "FROM chat_friends f JOIN chat_profiles pf ON pf.user_key=f.friend_key "
            "WHERE f.user_key=?",
            (user_key,),
        ).fetchall()
        rows = _dedup_people_rows(rows)
        out = []
        for r in rows:
            fk = r["user_key"]
            fc = r["friend_code"] or ""
            st = _status_for(conn, fk, fc, user_key)
            try:
                last = conn.execute(
                    "SELECT id, user_key, text, created, attachment_type FROM community_messages "
                    "WHERE ((user_key=? AND to_key=?) OR (user_key=? AND to_key=?)) "
                    "AND (expires_at IS NULL OR expires_at = 0 OR expires_at > ?) "
                    "ORDER BY id DESC LIMIT 1",
                    (user_key, fk, fk, user_key, time.time()),
                ).fetchone()
            except sqlite3.Error:
                last = None
            # Список диалогов = только реальные переписки (хотя бы 1 сообщение).
            if last is None:
                continue
            out.append({
                "user_key": fk,
                "code": fc,
                "username": r["username"] or "",
                "display_name": html_escape(r["display_name"] or r["nickname"] or r["username"] or ""),
                "nick": html_escape(r["nickname"] or r["display_name"] or r["username"] or ""),
                "is_online": st.get("is_online", False),
                "online_label": st.get("online_label", ""),
                "last_seen_at": st.get("last_seen_at", 0),
                "last_seen_ts": st.get("last_seen_ts", 0),
                "is_typing": st.get("is_typing", False),
                "peer_typing": bool(st.get("is_typing", False)),
                "verified": bool(r["is_verified"]),
                "is_verified": bool(r["is_verified"]),
                "last_message": {
                    "id": last["id"],
                    "text": html_escape(_msg_decrypt(last["text"] or "")) if last["text"] else "",
                    "mine": bool(last and last["user_key"] == user_key),
                    "created": last["created"] if last else "",
                    "attachment_type": (last["attachment_type"] or "text") if last else "text",
                } if last else None,
            })
        out.sort(key=lambda t: -float(t.get("last_seen_ts") or 0))
    finally:
        conn.close()
    return web.json_response({"ok": True, "threads": out, "count": len(out)})


async def api_e2ee_backup_key(request):
    """POST /api/e2ee/backup_key — сохранить зашифрованный бэкап приватного ключа.

    Клиент шифрует приватный ключ E2EE мастер-ключом из пароля
    (PBKDF2-SHA256 -> AES-256-GCM) и присылает Base64-блоб. Сервер не может
    его расшифровать, но вернёт при входе на новом устройстве.
    Тело: {encrypted_key_backup: "..."}.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    token = _session_token_from_request(request)
    user_key = _session_user_key(token) if token else ""
    if not user_key or user_key == "guest":
        user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    blob = str(body.get("encrypted_key_backup") or body.get("backup") or "").strip()
    if not blob or len(blob) > 4096:
        return web.json_response({"ok": False, "error": "Некорректный бэкап ключа"}, status=400)
    if not re.match(r"^[A-Za-z0-9+/=_.:-]+$", blob):
        return web.json_response({"ok": False, "error": "Некорректный формат бэкапа"}, status=400)
    conn = _db_conn()
    try:
        ok = _save_encrypted_key_backup(conn, user_key, blob)
        stored = _encrypted_key_backup_for(conn, user_key) if ok else ""
    finally:
        conn.close()
    if not ok:
        return web.json_response({"ok": False, "error": "Не удалось сохранить бэкап"}, status=500)
    return web.json_response({
        "ok": True, "encrypted_key_backup": stored, "saved": True,
        "note": "Бэкап ключа E2EE сохранён в облаке",
    })


async def api_users_search(request):
    """GET /api/users/search?q=... — мгновенный поиск людей по @username и имени.

    Частичное совпадение без учёта регистра (LIKE %q%); при пустом запросе
    возвращает всех пользователей (включая только что зарегистрированных).
    """
    return await api_chat_search(request)


async def api_keys_publish(request):
    """POST /api/keys/publish — сохраняет публичный ключ устройства пользователя
    для сквозного шифрования личных переписок (ECDH P-256 + AES-256-GCM).
    Тело: {public_key: base64(X.509 SubjectPublicKeyInfo)}. Закрытый ключ
    никогда не покидает устройство."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Нужен вход в аккаунт"}, status=401)
    public_key = (body.get("public_key") or "").strip()
    if not public_key or len(public_key) > 1024:
        return web.json_response({"ok": False, "error": "Некорректный публичный ключ"}, status=400)
    # Допускаем только base64 (X.509 SPKI для EC P-256 обычно ~124 символа).
    if not re.match(r"^[A-Za-z0-9+/=]+$", public_key):
        return web.json_response({"ok": False, "error": "Некорректный формат ключа"}, status=400)
    try:
        raw = base64.b64decode(public_key)
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Ключ не декодируется"}, status=400)
    if len(raw) < 32 or len(raw) > 512:
        return web.json_response({"ok": False, "error": "Недопустимая длина ключа"}, status=400)
    conn = _db_conn()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO users(user_key, created) VALUES(?,?)",
            (user_key, datetime.now().isoformat()),
        )
        conn.execute("UPDATE users SET public_key=? WHERE user_key=?", (public_key, user_key))
        conn.commit()
    finally:
        conn.close()
    return web.json_response({"ok": True, "public_key": public_key})


async def api_security_fingerprint(request):
    """Возвращает 8-значный Security Fingerprint текущего профиля (защита от подмены)."""
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    conn = _db_conn()
    _ensure_profile(conn, user_key)
    fp = _security_fingerprint(conn, user_key)
    username = conn.execute(
        "SELECT username FROM chat_profiles WHERE user_key=?", (user_key,)
    ).fetchone()
    conn.close()
    return web.json_response({
        "ok": True, "fingerprint": fp, "encrypted": _CRYPTO_OK,
        "username": (username["username"] if username else "") or "",
    })


# ---------------------------------------------------------------------------
# Официальный канал «АльтСвязь · Новости»
# ---------------------------------------------------------------------------
def _can_publish_channel(request) -> bool:
    """Официальный канал может вести только создатель.

    Доступ открыт тремя способами:
      * мастер-ключ (X-Owner-Key, активированный ранее либо в этом запросе);
      * аккаунты создателя rodion_dev / rod_2027 (по @username профиля запроса).
    """
    if _is_owner_for(request):
        return True
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key and user_key != "guest":
        conn = _db_conn()
        try:
            row = conn.execute(
                "SELECT username FROM chat_profiles WHERE user_key=?", (user_key,)
            ).fetchone()
        finally:
            conn.close()
        if row and row["username"]:
            if row["username"].strip().lower() in CREATOR_USERNAMES:
                return True
    return False


async def api_channel_posts_get(request):
    """Лента официального канала (от нового к старому).

    При пустой таблице автоматически создаёт приветственный пост от создателя.
    """
    user_key, _fp, _ip = _resolve_identity(request)
    # Стартовое наполнение канала: 3 приветственных поста.
    welcome_posts = (
        "🚀 Добро пожаловать в АльтСвязь! Быстрый и защищённый мессенджер без привязки к номеру телефона: "
        "личные диалоги, голосовые и видеокружочки, аудио- и видеозвонки, а также встроенный ИИ-Напарник.",
        "🔒 Сквозное шифрование E2EE: ваши личные переписки защищены шифрованием ECDH + AES-256-GCM "
        "прямо на устройствах — доступ к тексту есть только у вас и собеседника.",
        "💡 Полезные советы: делитесь своим @username или QR-кодом из раздела «Настройки», "
        "чтобы друзья находили вас за секунду.",
    )
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        rows_all = conn.execute(
            "SELECT id,text,created_at,attachment_b64,attachment_type,"
            "COALESCE(deleted,0) AS deleted, COALESCE(hidden_for,'') AS hidden_for "
            "FROM official_posts ORDER BY id DESC"
        ).fetchall()
        legacy_welcome = (
            len(rows_all) == 1
            and (rows_all[0]["text"] or "").strip().startswith(
                "Добро пожаловать в официальный канал «АльтСвязь · Новости»!"
            )
        )
        if not rows_all or legacy_welcome:
            if legacy_welcome:
                conn.execute("DELETE FROM official_posts WHERE id=?", (rows_all[0]["id"],))
            now_ms = int(time.time() * 1000)
            # Вставляем в обратном порядке, чтобы лента (id DESC) начиналась с поста №1.
            for idx, post_text in enumerate(reversed(welcome_posts)):
                conn.execute(
                    "INSERT INTO official_posts(text,created_at,attachment_b64,attachment_type) VALUES(?,?,?,?)",
                    (post_text, now_ms + idx, "", "text"),
                )
            conn.commit()
            rows_all = conn.execute(
                "SELECT id,text,created_at,attachment_b64,attachment_type,"
                "COALESCE(deleted,0) AS deleted, COALESCE(hidden_for,'') AS hidden_for "
                "FROM official_posts ORDER BY id DESC"
            ).fetchall()
    finally:
        conn.close()
    # Читатели не видят удалённые для всех посты и посты, скрытые лично для них.
    viewer_token = "," + (user_key or "") + ","
    rows = [
        r for r in rows_all
        if not int(r["deleted"] or 0) and viewer_token not in (r["hidden_for"] or "")
    ]
    out = [{
        "id": r["id"],
        "text": html_escape(r["text"] or ""),
        "created_at": int(r["created_at"] or 0),
        "attachment_b64": r["attachment_b64"] or "",
        "attachment_type": (r["attachment_type"] or "text"),
        "author_name": "АльтСвязь · Новости",
        "author_username": "altsvyaz",
        "author_key": "official_channel",
        "author_avatar": "",
    } for r in rows]
    return web.json_response({
        "ok": True, "posts": out,
        "channel": {"title": "АльтСвязь · Новости", "verified": True, "is_verified": True},
    })


async def api_channel_posts_post(request):
    """Публикация нового поста о выходе обновлений. Только для создателя.

    Проверка: мастер-ключ (X-Owner-Key, активированный ранее или в этом
    запросе) или аккаунты rodion_dev / rod_2027. Остальным — 403.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    text = (body.get("text") or "").strip()
    attachment_b64 = (body.get("attachment_b64") or "").strip()
    attachment_type = (body.get("attachment_type") or "text").strip().lower()
    if attachment_type not in ("image",):
        attachment_type = "text"
    if attachment_type == "image":
        if attachment_b64.startswith("data:") and "," in attachment_b64:
            attachment_b64 = attachment_b64.partition(",")[2].strip()
        if not attachment_b64:
            attachment_type = "text"
        elif len(attachment_b64) > 180000:
            return web.json_response({"ok": False, "error": "Фото слишком большое"}, status=413)
    else:
        attachment_b64 = ""
    if not text and not (attachment_type == "image" and attachment_b64):
        return web.json_response({"ok": False, "error": "Пустой текст поста"}, status=400)
    if len(text) > 3000:
        return web.json_response({"ok": False, "error": "Пост слишком длинный (макс. 3000 символов)"}, status=400)

    # Принимаем мастер-ключ в теле (как в /api/set_owner_key) или заголовком.
    master_key = (body.get("owner_key") or (request.headers.get("X-Owner-Key") or "")).strip()
    if master_key and OWNER_KEY and hmac.compare_digest(master_key, OWNER_KEY):
        _set_owner_flag(True)
    if not _can_publish_channel(request):
        return web.json_response(
            {"ok": False, "error": "Публиковать новости может только создатель АльтСвязь"}, status=403)

    now_ms = int(time.time() * 1000)
    conn = _db_conn()
    try:
        _run_migrations(conn)
        conn.execute(
            "INSERT INTO official_posts(text,created_at,attachment_b64,attachment_type) VALUES(?,?,?,?)",
            (text, now_ms, attachment_b64, attachment_type),
        )
        conn.commit()
        post_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    finally:
        conn.close()
    return web.json_response({"ok": True, "post": {"id": post_id, "text": html_escape(text),
                                                    "created_at": now_ms,
                                                    "attachment_b64": attachment_b64,
                                                    "attachment_type": attachment_type,
                                                    "author_name": "АльтСвязь · Новости",
                                                    "author_username": "altsvyaz",
                                                    "author_key": "official_channel",
                                                    "author_avatar": ""}})


# ---------------------------------------------------------------------------
# Онлайн-статусы + каналы (создание пользовательских каналов)
# ---------------------------------------------------------------------------
async def api_chat_ping(request):
    """Фиксирует заход пользователя: обновляет last_seen_at, battery_pct,
    typing_state (TTL 5 сек)."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    try:
        battery = int(body.get("battery_pct", -1))
    except Exception:  # noqa: BLE001
        battery = -1
    if battery < -1:
        battery = -1
    if battery > 100:
        battery = 100
    typing_to = (body.get("typing_to") or "").strip()
    conn = _db_conn()
    try:
        _ensure_profile(conn, user_key)
        now_ts = time.time()
        try:
            conn.execute(
                "UPDATE chat_profiles SET last_seen_at=?, last_seen_ts=?, battery_pct=?, is_online=1 "
                "WHERE user_key=?",
                (int(now_ts), now_ts, battery, user_key),
            )
        except sqlite3.Error:
            conn.execute(
                "UPDATE chat_profiles SET last_seen_at=?, last_seen_ts=?, battery_pct=? WHERE user_key=?",
                (int(now_ts), now_ts, battery, user_key),
            )
        conn.commit()
    finally:
        conn.close()
    _PRESENCE_TOUCH[user_key] = time.time()
    if typing_to:
        _typing_set(user_key, typing_to)
    return web.json_response({"ok": True})


async def api_chat_offline(request):
    """Сброс онлайн-флага: last_seen_at = now - 65, typing_state очищается."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    conn = _db_conn()
    try:
        _ensure_profile(conn, user_key)
        off_ts = time.time()
        try:
            conn.execute(
                "UPDATE chat_profiles SET is_online=0, last_seen_at=?, last_seen_ts=? WHERE user_key=?",
                (int(off_ts), off_ts, user_key),
            )
        except sqlite3.Error:
            conn.execute(
                "UPDATE chat_profiles SET last_seen_at=?, last_seen_ts=? WHERE user_key=?",
                (int(off_ts), off_ts, user_key),
            )
        conn.commit()
    finally:
        conn.close()
    _PRESENCE_TOUCH[user_key] = 0.0
    _typing_clear(user_key)
    return web.json_response({"ok": True, "is_online": False, "last_seen_ts": off_ts})


async def api_presence_ping(request):
    """Живой статус «в сети»: обновляет last_seen_ts авторизованного пользователя."""
    try:
        await request.json()
    except Exception:  # noqa: BLE001
        pass
    token = _session_token_from_request(request)
    token_hash = _session_token_hash(token) if token else ""
    user_key = _session_user_key(token) if token else ""
    if not user_key:
        user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать пользователя"}, status=400)
    now = time.time()
    conn = _db_conn()
    try:
        _ensure_profile(conn, user_key)
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        try:
            conn.execute(
                "UPDATE chat_profiles SET is_online=1, last_seen_ts=?, last_seen_at=? WHERE user_key=?",
                (now, int(now), user_key),
            )
        except sqlite3.Error:
            conn.execute(
                "UPDATE chat_profiles SET last_seen_ts=?, last_seen_at=? WHERE user_key=?",
                (now, int(now), user_key),
            )
        if token_hash:
            try:
                conn.execute("UPDATE auth_sessions SET last_active=? WHERE token=?", (now, token_hash))
            except sqlite3.Error:
                pass
        conn.commit()
    finally:
        conn.close()
    _PRESENCE_TOUCH[user_key] = now
    return web.json_response({
        "ok": True, "user_key": user_key, "ts": now, "is_online": True, "online_label": "в сети",
    })


async def api_presence_offline(request):
    """Переводит пользователя в офлайн: last_seen_ts = time.time() - 40,
    чтобы статус сразу стал «был(а) только что»."""
    try:
        await request.json()
    except Exception:  # noqa: BLE001
        pass
    token = _session_token_from_request(request)
    user_key = _session_user_key(token) if token else ""
    if not user_key:
        user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать пользователя"}, status=400)
    off_ts = time.time()
    conn = _db_conn()
    try:
        _ensure_profile(conn, user_key)
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        try:
            conn.execute(
                "UPDATE chat_profiles SET is_online=0, last_seen_ts=?, last_seen_at=? WHERE user_key=?",
                (off_ts, int(off_ts), user_key),
            )
        except sqlite3.Error:
            conn.execute(
                "UPDATE chat_profiles SET last_seen_ts=?, last_seen_at=? WHERE user_key=?",
                (off_ts, int(off_ts), user_key),
            )
        conn.commit()
    finally:
        conn.close()
    _PRESENCE_TOUCH[user_key] = 0.0
    try:
        _typing_clear(user_key)
    except Exception:  # noqa: BLE001
        pass
    return web.json_response({"ok": True, "user_key": user_key, "ts": off_ts, "is_online": False})


async def api_devices_list(request):
    """Список активных устройств/сеансов текущего пользователя (/api/devices)."""
    token = _session_token_from_request(request)
    token_hash = _session_token_hash(token) if token else ""
    user_key = _session_user_key(token) if token else ""
    if not user_key:
        user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    now = time.time()
    current_model = (request.headers.get("X-Device-Model") or "").strip()[:120]
    current_os = (request.headers.get("X-Device-OS") or "").strip()[:80]
    conn = _db_conn()
    devices = []
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        _ensure_profile(conn, user_key)
        rows = conn.execute(
            "SELECT token, device_fp, device_model, device_os, ip, city, created, expires, last_active, revoked "
            "FROM auth_sessions WHERE user_key=? AND revoked=0",
            (user_key,),
        ).fetchall()
        seen = set()
        for r in rows:
            exp = r["expires"] or ""
            if exp:
                try:
                    if datetime.fromisoformat(exp) < datetime.now():
                        continue
                except Exception:  # noqa: BLE001
                    pass
            th = r["token"] or ""
            if not th or th in seen:
                continue
            seen.add(th)
            is_cur = bool(token_hash) and hmac.compare_digest(th, token_hash)
            last_active = float(r["last_active"] or 0)
            if is_cur and last_active <= 0:
                last_active = now
            online, label, ts_out = _online_label_for(last_active)
            if is_cur:
                online, label = True, "в сети"
            model = (r["device_model"] or "").strip()
            os_ver = (r["device_os"] or "").strip()
            if is_cur:
                if not model:
                    model = current_model
                if not os_ver:
                    os_ver = current_os
            devices.append({
                "id": th[:12],
                "device": model or "Смартфон",
                "os": os_ver,
                "ip": (r["ip"] or "").strip() or (_client_ip(request) if is_cur else ""),
                "city": (r["city"] or "").strip() or (_geo_city_for_ip(_client_ip(request)) if is_cur else ""),
                "created": r["created"] or "",
                "last_seen_ts": ts_out or last_active or now,
                "is_online": online,
                "online_label": label,
                "is_current": is_cur,
                "badge": "Это устройство" if is_cur else "",
            })
        if not devices:
            ip = _client_ip(request)
            st = _status_for(conn, user_key, "", user_key)
            devices.append({
                "id": "current",
                "device": current_model or "Смартфон",
                "os": current_os,
                "ip": ip,
                "city": _geo_city_for_ip(ip),
                "created": "",
                "last_seen_ts": st.get("last_seen_ts") or now,
                "is_online": True,
                "online_label": "в сети",
                "is_current": True,
                "badge": "Это устройство",
            })
    finally:
        conn.close()
    devices.sort(key=lambda d: (not d.get("is_current"), -(float(d.get("last_seen_ts") or 0))))
    return web.json_response({"ok": True, "devices": devices, "count": len(devices)})


LINK_CODE_TTL_SEC = 180


async def api_devices_link_init(request):
    """POST /api/devices/link_init — создать сессию привязки нового устройства.

    Вызывается с экрана входа на НОВОМ устройстве (авторизация не требуется):
    создаёт одноразовый 6-значный код на 180 секунд. QR-код содержит данные
    `altsvyaz://link?code=NNNNNN`. Если запрос уже авторизован (старое
    устройство), код всё равно создаётся и может быть подтверждён с него же.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    token = _session_token_from_request(request)
    user_key = _session_user_key(token) if token else ""
    if not user_key or user_key == "guest":
        user_key = ""
    now = time.time()
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        # Чистим просроченные и старые pending-коды.
        try:
            conn.execute(
                "UPDATE device_link_codes SET status='expired' "
                "WHERE status='pending' AND expires_at > 0 AND expires_at < ?",
                (now,),
            )
            if user_key:
                conn.execute(
                    "DELETE FROM device_link_codes WHERE owner_key=? AND status='pending'",
                    (user_key,),
                )
        except sqlite3.Error:
            pass
        code = ""
        rnd = random.SystemRandom()
        for _ in range(20):
            cand = f"{rnd.randrange(100000, 1000000)}"
            exists = conn.execute(
                "SELECT 1 FROM device_link_codes WHERE code=?", (cand,)
            ).fetchone()
            if not exists:
                code = cand
                break
        if not code:
            return web.json_response({"ok": False, "error": "Не удалось создать код"}, status=500)
        exp = now + LINK_CODE_TTL_SEC
        conn.execute(
            "INSERT INTO device_link_codes(code, owner_key, created_at, expires_at, status, attempts) "
            "VALUES(?,?,?,?,'pending',0)",
            (code, user_key, datetime.now().isoformat(), exp),
        )
        conn.commit()
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "code": code,
        "qr_data": f"altsvyaz://login?code={code}",
        "expires_at": exp,
        "expires_in_seconds": LINK_CODE_TTL_SEC,
        "ttl_sec": LINK_CODE_TTL_SEC,
    })


async def api_devices_link_poll(request):
    """GET /api/devices/link_poll?code=NNNNNN — опрос статуса привязки (новое устройство).

    pending -> ждём подтверждения; confirmed -> одноразово выдаём session_token,
    профиль и encrypted_key_backup (чтобы E2EE-история сразу читалась на новом
    устройстве); expired / consumed / not_found -> ошибка.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "status": "rate_limited", "error": rate_err}, status=429)
    code = (request.query.get("code") or "").strip()
    code = re.sub(r"\D", "", code)[:6]
    if not re.fullmatch(r"\d{6}", code):
        return web.json_response({"ok": False, "status": "invalid", "error": "Некорректный код"}, status=400)
    now = time.time()
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        row = conn.execute(
            "SELECT code, owner_key, status, expires_at, attempts, consumed_by FROM device_link_codes WHERE code=?",
            (code,),
        ).fetchone()
        if not row:
            return web.json_response({"ok": False, "status": "not_found"})
        status = (row["status"] or "pending")
        exp = float(row["expires_at"] or 0)
        if exp and now > exp and status == "pending":
            try:
                conn.execute("UPDATE device_link_codes SET status='expired' WHERE code=?", (code,))
                conn.commit()
            except sqlite3.Error:
                pass
            return web.json_response({"ok": False, "status": "expired"})
        if status == "consumed":
            return web.json_response({"ok": False, "status": "consumed"})
        if status == "pending":
            return web.json_response({
                "ok": True, "status": "pending",
                "expires_in_seconds": max(0, int(exp - now)) if exp else 0,
            })
        if status != "confirmed":
            return web.json_response({"ok": False, "status": status})
        # confirmed — выдаём сессию новому устройству (один раз).
        owner_key = row["owner_key"] or ""
        if not owner_key:
            return web.json_response({"ok": False, "status": "not_found"})
        prow = conn.execute(
            "SELECT username, display_name, nickname, is_verified, is_pro, recovery_code "
            "FROM chat_profiles WHERE user_key=?", (owner_key,)
        ).fetchone()
        owner_username = (prow["username"] if prow else "") or ""
        owner_display = (prow["display_name"] if prow else "") or (prow["nickname"] if prow else "") or owner_username
        device_fp = (request.headers.get("X-Device-FP") or "").strip()[:80] or ("link-" + uuid.uuid4().hex[:16])
        device_model = (request.headers.get("X-Device-Model") or "").strip()[:120]
        device_os = (request.headers.get("X-Device-OS") or "").strip()[:80]
        try:
            token = _issue_session(owner_key, owner_username, "", request=None,
                                   device_model=device_model, device_os=device_os)
        except Exception:  # noqa: BLE001
            token = ""
        if not token:
            return web.json_response({"ok": False, "status": "error", "error": "Не удалось создать сессию"}, status=500)
        # Привязываем устройство к владельцу (device_aliases / devices).
        try:
            conn.execute(
                "INSERT OR REPLACE INTO device_aliases(alias, user_key, device_fp, ip_hash, seen_at) VALUES(?,?,?,?,?)",
                ("link_" + uuid.uuid4().hex[:12], owner_key, device_fp, _ip_hash(request), datetime.now().isoformat()),
            )
            conn.execute(
                "INSERT INTO devices(device_fp, user_key, ip_hash, ip_subnet, first_seen) "
                "VALUES(?,?,?,?,?) ON CONFLICT(device_fp) DO UPDATE SET user_key=excluded.user_key",
                (device_fp, owner_key, _ip_hash(request), _ip_subnet(_client_ip(request)), datetime.now().isoformat()),
            )
        except sqlite3.Error:
            pass
        try:
            conn.execute(
                "UPDATE device_link_codes SET status='consumed', consumed_by=?, consumed_at=? WHERE code=?",
                (device_fp, datetime.now().isoformat(), code),
            )
            conn.commit()
        except sqlite3.Error:
            pass
        av = _avatar_b64_for(conn, owner_key)
        key_backup = _encrypted_key_backup_for(conn, owner_key)
        recovery_code = (prow["recovery_code"] if prow else "") or ""
        if not recovery_code:
            try:
                recovery_code = _ensure_recovery_code(conn, owner_key)
            except Exception:  # noqa: BLE001
                recovery_code = ""
        vfields = {}
        try:
            vfields = _verification_fields(conn, owner_key, owner_display)
        except Exception:  # noqa: BLE001
            pass
        is_pro = bool(prow["is_pro"]) if prow else False
        is_verified = bool(prow["is_verified"]) if prow else False
        public_key = _public_key_for(conn, owner_key)
        return web.json_response({
            "ok": True, "status": "confirmed",
            "session_token": token,
            "token": token,
            "user_key": owner_key,
            "username": owner_username,
            "display_name": html_escape(owner_display),
            "avatar": av,
            "avatar_b64": av,
            "avatar_url": ("data:image/jpeg;base64," + av) if av else "",
            "is_pro": is_pro,
            "verified": is_verified,
            "is_verified": is_verified,
            "recovery_code": recovery_code,
            "encrypted_key_backup": key_backup,
            "public_key": public_key,
            "profile": {
                "user_key": owner_key,
                "username": owner_username,
                "display_name": html_escape(owner_display),
                "nickname": html_escape(owner_display),
                "avatar": av,
                "avatar_b64": av,
                "avatar_url": ("data:image/jpeg;base64," + av) if av else "",
                "is_pro": is_pro,
                "verified": is_verified,
                "is_verified": is_verified,
                **vfields,
            },
            **vfields,
            "note": "Устройство подключено",
        })
    finally:
        conn.close()


async def api_devices_link_confirm(request):
    """POST /api/devices/link_confirm — подтверждение входа с авторизованного телефона.

    Тело: {code}. Требуется вход (session_token). Телефон может подтвердить
    любой pending-код (обычно отсканированный камерой или введённый вручную),
    после чего новый девайс получит сессию и профиль через link_poll.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    token = _session_token_from_request(request)
    user_key = _session_user_key(token) if token else ""
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    raw_code = str(body.get("code") or "").strip()
    # Принимаем и 6 цифр, и ссылку/строку altsvyaz://link?code=NNNNNN.
    m = re.search(r"(\d{6})", raw_code)
    code = m.group(1) if m else raw_code
    if not re.fullmatch(r"\d{6}", code):
        return web.json_response({"ok": False, "status": "invalid", "error": "Некорректный код"}, status=400)
    now = time.time()
    conn = _db_conn()
    try:
        row = conn.execute(
            "SELECT code, owner_key, status, expires_at FROM device_link_codes WHERE code=?", (code,)
        ).fetchone()
        if not row:
            return web.json_response({"ok": False, "status": "not_found", "error": "Код не найден"}, status=404)
        status = (row["status"] or "pending")
        exp = float(row["expires_at"] or 0)
        if exp and now > exp and status == "pending":
            conn.execute("UPDATE device_link_codes SET status='expired' WHERE code=?", (code,))
            conn.commit()
            return web.json_response({"ok": False, "status": "expired", "error": "Код истёк"})
        if status == "confirmed" and row["owner_key"] == user_key:
            return web.json_response({"ok": True, "status": "confirmed", "note": "Уже подтверждено"})
        if status == "consumed":
            return web.json_response({"ok": False, "status": "consumed", "error": "Код уже использован"}, status=409)
        if status != "pending":
            return web.json_response({"ok": False, "status": status, "error": f"Код уже {status}"}, status=409)
        conn.execute(
            "UPDATE device_link_codes SET status='confirmed', owner_key=? WHERE code=?",
            (user_key, code),
        )
        conn.commit()
    finally:
        conn.close()
    return web.json_response({
        "ok": True, "status": "confirmed", "code": code,
        "user_key": user_key, "note": "Устройство подтверждено",
    })


async def api_devices_terminate_others(request):
    """Завершает все остальные сеансы пользователя, кроме текущего."""
    token = _session_token_from_request(request)
    token_hash = _session_token_hash(token) if token else ""
    user_key = _session_user_key(token) if token else ""
    if not user_key:
        user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        if token_hash:
            cur = conn.execute(
                "UPDATE auth_sessions SET revoked=1 WHERE user_key=? AND revoked=0 AND token!=?",
                (user_key, token_hash),
            )
        else:
            cur = conn.execute(
                "UPDATE auth_sessions SET revoked=1 WHERE user_key=? AND revoked=0",
                (user_key,),
            )
        terminated = int(cur.rowcount or 0)
        conn.commit()
    finally:
        conn.close()
    _SESSION_CACHE.clear()
    return web.json_response({
        "ok": True, "terminated": terminated,
        "note": "Все остальные сеансы завершены",
    })


def _channel_out(r, conn, user_key=""):
    posts = conn.execute(
        "SELECT id,text,created_at FROM channel_posts WHERE channel_id=? "
        "AND COALESCE(deleted,0)=0 "
        "AND instr(COALESCE(hidden_for,''), ',' || ? || ',') = 0 "
        "ORDER BY id DESC LIMIT 60",
        (r["id"], user_key or ""),
    ).fetchall()
    owner_verified = False
    try:
        prow = conn.execute(
            "SELECT is_verified FROM chat_profiles WHERE user_key=?", (r["owner_key"] or "",)
        ).fetchone()
        owner_verified = bool(prow["is_verified"]) if prow else False
    except sqlite3.Error:
        owner_verified = False
    return {
        "id": r["id"],
        "title": html_escape(r["title"] or ""),
        "description": html_escape(r["description"] or ""),
        "owner_key": r["owner_key"] or "",
        "verified": owner_verified,
        "is_verified": owner_verified,
        "created_at": int(r["created_at"] or 0),
        "posts": [{"id": p["id"], "text": html_escape(p["text"] or ""),
                   "created_at": int(p["created_at"] or 0)} for p in posts],
    }


async def api_channels_catalog_get(request):
    """GET /api/channels/catalog — публичный каталог для кнопки «🔍 Поиск каналов».

    Всегда возвращает официальный канал «АльтСвязь · Новости» с реальным
    счётчиком подписчиков (channel_subscribers, channel_id=0) и признаком
    is_creator, а также публичные пользовательские каналы (с фильтром ?q=).
    """
    user_key, _fp, _ip = _resolve_identity(request)
    q = (request.query.get("q") or "").strip().lower()
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        official = _official_channel_info(conn, user_key)
        if q:
            like = f"%{q}%"
            rows = conn.execute(
                "SELECT id,owner_key,title,description,created_at FROM channels "
                "WHERE LOWER(title) LIKE ? OR LOWER(description) LIKE ? "
                "ORDER BY id DESC LIMIT 100",
                (like, like),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id,owner_key,title,description,created_at FROM channels "
                "ORDER BY id DESC LIMIT 100"
            ).fetchall()
        out = []
        for r in rows:
            item = _channel_out(r, conn, user_key)
            # Для пользовательских каналов отдельный счётчик подписчиков пока не ведётся.
            item["subscribers"] = 0
            out.append(item)
    finally:
        conn.close()
    return web.json_response({"ok": True, "official": official, "channels": out})


async def api_channels_get(request):
    """Пользовательские каналы: свои — без запроса, остальные — только через поиск ?q=..."""
    user_key, _fp, _ip = _resolve_identity(request)
    q = (request.query.get("q") or "").strip().lower()
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        if q:
            like = f"%{q}%"
            rows = conn.execute(
                "SELECT id,owner_key,title,description,created_at FROM channels "
                "WHERE LOWER(title) LIKE ? OR LOWER(description) LIKE ? "
                "ORDER BY id DESC LIMIT 50",
                (like, like),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id,owner_key,title,description,created_at FROM channels "
                "WHERE owner_key=? ORDER BY id DESC LIMIT 50",
                (user_key,),
            ).fetchall()
        out = [_channel_out(r, conn, user_key) for r in rows]
    finally:
        conn.close()
    return web.json_response({"ok": True, "channels": out})


async def api_channels_post(request):
    """Создание нового канала от текущего пользователя."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    title = (body.get("title") or "").strip()[:120]
    desc = (body.get("description") or "").strip()[:400]
    if not title:
        return web.json_response({"ok": False, "error": "Заголовок канала обязателен"}, status=400)
    conn = _db_conn()
    try:
        _ensure_profile(conn, user_key)
        cur = conn.execute(
            "INSERT INTO channels(owner_key,title,description,created_at) VALUES(?,?,?,?)",
            (user_key, title, desc, int(time.time() * 1000)),
        )
        conn.commit()
        channel_id = cur.lastrowid
        row = conn.execute(
            "SELECT id,owner_key,title,description,created_at FROM channels WHERE id=?",
            (channel_id,),
        ).fetchone()
        out = _channel_out(row, conn, user_key)
    finally:
        conn.close()
    return web.json_response({"ok": True, "channel": out})


async def api_chat_profile_avatar(request):
    """Загрузка фото-аватарки текущего пользователя (JPEG base64, до 512 КБ).

    Сохраняется в колонку avatar_b64 таблицы chat_profiles (с автомиграцией).
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    b64 = (body.get("avatar") or "").strip()
    if not b64:
        return web.json_response({"ok": False, "error": "Нет данных фото"}, status=400)
    # Возможно "data:<mime>;base64,..." префикс — отрезаем при наличии.
    if b64.startswith("data:") and "," in b64:
        _, _, b64 = b64.partition(",")
        b64 = b64.strip()
    if len(b64) > 512 * 1024 + 2048:  # допустимая доп. битность base64 к 512 КБ
        return web.json_response({"ok": False, "error": "Фото слишком большое (макс. 512 КБ)"}, status=413)
    try:
        raw = base64.b64decode(b64, validate=False)
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректные данные фото"}, status=400)
    if len(raw) > 512 * 1024:
        return web.json_response({"ok": False, "error": "Фото слишком большое (макс. 512 КБ)"}, status=413)
    conn = _db_conn()
    try:
        _ensure_profile(conn, user_key)
        _run_migrations(conn)
        _store_user_avatar(conn, user_key, raw)
        conn.commit()
    finally:
        conn.close()
    return web.json_response({"ok": True, "note": "Аватар обновлён"})


# ---------------------------------------------------------------------------
# Отзывы
# ---------------------------------------------------------------------------
_SEED_REVIEWS = [
    {"nick": "Алексей", "stars": 5, "text": "Собрал сайт-визитку за вечер — раньше на это уходила неделя. Интерфейс простой, всё работает локально."},
    {"nick": "Марина", "stars": 5, "text": "Пользуюсь неделю, делаю карточки для WB. Программа сама подставляет SEO-тексты и фото. Время на рутину сократилось вдвое."},
    {"nick": "Дмитрий", "stars": 4, "text": "Отличная сборка для маркетплейсов и ботов. Несколько раз пересобирал проект под свой стиль — никаких нареканий."},
]


async def api_reviews_get(request):
    conn = _db_conn()
    rows = conn.execute(
        "SELECT nickname,stars,text,created FROM app_reviews ORDER BY stars DESC, id DESC LIMIT 50"
    ).fetchall()
    conn.close()
    if not rows:
        return web.json_response({"ok": True, "reviews": [
            {"nick": r["nick"], "stars": r["stars"], "text": r["text"], "created": ""}
            for r in _SEED_REVIEWS
        ]})
    return web.json_response({"ok": True, "reviews": [
        {"nick": html_escape(r["nickname"] or "Пользователь"), "stars": r["stars"],
         "text": html_escape(r["text"] or ""), "created": r["created"]}
        for r in rows
    ]})


async def api_reviews_post(request):
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    try:
        stars = int(body.get("stars") or 0)
    except (TypeError, ValueError):  # noqa: BLE001
        stars = 0
    if stars < 1 or stars > 5:
        return web.json_response({"ok": False, "error": "Оценка должна быть от 1 до 5"}, status=400)
    text = html_escape((body.get("text") or "").strip())[:2000]
    conn = _db_conn()
    profile = _ensure_profile(conn, user_key)
    conn.execute(
        "INSERT INTO app_reviews(user_key,nickname,stars,text,created) VALUES(?,?,?,?,?)",
        (user_key, profile["nickname"], stars, text, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()
    return web.json_response({"ok": True, "note": "Спасибо! Отзыв опубликован."})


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
# CORS + безопасные заголовки + лимит тела + middleware
# ---------------------------------------------------------------------------
async def _cors_middleware(request, handler):
    if request.method == "OPTIONS":
        # Любой preflight-запрос отвечаем 200 OK с полным набором CORS-заголовков,
        # чтобы браузеры и приложения не видели «Failed to fetch».
        return web.Response(status=200, headers=_cors_headers(request))
    # Быстрый in-memory анти-DDoS щит только для входа/регистрации:
    # опросы звонков, typing, dm, chats и прочий realtime-трафик не считаются
    # и никогда не получают 429 «слишком много попыток».
    if _is_auth_rate_limited_path(request):
        shield = _ddos_banned_ip(request)
        if shield:
            return web.json_response({"ok": False, "error": shield}, status=429)
    response = await handler(request)
    try:
        _presence_touch_from_request(request)
    except Exception:  # noqa: BLE001
        pass
    for k, v in _cors_headers(request).items():
        response.headers[k] = v
    return response
_cors_middleware = web.middleware(_cors_middleware)


async def _security_headers_middleware(request, handler):
    response = await handler(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    return response
_security_headers_middleware = web.middleware(_security_headers_middleware)


def _cors_headers(request):
    # Разрешаем любой origin, в том числе https://neurorodion.github.io (Safari iOS / PWA).
    # Переменная PULSEALT_CORS_ORIGINS больше не сужает список: раньше она могла
    # подставляться в Access-Control-Allow-Origin как есть и ломать запросы из браузера.
    return {
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        "Access-Control-Allow-Headers": "*",
        "Access-Control-Allow-Credentials": "false",
    }


# ---------------------------------------------------------------------------
# АльтСвязь: @username, профиль, PRO (ЮKassa) и Панель создателя
# ---------------------------------------------------------------------------
async def api_me(request):
    """Текущий профиль пользователя (GET /api/me).

    Всегда отдаёт актуальные avatar_b64 / avatar_url из user_avatars / users / chat_profiles.
    Идентификация: по действующему X-Session-Token, иначе по X-User-Key устройства.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    user_key = ""
    token = (request.headers.get("X-Session-Token") or "").strip()
    if not token:
        auth = (request.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
    if token:
        try:
            conn_t = _db_conn()
            try:
                row_t = conn_t.execute(
                    "SELECT user_key FROM auth_sessions WHERE token=? AND revoked=0",
                    (_session_token_hash(token),),
                ).fetchone()
            finally:
                conn_t.close()
            if row_t:
                user_key = (row_t["user_key"] or "").strip()
        except Exception:  # noqa: BLE001
            user_key = ""
    if not user_key:
        user_key = _user_key(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        profile = conn.execute(
            "SELECT * FROM chat_profiles WHERE user_key=?", (user_key,)
        ).fetchone()
        if not profile:
            return web.json_response({"ok": False, "error": "Профиль не найден"}, status=404)
        username = (profile["username"] or "").strip()
        display = (profile["display_name"] or profile["nickname"] or username or "").strip()
        bio = (profile["bio"] or "") if "bio" in profile.keys() else ""
        try:
            mood_status = (profile["mood_status"] or "").strip()
        except Exception:
            mood_status = ""
        try:
            interests = _interests_from(profile)
        except Exception:
            interests = []
        av = _avatar_b64_for(conn, user_key)
        vfields = _verification_fields(conn, user_key, display)
        dm_privacy = _dm_privacy_for(conn, user_key)
        notify_new_logins = _notify_new_logins_for(conn, user_key)
        recovery_code = _ensure_recovery_code(conn, user_key)
        is_pro = _profile_pro_active(conn, user_key)
        is_creator = _is_creator_user_key(conn, user_key)
        try:
            alert_rows = conn.execute(
                "SELECT id, device, os, ip, city, created_at FROM login_alerts "
                "WHERE user_key=? AND is_read=0 ORDER BY id DESC LIMIT 20",
                (user_key,),
            ).fetchall()
            login_alerts = [{
                "id": int(r["id"]),
                "device": r["device"] or "Устройство",
                "os": r["os"] or "",
                "ip": r["ip"] or "",
                "city": r["city"] or "",
                "created_at": float(r["created_at"] or 0),
            } for r in alert_rows]
        except sqlite3.Error:
            login_alerts = []
        me_invisible = _privacy_flag(conn, user_key, "stealth_mode")
        me_hide_photo = _privacy_flag(conn, user_key, "hide_photo_from_strangers")
        me_deny_calls = _privacy_flag(conn, user_key, "deny_strangers_calls")
    finally:
        conn.close()
    avatar_url = ("data:image/jpeg;base64," + av) if av else ""
    return web.json_response({
        "ok": True,
        "user_key": user_key,
        "username": username,
        "display_name": display,
        "bio": bio,
        "mood_status": mood_status,
        "interests": interests,
        "avatar": av,
        "avatar_b64": av,
        "avatar_url": avatar_url,
        "dm_privacy": dm_privacy,
        "notify_new_logins": notify_new_logins,
        "invisible": me_invisible,
        "hide_photo_from_strangers": me_hide_photo,
        "deny_strangers_calls": me_deny_calls,
        "recovery_code": recovery_code,
        "login_alerts": login_alerts,
        "is_pro": is_pro,
        "is_creator": is_creator,
        **vfields,
        "profile": {
            "user_key": user_key,
            "username": username,
            "display_name": display,
            "bio": bio,
            "mood_status": mood_status,
            "interests": interests,
            "avatar": av,
            "avatar_b64": av,
            "avatar_url": avatar_url,
            "dm_privacy": dm_privacy,
            "notify_new_logins": notify_new_logins,
            "invisible": me_invisible,
            "hide_photo_from_strangers": me_hide_photo,
            "deny_strangers_calls": me_deny_calls,
            "recovery_code": recovery_code,
            "is_pro": is_pro,
            "is_creator": is_creator,
            **vfields,
        },
    })


def _requester_user_key(request) -> str:
    """user_key текущего пользователя: по сессии, иначе по X-User-Key устройства."""
    token = _session_token_from_request(request)
    uk = _session_user_key(token) if token else ""
    if not uk:
        uk = _user_key(request)
    return (uk or "").strip()


async def api_privacy_update(request):
    """POST /api/privacy/update — «Кто может писать мне» + уведомления о входах."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key = _requester_user_key(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        _ensure_profile(conn, user_key)
        updates = []
        args = []
        pro_fields = ("invisible", "hide_photo_from_strangers", "deny_strangers_calls")
        if any(k in body for k in pro_fields):
            # Расширенная приватность — платная функция АльтСвязь PRO (или владелец).
            if not _privacy_pro_active(conn, user_key):
                return web.json_response(
                    {
                        "ok": False,
                        "error": "Доступно с подпиской АльтСвязь PRO",
                        "need_pro": True,
                    },
                    status=403,
                )
        if "dm_privacy" in body:
            value = str(body.get("dm_privacy") or "").strip().lower()
            if value not in ("all", "contacts", "nobody"):
                return web.json_response(
                    {"ok": False, "error": "Недопустимое значение dm_privacy"}, status=400
                )
            updates.append("dm_privacy=?")
            args.append(value)
        if "notify_new_logins" in body:
            flag = 1 if bool(body.get("notify_new_logins")) else 0
            updates.append("notify_new_logins=?")
            args.append(flag)
        if "invisible" in body:
            updates.append("stealth_mode=?")
            args.append(1 if bool(body.get("invisible")) else 0)
        if "hide_photo_from_strangers" in body:
            updates.append("hide_photo_from_strangers=?")
            args.append(1 if bool(body.get("hide_photo_from_strangers")) else 0)
        if "deny_strangers_calls" in body:
            updates.append("deny_strangers_calls=?")
            args.append(1 if bool(body.get("deny_strangers_calls")) else 0)
        if not updates:
            return web.json_response(
                {"ok": False, "error": "Не передано ни одного параметра"}, status=400
            )
        args.append(user_key)
        conn.execute(
            f"UPDATE chat_profiles SET {', '.join(updates)} WHERE user_key=?", tuple(args)
        )
        conn.commit()
        dm_privacy = _dm_privacy_for(conn, user_key)
        notify_new_logins = _notify_new_logins_for(conn, user_key)
        invisible = _privacy_flag(conn, user_key, "stealth_mode")
        hide_photo = _privacy_flag(conn, user_key, "hide_photo_from_strangers")
        deny_calls = _privacy_flag(conn, user_key, "deny_strangers_calls")
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "dm_privacy": dm_privacy,
        "notify_new_logins": notify_new_logins,
        "invisible": invisible,
        "hide_photo_from_strangers": hide_photo,
        "deny_strangers_calls": deny_calls,
    })


async def api_alerts_ack(request):
    """POST /api/alerts/ack — пометить оповещения о новых входах прочитанными."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    user_key = _requester_user_key(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    ids = body.get("ids") if isinstance(body, dict) else None
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        if isinstance(ids, list) and ids:
            clean = [int(i) for i in ids if str(i).isdigit()]
            if clean:
                ph = ",".join("?" for _ in clean)
                cur = conn.execute(
                    f"UPDATE login_alerts SET is_read=1 WHERE user_key=? AND id IN ({ph})",
                    (user_key, *clean),
                )
            else:
                cur = conn.execute(
                    "UPDATE login_alerts SET is_read=1 WHERE user_key=? AND is_read=0",
                    (user_key,),
                )
        else:
            cur = conn.execute(
                "UPDATE login_alerts SET is_read=1 WHERE user_key=? AND is_read=0",
                (user_key,),
            )
        conn.commit()
        acknowledged = int(cur.rowcount or 0)
    finally:
        conn.close()
    return web.json_response({"ok": True, "acknowledged": acknowledged})


async def api_auth_reset_password(request):
    """POST /api/auth/reset_password — сброс пароля по резервному коду ALT-XXXX-XXXX."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    login = str(body.get("login") or body.get("username") or "").strip().lower().lstrip("@")
    recovery_code = str(body.get("recovery_code") or body.get("code") or "").strip().upper()
    new_password = body.get("new_password") or body.get("password") or ""
    if not login:
        return web.json_response({"ok": False, "error": "Введите @username"}, status=400)
    if not recovery_code:
        return web.json_response({"ok": False, "error": "Введите резервный код"}, status=400)
    if len(new_password) < 4:
        return web.json_response({"ok": False, "error": "Пароль минимум 4 символа"}, status=400)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        if "@" in login:
            row = conn.execute(
                "SELECT * FROM chat_profiles WHERE LOWER(email)=? OR LOWER(username)=? LIMIT 1",
                (login, login),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM chat_profiles WHERE LOWER(username)=? LIMIT 1", (login,)
            ).fetchone()
        if not row:
            return web.json_response({"ok": False, "error": "Аккаунт не найден"}, status=404)
        stored = str(row["recovery_code"] or "").strip().upper()
        if not stored or not hmac.compare_digest(stored, recovery_code):
            return web.json_response({"ok": False, "error": "Неверный резервный код"}, status=400)
        salt = _gen_password_salt()
        p_hash = _hash_password(new_password, salt)
        conn.execute(
            "UPDATE chat_profiles SET password_hash=?, password_salt=? WHERE user_key=?",
            (p_hash, salt, row["user_key"]),
        )
        # Завершаем старые сессии для безопасности.
        try:
            conn.execute(
                "UPDATE auth_sessions SET revoked=1 WHERE user_key=? AND revoked=0",
                (row["user_key"],),
            )
        except sqlite3.Error:
            pass
        conn.commit()
    finally:
        conn.close()
    try:
        _SESSION_CACHE.clear()
    except Exception:  # noqa: BLE001
        pass
    _log_activity("login", login, row["display_name"] or login,
                  "Сброс пароля по резервному коду", ref="auth")
    return web.json_response({
        "ok": True,
        "username": row["username"] or login,
        "note": "Пароль изменён. Войдите с новым паролем.",
    })


# ---------------------------------------------------------------------------
# Защита от подмены возраста (18+)
# Пользователь, указавший возраст < 18 (или нажавший «Мне нет 18 лет»), навсегда
# получает метку age_underage_flagged = 1. Снять её может только создатель через
# «Разблокировать 18+» (POST /api/admin/age-unblock -> age_verified_by_admin = 1).
# ---------------------------------------------------------------------------
def _creator_user_keys(conn):
    """user_key всех аккаунтов создателя (is_creator == 1)."""
    keys = []
    try:
        for r in conn.execute(
            "SELECT user_key, username, display_name, nickname FROM chat_profiles"
        ).fetchall():
            uk = (r["user_key"] or "").strip()
            if uk and _is_creator_profile_row(r):
                keys.append(uk)
    except sqlite3.Error:
        pass
    return keys


def _age_flag_state(conn, user_key):
    """(age_underage_flagged, age_verified_by_admin, username, display_name)."""
    try:
        row = conn.execute(
            "SELECT age_underage_flagged, age_verified_by_admin, username, display_name, nickname "
            "FROM chat_profiles WHERE user_key=?",
            (user_key,),
        ).fetchone()
    except sqlite3.Error:
        return 0, 0, "", ""
    if not row:
        return 0, 0, "", ""
    keys = row.keys()
    flagged = int(row["age_underage_flagged"] or 0) if "age_underage_flagged" in keys else 0
    verified = int(row["age_verified_by_admin"] or 0) if "age_verified_by_admin" in keys else 0
    return flagged, verified, (row["username"] or ""), (row["display_name"] or row["nickname"] or "")


def _age_blocked_for(conn, user_key):
    """True, если доступ в «Знакомства 18+» запрещён (метка < 18 и нет разблокировки создателем).

    Аккаунт создателя возрастными ограничениями не ограничивается никогда.
    """
    if not user_key or user_key == "guest":
        return False
    try:
        if _is_creator_user_key(conn, user_key):
            return False
    except Exception:  # noqa: BLE001
        pass
    flagged, verified, _u, _d = _age_flag_state(conn, user_key)
    return bool(flagged) and not bool(verified)


def _flag_underage(conn, user_key, device_fp=""):
    """Навсегда ставит метку age_underage_flagged = 1 для userId и устройства."""
    if not user_key or user_key == "guest":
        return False
    try:
        if _is_creator_user_key(conn, user_key):
            return False
    except Exception:  # noqa: BLE001
        pass
    try:
        _ensure_profile(conn, user_key)
        conn.execute(
            "UPDATE chat_profiles SET age_underage_flagged=1, age_verified_by_admin=0, "
            "age_flagged_at=?, age_flagged_device=? WHERE user_key=?",
            (datetime.now().isoformat(), (device_fp or "")[:80], user_key),
        )
        try:
            conn.execute("UPDATE dating_profiles SET is_active=0 WHERE user_key=?", (user_key,))
        except sqlite3.Error:
            pass
        conn.commit()
        return True
    except sqlite3.Error:
        return False


def _notify_creator_age_bypass(conn, user_key, device_fp=""):
    """Создаёт новое обращение в «Поддержке» для создателя (is_creator == 1)."""
    _flagged, _verified, username, display = _age_flag_state(conn, user_key)
    creator_keys = _creator_user_keys(conn)
    if not creator_keys:
        return False
    uname = username or user_key
    text = (
        f"⚠️ Попытка подмены возраста (18+): пользователь @{uname} (ID: {user_key}) "
        "ранее указал возраст до 18 лет, а затем попытался войти в раздел «Знакомства 18+»"
    )
    now_ms = time.time()
    now = datetime.now().isoformat()
    made = 0
    for ck in creator_keys:
        try:
            conn.execute(
                "INSERT INTO support_chat(user_key,username,display_name,sender,text,ts,is_read,created) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (ck, uname, display or uname, "user", text, now_ms, 0, now),
            )
            made += 1
        except sqlite3.Error:
            pass
    if made:
        try:
            conn.commit()
        except sqlite3.Error:
            pass
        try:
            _start_github_sync()
        except Exception:  # noqa: BLE001
            pass
    return made > 0


def _age_bypass_denied(conn, user_key, device_fp=""):
    """Реакция на попытку обхода возраста: сигнал создателю + отказ."""
    try:
        _notify_creator_age_bypass(conn, user_key, device_fp)
    except Exception:  # noqa: BLE001
        pass
    return web.json_response(
        {
            "ok": False,
            "age_blocked": True,
            "error": "Доступ в раздел «Знакомства 18+» ограничен: ранее указанный возраст до 18 лет. "
                     "Обратитесь в поддержку для разблокировки создателем.",
        },
        status=403,
    )


async def api_age_flag_underage(request):
    """POST /api/age/flag-underage — навсегда зафиксировать возраст < 18 (userId + устройство)."""
    try:
        await request.json()
    except Exception:  # noqa: BLE001
        pass
    token = _session_token_from_request(request)
    user_key = _session_user_key(token) if token else ""
    if not user_key:
        user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    device_fp = _device_fp(request)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        _ensure_profile(conn, user_key)
        if _is_creator_user_key(conn, user_key):
            # На создателя возрастные ограничения не действуют.
            return web.json_response({"ok": True, "age_underage_flagged": 0, "creator": True})
        _flag_underage(conn, user_key, device_fp)
    finally:
        conn.close()
    return web.json_response({"ok": True, "age_underage_flagged": 1, "user_key": user_key})


async def api_admin_age_unblock(request):
    """POST /api/admin/age-unblock — создатель снимает запрет 18+ для пользователя.

    Тело: {user_key} или {username}. Ставит age_verified_by_admin = 1 и снимает
    age_underage_flagged. Доступно только создателю (_admin_authorized).
    """
    if not _admin_authorized(request):
        return web.json_response({"ok": False, "error": "Доступно только создателю"}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    target_key = str(body.get("user_key") or body.get("userKey") or "").strip()
    target_username = str(body.get("username") or "").strip().lstrip("@").lower()
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        row = None
        if target_key:
            row = conn.execute(
                "SELECT user_key, username FROM chat_profiles WHERE user_key=?", (target_key,)
            ).fetchone()
        if row is None and target_username:
            row = conn.execute(
                "SELECT user_key, username FROM chat_profiles WHERE LOWER(username)=? LIMIT 1",
                (target_username,),
            ).fetchone()
        if row is None:
            return web.json_response({"ok": False, "error": "Пользователь не найден"}, status=404)
        conn.execute(
            "UPDATE chat_profiles SET age_underage_flagged=0, age_verified_by_admin=1, "
            "age_flagged_at='', age_flagged_device='' WHERE user_key=?",
            (row["user_key"],),
        )
        conn.commit()
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "user_key": row["user_key"],
        "username": row["username"] or "",
        "age_verified_by_admin": 1,
        "note": "Доступ в «Знакомства 18+» разблокирован",
    })


async def api_dating_profile(request):
    """POST /api/dating/profile — сохранить/обновить анкету «Знакомства 18+»."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key = _requester_user_key(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    try:
        age = int(body.get("age") or 0)
    except (TypeError, ValueError):
        age = 0
    if age < 18:
        # Указан возраст < 18 — навсегда фиксируем метку на сервере.
        try:
            fconn = _db_conn()
            try:
                try:
                    _run_migrations(fconn)
                except Exception:  # noqa: BLE001
                    pass
                _flag_underage(fconn, user_key, _device_fp(request))
            finally:
                fconn.close()
        except Exception:  # noqa: BLE001
            pass
        return web.json_response(
            {"ok": False, "error": "Доступ разрешён только пользователям старше 18 лет"}, status=403
        )
    if age > 120:
        return web.json_response({"ok": False, "error": "Проверьте возраст"}, status=400)
    gender = str(body.get("gender") or "").strip().lower()
    if gender in ("girl", "девушка", "женский", "ж", "f"):
        gender = "female"
    elif gender in ("boy", "парень", "мужской", "м", "m"):
        gender = "male"
    if gender not in ("female", "male"):
        return web.json_response({"ok": False, "error": "Укажите пол: Девушка или Парень"}, status=400)
    city = str(body.get("city") or "").strip()[:80]
    goal = str(body.get("goal") or "").strip()[:80]
    bio = str(body.get("bio") or "").strip()[:600]
    display_name = str(body.get("display_name") or "").strip()[:60]
    avatar_b64 = str(body.get("avatar_b64") or "").strip()
    body_interests = body.get("interests")
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        _ensure_profile(conn, user_key)
        prow = conn.execute(
            "SELECT username, display_name, interests FROM chat_profiles WHERE user_key=?", (user_key,)
        ).fetchone()
        username = str(body.get("username") or (prow["username"] if prow else "") or "").strip().lstrip("@")
        if not display_name:
            display_name = str((prow["display_name"] if prow else "") or username or "Пользователь")
        if not avatar_b64:
            try:
                avatar_b64 = _avatar_b64_for(conn, user_key)
            except Exception:  # noqa: BLE001
                avatar_b64 = ""
        # Интересы: приоритет — переданные в анкете, иначе из профиля пользователя.
        interests_json = ""
        if isinstance(body_interests, (list, tuple)):
            clean = [str(x).strip()[:40] for x in body_interests if str(x).strip()][:8]
            interests_json = json.dumps(clean, ensure_ascii=False)
        if not interests_json and prow is not None:
            try:
                interests_json = json.dumps(_interests_from(prow), ensure_ascii=False)
            except Exception:  # noqa: BLE001
                interests_json = ""
        conn.execute(
            "INSERT INTO dating_profiles(user_key,username,display_name,age,gender,city,goal,bio,"
            "avatar_b64,interests,is_active,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,1,?) "
            "ON CONFLICT(user_key) DO UPDATE SET username=excluded.username, "
            "display_name=excluded.display_name, age=excluded.age, gender=excluded.gender, "
            "city=excluded.city, goal=excluded.goal, bio=excluded.bio, "
            "avatar_b64=excluded.avatar_b64, interests=excluded.interests, "
            "is_active=1, updated_at=excluded.updated_at",
            (user_key, username, display_name, age, gender, city, goal, bio,
             avatar_b64, interests_json, int(time.time())),
        )
        conn.commit()
    finally:
        conn.close()
    try:
        saved_interests = json.loads(interests_json) if interests_json else []
    except Exception:  # noqa: BLE001
        saved_interests = []
    return web.json_response({
        "ok": True,
        "profile": {
            "user_key": user_key, "username": username, "display_name": display_name,
            "age": age, "gender": gender, "city": city, "goal": goal, "bio": bio,
            "avatar_b64": avatar_b64, "interests": saved_interests,
        },
    })


async def api_dating_feed(request):
    """GET /api/dating/feed — ТОЛЬКО реальные анкеты 18+, сохранённые через POST /api/dating/profile.

    Никаких стартовых/демо-анкет: лента пуста, пока живые пользователи сами не заполнят анкеты.
    """
    user_key = _requester_user_key(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    gender_filter = (request.query.get("gender") or "all").strip().lower()
    city_filter = (request.query.get("city") or "").strip().lower()
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        # Защита от подмены возраста: пользователь с меткой < 18 не допускается
        # в «Знакомства 18+», а при каждой попытке создатель получает сигнал.
        if _age_blocked_for(conn, user_key):
            return _age_bypass_denied(conn, user_key, _device_fp(request))
        # Разовая очистка: удаляем ранее автоматически добавленные стартовые анкеты,
        # чтобы в ленте остались только реальные пользователи.
        try:
            conn.execute(
                "DELETE FROM dating_profiles WHERE user_key IN "
                "('starter_anna','starter_sofia','starter_alina','starter_maxim','starter_artem')"
            )
            conn.execute("DELETE FROM dating_likes WHERE target_key LIKE 'starter_%'")
            conn.commit()
        except sqlite3.Error:
            pass
        if city_filter == "my":
            row = conn.execute(
                "SELECT city FROM dating_profiles WHERE user_key=?", (user_key,)
            ).fetchone()
            city_filter = str((row["city"] if row else "") or "").strip().lower()
        where = ["is_active=1", "age >= 18", "user_key != ?", "user_key NOT LIKE 'starter_%'"]
        args = [user_key]
        if gender_filter in ("female", "male"):
            where.append("gender=?")
            args.append(gender_filter)
        elif gender_filter in ("girls", "девушки", "f"):
            where.append("gender='female'")
        elif gender_filter in ("boys", "парни", "m"):
            where.append("gender='male'")
        if city_filter:
            where.append("LOWER(city) LIKE ?")
            args.append(f"%{city_filter}%")
        age_min_raw = (request.query.get("age_min") or "").strip()
        age_max_raw = (request.query.get("age_max") or "").strip()
        if age_min_raw.isdigit():
            where.append("age >= ?")
            args.append(max(18, int(age_min_raw)))
        if age_max_raw.isdigit():
            where.append("age <= ?")
            args.append(min(120, int(age_max_raw)))
        rows = conn.execute(
            "SELECT * FROM dating_profiles WHERE " + " AND ".join(where) +
            " ORDER BY updated_at DESC, user_key ASC LIMIT 60",
            tuple(args),
        ).fetchall()
        seen = set()
        profiles = []
        for r in rows:
            uk = (r["user_key"] or "").strip()
            if not uk or uk == user_key or uk in seen:
                continue
            seen.add(uk)
            try:
                age = int(r["age"] or 0)
            except (TypeError, ValueError):
                age = 0
            if age < 18:
                continue
            friend_code = ""
            interests = []
            try:
                fc = conn.execute(
                    "SELECT friend_code, interests FROM chat_profiles WHERE user_key=?", (uk,)
                ).fetchone()
                friend_code = (fc["friend_code"] if fc else "") or ""
                interests = _interests_from(fc) if fc else []
            except sqlite3.Error:
                friend_code = ""
                interests = []
            # Интересы анкеты (в dating_profiles.interests) важнее профиля — для
            # пользователей, сохранивших анкету с интересами.
            try:
                own_interests = _interests_from(r) if "interests" in r.keys() else []
                if own_interests:
                    interests = own_interests
            except Exception:  # noqa: BLE001
                pass
            try:
                st = _status_for(conn, uk, "", user_key)
                is_online = bool(st.get("is_online"))
                online_label = str(st.get("online_label") or "был(а) давно")
            except Exception:  # noqa: BLE001
                is_online = False
                online_label = "был(а) давно"
            profiles.append({
                "user_key": uk,
                "friend_code": friend_code,
                "username": (r["username"] or "").strip(),
                "display_name": (r["display_name"] or "").strip() or (r["username"] or "").strip() or "Пользователь",
                "age": age,
                "gender": (r["gender"] or "").strip(),
                "city": (r["city"] or "").strip(),
                "goal": (r["goal"] or "").strip(),
                "bio": (r["bio"] or "").strip(),
                "avatar_b64": (r["avatar_b64"] or ""),
                "interests": interests,
                "is_online": is_online,
                "online_label": online_label,
                "updated_at": int(r["updated_at"] or 0),
            })
        my_row = conn.execute(
            "SELECT * FROM dating_profiles WHERE user_key=?", (user_key,)
        ).fetchone()
        my_interests = []
        try:
            mp = conn.execute(
                "SELECT interests FROM chat_profiles WHERE user_key=?", (user_key,)
            ).fetchone()
            my_interests = _interests_from(mp) if mp else []
        except sqlite3.Error:
            my_interests = []
        my_profile = None
        if my_row:
            try:
                my_own = _interests_from(my_row) if "interests" in my_row.keys() else []
                if my_own:
                    my_interests = my_own
            except Exception:  # noqa: BLE001
                pass
            my_profile = {
                "user_key": user_key,
                "username": (my_row["username"] or "").strip(),
                "display_name": (my_row["display_name"] or "").strip(),
                "age": int(my_row["age"] or 0),
                "gender": (my_row["gender"] or "").strip(),
                "city": (my_row["city"] or "").strip(),
                "goal": (my_row["goal"] or "").strip(),
                "bio": (my_row["bio"] or "").strip(),
                "avatar_b64": (my_row["avatar_b64"] or ""),
                "interests": my_interests,
            }
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "profiles": profiles,
        "count": len(profiles),
        "my_profile": my_profile,
        "my_interests": my_interests,
    })


async def api_dating_like(request):
    """POST /api/dating/like — симпатия к анкете. Возвращает mutual: true, если обе стороны взаимны."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key = _requester_user_key(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    target = (body.get("target_user_key") or body.get("target_key") or "").strip()
    if not target or target == user_key:
        return web.json_response({"ok": False, "error": "Не указан target_user_key"}, status=400)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        trow = conn.execute(
            "SELECT user_key, age FROM dating_profiles WHERE user_key=? AND is_active=1",
            (target,),
        ).fetchone()
        if not trow:
            return web.json_response({"ok": False, "error": "Анкета не найдена"}, status=404)
        try:
            age = int(trow["age"] or 0)
        except (TypeError, ValueError):
            age = 0
        if age < 18:
            return web.json_response({"ok": False, "error": "Анкеты доступны только с 18 лет"}, status=403)
        now = datetime.now().isoformat()
        conn.execute(
            "INSERT OR IGNORE INTO dating_likes(user_key, target_key, created) VALUES(?,?,?)",
            (user_key, target, now),
        )
        # Взаимность: обе стороны поставили лайк друг другу.
        mutual = conn.execute(
            "SELECT 1 FROM dating_likes WHERE user_key=? AND target_key=? LIMIT 1",
            (target, user_key),
        ).fetchone() is not None
        conn.commit()
    finally:
        conn.close()
    return web.json_response({"ok": True, "mutual": mutual, "target_user_key": target})


async def api_dating_report(request):
    """POST /api/dating/report — жалоба/скрытие анкеты (модерация)."""
    if not _rate_limited(request):
        pass
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key = _requester_user_key(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    target = (body.get("target_user_key") or body.get("target_key") or "").strip()
    reason = str(body.get("reason") or body.get("text") or "").strip()[:400]
    if not target or target == user_key:
        return web.json_response({"ok": False, "error": "Не указан target_user_key"}, status=400)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        try:
            _log_activity("dating_report", "", "",
                          f"Жалоба на анкету {target[:24]}", ip_hash="", ref="dating")
        except Exception:  # noqa: BLE001
            pass
    finally:
        conn.close()
    return web.json_response({"ok": True, "reported": True, "target_user_key": target})


async def api_profile_check(request):
    """Публичная проверка профиля: только факт существования @username и имя."""
    username = (request.query.get("username") or "").strip().lower()
    if not _username_valid(username):
        return web.json_response({"ok": False, "error": "Некорректный @username"}, status=400)
    conn = _db_conn()
    row = conn.execute(
        "SELECT user_key, username, display_name, is_verified FROM chat_profiles WHERE username=?", (username,)
    ).fetchone()
    st = _status_for(conn, row["user_key"], "", "") if row else None
    conn.close()
    if not row:
        return web.json_response({"ok": True, "exists": False})
    return web.json_response({
        "ok": True, "exists": True, "username": row["username"],
        "display_name": row["display_name"] or row["username"],
        "verified": bool(row["is_verified"]),
        "is_verified": bool(row["is_verified"]),
        "is_online": bool(st["is_online"]) if st else False,
        "online_label": (st["online_label"] if st else "был(а) давно"),
        "last_seen_ts": (st["last_seen_ts"] if st else 0),
    })


async def api_set_username(request):
    """Первый вход: пользователь задаёт уникальный @username и отображаемое имя."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    username = (body.get("username") or "").strip()
    display_name = (body.get("display_name") or "").strip()
    ok, reason = _set_profile_identity(user_key, username, display_name)
    if not ok:
        return web.json_response({"ok": False, "error": reason}, status=400)
    return web.json_response({"ok": True, "username": username.lower(), "display_name": display_name or username.lower()})


async def api_profile_update(request):
    """Редактирование профиля: display_name, bio («О себе»), @username и avatar_b64."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)

    display_name = re.sub(r"\s+", " ", (body.get("display_name") or "").strip())[:120]
    bio = (body.get("bio") or "").strip()
    if len(bio) > 120:
        bio = bio[:120]
    raw_username = (body.get("username") or "").strip().lower()
    raw_username = re.sub(r"^@+", "", raw_username)
    raw_username = re.sub(r"\s+", "", raw_username)
    avatar_b64 = (body.get("avatar_b64") or "").strip()
    if avatar_b64.startswith("data:") and "," in avatar_b64:
        avatar_b64 = avatar_b64.partition(",")[2].strip()

    avatar_raw = None
    if avatar_b64:
        if len(avatar_b64) > 512 * 1024 + 2048:
            return web.json_response({"ok": False, "error": "Фото слишком большое (макс. 512 КБ)"}, status=413)
        try:
            avatar_raw = base64.b64decode(avatar_b64, validate=False)
        except Exception:  # noqa: BLE001
            return web.json_response({"ok": False, "error": "Некорректные данные фото"}, status=400)
        if len(avatar_raw) > 512 * 1024:
            return web.json_response({"ok": False, "error": "Фото слишком большое (макс. 512 КБ)"}, status=413)

    conn = _db_conn()
    try:
        with _DB_LOCK:
            profile = _ensure_profile(conn, user_key)
            _run_migrations(conn)
            profile = conn.execute(
                "SELECT * FROM chat_profiles WHERE user_key=?", (user_key,)
            ).fetchone()
            cur_username = (profile["username"] or "").strip().lower() if profile else ""
            new_username = raw_username or cur_username
            if new_username != cur_username:
                if not _QUICK_USERNAME_RE.match(new_username):
                    return web.json_response(
                        {"ok": False, "error": "Имя пользователя: 3–24 символа (латиница, цифры, _ или .)"},
                        status=400)
                taken = conn.execute(
                    "SELECT user_key FROM chat_profiles WHERE username=? AND user_key<>?",
                    (new_username, user_key),
                ).fetchone()
                if taken:
                    return web.json_response({"ok": False, "error": "Этот @username уже занят"}, status=400)
            effective_name = display_name or new_username or (profile["display_name"] if profile else "") or user_key
            conn.execute(
                "UPDATE chat_profiles SET username=?, display_name=?, nickname=?, bio=? WHERE user_key=?",
                (new_username, effective_name, effective_name, bio, user_key),
            )
            if avatar_raw is not None:
                _store_user_avatar(conn, user_key, avatar_raw)
            conn.commit()
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "username": new_username,
        "display_name": effective_name,
        "bio": bio,
    })


async def api_profile_details(request):
    """POST /api/profile/details — сохранение статуса-настроения, «О себе» и интересов.

    Тело: {
      "mood_status": "🎧 На волне",        # строка, до 60 символов
      "bio": "короткое описание",          # строка, до 400 символов
      "interests": ["Музыка","Игры"]        # JSON-список тегов, максимум 8
    }
    Сохраняет в chat_profiles.mood_status / bio / interests и в users.mood_status / bio / interests.
    Возвращает сохранённые значения.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)

    mood_status = str(body.get("mood_status") or "").strip()[:60]
    bio = str(body.get("bio") or "").strip()[:400]
    interests_raw = body.get("interests")
    interests_list = []
    if isinstance(interests_raw, list):
        for item in interests_raw:
            t = str(item).strip()[:40]
            if t and t not in interests_list:
                interests_list.append(t)
    elif isinstance(interests_raw, str):
        for item in interests_raw.replace(",", ";").split(";"):
            t = str(item).strip().strip("[]\"")[:40]
            if t and t not in interests_list:
                interests_list.append(t)
    interests_list = interests_list[:8]
    interests_json = json.dumps(interests_list, ensure_ascii=False) if interests_list else ""

    conn = _db_conn()
    try:
        with _DB_LOCK:
            _ensure_profile(conn, user_key)
            _run_migrations(conn)
            conn.execute(
                "UPDATE chat_profiles SET mood_status=?, bio=?, interests=? WHERE user_key=?",
                (mood_status, bio, interests_json, user_key),
            )
            try:
                conn.execute(
                    "UPDATE users SET mood_status=?, bio=?, interests=? WHERE user_key=?",
                    (mood_status, bio, interests_json, user_key),
                )
            except sqlite3.Error:
                pass
            conn.commit()
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "mood_status": mood_status,
        "bio": bio,
        "interests": interests_list,
        "interests_json": interests_json,
    })


def _interests_from(row) -> list:
    """Читает JSON-список тегов интересов из строки колонки."""
    try:
        raw = (row["interests"] or "") if row else ""
    except Exception:
        return []
    raw = raw.strip()
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()][:8]
    except Exception:
        pass
    return []


async def api_user_profile(request):
    """GET /api/user/profile — профиль текущего пользователя (mood/bio/interests).

    При наличии ?user_key= или ?username= возвращает профиль указанного пользователя
    (только публичная информация).
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    target_key = (request.query.get("user_key") or "").strip()
    target_username = (request.query.get("username") or "").strip().lstrip("@").lower()
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        # Ищем профиль по @username, user_key, коду PA-XXXX или старому алиасу устройства.
        if (target_key and target_key != user_key) or target_username:
            row = _find_profile_row(conn, target_key or target_username)
        else:
            row = _find_profile_row(conn, user_key)
        if not row:
            return web.json_response({"ok": False, "error": "Профиль не найден"}, status=404)
        display = (row["display_name"] or row["nickname"] or row["username"] or "").strip()
        bio = (row["bio"] or "").strip()
        mood_status = (row["mood_status"] or "").strip()
        interests = _interests_from(row)
        av = _avatar_b64_for_viewer(conn, row["user_key"], user_key)
        avatar_url = ("data:image/jpeg;base64," + av) if av else ""
        target_public_key = _public_key_for(conn, row["user_key"])
        # Реальный статус присутствия: «● в сети» или точное время последнего визита.
        try:
            st = _status_for(conn, row["user_key"], "", user_key)
        except Exception:  # noqa: BLE001
            st = {"is_online": False, "online_label": "", "last_seen_at": 0, "last_seen_ts": 0}
    finally:
        conn.close()
    real_username = (row["username"] or "").strip()
    if real_username.upper().startswith("PA-"):
        real_username = ""
    return web.json_response({
        "ok": True,
        "user_key": row["user_key"] or "",
        "username": real_username,
        "display_name": display,
        "bio": bio,
        "mood_status": mood_status,
        "interests": interests,
        "verified": bool(row["is_verified"]),
        "is_verified": bool(row["is_verified"]),
        "is_creator": _is_creator_profile_row(row),
        "public_key": target_public_key,
        "avatar": av,
        "avatar_b64": av,
        "avatar_url": avatar_url,
        "is_online": bool(st.get("is_online", False)),
        "online_label": st.get("online_label", "") or "",
        "last_seen_at": int(st.get("last_seen_at", 0) or 0),
        "last_seen_ts": float(st.get("last_seen_ts", 0) or 0),
        "gender": st.get("gender", "") or "",
    })


# ---------------------------------------------------------------------------
# Автоматическая проверка личности (синяя галочка)
# ---------------------------------------------------------------------------
async def api_verification_status(request):
    """Текущий статус проверки личности и персональный код ALTSVYAZ-XXXX."""
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    conn = _db_conn()
    try:
        profile = _ensure_profile(conn, user_key)
        code, verified = _ensure_verify_code(conn, user_key)
        display = (profile["display_name"] or profile["nickname"] or profile["username"] or "").strip()
        username = (profile["username"] or "").strip()
        st = _status_for(conn, user_key, "", user_key)
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "verified": bool(verified),
        "is_verified": bool(verified),
        "verify_code": code,
        "needs_auto_verify": bool(_is_public_figure(display) and not verified),
        "username": username,
        "display_name": display,
        "is_online": st["is_online"],
        "online_label": st["online_label"],
        "last_seen_ts": st["last_seen_ts"],
    })


async def api_verification_auto_check(request):
    """Автоматическая проверка подлинности без администратора.

    Принимает {"url": "https://..."} — ссылку на официальную страницу/канал/сайт.
    Сервер сам делает HTTP GET (timeout=6 с) и проверяет два условия:
      1) на странице есть персональный код пользователя ALTSVYAZ-XXXX;
      2) на странице упоминается имя или @username пользователя.
    Если оба выполнены — автоматически ставит is_verified=1.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, ip_hash = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)

    conn = _db_conn()
    try:
        profile = _ensure_profile(conn, user_key)
        code, verified = _ensure_verify_code(conn, user_key)
        username = (profile["username"] or "").strip().lower()
        display = (profile["display_name"] or profile["nickname"] or username or "").strip()
        nickname = (profile["nickname"] or "").strip()
    finally:
        conn.close()

    if verified:
        return web.json_response({
            "ok": True, "verified": True, "is_verified": True,
            "verify_code": code, "message": "Профиль уже подтверждён",
        })
    if not code:
        return web.json_response({"ok": False, "verified": False,
                                  "error": "Не удалось сгенерировать проверочный код"}, status=500)
    url = (body.get("url") or "").strip()
    hint_code = (f"Разместите код {code} в описании вашей официальной страницы "
                 f"и нажмите Проверить")
    if not url:
        return web.json_response({"ok": True, "verified": False, "is_verified": False,
                                  "verify_code": code, "error": hint_code,
                                  "message": hint_code}, status=400)

    try:
        loop = asyncio.get_event_loop()
        page = await loop.run_in_executor(None, _fetch_public_page, url)
    except ValueError as exc:
        return web.json_response({
            "ok": False, "verified": False, "is_verified": False,
            "verify_code": code, "error": str(exc), "message": str(exc),
        }, status=400)
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError):
        return web.json_response({
            "ok": True, "verified": False, "is_verified": False,
            "verify_code": code, "error": hint_code, "message": hint_code,
        })
    except Exception:  # noqa: BLE001
        return web.json_response({
            "ok": True, "verified": False, "is_verified": False,
            "verify_code": code, "error": hint_code, "message": hint_code,
        })

    text = html_unescape(page).lower()

    # Условие 1: персональный проверочный код на странице.
    code_ok = code.lower() in text

    # Условие 2: упоминание имени или @username на странице.
    name_ok = False
    for candidate in (display, nickname):
        c = (candidate or "").strip().lower().replace("ё", "е")
        if len(c) >= 2 and (c in text.replace("ё", "е")):
            name_ok = True
            break
    if not name_ok and username:
        if ("@" + username) in text:
            name_ok = True
        elif len(username) >= 3 and username in text:
            name_ok = True

    if code_ok and name_ok:
        # Синяя галочка выдаётся только создателю или после одобрения
        # официальной заявки в verification_requests (status='approved').
        approved = False
        conn = _db_conn()
        try:
            if username in CREATOR_USERNAMES:
                approved = True
            else:
                try:
                    approved = conn.execute(
                        "SELECT 1 FROM verification_requests "
                        "WHERE user_key=? AND status='approved' LIMIT 1",
                        (user_key,),
                    ).fetchone() is not None
                except sqlite3.Error:
                    approved = False
            if approved:
                with _DB_LOCK:
                    conn.execute("UPDATE chat_profiles SET is_verified=1 WHERE user_key=?", (user_key,))
                    try:
                        conn.execute("UPDATE users SET is_verified=1 WHERE user_key=?", (user_key,))
                    except sqlite3.Error:
                        pass
                    conn.commit()
        finally:
            conn.close()
        if not approved:
            return web.json_response({
                "ok": True, "verified": False, "is_verified": False,
                "verify_code": code, "url": url,
                "checked": {"code_found": True, "name_found": True},
                "error": "Личность проверена, но синяя галочка выдаётся только после одобрения заявки модератором",
                "message": "Личность проверена, но синяя галочка выдаётся только после одобрения заявки модератором",
            })
        _log_activity("verified", username, display,
                      f"Автоподтверждение по ссылке {url[:120]}", ip_hash=ip_hash, ref="verify")
        return web.json_response({
            "ok": True, "verified": True, "is_verified": True,
            "verify_code": code, "url": url,
            "checked": {"code_found": True, "name_found": True},
            "message": "Личность подтверждена — синяя галочка активирована",
        })

    if not code_ok:
        hint = hint_code
    else:
        uname = ("@" + username) if username else "ваше имя"
        hint = (f"Код {code} найден, но на странице не найдено ваше имя или {uname}. "
                f"Добавьте имя или @username в описание страницы и нажмите Проверить")
    return web.json_response({
        "ok": True, "verified": False, "is_verified": False,
        "verify_code": code, "url": url,
        "checked": {"code_found": code_ok, "name_found": name_ok},
        "error": hint, "message": hint,
    })


# ---------------------------------------------------------------------------
# Официальные заявки на синюю галочку (профиль / канал) и их модерация
# ---------------------------------------------------------------------------
def _verify_request_dict(row) -> dict:
    """Сериализует строку таблицы verification_requests для API."""
    status = (row["status"] or "pending").strip() or "pending"
    label = {"approved": "Одобрено", "rejected": "Отклонено"}.get(status, "На модерации")
    return {
        "id": int(row["id"] or 0),
        "user_key": row["user_key"] or "",
        "username": (row["username"] or "").strip(),
        "display_name": (row["display_name"] or "").strip(),
        "target_type": (row["target_type"] or "profile").strip() or "profile",
        "target_name": (row["target_name"] or "").strip(),
        "category": (row["category"] or "").strip(),
        "link": (row["link"] or "").strip(),
        "comment": (row["comment"] or "").strip(),
        "status": status,
        "status_label": label,
        "reject_reason": (row["reject_reason"] or "").strip(),
        "reviewed_by": (row["reviewed_by"] or "").strip(),
        "created_at": float(row["created_at"] or 0),
        "reviewed_at": float(row["reviewed_at"] or 0),
    }


async def api_verify_apply(request):
    """POST /api/verify/apply — подача официальной заявки на галочку верификации.

    Тело: {
      "target_type": "profile" | "channel",
      "category": "Блогер / СМИ / Бренд / Публичная личность / Другое",
      "link": "https://...",             # ссылка-подтверждение
      "target_name": "Название канала",   # для канала
      "comment": "Комментарий"            # необязательно
    }
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key = _requester_user_key(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)

    raw_type = str(body.get("target_type") or body.get("kind") or body.get("type") or "profile").strip().lower()
    target_type = "channel" if raw_type in ("channel", "канал", "канала", "channel_name") else "profile"
    category = str(body.get("category") or "").strip()[:80]
    link = str(body.get("link") or body.get("url") or "").strip()[:400]
    target_name = str(body.get("target_name") or body.get("channel_name") or body.get("name") or "").strip()[:100]
    comment = str(body.get("comment") or body.get("note") or body.get("description") or "").strip()[:500]
    if not category:
        return web.json_response({"ok": False, "error": "Укажите категорию"}, status=400)
    if not link:
        return web.json_response({"ok": False, "error": "Укажите ссылку-подтверждение"}, status=400)
    if not re.match(r"^https?://", link, re.I):
        link = "https://" + link
    if target_type == "channel" and not target_name:
        return web.json_response({"ok": False, "error": "Укажите название канала"}, status=400)

    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        profile = _ensure_profile(conn, user_key)
        username = (profile["username"] or "").strip()
        display = (profile["display_name"] or profile["nickname"] or username or "").strip()
        if not target_name:
            target_name = display or username
        with _DB_LOCK:
            existing = conn.execute(
                "SELECT id FROM verification_requests WHERE user_key=? AND status='pending' "
                "ORDER BY id DESC LIMIT 1",
                (user_key,),
            ).fetchone()
            now = time.time()
            if existing:
                conn.execute(
                    "UPDATE verification_requests SET username=?, display_name=?, target_type=?, "
                    "target_name=?, category=?, link=?, comment=?, created_at=? WHERE id=?",
                    (username, display, target_type, target_name, category, link, comment,
                     now, int(existing["id"])),
                )
                req_id = int(existing["id"])
            else:
                cur = conn.execute(
                    "INSERT INTO verification_requests(user_key, username, display_name, target_type, "
                    "target_name, category, link, comment, status, created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,'pending',?)",
                    (user_key, username, display, target_type, target_name, category, link, comment, now),
                )
                req_id = int(cur.lastrowid or 0)
            conn.commit()
        row = conn.execute("SELECT * FROM verification_requests WHERE id=?", (req_id,)).fetchone()
    finally:
        conn.close()
    try:
        _log_activity("verify_apply", username, display,
                      f"Заявка на галочку #{req_id} ({target_type}: {target_name})", ref="verify")
    except Exception:  # noqa: BLE001
        pass
    return web.json_response({
        "ok": True,
        "request": _verify_request_dict(row) if row else None,
        "status": "pending",
        "status_label": "На модерации",
    })


async def api_verify_my(request):
    """GET /api/verify/my — мои заявки на галочку и их статусы."""
    user_key = _requester_user_key(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        rows = conn.execute(
            "SELECT * FROM verification_requests WHERE user_key=? ORDER BY id DESC LIMIT 50",
            (user_key,),
        ).fetchall()
        verified = False
        try:
            prow = conn.execute(
                "SELECT is_verified FROM chat_profiles WHERE user_key=?", (user_key,)
            ).fetchone()
            verified = bool(prow and prow["is_verified"])
        except sqlite3.Error:
            verified = False
    finally:
        conn.close()
    requests = [_verify_request_dict(r) for r in rows]
    latest = requests[0] if requests else None
    return web.json_response({
        "ok": True,
        "requests": requests,
        "latest": latest,
        "status": latest["status"] if latest else "",
        "status_label": latest["status_label"] if latest else "",
        "verified": verified,
        "is_verified": verified,
    })


async def api_admin_verify_list(request):
    """GET /api/admin/verify/list — очередь заявок на галочку (только создатель)."""
    if not _admin_authorized(request):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    status_filter = (request.query.get("status") or "all").strip().lower()
    if status_filter not in ("all", "pending", "approved", "rejected"):
        status_filter = "all"
    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        if status_filter == "all":
            rows = conn.execute(
                "SELECT * FROM verification_requests "
                "ORDER BY CASE WHEN status='pending' THEN 0 ELSE 1 END, id DESC LIMIT 200"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM verification_requests WHERE status=? ORDER BY id DESC LIMIT 200",
                (status_filter,),
            ).fetchall()
        pending_count = 0
        try:
            pr = conn.execute(
                "SELECT COUNT(*) AS c FROM verification_requests WHERE status='pending'"
            ).fetchone()
            pending_count = int(pr["c"] if pr else 0)
        except sqlite3.Error:
            pending_count = 0
        verified_keys = {}
        for r in rows:
            uk = (r["user_key"] or "").strip()
            if uk and uk not in verified_keys:
                try:
                    vr = conn.execute(
                        "SELECT is_verified FROM chat_profiles WHERE user_key=?", (uk,)
                    ).fetchone()
                    verified_keys[uk] = bool(vr and vr["is_verified"])
                except sqlite3.Error:
                    verified_keys[uk] = False
    finally:
        conn.close()
    requests = []
    for r in rows:
        d = _verify_request_dict(r)
        d["target_verified"] = bool(verified_keys.get(d["user_key"], False))
        requests.append(d)
    return web.json_response({
        "ok": True,
        "requests": requests,
        "pending_count": pending_count,
    })


async def api_admin_verify_review(request):
    """POST /api/admin/verify/review — модерация заявки: approve / reject (только создатель).

    Тело: {"id": 12, "action": "approve" | "reject", "reason": "причина отказа"}.
    approve — ставит is_verified=1 профилю заявителя; reject — отклоняет с причиной.
    """
    if not _admin_authorized(request):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    try:
        req_id = int(body.get("id") or body.get("request_id") or 0)
    except (TypeError, ValueError):
        req_id = 0
    if req_id <= 0:
        return web.json_response({"ok": False, "error": "Не указан id заявки"}, status=400)
    action = str(body.get("action") or body.get("decision") or "approve").strip().lower()
    approve = action in ("approve", "approved", "ok", "accept", "accept", "approve_verify")
    reject = action in ("reject", "rejected", "decline", "deny")
    if not approve and not reject:
        return web.json_response({"ok": False, "error": "Неизвестное действие"}, status=400)
    reason = str(body.get("reason") or body.get("reject_reason") or "").strip()[:300]

    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        row = conn.execute("SELECT * FROM verification_requests WHERE id=?", (req_id,)).fetchone()
        if not row:
            return web.json_response({"ok": False, "error": "Заявка не найдена"}, status=404)
        target_key = (row["user_key"] or "").strip()
        username = (row["username"] or "").strip()
        display = (row["display_name"] or "").strip()
        now = time.time()
        with _DB_LOCK:
            if approve:
                conn.execute(
                    "UPDATE verification_requests SET status='approved', reject_reason='', "
                    "reviewed_by='creator', reviewed_at=? WHERE id=?",
                    (now, req_id),
                )
                if target_key:
                    try:
                        conn.execute(
                            "UPDATE chat_profiles SET is_verified=1 WHERE user_key=?", (target_key,)
                        )
                    except sqlite3.Error:
                        pass
                    try:
                        conn.execute("UPDATE users SET is_verified=1 WHERE user_key=?", (target_key,))
                    except sqlite3.Error:
                        pass
            else:
                conn.execute(
                    "UPDATE verification_requests SET status='rejected', reject_reason=?, "
                    "reviewed_by='creator', reviewed_at=? WHERE id=?",
                    (reason, now, req_id),
                )
            conn.commit()
        updated = conn.execute("SELECT * FROM verification_requests WHERE id=?", (req_id,)).fetchone()
    finally:
        conn.close()
    try:
        _log_activity(
            "verify_approved" if approve else "verify_rejected",
            username, display,
            f"Заявка #{req_id}: " + ("галочка выдана" if approve else f"отклонена — {reason[:120]}"),
            ref="verify",
        )
    except Exception:  # noqa: BLE001
        pass
    return web.json_response({
        "ok": True,
        "approved": approve,
        "request": _verify_request_dict(updated) if updated else None,
        "note": "Заявка одобрена, галочка выдана" if approve else "Заявка отклонена",
    })


async def api_pro_status(request):
    """Текущий статус подписки PRO по @username пользователя.

    Поддерживает проверку по ?username=... (кнопка «Обновить статус» на сайте).
    """
    user_key = _requester_user_key(request)
    if not user_key or user_key == "guest":
        user_key, _fp, _ip = _resolve_identity(request)
    query_username = (request.query.get("username") or "").strip().lower().lstrip("@")
    conn = _db_conn()
    if query_username and _username_valid(query_username):
        prow = conn.execute(
            "SELECT user_key, username, display_name, nickname FROM chat_profiles WHERE username=?",
            (query_username,),
        ).fetchone()
        if not prow:
            conn.close()
            return web.json_response({"ok": False, "error": "Профиль не найден"}, status=404)
        user_key = prow["user_key"] or user_key
        profile = prow
    else:
        profile = _ensure_profile(conn, user_key)
    username = (profile["username"] or "").strip().lower()
    pro = None
    is_pro = False
    profile_is_pro = bool(profile["is_pro"]) if "is_pro" in profile.keys() else False
    if username:
        row = conn.execute(
            "SELECT * FROM pro_subscriptions WHERE username=?", (username,)
        ).fetchone()
        if row:
            is_pro = bool(row["is_pro"])
            until = row["unlimited_until"] or ""
            active = is_pro and (not until or date.fromisoformat(until) >= date.today())
            pro = {
                "is_pro": active, "plan": row["plan"] or "premium_1",
                "until": until, "starting": not active,
            }
    if profile_is_pro and (not pro or not pro.get("is_pro")):
        pro = pro or {"is_pro": True, "plan": "premium_1", "until": "", "starting": False}
        pro["is_pro"] = True
        pro["starting"] = False
    st = _status_for(conn, user_key, "", user_key)
    conn.close()
    return web.json_response({
        "ok": True, "username": username,
        "display_name": profile["display_name"] or profile["nickname"],
        "is_online": st["is_online"], "online_label": st["online_label"],
        "last_seen_ts": st["last_seen_ts"],
        "pro": pro or {"is_pro": False, "plan": "", "until": "", "starting": True},
        "packages": list(ALTSVYAZ_PRO_PACKAGES.values()),
    })


def _apply_succeeded_payment(payment_id, plan_id, username="", user_key="", amount="", db_row=None):
    """Единая логика активации Премиума после подтверждённой оплаты ЮKassa.

    Привязывает оплату к активному профилю (user_key из сессии) и/или
    @username и сразу включает is_pro=1 в БД. Возвращает True, если
    активация выполнена впервые.
    """
    payment_id = (payment_id or "").strip()
    if not payment_id:
        return False
    plan = ALTSVYAZ_PRO_MAP.get((plan_id or "").strip())
    username = (username or "").strip().lower().lstrip("@")
    user_key = (user_key or "").strip()
    conn = _db_conn()
    try:
        processed = conn.execute(
            "SELECT 1 FROM processed_payments WHERE payment_id=?", (payment_id,)
        ).fetchone()
        if processed:
            return False
        row = db_row or conn.execute(
            "SELECT * FROM payments WHERE payment_id=?", (payment_id,)
        ).fetchone()
        if not row:
            return False
        if not plan:
            plan = ALTSVYAZ_PRO_MAP.get((row["package"] or "").strip())
        if not plan:
            return False
        if not user_key:
            user_key = (row["user_key"] or "").strip()
        if not username and user_key and user_key != "guest":
            prow = conn.execute(
                "SELECT username FROM chat_profiles WHERE user_key=?", (user_key,)
            ).fetchone()
            if prow:
                username = (prow["username"] or "").strip().lower().lstrip("@")
        applied = False
        if username:
            applied = _grant_pro_by_username(username, plan)
            if user_key and user_key != "guest":
                conn.execute("UPDATE chat_profiles SET is_pro=1 WHERE user_key=?", (user_key,))
                conn.execute("UPDATE pro_subscriptions SET user_key=? WHERE username=?", (user_key, username))
        elif user_key and user_key != "guest":
            applied = _grant_pro_by_user_key(user_key, plan)
        conn.execute("UPDATE payments SET status='succeeded' WHERE payment_id=?", (payment_id,))
        conn.execute(
            "INSERT OR IGNORE INTO processed_payments(payment_id,user_key,package,amount,applied_at) "
            "VALUES(?,?,?,?,?)",
            (payment_id, row["user_key"], row["package"], row["amount"], datetime.now().isoformat()),
        )
        conn.commit()
        return bool(applied)
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


async def api_pro_pay(request):
    """Оформление «АльтСвязь Премиум» через ЮKassa.

    Поле @username необязательно: оплата привязывается к активному профилю
    из сессии (X-Session-Token) и/или ID устройства (X-User-Key). После
    подтверждения платежа webhook сразу включает is_pro=1 в БД.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    plan_id = (body.get("plan") or "").strip()
    plan = ALTSVYAZ_PRO_MAP.get(plan_id)
    if not plan:
        return web.json_response({"ok": False, "error": "Неизвестный тариф Премиум"}, status=400)
    if not YOOKASSA_SHOP_ID or not YOOKASSA_SECRET_KEY:
        return web.json_response({"ok": False, "error": "Оплата пока не настроена"}, status=400)
    if _is_owner_for(request):
        return web.json_response({"ok": False, "error": "Владельцу оплата не требуется"}, status=400)

    user_key = _requester_user_key(request)
    if not user_key or user_key == "guest":
        user_key, _fp, _ip = _resolve_identity(request)
    user_key = (user_key or "").strip()

    username = (body.get("username") or "").strip().lower().lstrip("@")
    if username and not _username_valid(username):
        return web.json_response({"ok": False, "error": "Укажите корректный @username"}, status=400)
    body_user_key = (body.get("user_key") or "").strip()
    if (not user_key or user_key == "guest") and body_user_key:
        user_key = body_user_key

    conn = _db_conn()
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        profile_username = ""
        if user_key and user_key != "guest":
            prow = conn.execute(
                "SELECT username FROM chat_profiles WHERE user_key=?", (user_key,)
            ).fetchone()
            if prow:
                profile_username = (prow["username"] or "").strip().lower().lstrip("@")
        if not username:
            username = profile_username
        elif not conn.execute(
            "SELECT 1 FROM chat_profiles WHERE username=?", (username,)
        ).fetchone():
            # Профиль появится позже — платёж всё равно привяжется по user_key из metadata/сессии.
            username = ""
    finally:
        conn.close()

    return_url = f"{SITE_URL}/?paid=1&plan={quote(plan_id)}"
    idem = str(uuid.uuid4())
    metadata = {"plan": plan_id}
    if username:
        metadata["altsvyaz_username"] = username
    if user_key and user_key != "guest":
        metadata["altsvyaz_user_key"] = user_key
    try:
        auth = aiohttp.BasicAuth(YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY)
        async with aiohttp.ClientSession(auth=auth) as s:
            async with s.post(
                "https://api.yookassa.ru/v3/payments",
                headers={"Idempotence-Key": idem, "Content-Type": "application/json"},
                json={
                    "amount": {"value": plan["price"], "currency": "RUB"},
                    "capture": True,
                    "confirmation": {"type": "redirect", "return_url": return_url},
                    "description": f"АльтСвязь · {plan['label']}",
                    "metadata": metadata,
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
        (user_key or "", plan_id, plan["price"], data.get("id"), data.get("status"), datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()
    url = (data.get("confirmation") or {}).get("confirmation_url", "")
    return web.json_response({"ok": True, "url": url, "payment_id": data.get("id")})


async def api_pro_yookassa_webhook(request):
    """POST /api/pro/yookassa/webhook — уведомление ЮKassa о платеже.

    Привязывает оплату к активному профилю / ID из сессии (metadata
    altsvyaz_user_key / altsvyaz_username) и сразу включает is_pro=1 в БД.
    """
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    event = str(body.get("event") or "").strip().lower()
    obj = body.get("object") or {}
    payment_id = str(obj.get("id") or "").strip()
    status = str(obj.get("status") or "").strip().lower()
    metadata = obj.get("metadata") or {}
    if event not in ("payment.succeeded", "payment.waiting_for_capture") and status != "succeeded":
        return web.json_response({"ok": True, "ignored": True})
    if not payment_id:
        return web.json_response({"ok": False, "error": "Нет payment_id"}, status=400)

    # Контрольная проверка статуса напрямую у ЮKassa (защита от подделки webhook).
    if YOOKASSA_SHOP_ID and YOOKASSA_SECRET_KEY:
        try:
            auth = aiohttp.BasicAuth(YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY)
            async with aiohttp.ClientSession(auth=auth) as s:
                async with s.get(f"https://api.yookassa.ru/v3/payments/{payment_id}") as resp:
                    data = await resp.json()
            real_status = str((data or {}).get("status") or "").strip().lower()
            if real_status == "succeeded":
                status = "succeeded"
                metadata = (data or {}).get("metadata") or metadata
            else:
                return web.json_response({"ok": True, "ignored": True, "status": real_status or status})
        except Exception:  # noqa: BLE001
            pass

    if status != "succeeded":
        return web.json_response({"ok": True, "ignored": True, "status": status})

    plan_id = str(metadata.get("plan") or "").strip()
    username = str(metadata.get("altsvyaz_username") or "").strip().lower().lstrip("@")
    user_key = str(metadata.get("altsvyaz_user_key") or "").strip()
    applied = _apply_succeeded_payment(
        payment_id, plan_id, username=username, user_key=user_key
    )
    return web.json_response({"ok": True, "activated": bool(applied), "payment_id": payment_id})


async def api_pro_payment_result(request):
    """Проверка чека ЮKassa по payment_id. Только после status==succeeded
    включает is_pro=1 профилю из metadata/сессии (защита от фальшивых оплат)."""
    payment_id = (request.query.get("payment_id") or "").strip()
    if not payment_id or not YOOKASSA_SHOP_ID or not YOOKASSA_SECRET_KEY:
        return web.json_response({"ok": False, "error": "Нет payment_id"}, status=400)
    try:
        auth = aiohttp.BasicAuth(YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY)
        async with aiohttp.ClientSession(auth=auth) as s:
            async with s.get(f"https://api.yookassa.ru/v3/payments/{payment_id}") as resp:
                data = await resp.json()
        status = (data or {}).get("status")
        metadata = (data or {}).get("metadata") or {}

        username = str(metadata.get("altsvyaz_username") or "").strip().lower().lstrip("@")
        user_key = str(metadata.get("altsvyaz_user_key") or "").strip()
        plan_id = str(metadata.get("plan") or "").strip()
        conn = _db_conn()
        processed = conn.execute(
            "SELECT 1 FROM processed_payments WHERE payment_id=?", (payment_id,)
        ).fetchone()
        row = conn.execute("SELECT * FROM payments WHERE payment_id=?", (payment_id,)).fetchone()
        conn.close()
        granted = False
        if status == "succeeded" and not processed and row:
            granted = _apply_succeeded_payment(
                payment_id,
                plan_id or (row["package"] or ""),
                username=username,
                user_key=user_key,
                db_row=row,
            )
        return web.json_response({
            "ok": True, "status": status,
            "already_processed": bool(processed),
            "activated": bool(granted),
        })
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(exc)}, status=502)


async def api_admin_activity(request):
    """Панель создателя: живая лента активности (OWNER_KEY в заголовке X-Owner-Key)."""
    owner_key = (request.headers.get("X-Owner-Key") or "").strip()
    if not owner_key or not OWNER_KEY or not hmac.compare_digest(owner_key, OWNER_KEY):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    limit = int(request.query.get("limit") or "50")
    limit = max(1, min(limit, 200))
    conn = _db_conn()
    rows = conn.execute(
        "SELECT id,event_type,username,display_name,detail,ip_hash,ref,created "
        "FROM activity_logs ORDER BY id DESC LIMIT ?", (limit,),
    ).fetchall()
    conn.close()
    return web.json_response({"ok": True, "activity": [
        dict(r) for r in rows
    ]})


async def api_admin_moderate(request):
    """Панель создателя: удаление спама/сообщений (OWNER_KEY в заголовке X-Owner-Key)."""
    owner_key = (request.headers.get("X-Owner-Key") or "").strip()
    if not owner_key or not OWNER_KEY or not hmac.compare_digest(owner_key, OWNER_KEY):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    action = (body.get("action") or "").strip()
    if action == "delete_message":
        msg_id = body.get("message_id")
        conn = _db_conn()
        conn.execute("DELETE FROM community_messages WHERE id=?", (msg_id,))
        conn.commit()
        conn.close()
        _log_activity("moderate", "", "", f"Удалено сообщение id={msg_id}", ip_hash="", ref="moderation")
        return web.json_response({"ok": True, "note": "Сообщение удалено"})
    if action == "delete_user":
        username = (body.get("username") or "").strip().lower()
        conn = _db_conn()
        user_keys = conn.execute(
            "SELECT user_key FROM chat_profiles WHERE username=?", (username,)
        ).fetchall()
        if user_keys:
            for uk in user_keys:
                conn.execute("DELETE FROM chat_profiles WHERE user_key=?", (uk["user_key"],))
        conn.commit()
        conn.close()
        _log_activity("moderate", username, "", "Удалён пользователь/профиль", ip_hash="", ref="moderation")
        return web.json_response({"ok": True, "note": "Пользователь удалён"})
    return web.json_response({"ok": False, "error": "Неизвестное действие"}, status=400)


def _collect_guest_keys(conn, candidates):
    """Гостевые/технические записи: без @username и/или с гостевими никами/ключами."""
    try:
        for r in conn.execute(
            "SELECT user_key, nickname, display_name, username FROM chat_profiles"
        ).fetchall():
            uk = (r["user_key"] or "").strip()
            if not uk or uk == "guest" or uk in candidates:
                continue
            uname = (r["username"] or "").strip()
            nick = (r["nickname"] or r["display_name"] or "").strip().lower()
            low_uk = uk.lower()
            if uname:
                continue
            if (low_uk == "guest" or low_uk.startswith("guest") or low_uk.endswith("uest")
                    or nick == "guest" or nick == "гость" or nick.startswith("пользователь-")
                    or not nick):
                candidates.append(uk)
    except sqlite3.Error:
        pass
    try:
        for r in conn.execute(
            "SELECT user_key, nickname FROM users"
        ).fetchall():
            uk = (r["user_key"] or "").strip()
            if not uk or uk == "guest" or uk in candidates:
                continue
            nick = (r["nickname"] or "").strip().lower()
            low_uk = uk.lower()
            if (low_uk == "guest" or low_uk.startswith("guest") or low_uk.endswith("uest")
                    or nick == "guest" or nick == "гость" or nick.startswith("пользователь-")
                    or not nick):
                candidates.append(uk)
    except sqlite3.Error:
        pass


async def api_admin_user_delete(request):
    """Полное удаление пользователя и его аккаунта (только создатель).

    Принимает target_user_key. Удаляет пользователя из users, user_avatars,
    chat_profiles, auth_sessions, devices, его сообщения из общего чата и
    сразу запускает sync_db_to_github() в фоне.
    """
    if not _admin_authorized(request):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    target = (body.get("target_user_key") or body.get("user_key") or "").strip()
    username_hint = str(body.get("username") or "").strip().lstrip("@")
    display_hint = str(body.get("display_name") or body.get("nick") or body.get("nickname") or "").strip()

    # Определяем, кто запрашивает (чтобы не позволить удалить собственный аккаунт).
    requester_key = _user_key(request)
    token = (request.headers.get("X-Session-Token") or "").strip()
    if token:
        try:
            conn_t = _db_conn()
            try:
                r_t = conn_t.execute(
                    "SELECT user_key FROM auth_sessions WHERE token=? AND revoked=0",
                    (_session_token_hash(token),),
                ).fetchone()
            finally:
                conn_t.close()
            if r_t:
                requester_key = r_t["user_key"] or requester_key
        except Exception:  # noqa: BLE001
            pass

    conn = _db_conn()
    usernames = []
    targets = []
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass

        def _collect_keys(table, where, args):
            try:
                for r in conn.execute(
                    f"SELECT DISTINCT user_key FROM {table} WHERE ({where}) "
                    "AND user_key IS NOT NULL AND TRIM(user_key) != '' AND user_key != 'guest'",
                    args,
                ).fetchall():
                    uk = (r["user_key"] or "").strip()
                    if uk and uk not in candidates:
                        candidates.append(uk)
            except sqlite3.Error:
                pass

        candidates = []
        # 1) Точный target_user_key, если он есть в базе.
        known_target = False
        if target and target != "guest":
            row_t = conn.execute(
                "SELECT 1 FROM chat_profiles WHERE user_key=? "
                "UNION ALL SELECT 1 FROM users WHERE user_key=? LIMIT 1",
                (target, target),
            ).fetchone()
            known_target = row_t is not None

        if known_target:
            candidates.append(target)
        else:
            # 2) Запасной поиск: по @username.
            if username_hint:
                _collect_keys("chat_profiles", "LOWER(username)=LOWER(?)", (username_hint,))
                _collect_keys("users", "LOWER(nickname)=LOWER(?)", (username_hint,))
            # 3) По display_name / nickname (например, «Пользователь-UEST»).
            if display_hint:
                _collect_keys(
                    "chat_profiles",
                    "LOWER(display_name)=LOWER(?) OR LOWER(nickname)=LOWER(?) OR LOWER(username)=LOWER(?)",
                    (display_hint, display_hint, display_hint),
                )
                _collect_keys("users", "LOWER(nickname)=LOWER(?)", (display_hint,))
            # 4) Если target_user_key пуст — ищем по характерному фрагменту user_key.
            if not target or target == "guest":
                _collect_keys("chat_profiles", "LOWER(user_key) LIKE '%uest%'", ())
                _collect_keys("users", "LOWER(user_key) LIKE '%uest%'", ())
            # 5) Если ничего не нашли, но валидный target передан — удаляем по нему.
            if not candidates and target and target != "guest":
                candidates.append(target)

        targets = [uk for uk in candidates if uk and uk != "guest" and uk != requester_key]
        if not targets:
            if target == requester_key and target:
                return web.json_response({"ok": False, "error": "Нельзя удалить собственный аккаунт"}, status=400)
            # Если target не указан — удаляем любых гостевых пользователей и всех
            # технических пустых записей (Пользователь-UEST / без username).
            if not target or target == "guest":
                _collect_guest_keys(conn, candidates)
                targets = [uk for uk in candidates if uk and uk != "guest" and uk != requester_key]
            if not targets:
                # Фолбэк: при указанном target — удалить и его, если неизвестен в БД.
                if target and target != "guest":
                    candidates.append(target)
                    targets = [target]
            if not targets:
                return web.json_response({"ok": False, "error": "Не удалось найти пользователя для удаления"}, status=400)

        with _DB_LOCK:
            for uk in targets:
                row = conn.execute(
                    "SELECT username FROM chat_profiles WHERE user_key=?", (uk,)
                ).fetchone()
                uname = (row["username"] or "") if row else ""
                if uname:
                    usernames.append(uname)
                statements = [
                    ("DELETE FROM users WHERE user_key=?", (uk,)),
                    ("DELETE FROM user_avatars WHERE user_key=?", (uk,)),
                    ("DELETE FROM chat_profiles WHERE user_key=?", (uk,)),
                    ("DELETE FROM auth_sessions WHERE user_key=?", (uk,)),
                    ("DELETE FROM devices WHERE user_key=?", (uk,)),
                    ("DELETE FROM device_aliases WHERE user_key=?", (uk,)),
                    ("DELETE FROM community_messages WHERE user_key=? OR to_key=?", (uk, uk)),
                    ("DELETE FROM chat_friends WHERE user_key=? OR friend_key=?", (uk, uk)),
                    ("DELETE FROM stories WHERE user_id=?", (uk,)),
                    ("DELETE FROM support_chat WHERE user_key=?", (uk,)),
                    ("DELETE FROM support_tickets WHERE user_key=?", (uk,)),
                    ("DELETE FROM max_bindings WHERE user_key=?", (uk,)),
                    ("DELETE FROM chat_reports WHERE reporter_key=? OR target_key=?", (uk, uk)),
                ]
                if uname:
                    statements.append(("DELETE FROM pro_subscriptions WHERE username=?", (uname,)))
                for sql, args in statements:
                    try:
                        conn.execute(sql, args)
                    except sqlite3.Error:
                        pass
            conn.commit()
    finally:
        conn.close()
    username = usernames[0] if usernames else ""
    _log_activity("moderate", username, "", "Удалён пользователь и его аккаунт", ip_hash="", ref="admin")
    # Сразу синхронизируем БД с GitHub-бэкапом в фоне.
    try:
        threading.Thread(target=sync_db_to_github, name="altsvyaz-gh-sync", daemon=True).start()
    except Exception:  # noqa: BLE001
        pass
    return web.json_response({
        "ok": True,
        "target_user_key": targets[0],
        "deleted_keys": targets,
        "username": username,
        "note": "Пользователь и его аккаунт удалены",
    })


# ---------------------------------------------------------------------------
# Панель создателя: экспорт/импорт всех аккаунтов в 1 клик.
# Доступ: X-Owner-Key == OWNER_KEY либо сессия профиля создателя (rod*/CREATOR).
# ---------------------------------------------------------------------------
_BACKUP_TABLES = (
    "chat_profiles", "user_avatars", "users", "community_messages", "chat_friends", "stories",
    "auth_sessions", "max_bindings", "pro_subscriptions", "channels",
    "channel_posts", "official_posts", "devices", "device_aliases",
    "support_tickets", "support_chat", "app_reviews", "chat_reports",
    "activity_logs", "referrals", "redeemed_refs", "referral_activations",
    "payments", "processed_payments", "daily_activated_referrals",
    "verification_requests",
)


def _is_creator_profile_row(row) -> bool:
    """Создатель строго по главному @username @rids_2026 либо флагу is_creator=1.

    Имя «Родион/Родя/Rod» НЕ делает аккаунт создателем: обычный пользователь
    с таким именем не должен получать синюю галочку или права создателя.
    """
    if not row:
        return False
    try:
        keys = row.keys()
    except Exception:  # noqa: BLE001
        keys = []
    if "is_creator" in keys:
        try:
            if int(row["is_creator"] or 0) == 1:
                return True
        except (TypeError, ValueError):
            pass
    uname = (row["username"] or "").strip().lower()
    return bool(uname) and uname in CREATOR_USERNAMES


def _admin_authorized(request) -> bool:
    owner_key = (request.headers.get("X-Owner-Key") or "").strip()
    if owner_key and OWNER_KEY and hmac.compare_digest(owner_key, OWNER_KEY):
        return True
    token = (request.headers.get("X-Session-Token") or "").strip()
    if not token:
        auth = (request.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
    try:
        conn = _db_conn()
        try:
            if token:
                row = conn.execute(
                    "SELECT p.username, p.display_name, p.nickname FROM auth_sessions s "
                    "JOIN chat_profiles p ON p.user_key=s.user_key "
                    "WHERE s.token=? AND s.revoked=0",
                    (_session_token_hash(token),),
                ).fetchone()
                if _is_creator_profile_row(row):
                    return True
            # Доступ создателя по X-User-Key (профиль пользователя из заголовка).
            x_user_key = (request.headers.get("X-User-Key") or "").strip()
            if x_user_key and x_user_key != "guest":
                xrow = conn.execute(
                    "SELECT username, display_name, nickname FROM chat_profiles WHERE user_key=?",
                    (x_user_key,),
                ).fetchone()
                if _is_creator_profile_row(xrow):
                    return True
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return False
    return False


def _export_all_users_dict() -> dict:
    conn = _db_conn()
    out = {"version": 1, "exported_at": datetime.now().isoformat(), "tables": {}}
    try:
        for table in _BACKUP_TABLES:
            try:
                rows = conn.execute(f"SELECT * FROM {table}").fetchall()
                out["tables"][table] = [dict(r) for r in rows]
            except sqlite3.Error:
                continue
    finally:
        conn.close()
    return out


async def api_admin_export_users(request):
    """Экспорт всех аккаунтов/чатов/постов одним JSON (для переноса/бэкапа)."""
    if not _admin_authorized(request):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    data = _export_all_users_dict()
    return web.json_response({"ok": True, "export": data})


async def api_admin_import_users(request):
    """Импорт всех аккаунтов/чатов/постов из JSON экспорта (1 клик)."""
    if not _admin_authorized(request):
        return web.json_response({"ok": False, "error": "Доступ запрещён"}, status=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    data = body.get("export") if isinstance(body.get("export"), dict) else body
    tables = data.get("tables") if isinstance(data, dict) else None
    if not isinstance(tables, dict):
        return web.json_response({"ok": False, "error": "Нет поля tables"}, status=400)
    conn = _db_conn()
    imported = {}
    errors = []
    try:
        with _DB_LOCK:
            for table, rows in tables.items():
                if table not in _BACKUP_TABLES or not isinstance(rows, list):
                    continue
                try:
                    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
                except sqlite3.Error:
                    continue
                if not cols:
                    continue
                count = 0
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    keys = [k for k in row.keys() if k in cols]
                    if not keys:
                        continue
                    placeholders = ",".join("?" for _ in keys)
                    sql = (
                        f"INSERT OR REPLACE INTO {table}({','.join(keys)}) VALUES({placeholders})"
                    )
                    try:
                        conn.execute(sql, tuple(row[k] for k in keys))
                        count += 1
                    except sqlite3.Error as exc:
                        errors.append(f"{table}: {exc}")
                imported[table] = count
            conn.commit()
    finally:
        conn.close()
    schedule_backup(delay=0.5)
    return web.json_response({"ok": True, "imported": imported, "errors": errors[:10]})


def _app_build_mode(request) -> str:
    """Определяет сборку приложения по заголовку X-App-Mode (site|rustore)."""
    raw = (request.headers.get("X-App-Mode") or "").strip().lower()
    return "rustore" if raw == "rustore" else "site"


def _profile_pro_active(conn, user_key) -> bool:
    """PRO активен ли у пользователя (по @username)."""
    row = conn.execute("SELECT username FROM chat_profiles WHERE user_key=?", (user_key,)).fetchone()
    if not row or not row["username"]:
        return False
    sub = conn.execute("SELECT is_pro, unlimited_until FROM pro_subscriptions WHERE username=?", (row["username"],)).fetchone()
    if not sub or not sub["is_pro"]:
        return False
    until = sub["unlimited_until"] or ""
    return (not until) or (date.fromisoformat(until) >= date.today())


def _privacy_pro_active(conn, user_key) -> bool:
    """Доступ к расширенной приватности: создатель, PRO-подписка или флаг is_pro профиля."""
    if not user_key or user_key == "guest":
        return False
    try:
        if _is_creator_user_key(conn, user_key):
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        row = conn.execute(
            "SELECT is_pro FROM chat_profiles WHERE user_key=?", (user_key,)
        ).fetchone()
        if row and int(row["is_pro"] or 0):
            return True
    except Exception:  # noqa: BLE001
        pass
    try:
        return _profile_pro_active(conn, user_key)
    except Exception:  # noqa: BLE001
        return False


def _history_to_messages(history):
    out = []
    for item in (history or [])[-12:]:
        if not isinstance(item, dict):
            continue
        role = (item.get("role") or "user").strip().lower()
        if role not in ("user", "assistant"):
            role = "user"
        content = (item.get("content") or "").strip()
        if not content:
            continue
        out.append({"role": role, "content": content[:4000]})
    return out


async def api_ai_assist(request):
    """ИИ-помощник в чате: улучшить текст / пересказать / подсказать ответ."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    action = (body.get("action") or "").strip().lower()
    text = (body.get("text") or "").strip()
    style = (body.get("style") or "").strip().lower()
    if style not in ("polite", "humor", "short"):
        style = ""
    if action not in ("improve", "recap", "suggest", "suggest3"):
        return web.json_response({"ok": False, "error": "Неизвестное действие"}, status=400)
    if not text:
        return web.json_response({"ok": False, "error": "Нет текста"}, status=400)
    if len(text) > 12000:
        return web.json_response({"ok": False, "error": "Текст слишком длинный"}, status=400)
    if action == "improve" and len(text) < 2:
        return web.json_response({"ok": False, "error": "Текст слишком короткий"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    owner = _is_owner_for(request)
    ok, reason = check_quota(user_key, "gigachat", owner)
    if not ok:
        return web.json_response({"ok": False, "error": reason}, status=403)
    if action == "improve":
        if style == "polite":
            system = (
                "Ты — редактор текстов. Перепиши заданный текст вежливо и тактично: добавь уважительные "
                "формулировки и благодарность, но сохрани смысл и язык. Верни ТОЛЬКО улучшенный текст без "
                "пояснений и кавычек."
            )
        elif style == "humor":
            system = (
                "Ты — редактор текстов. Перепиши заданный текст с лёгким добрым юмором и ироничной улыбкой, "
                "не обижая собеседника, сохрани смысл и язык. Верни ТОЛЬКО улучшенный текст без пояснений "
                "и кавычек."
            )
        elif style == "short":
            system = (
                "Ты — редактор текстов. Сократи заданный текст до 1–2 коротких ёмких предложений, сохрани "
                "смысл и язык. Верни ТОЛЬКО улучшенный текст без пояснений и кавычек."
            )
        else:
            system = (
                "Ты — редактор текстов. Улучши заданный текст: грамматика, стилистика, ясность. "
                "Сохрани смысл, язык, тон и длину письма. Верни ТОЛЬКО улучшенный текст без пояснений и кавычек."
            )
        user_payload = text
    elif action == "recap":
        system = (
            "Ты — ассистент в мессенджере. Кратко перескажи переписку (2–5 пунктов, русский язык). "
            "Верни ТОЛЬКО пересказ без пояснений."
        )
        user_payload = "Переписка:\n" + text
    elif action == "suggest3":
        system = (
            "Ты — ассистент в мессенджере. Предложи РОВНО 3 коротких готовых ответа (1–2 предложения каждый, "
            "русский язык), которые логично продолжат переписку от лица пользователя. "
            "Ответы должны быть разными по смыслу. Верни каждый ответ с новой строки в формате «1. ...», "
            "«2. ...», «3. ...» — без пояснений, заголовков и кавычек."
        )
        user_payload = "Переписка:\n" + text
    else:
        system = (
            "Ты — ассистент в мессенджере. Подскажи ОДИН короткий ответ (1–3 предложения на русском языке), "
            "который логично продолжит переписку. Верни ТОЛЬКО текст ответа без пояснений."
        )
        user_payload = "Переписка:\n" + text
    messages = _strict_roles([
        {"role": "user", "content": system},
        *_history_to_messages(body.get("history")),
        {"role": "user", "content": user_payload},
    ])
    try:
        answer = await _model_request("gigachat", messages, owner=owner, user_key=user_key)
        answer = (answer or "").strip().strip("\"«»")
        _record_usage(user_key, "gigachat", success=True)
        actualize_referral(user_key)
        resp = {"ok": True, "action": action, "result": answer}
        if action == "suggest3":
            # Разбираем пронумерованные строки «1. ...» в список из 3 готовых ответов.
            import re as _re
            variants = []
            for line in (answer or "").splitlines():
                s = line.strip()
                if not s:
                    continue
                s = _re.sub(r"^\s*(?:[-•*]|\d+[\.\):])\s*", "", s).strip().strip("\"«»")
                if s and s not in variants:
                    variants.append(s)
            variants = variants[:3]
            resp["variants"] = variants
            if variants:
                resp["result"] = variants[0]
        elif action == "improve" and style:
            resp["style"] = style
        return web.json_response(resp)
    except PermissionError as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(exc)}, status=403)
    except Exception as exc:  # noqa: BLE001
        _record_usage(user_key, "gigachat", success=False)
        return web.json_response({"ok": False, "error": str(exc)}, status=502)


def _clean_user_key(raw):
    """Очищает user_key из заголовка или параметра запроса."""
    key = (raw or "").strip()
    if not key or len(key) > 128:
        return ""
    return re.sub(r"[^A-Za-z0-9_-]", "", key) or ""


def _channel_viewer_keys(request):
    """Кандидаты user_key зрителя канала «АльтСвязь · Новости».

    Принимает идентификацию по Authorization: Bearer <token> / X-Session-Token,
    по заголовку X-User-Key и по параметрам user_key / user_id в query
    (включая канонический ключ устройства через device_fp и device_aliases).
    """
    keys = []
    try:
        token = _session_token_from_request(request)
    except Exception:  # noqa: BLE001
        token = ""
    if token:
        try:
            uk = (_session_user_key(token) or "").strip()
        except Exception:  # noqa: BLE001
            uk = ""
        if uk:
            keys.append(uk)
    hdr = _clean_user_key(request.headers.get("X-User-Key") or "")
    if hdr:
        keys.append(hdr)
    for qname in ("user_key", "user_id", "userKey"):
        qv = _clean_user_key(request.query.get(qname) or "")
        if qv:
            keys.append(qv)
    try:
        device_fp = (request.headers.get("X-Device-FP", "") or "").strip()[:128]
        conn = _db_conn()
        try:
            for k in list(keys):
                try:
                    row = conn.execute(
                        "SELECT user_key FROM device_aliases WHERE alias=? LIMIT 1", (k,)
                    ).fetchone()
                    if row and (row["user_key"] or "").strip():
                        keys.append((row["user_key"] or "").strip())
                except sqlite3.Error:
                    pass
            if device_fp:
                try:
                    row = conn.execute(
                        "SELECT user_key FROM devices WHERE device_fp=? LIMIT 1", (device_fp,)
                    ).fetchone()
                    if row and (row["user_key"] or "").strip():
                        keys.append((row["user_key"] or "").strip())
                except sqlite3.Error:
                    pass
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass
    out = []
    for k in keys:
        k = _clean_user_key(k)
        if k and k != "guest" and k not in out:
            out.append(k)
    return out


async def api_room_members(request):
    """Живой список участников сообщества / подписчиков официального канала."""
    room_raw = (request.query.get("room") or "general").strip().lower()
    if room_raw in ("channel", "news", "official", "altsvyaz", "новости"):
        room_key = "channel"
        room_label = "Подписчики"
    else:
        room_key = "general"
        room_label = "Участники"
    viewer_keys = _channel_viewer_keys(request)
    requester_key = viewer_keys[0] if viewer_keys else "guest"
    conn = _db_conn()
    try:
        if requester_key != "guest":
            try:
                _ensure_profile(conn, requester_key)
            except Exception:  # noqa: BLE001
                pass
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        requester_is_creator = False
        for k in viewer_keys:
            try:
                if _is_creator_user_key(conn, k):
                    requester_is_creator = True
                    requester_key = k
                    break
            except Exception:  # noqa: BLE001
                pass
        if room_key == "channel":
            # «АльтСвязь · Новости»: только реальные подписчики, которые подписались
            # сами через POST /api/channel/subscribe. Ручного добавления людей в канал нет.
            rows = conn.execute(
                "SELECT p.user_key, p.username, p.display_name, p.nickname, p.friend_code, p.is_verified "
                "FROM channel_subscribers cs JOIN chat_profiles p ON p.user_key = cs.user_key "
                "WHERE cs.channel_id = 0 ORDER BY cs.rowid ASC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT user_key, username, display_name, nickname, friend_code, is_verified "
                "FROM chat_profiles WHERE user_key IS NOT NULL AND user_key != '' "
                "ORDER BY COALESCE(NULLIF(display_name,''), NULLIF(nickname,''), username, '') COLLATE NOCASE"
            ).fetchall()
        # Скрытие личного аккаунта создателя из канала «АльтСвязь · Новости»:
        # официальный канал публикуется строго от имени канала — аккаунт создателя
        # (is_creator == true) полностью исключается из подписчиков для всех.
        creator_keys = set()
        if room_key == "channel":
            for r in rows:
                try:
                    if _is_creator_profile_row(r):
                        creator_keys.add(r["user_key"])
                except Exception:  # noqa: BLE001
                    pass
            try:
                creator_keys.update(_creator_user_keys(conn))
            except Exception:  # noqa: BLE001
                pass
        members = []
        online_count = 0
        for r in rows:
            uk = r["user_key"]
            if room_key == "channel" and uk in creator_keys:
                continue
            try:
                st = _status_for(conn, uk, "", requester_key)
            except Exception:  # noqa: BLE001
                st = {"is_online": False, "online_label": "был(а) давно"}
            is_online = bool(st.get("is_online", False))
            if is_online:
                online_count += 1
            av = _avatar_b64_for(conn, uk)
            display = (r["display_name"] or r["nickname"] or r["username"] or "Пользователь").strip()
            members.append({
                "user_key": uk,
                "username": r["username"] or "",
                "display_name": html_escape(display),
                "friend_code": r["friend_code"] or "",
                "code": r["friend_code"] or "",
                "avatar_b64": av,
                "verified": bool(r["is_verified"]),
                "is_verified": bool(r["is_verified"]),
                "is_online": is_online,
                "online_label": st.get("online_label", "") or ("в сети" if is_online else "был(а) давно"),
            })
        total_count = len(members)
        # Онлайн-участники — в начале списка.
        members.sort(key=lambda m: (not m["is_online"], m["display_name"].lower()))
        members_hidden = bool(room_key == "channel" and not requester_is_creator)
        if members_hidden:
            # Список подписчиков официального канала виден только его владельцу.
            # Обычные пользователи видят лишь реальный счётчик подписчиков.
            members = []
            online_count = 0
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "room": room_key,
        "room_label": room_label,
        "total_count": total_count,
        "online_count": online_count,
        "members": members[:500],
        "subscribers": members[:500] if room_key == "channel" else [],
        "members_hidden": members_hidden,
    })


async def api_channel_subscribe(request):
    """POST /api/channel/subscribe — самостоятельная подписка на официальный канал.

    Пользователи подписываются на «АльтСвязь · Новости» исключительно сами;
    ручного добавления людей в канал нет. Подписчики хранятся в таблице
    channel_subscribers (channel_id=0 — официальный канал).
    Тело: {} — подписаться, {"unsubscribe": true} — отписаться.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    unsubscribe = bool(body.get("unsubscribe")) if isinstance(body, dict) else False
    try:
        if request.path.rstrip("/").lower().endswith("/unsubscribe"):
            unsubscribe = True
    except Exception:  # noqa: BLE001
        pass
    conn = _db_conn()
    try:
        _ensure_profile(conn, user_key)
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        is_creator_sub = _is_creator_user_key(conn, user_key)
        if unsubscribe:
            conn.execute(
                "DELETE FROM channel_subscribers WHERE channel_id=0 AND user_key=?",
                (user_key,),
            )
        elif not is_creator_sub:
            # Личный аккаунт создателя не входит в подписчики официального канала:
            # посты публикуются строго от имени канала «АльтСвязь · Новости».
            conn.execute(
                "INSERT OR IGNORE INTO channel_subscribers(channel_id, user_key) VALUES(0, ?)",
                (user_key,),
            )
        else:
            conn.execute(
                "DELETE FROM channel_subscribers WHERE channel_id=0 AND user_key=?",
                (user_key,),
            )
        conn.commit()
        total = _official_channel_subscriber_count(conn)
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "subscribed": (not unsubscribe) and not is_creator_sub,
        "subscribers": int(total or 0),
    })


async def api_channel_status(request):
    """GET /api/channel/status — подписан ли пользователь на «АльтСвязь · Новости»."""
    user_key, _fp, _ip = _resolve_identity(request)
    conn = _db_conn()
    try:
        info = _official_channel_info(conn, user_key)
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "subscribed": bool(info["subscribed"]),
        "subscribers": int(info["subscribers"]),
        "channel": info,
    })


async def api_channel_subscribers(request):
    """GET /api/channel/subscribers — подписчики «АльтСвязь · Новости» для владельца канала.

    Список доступен только создателю (is_creator == true); обычным пользователям
    возвращается 403. Сам аккаунт создателя в список не включается.

    Идентификация создателя: Authorization: Bearer <token> (или X-Session-Token),
    заголовок X-User-Key, параметры user_key / user_id в query.
    """
    viewer_keys = _channel_viewer_keys(request)
    requester_key = viewer_keys[0] if viewer_keys else "guest"
    conn = _db_conn()
    try:
        if requester_key != "guest":
            try:
                _ensure_profile(conn, requester_key)
            except Exception:  # noqa: BLE001
                pass
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        requester_is_creator = False
        for k in viewer_keys:
            try:
                if _is_creator_user_key(conn, k):
                    requester_is_creator = True
                    requester_key = k
                    break
            except Exception:  # noqa: BLE001
                pass
        if not requester_is_creator:
            return web.json_response(
                {"ok": False, "error": "Список подписчиков доступен только владельцу канала",
                 "total_count": 0, "subscribers": []},
                status=403,
            )
        rows = conn.execute(
            "SELECT p.user_key, p.username, p.display_name, p.nickname, p.friend_code, p.is_verified "
            "FROM channel_subscribers cs JOIN chat_profiles p ON p.user_key = cs.user_key "
            "WHERE cs.channel_id = 0 ORDER BY cs.rowid ASC"
        ).fetchall()
        creator_keys = set()
        try:
            creator_keys.update(_creator_user_keys(conn))
        except Exception:  # noqa: BLE001
            pass
        creator_keys.add(requester_key)
        for k in viewer_keys:
            try:
                if _is_creator_user_key(conn, k):
                    creator_keys.add(k)
            except Exception:  # noqa: BLE001
                pass
        subscribers = []
        for r in rows:
            uk = r["user_key"]
            if not uk or uk in creator_keys:
                continue
            try:
                if _is_creator_profile_row(r):
                    continue
            except Exception:  # noqa: BLE001
                pass
            try:
                st = _status_for(conn, uk, "", requester_key)
            except Exception:  # noqa: BLE001
                st = {"is_online": False, "online_label": "был(а) давно"}
            is_online = bool(st.get("is_online", False))
            av = _avatar_b64_for(conn, uk)
            display = (r["display_name"] or r["nickname"] or r["username"] or "Пользователь").strip()
            subscribers.append({
                "user_key": uk,
                "username": r["username"] or "",
                "display_name": html_escape(display),
                "friend_code": r["friend_code"] or "",
                "code": r["friend_code"] or "",
                "avatar_b64": av,
                "verified": bool(r["is_verified"]),
                "is_verified": bool(r["is_verified"]),
                "is_online": is_online,
                "online_label": st.get("online_label", "") or ("в сети" if is_online else "был(а) давно"),
            })
        subscribers.sort(key=lambda m: (not m["is_online"], m["display_name"].lower()))
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "total_count": len(subscribers),
        "online_count": sum(1 for m in subscribers if m["is_online"]),
        "subscribers": subscribers[:500],
    })


async def api_stories_get(request):
    """Список активных историй (24ч), непросроченные, от новых к старым."""
    user_key, _fp, _ip = _resolve_identity(request)
    # Автоочистка просроченных историй перед выдачей
    try:
        _purge_expired_stories()
    except Exception:  # noqa: BLE001
        pass
    now = datetime.now().isoformat()
    out = []
    conn = _db_conn()
    try:
        _run_migrations(conn)
        rows = conn.execute(
            "SELECT id,user_id,username,display_name,avatar_b64,image_b64,caption,created_at,expires_at,privacy "
            "FROM stories WHERE expires_at > ? ORDER BY id DESC LIMIT 200", (now,)
        ).fetchall()
        for r in rows:
            author_key = r["user_id"] or ""
            privacy = ((r["privacy"] if "privacy" in r.keys() else "") or "public").strip().lower()
            if privacy not in ("public", "private"):
                privacy = "public"
            mine = bool(user_key and user_key != "guest" and author_key == user_key)
            if privacy == "private" and not mine and not _story_visible_to(conn, user_key, author_key):
                continue
            out.append({
                "id": r["id"],
                "user_id": author_key,
                "username": r["username"] or "",
                "display_name": r["display_name"] or "",
                "avatar_b64": r["avatar_b64"] or "",
                "image_b64": r["image_b64"] or "",
                "caption": r["caption"] or "",
                "created_at": r["created_at"] or "",
                "expires_at": r["expires_at"] or "",
                "privacy": privacy,
                "mine": mine,
            })
            if len(out) >= 80:
                break
    finally:
        conn.close()
    return web.json_response({"ok": True, "stories": out})


async def api_stories_post(request):
    """Публикация истории (24ч). В режиме site — только PRO, в rustore — всегда."""
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    user_key, _fp, _ip = _resolve_identity(request)
    if user_key == "guest":
        return web.json_response({"ok": False, "error": "Не удалось распознать устройство"}, status=400)
    conn = _db_conn()
    try:
        _ensure_profile(conn, user_key)
        mode = _app_build_mode(request)
        privacy = (body.get("privacy") or "public").strip().lower()
        if privacy not in ("public", "private"):
            privacy = "public"
        if mode != "rustore" and not _profile_pro_active(conn, user_key):
            prow = conn.execute("SELECT username FROM chat_profiles WHERE user_key=?", (user_key,)).fetchone()
            creator_username = (prow["username"] or "").strip().lower() if prow else ""
            if creator_username not in CREATOR_USERNAMES:
                conn.close()
                return web.json_response({"ok": False, "error": "pro_required", "pro_required": True}, status=403)
        b64 = (body.get("image_b64") or body.get("image") or "").strip()
        if b64.startswith("data:") and "," in b64:
            _, _, b64 = b64.partition(",")
            b64 = b64.strip()
        if not b64:
            conn.close()
            return web.json_response({"ok": False, "error": "Нет фото"}, status=400)
        try:
            raw = base64.b64decode(b64, validate=False)
        except Exception:  # noqa: BLE001
            conn.close()
            return web.json_response({"ok": False, "error": "Некорректные данные фото"}, status=400)
        if len(raw) > 2 * 1024 * 1024:
            conn.close()
            return web.json_response({"ok": False, "error": "Фото слишком большое (макс. 2 МБ)"}, status=413)
        caption = html_escape((body.get("caption") or "").strip())[:280]
        profile = conn.execute("SELECT username, display_name, nickname, avatar_b64 FROM chat_profiles WHERE user_key=?", (user_key,)).fetchone()
        avatar_raw = profile["avatar_b64"] if profile else None
        avatar_b64_out = base64.b64encode(avatar_raw).decode("ascii") if avatar_raw else ""
        now = datetime.now()
        expires = now + timedelta(hours=24)
        cur = conn.execute(
            "INSERT INTO stories(user_id,username,display_name,avatar_b64,image_b64,caption,created_at,expires_at,privacy) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (
                user_key,
                (profile["username"] or "") if profile else "",
                (profile["display_name"] or profile["nickname"] or "") if profile else "",
                avatar_b64_out,
                b64,
                caption,
                now.isoformat(),
                expires.isoformat(),
                privacy,
            ),
        )
        conn.commit()
        story_id = cur.lastrowid
        conn.close()
    except Exception as exc:  # noqa: BLE001
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
        return web.json_response({"ok": False, "error": str(exc)}, status=500)
    return web.json_response({"ok": True, "story": {
        "id": story_id, "created_at": datetime.now().isoformat(), "privacy": privacy,
    }})


async def _stories_cleanup_loop(app):
    """Фоновая автоочистка просроченных историй (каждые 5 минут)."""
    try:
        while True:
            try:
                _purge_expired_stories()
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(300)
    except asyncio.CancelledError:
        pass


# ---------------------------------------------------------------------------
# WebSocket: реальное присутствие «в сети» и мгновенная рассылка сообщений
# ---------------------------------------------------------------------------
_WS_CLIENTS = {}


def _ws_broadcast(user_keys, payload):
    """Отправляет JSON-событие всем открытым WebSocket-сессиям указанных пользователей."""
    targets = [uk for uk in (user_keys or []) if uk and uk != "guest"]
    if not targets:
        return
    try:
        loop = asyncio.get_event_loop()
    except Exception:  # noqa: BLE001
        return
    if loop.is_closed():
        return
    for uk in targets:
        for ws in list(_WS_CLIENTS.get(uk, ())):
            try:
                loop.create_task(ws.send_json(payload))
            except Exception:  # noqa: BLE001
                pass


def _profile_username_for_key(user_key):
    """@username (без @) профиля по user_key — для идентификации отправителя на клиенте."""
    uk = (user_key or "").strip()
    if not uk or uk == "guest":
        return ""
    try:
        conn = _db_conn()
        try:
            row = conn.execute(
                "SELECT username FROM chat_profiles WHERE user_key=? LIMIT 1", (uk,)
            ).fetchone()
            if row:
                return (row["username"] or "").strip().lstrip("@")
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        pass
    return ""


def _ws_notify_dm(peer_key, sender_key, msg):
    """Мгновенная доставка нового личного сообщения через WebSocket.

    В событии передаются все идентификаторы отправителя (from_key, from_username,
    message.username), чтобы клиент мгновенно сопоставил собеседника по любому из них.
    """
    sender_username = _profile_username_for_key(sender_key)
    msg_out = dict(msg) if isinstance(msg, dict) else msg
    if isinstance(msg_out, dict) and sender_username:
        msg_out.setdefault("username", sender_username)
        msg_out.setdefault("sender_username", sender_username)
    payload = {
        "type": "message",
        "peer": sender_key,
        "from_key": sender_key,
        "from_username": sender_username,
        "message": msg_out,
    }
    _ws_broadcast([peer_key, sender_key], payload)


def _ws_typing_target_keys(data):
    """Разбирает адресата события typing/typing_stop по всем известным идентификаторам."""
    raw_ids = []
    for field in (
        "to", "peer", "to_username", "to_key", "to_user_key",
        "peer_username", "peer_key", "to_id", "id",
    ):
        val = str(data.get(field) or "").strip()
        if val:
            raw_ids.append(val)
    target_keys = set()
    resolved_key = ""
    for raw in raw_ids:
        norm = raw.lstrip("@").strip().lower()
        if raw:
            target_keys.add(raw)
        if norm:
            target_keys.add(norm)
            target_keys.add("@" + norm)
        try:
            rk = _call_resolve_peer(raw)
        except Exception:  # noqa: BLE001
            rk = ""
        if rk and not resolved_key:
            resolved_key = rk
        if rk:
            target_keys.add(rk)
            try:
                target_keys.update(_call_identity_keys(rk))
            except Exception:  # noqa: BLE001
                pass
    norm_keys = {k.lstrip("@").strip().lower() for k in target_keys}
    for ws_key in list(_WS_CLIENTS.keys()):
        if ws_key == resolved_key or ws_key.strip().lower() in norm_keys:
            target_keys.add(ws_key)
    return raw_ids, target_keys, resolved_key


def _ws_presence_peers(user_key):
    """Активные собеседники пользователя (друзья/контакты в обе стороны)."""
    peers = set()
    uk = (user_key or "").strip()
    if not uk or uk == "guest":
        return peers
    conn = _db_conn()
    try:
        try:
            for r in conn.execute(
                "SELECT friend_key FROM chat_friends WHERE user_key=?", (uk,)
            ).fetchall():
                v = (r["friend_key"] or "").strip()
                if v and v != uk:
                    peers.add(v)
            for r in conn.execute(
                "SELECT user_key FROM chat_friends WHERE friend_key=?", (uk,)
            ).fetchall():
                v = (r["user_key"] or "").strip()
                if v and v != uk:
                    peers.add(v)
        except sqlite3.Error:
            pass
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
    return peers


def _ws_broadcast_offline(user_key, off_ts):
    """Мгновенно сообщает активным собеседникам, что пользователь вышел (только что)."""
    targets = set()
    for peer in _ws_presence_peers(user_key):
        targets.add(peer)
        try:
            targets.update(_call_identity_keys(peer))
        except Exception:  # noqa: BLE001
            pass
    # Дополнительно — все открытые WS-собеседники, кроме самого ушедшего.
    for ws_key in list(_WS_CLIENTS.keys()):
        if ws_key != user_key:
            targets.add(ws_key)
    payload = {
        "type": "presence",
        "event": "offline",
        "user_key": user_key,
        "from_key": user_key,
        "is_online": False,
        "online_label": "был(а) только что",
        "last_seen_ts": off_ts,
        "last_seen_at": int(off_ts),
    }
    _ws_broadcast(sorted(targets), payload)


async def api_ws(request):
    """GET /ws?token=... — WebSocket пользователя.

    Пока соединение открыто, пользователь считается онлайн (is_online=1).
    При разрыве соединения (если других WS-сессий нет) — мгновенно офлайн
    с точным временем last_seen_ts = now.
    """
    token = (request.query.get("token") or "").strip()
    if not token:
        token = _session_token_from_request(request)
    user_key = _session_user_key(token) if token else ""
    if not user_key:
        user_key = (request.query.get("user_key") or "").strip()
    if not user_key:
        user_key = _user_key(request)
    ws = web.WebSocketResponse(heartbeat=25, max_msg_size=65536)
    await ws.prepare(request)
    registered = bool(user_key and user_key != "guest")
    if registered:
        _WS_CLIENTS.setdefault(user_key, set()).add(ws)
        _mark_online_state(user_key, True)
    try:
        await ws.send_json({"type": "hello", "user_key": user_key, "ts": time.time(), "is_online": registered})
        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    data = json.loads(msg.data)
                except Exception:  # noqa: BLE001
                    data = {}
                mtype = str(data.get("type") or "").lower()
                if mtype in ("ping", "heartbeat"):
                    if registered:
                        _mark_online_state(user_key, True)
                    try:
                        await ws.send_json({"type": "pong", "ts": time.time()})
                    except Exception:  # noqa: BLE001
                        break
                elif mtype == "typing":
                    # Собеседник ищется по любому идентификатору: user_key, username без @, id.
                    raw_ids, target_keys, resolved_key = _ws_typing_target_keys(data)
                    if raw_ids:
                        from_username = _profile_username_for_key(user_key)
                        # Держим HTTP-фолбэк (/api/dm → peer_typing) в том же состоянии,
                        # что и мгновенное WebSocket-событие «печатает...».
                        if registered:
                            try:
                                _typing_set(user_key, resolved_key or raw_ids[0].lstrip("@"))
                            except Exception:  # noqa: BLE001
                                pass
                        _ws_broadcast(sorted(target_keys), {
                            "type": "typing",
                            "from_key": user_key,
                            "from_username": from_username,
                        })
                elif mtype == "typing_stop":
                    # Мгновенная остановка «печатает...» у собеседника в тот же тик.
                    if registered:
                        try:
                            _typing_clear(user_key)
                        except Exception:  # noqa: BLE001
                            pass
                    raw_ids, target_keys, _resolved_key = _ws_typing_target_keys(data)
                    if raw_ids or target_keys:
                        from_username = _profile_username_for_key(user_key)
                        _ws_broadcast(sorted(target_keys), {
                            "type": "typing_stop",
                            "from_key": user_key,
                            "from_username": from_username,
                        })
                elif mtype == "offline":
                    if registered:
                        off_ts = int(time.time())
                        _mark_online_state(user_key, False, off_ts)
                        try:
                            _typing_clear(user_key)
                        except Exception:  # noqa: BLE001
                            pass
                        _ws_broadcast_offline(user_key, off_ts)
                elif mtype in ("call_answer", "call_reject", "call_end",
                               "webrtc_offer", "webrtc_answer", "webrtc_ice"):
                    peer_raw = str(data.get("peer") or data.get("to") or "").strip()
                    peer_key = _call_resolve_peer(peer_raw) if peer_raw else ""
                    if registered and peer_key and peer_key != user_key:
                        relay = dict(data)
                        relay["type"] = mtype
                        relay["from"] = user_key
                        relay["from_key"] = user_key
                        if mtype in ("webrtc_offer", "webrtc_answer", "webrtc_ice"):
                            _call_signal_store(peer_key, relay)
                        else:
                            _ws_broadcast([peer_key], relay)
            elif msg.type == web.WSMsgType.ERROR:
                break
    finally:
        if registered:
            conns = _WS_CLIENTS.get(user_key)
            if conns is not None:
                conns.discard(ws)
                if not conns:
                    _WS_CLIENTS.pop(user_key, None)
                    off_ts = int(time.time())
                    _mark_online_state(user_key, False, off_ts)
                    try:
                        _typing_clear(user_key)
                    except Exception:  # noqa: BLE001
                        pass
                    # Мгновенно рассылаем собеседникам точный статус «только что»
                    # (без 25-секундной задержки ONLINE_WINDOW_SEC).
                    _ws_broadcast_offline(user_key, off_ts)
    return ws


async def _on_app_startup(app):
    app["stories_cleanup_task"] = asyncio.ensure_future(_stories_cleanup_loop(app))


async def _on_app_cleanup(app):
    task = app.get("stories_cleanup_task")
    if task is not None:
        task.cancel()




# ---------------------------------------------------------------------------
# «АльтСвязь 2.0.6»: единый поиск людей и каналов от 2 символов
# ---------------------------------------------------------------------------
def _search_accounts_rows(conn, raw_q, exclude_key=""):
    """Ищет зарегистрированные аккаунты в users и chat_profiles от 2 символов.

    Очищает запрос от @ и пробелов, сравнивает без учёта регистра (включая
    кириллицу через Python .lower(), т.к. SQLite LOWER() не знает кириллицу),
    исключает только самого текущего пользователя и технические guest-записи.
    Возвращает список словарей с полями профиля (user_key, username,
    display_name, nickname, friend_code, is_verified, last_seen_ts, last_seen_at).
    """
    q = (raw_q or "").strip().lstrip("@").strip().lower().replace("ё", "е")
    if len(q) < 2:
        return []

    def _norm(v):
        return (v or "").strip().lower().replace("ё", "е")

    merged = {}

    def _touch(uk, username="", display_name="", nickname="", friend_code="",
               is_verified=0, last_seen_ts=0.0, last_seen_at=0, updated_at=0.0):
        uk = (uk or "").strip()
        if not uk or uk == "guest" or uk.lower().startswith("guest"):
            return
        if exclude_key and uk == exclude_key:
            return
        cur = merged.get(uk)
        if cur is None:
            cur = {
                "user_key": uk, "username": "", "display_name": "", "nickname": "",
                "friend_code": "", "is_verified": 0, "last_seen_ts": 0.0,
                "last_seen_at": 0, "updated_at": 0.0,
            }
            merged[uk] = cur
        if username and not cur["username"]:
            cur["username"] = str(username).strip()
        if display_name and not cur["display_name"]:
            cur["display_name"] = str(display_name).strip()
        if nickname and not cur["nickname"]:
            cur["nickname"] = str(nickname).strip()
        if friend_code and not cur["friend_code"]:
            cur["friend_code"] = str(friend_code).strip()
        try:
            cur["is_verified"] = max(int(cur.get("is_verified") or 0), int(is_verified or 0))
        except (TypeError, ValueError):
            pass
        for fld in ("last_seen_ts", "last_seen_at", "updated_at"):
            try:
                val = float(locals().get(fld) or 0)
                if val > float(cur.get(fld) or 0):
                    cur[fld] = val
            except (TypeError, ValueError):
                pass

    # 1) Профили пользователей (username / display_name / nickname)
    try:
        for r in conn.execute(
            "SELECT user_key, username, display_name, nickname, friend_code, is_verified, "
            "last_seen_ts, last_seen_at, updated_at FROM chat_profiles"
        ).fetchall():
            _touch(
                r["user_key"], r["username"], r["display_name"], r["nickname"],
                r["friend_code"], r["is_verified"], r["last_seen_ts"],
                r["last_seen_at"], r["updated_at"],
            )
    except sqlite3.Error:
        pass

    # 2) Вся таблица users (username/display_name добавляются, если колонки есть)
    try:
        ucols = {row[1] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
        if "user_key" in ucols:
            sel = ["user_key"]
            sel.append("nickname" if "nickname" in ucols else "'' AS nickname")
            sel.append("username" if "username" in ucols else "'' AS username")
            sel.append("display_name" if "display_name" in ucols else "'' AS display_name")
            sel.append("is_verified" if "is_verified" in ucols else "0 AS is_verified")
            for r in conn.execute("SELECT " + ",".join(sel) + " FROM users").fetchall():
                _touch(
                    r["user_key"], r["username"], r["display_name"], r["nickname"],
                    "", r["is_verified"],
                )
    except sqlite3.Error:
        pass

    out = []
    for row in merged.values():
        uname = _norm(row.get("username")).lstrip("@")
        dname = _norm(row.get("display_name"))
        nname = _norm(row.get("nickname"))
        code = _norm(row.get("friend_code"))
        if q in uname or q in dname or q in nname or (code and q == code):
            row["_rank"] = 0 if (uname == q or uname.startswith(q) or nname.startswith(q) or dname.startswith(q)) else 1
            out.append(row)
    out.sort(key=lambda r: (
        r.get("_rank", 1),
        -max(float(r.get("last_seen_ts") or 0), float(r.get("last_seen_at") or 0), float(r.get("updated_at") or 0)),
    ))
    return out


async def api_search_all(request):
    """GET /api/search?q=... — мгновенный поиск людей (display_name, @username)
    и каналов (официальный «АльтСвязь · Новости» + публичные каналы) от 2 символов.

    Поиск без учёта регистра и символа @. Возвращает разделы people и channels.
    """
    user_key, _fp, _ip = _resolve_identity(request)
    raw_q = (request.query.get("q") or "").strip()
    q = raw_q.lstrip("@").strip().lower()
    if len(q) < 2:
        return web.json_response({"ok": True, "query": q, "people": [], "channels": [],
                                  "min_len": 2, "official": None})
    like = f"%{q.replace('ё', 'е')}%"
    conn = _db_conn()
    people = []
    channels = []
    official_payload = None
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        # --- Люди: вся таблица users + профили по @username / имени / нику ---
        try:
            rows = _search_accounts_rows(conn, raw_q, user_key)
        except Exception:  # noqa: BLE001
            rows = []
        for r in rows[:60]:
            uk = r.get("user_key") or ""
            if not uk or uk == user_key or uk == "guest":
                continue
            if not _account_exists_in_users(conn, uk):
                continue
            name = r.get("display_name") or r.get("nickname") or r.get("username") or ""
            try:
                has_conv = _has_messages_for(conn, user_key, uk) if user_key != "guest" else False
            except Exception:  # noqa: BLE001
                has_conv = False
            try:
                st = _status_for(conn, uk, r.get("friend_code") or "", user_key)
            except Exception:  # noqa: BLE001
                st = {}
            av = _avatar_b64_for(conn, uk)
            people.append({
                "user_key": uk,
                "nick": html_escape(name),
                "display_name": html_escape(name),
                "username": r.get("username") or "",
                "code": r.get("friend_code") or "",
                "friend_code": r.get("friend_code") or "",
                "public_key": _public_key_for(conn, uk),
                "is_online": bool(st.get("is_online", False)),
                "online_label": st.get("online_label", ""),
                "last_seen_at": st.get("last_seen_at", 0),
                "last_seen_ts": st.get("last_seen_ts", 0),
                "gender": st.get("gender", ""),
                "is_typing": bool(st.get("is_typing", False)),
                "battery_pct": st.get("battery_pct", -1),
                "verified": bool(r.get("is_verified")),
                "is_verified": bool(r.get("is_verified")),
                "avatar_url": ("data:image/jpeg;base64," + av) if av else "",
                "has_conversation": has_conv,
                "type": "user",
            })
        # --- Каналы: официальный «АльтСвязь · Новости» ---
        off = _official_channel_info(conn, user_key)
        off_title = str(off.get("title") or OFFICIAL_CHANNEL_TITLE).lower().replace("ё", "е")
        if (q in off_title) or (q in "альтсвязь") or (q in "новости") or (q in "altsvyaz") \
                or _is_official_channel_query(q):
            official_payload = {
                "id": "official",
                "official": True,
                "type": "channel",
                "title": off["title"],
                "description": off.get("subtitle", "Официальный канал обновлений"),
                "verified": True,
                "is_verified": True,
                "subscribed": bool(off.get("subscribed")),
                "subscribers": int(off.get("subscribers") or 0),
                "is_creator": bool(off.get("is_creator")),
            }
            channels.append(official_payload)
        # --- Публичные каналы ---
        try:
            ch_rows = conn.execute(
                "SELECT id,owner_key,title,description,created_at FROM channels "
                "WHERE LOWER(title) LIKE ? OR LOWER(description) LIKE ? ORDER BY id DESC LIMIT 30",
                (like, like),
            ).fetchall()
        except sqlite3.Error:
            ch_rows = []
        for c in ch_rows:
            channels.append({
                "id": c["id"],
                "official": False,
                "type": "channel",
                "title": c["title"] or "",
                "description": c["description"] or "",
                "owner_key": c["owner_key"] or "",
                "created_at": c["created_at"] or 0,
                "verified": False,
                "is_verified": False,
                "subscribed": False,
                "subscribers": 0,
                "is_creator": (c["owner_key"] or "") == (user_key or ""),
            })
    finally:
        conn.close()
    return web.json_response({
        "ok": True,
        "query": q,
        "min_len": 2,
        "people": people[:40],
        "channels": channels[:40],
        "official": official_payload,
    })


# ---------------------------------------------------------------------------
# «АльтСвязь 2.0.6»: входящие звонки (POST /api/calls/invite и др.)
# ---------------------------------------------------------------------------
_CALL_INVITES = {}
CALL_INVITE_TTL_SEC = 35.0
_CALL_ROOM_STATUS = {}
CALL_STATUS_TTL_SEC = 300.0


def _call_set_status(room, status, reason=""):
    """Сохраняет статус комнаты звонка: ringing / active / ended (+ reason rejected/ended)."""
    room = str(room or "").strip()
    if not room:
        return
    now = time.time()
    if len(_CALL_ROOM_STATUS) > 500:
        for k in list(_CALL_ROOM_STATUS.keys()):
            it = _CALL_ROOM_STATUS.get(k) or {}
            if now - float(it.get("ts") or 0) > CALL_STATUS_TTL_SEC:
                _CALL_ROOM_STATUS.pop(k, None)
    _CALL_ROOM_STATUS[room] = {"status": status, "reason": reason, "ts": now}


def _call_get_status(room):
    room = str(room or "").strip()
    if not room:
        return None
    it = _CALL_ROOM_STATUS.get(room)
    if not it:
        return None
    if time.time() - float(it.get("ts") or 0) > CALL_STATUS_TTL_SEC:
        _CALL_ROOM_STATUS.pop(room, None)
        return None
    return it


def _call_peer_user_key(conn, raw):
    """Резолвит собеседника звонка: user_key, @username, PA-код или алиас устройства."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    uname = raw.lstrip("@").strip().lower()
    code = _norm_friend_code(raw)
    row = None
    try:
        # 1) user_key в профилях и пользователях
        row = conn.execute("SELECT user_key FROM chat_profiles WHERE user_key=? LIMIT 1", (raw,)).fetchone()
        if not row:
            try:
                row = conn.execute("SELECT user_key FROM users WHERE user_key=? LIMIT 1", (raw,)).fetchone()
            except sqlite3.Error:
                row = None
        # 2) username (@username)
        if not row and uname:
            row = conn.execute(
                "SELECT user_key FROM chat_profiles WHERE LOWER(username)=? LIMIT 1", (uname,)
            ).fetchone()
        # 3) друг-код PA-XXXX
        if not row and code:
            row = conn.execute(
                "SELECT user_key FROM chat_profiles WHERE friend_code=? LIMIT 1", (code,)
            ).fetchone()
        # 4) алиас устройства (старый ключ устройства / вторая запись)
        if not row:
            try:
                alias = conn.execute(
                    "SELECT user_key FROM device_aliases WHERE alias=? OR LOWER(alias)=? LIMIT 1",
                    (raw, uname),
                ).fetchone()
                if alias and alias["user_key"]:
                    row = conn.execute(
                        "SELECT user_key FROM chat_profiles WHERE user_key=? LIMIT 1",
                        (alias["user_key"],),
                    ).fetchone()
                    if not row:
                        row = alias
            except sqlite3.Error:
                row = None
        # 5) устройство по fingerprint (на случай, если передан device_fp)
        if not row:
            try:
                dev = conn.execute(
                    "SELECT user_key FROM devices WHERE device_fp=? LIMIT 1", (raw,)
                ).fetchone()
                if dev and dev["user_key"]:
                    row = dev
            except sqlite3.Error:
                row = None
    except sqlite3.Error:
        row = None
    uk = (row["user_key"] or "").strip() if row else ""
    if uk:
        # Если нашли по алиасу — приводим к каноническому ключу.
        try:
            canon = conn.execute(
                "SELECT user_key FROM device_aliases WHERE alias=? LIMIT 1", (uk,)
            ).fetchone()
            if canon and canon["user_key"]:
                uk = (canon["user_key"] or uk).strip()
        except sqlite3.Error:
            pass
    return uk


def _call_clean_human_text(raw, user_key=""):
    """Отбрасывает технические идентификаторы (user_key U_..., PA-XXXX, guest, цифры)."""
    s = str(raw or "").strip()
    if not s:
        return ""
    low = s.lower().lstrip("@")
    uk = str(user_key or "").strip().lower()
    if not low or low == uk:
        return ""
    if low.startswith("u_") or low.startswith("pa-") or low.startswith("guest"):
        return ""
    if low.isdigit():
        return ""
    return s.strip().lstrip("@").strip()


def _call_caller_identity(conn, user_key):
    """Возвращает (from_name, from_username) звонящего из человеческих полей профиля."""
    name = ""
    username = ""
    try:
        row = conn.execute(
            "SELECT display_name, nickname, username FROM chat_profiles WHERE user_key=? LIMIT 1",
            (user_key,),
        ).fetchone()
        if row:
            keys = row.keys()
            if "display_name" in keys:
                name = str(row["display_name"] or "").strip()
            if not name and "nickname" in keys:
                name = str(row["nickname"] or "").strip()
            if "username" in keys:
                username = str(row["username"] or "").strip().lstrip("@")
    except sqlite3.Error:
        pass
    if not name or not username:
        try:
            ucols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
            if "user_key" in ucols:
                sel = ["user_key"]
                sel.append("display_name" if "display_name" in ucols else "'' AS display_name")
                sel.append("nickname" if "nickname" in ucols else "'' AS nickname")
                sel.append("username" if "username" in ucols else "'' AS username")
                urow = conn.execute(
                    "SELECT " + ",".join(sel) + " FROM users WHERE user_key=? LIMIT 1",
                    (user_key,),
                ).fetchone()
                if urow:
                    if not name:
                        name = str(urow["display_name"] or urow["nickname"] or "").strip()
                    if not username:
                        username = str(urow["username"] or "").strip().lstrip("@")
        except sqlite3.Error:
            pass
    name = _call_clean_human_text(name, user_key)
    username = _call_clean_human_text(username, user_key)
    if not name:
        name = username
    return name, username


def _call_identity_keys(user_key):
    """Все ключи/алиасы/@username получателя для поиска приглашений и WS-рассылки."""
    keys = set()
    uk = (user_key or "").strip()
    if not uk or uk == "guest":
        return keys
    keys.add(uk)
    conn = _db_conn()
    try:
        try:
            row = conn.execute(
                "SELECT username, friend_code FROM chat_profiles WHERE user_key=? LIMIT 1", (uk,)
            ).fetchone()
            if row:
                uname = (row["username"] or "").strip().lower().lstrip("@")
                if uname:
                    keys.add(uname)
                    keys.add("@" + uname)
                if row["friend_code"]:
                    keys.add(str(row["friend_code"]).strip())
        except sqlite3.Error:
            pass
        try:
            for a in conn.execute(
                "SELECT alias FROM device_aliases WHERE user_key=?", (uk,)
            ).fetchall():
                alias = (a["alias"] or "").strip()
                if alias:
                    keys.add(alias)
        except sqlite3.Error:
            pass
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
    return keys


def _call_find_invite(user_key):
    """Активное (не старше 35 с) входящее приглашение для пользователя по любому его ключу."""
    if not user_key or user_key == "guest":
        return None
    now = time.time()
    my_keys = _call_identity_keys(user_key)
    my_keys.add(user_key.strip().lower())
    found = None
    for k in list(_CALL_INVITES.keys()):
        it = _CALL_INVITES.get(k) or {}
        if now - float(it.get("ts") or 0) > CALL_INVITE_TTL_SEC:
            _CALL_INVITES.pop(k, None)
            continue
        targets = set(str(x) for x in (it.get("target_keys") or []))
        targets.add(str(k))
        uname = str(it.get("peer_username") or "").strip().lower().lstrip("@")
        matched = (
            k == user_key
            or k.lower() in my_keys
            or bool(targets & my_keys)
            or (bool(uname) and (uname in my_keys or ("@" + uname) in my_keys))
        )
        if matched:
            if found is None or float(it.get("ts") or 0) >= float(found.get("ts") or 0):
                found = it
    return found


def _call_pop_invite(user_key):
    """Забирает и удаляет активное входящее приглашение пользователя (по всем ключам)."""
    inv = _call_find_invite(user_key)
    if not inv:
        return None
    room = str(inv.get("room") or "")
    from_key = str(inv.get("from_key") or "")
    for k in list(_CALL_INVITES.keys()):
        it = _CALL_INVITES.get(k) or {}
        if it is inv or (room and str(it.get("room") or "") == room and str(it.get("from_key") or "") == from_key):
            _CALL_INVITES.pop(k, None)
    return inv


def _call_drop_room_invites(room, from_key=""):
    """Убирает ожидающие приглашения комнаты (отмена/завершение/ответ)."""
    room = str(room or "").strip()
    from_key = str(from_key or "").strip()
    for k in list(_CALL_INVITES.keys()):
        it = _CALL_INVITES.get(k) or {}
        same_room = bool(room) and str(it.get("room") or "") == room
        same_from = bool(from_key) and str(it.get("from_key") or "") == from_key and (not room or not it.get("room"))
        if same_room or same_from:
            _CALL_INVITES.pop(k, None)


async def api_calls_invite(request):
    """POST /api/calls/invite — сигнал входящего аудио-/видеозвонка собеседнику.

    Тело: {peer_username, peer_key, room_id, call_type: "audio"|"video"}
    (поддерживаются и старые поля peer|code|to|user_key, room, audio_only).
    Собеседнику мгновенно уходит WebSocket-событие call_invite во все его сокеты,
    а также приглашение доступно через GET /api/calls/pending (TTL 35 сек).
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if not isinstance(body, dict):
        body = {}
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    peer_candidates = [
        body.get("peer_key"),
        body.get("peer_username"),
        body.get("peer"),
        body.get("code"),
        body.get("to"),
        body.get("user_key"),
        body.get("username"),
    ]
    room = str(body.get("room_id") or body.get("room") or "").strip()[:64]
    call_type = str(body.get("call_type") or "").strip().lower()
    if call_type not in ("audio", "video"):
        call_type = "audio" if bool(body.get("audio_only", True)) else "video"
    audio_only = call_type == "audio"
    if not room or not any(str(c or "").strip() for c in peer_candidates):
        return web.json_response({"ok": False, "error": "Нужен собеседник и комната звонка"}, status=400)
    conn = _db_conn()
    stranger_calls_blocked = False
    try:
        peer_key = ""
        for cand in peer_candidates:
            raw_c = str(cand or "").strip()
            if not raw_c:
                continue
            peer_key = _call_peer_user_key(conn, raw_c)
            if peer_key:
                break
        from_name, from_username = _call_caller_identity(conn, user_key)
        peer_username = ""
        if peer_key:
            try:
                prow = conn.execute(
                    "SELECT username FROM chat_profiles WHERE user_key=?", (peer_key,)
                ).fetchone()
                if prow and prow["username"]:
                    peer_username = (prow["username"] or "").strip().lstrip("@")
            except sqlite3.Error:
                pass
            # «Запретить звонки от незнакомцев» (АльтСвязь PRO): блокируем вызов
            # от того, с кем нет переписки/контакта. Создатель и сам звонящий — исключения.
            if (
                peer_key != user_key
                and _privacy_flag(conn, peer_key, "deny_strangers_calls")
                and not _is_contact_for(conn, user_key, peer_key)
                and not _is_creator_user_key(conn, user_key)
            ):
                stranger_calls_blocked = True
    finally:
        conn.close()
    if not peer_key or peer_key == "guest":
        return web.json_response({"ok": False, "error": "Собеседник не найден"}, status=404)
    if stranger_calls_blocked:
        return web.json_response(
            {"ok": False, "error": "Пользователь принимает звонки только от знакомых"},
            status=403,
        )
    target_keys = _call_identity_keys(peer_key)
    target_keys.add(peer_key)
    entry = {
        "room": room,
        "room_id": room,
        "audio_only": audio_only,
        "call_type": call_type,
        "from_key": user_key,
        "from_username": from_username,
        "from_name": from_name,
        "caller_name": from_name,
        "peer_key": peer_key,
        "peer_username": peer_username,
        "target_keys": sorted(target_keys),
        "ts": time.time(),
    }
    _CALL_INVITES[peer_key] = entry
    _call_set_status(room, "ringing")
    # Рассылаем call_invite во все WebSocket-сокеты получателя (все его ключи/алиасы).
    _ws_broadcast(sorted(target_keys), {
        "type": "call_invite",
        "room": room,
        "room_id": room,
        "audio_only": audio_only,
        "call_type": call_type,
        "from": user_key,
        "from_key": user_key,
        "from_username": from_username,
        "from_name": from_name,
        "caller_name": from_name,
        "caller_username": from_username,
    })
    return web.json_response({
        "ok": True, "peer_key": peer_key, "room": room, "room_id": room,
        "audio_only": audio_only, "call_type": call_type, "from_name": from_name,
        "from_username": from_username, "caller_name": from_name,
        "ttl_sec": CALL_INVITE_TTL_SEC,
    })


async def api_calls_pending(request):
    """GET /api/calls/pending — входящий звонок, ожидающий ответа (резерв для WebSocket)."""
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "call": None}, status=401)
    inv = _call_find_invite(user_key)
    if not inv:
        return web.json_response({"ok": True, "call": None})
    from_name = str(inv.get("from_name") or inv.get("caller_name") or "").strip()
    from_username = str(inv.get("from_username") or "").strip().lstrip("@")
    from_key = str(inv.get("from_key") or "").strip()
    if (not from_name or not from_username) and from_key:
        conn = _db_conn()
        try:
            fresh_name, fresh_username = _call_caller_identity(conn, from_key)
            if not from_name:
                from_name = fresh_name
            if not from_username:
                from_username = fresh_username
        finally:
            conn.close()
    from_name = _call_clean_human_text(from_name, from_key) or from_username
    from_username = _call_clean_human_text(from_username, from_key)
    return web.json_response({"ok": True, "call": {
        "room": inv.get("room", ""),
        "room_id": inv.get("room_id") or inv.get("room", ""),
        "audio_only": bool(inv.get("audio_only", True)),
        "call_type": inv.get("call_type") or ("audio" if bool(inv.get("audio_only", True)) else "video"),
        "from_key": from_key,
        "from_username": from_username,
        "from_name": from_name,
        "caller_name": from_name,
        "caller_username": from_username,
        "ttl_sec": CALL_INVITE_TTL_SEC,
    }})


async def api_calls_decline(request):
    """POST /api/calls/decline — отклонить/завершить входящий звонок."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if not isinstance(body, dict):
        body = {}
    user_key, _fp, _ip = _resolve_identity(request)
    inv = _call_pop_invite(user_key) if user_key else None
    peer = ""
    if inv:
        peer = inv.get("from_key", "")
    if not peer:
        raw_peer = str(body.get("peer_key") or body.get("peer_username") or body.get("peer") or body.get("code") or body.get("to") or "").strip()
        if raw_peer:
            conn = _db_conn()
            try:
                peer = _call_peer_user_key(conn, raw_peer)
            finally:
                conn.close()
    if peer and peer != user_key:
        room = (inv.get("room", "") if inv else "") or str(body.get("room_id") or body.get("room") or "")
        _call_drop_room_invites(room)
        _call_set_status(room, "ended", "rejected")
        targets = sorted(_call_identity_keys(peer) | {peer})
        _ws_broadcast(targets, {"type": "call_rejected", "from": user_key, "from_key": user_key, "room": room, "room_id": room})
        _ws_broadcast(targets, {"type": "call_reject", "from": user_key, "from_key": user_key, "room": room, "room_id": room})
        _ws_broadcast(targets, {"type": "call_declined", "from": user_key, "from_key": user_key, "room": room, "room_id": room})
    return web.json_response({"ok": True, "declined": True, "rejected": True})


async def api_calls_status(request):
    """GET /api/calls/status?room=... — резервная проверка статуса комнаты звонка."""
    room = (request.query.get("room") or "").strip()
    if not room:
        return web.json_response({"ok": False, "error": "Нужна комната"}, status=400)
    it = _call_get_status(room)
    if not it:
        return web.json_response({"ok": True, "status": "unknown", "reason": ""})
    return web.json_response({
        "ok": True,
        "status": it.get("status", ""),
        "reason": it.get("reason", ""),
    })


# ---------------------------------------------------------------------------
# «АльтСвязь 2.0.7»: нативный P2P WebRTC — сигнализация звонка через сервер
# ---------------------------------------------------------------------------
_CALL_SIGNALS = {}
_CALL_SIGNAL_SEQ = 0
CALL_SIGNAL_TTL_SEC = 90.0


def _call_resolve_peer(raw):
    raw = (raw or "").strip()
    if not raw:
        return ""
    conn = _db_conn()
    try:
        return _call_peer_user_key(conn, raw)
    except Exception:  # noqa: BLE001
        return ""
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass


def _call_signal_store(peer_key, payload):
    """Кладёт сигнал в очередь получателя и мгновенно шлёт его по WebSocket."""
    global _CALL_SIGNAL_SEQ
    now = time.time()
    _CALL_SIGNAL_SEQ += 1
    item = dict(payload or {})
    item["id"] = _CALL_SIGNAL_SEQ
    item["ts"] = now
    if not peer_key:
        return item["id"]
    lst = _CALL_SIGNALS.get(peer_key) or []
    lst = [x for x in lst if now - float(x.get("ts") or 0) <= CALL_SIGNAL_TTL_SEC]
    lst.append(item)
    _CALL_SIGNALS[peer_key] = lst[-120:]
    event = {k: v for k, v in item.items() if k != "ts"}
    _ws_broadcast([peer_key], event)
    return item["id"]


def _call_peer_from_body(user_key, body, inv=None):
    if inv and inv.get("from_key"):
        return inv.get("from_key", "")
    raw_peer = str(
        body.get("peer_key") or body.get("peer") or body.get("peer_username")
        or body.get("code") or body.get("to") or body.get("user_key") or ""
    ).strip()
    return _call_resolve_peer(raw_peer) if raw_peer else ""


async def api_calls_answer(request):
    """POST /api/calls/answer — собеседник принял входящий звонок (call_answer)."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if not isinstance(body, dict):
        body = {}
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    inv = _call_pop_invite(user_key)
    peer = _call_peer_from_body(user_key, body, inv)
    room = str(body.get("room_id") or body.get("room") or (inv.get("room") if inv else "") or "")
    audio_only = bool(body.get("audio_only", inv.get("audio_only", True) if inv else True))
    _call_drop_room_invites(room)
    if room:
        _call_set_status(room, "active")
    if peer and peer != user_key:
        _ws_broadcast(sorted(_call_identity_keys(peer) | {peer}), {
            "type": "call_answer",
            "from": user_key,
            "from_key": user_key,
            "room": room,
            "room_id": room,
            "audio_only": audio_only,
        })
    return web.json_response({"ok": True, "answered": True, "peer_key": peer, "room": room})


async def api_calls_reject(request):
    """POST /api/calls/reject — собеседник отклонил входящий звонок (call_reject)."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if not isinstance(body, dict):
        body = {}
    user_key, _fp, _ip = _resolve_identity(request)
    inv = _call_pop_invite(user_key) if user_key else None
    peer = _call_peer_from_body(user_key, body, inv)
    room = str(body.get("room_id") or body.get("room") or (inv.get("room") if inv else "") or "")
    _call_drop_room_invites(room)
    _call_set_status(room, "ended", "rejected")
    if peer and peer != user_key:
        targets = sorted(_call_identity_keys(peer) | {peer})
        _ws_broadcast(targets, {"type": "call_rejected", "from": user_key, "from_key": user_key, "room": room, "room_id": room})
        _ws_broadcast(targets, {"type": "call_reject", "from": user_key, "from_key": user_key, "room": room, "room_id": room})
        _ws_broadcast(targets, {"type": "call_declined", "from": user_key, "from_key": user_key, "room": room, "room_id": room})
    return web.json_response({"ok": True, "rejected": True})


async def api_calls_end(request):
    """POST /api/calls/end — завершение активного звонка (call_end)."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if not isinstance(body, dict):
        body = {}
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    inv = _call_pop_invite(user_key)
    peer = _call_peer_from_body(user_key, body, inv)
    room = str(body.get("room_id") or body.get("room") or (inv.get("room") if inv else "") or "")
    _call_drop_room_invites(room)
    _call_set_status(room, "ended", "ended")
    if peer and peer != user_key:
        targets = sorted(_call_identity_keys(peer) | {peer})
        _ws_broadcast(targets, {"type": "call_ended", "from": user_key, "from_key": user_key, "room": room, "room_id": room})
        _ws_broadcast(targets, {"type": "call_end", "from": user_key, "from_key": user_key, "room": room, "room_id": room})
    return web.json_response({"ok": True, "ended": True})


async def api_calls_signal(request):
    """POST /api/calls/signal — WebRTC SDP/ICE сигнал собеседнику.

    Тело: {peer|code|to, room, type: "offer"|"answer"|"ice", sdp?, candidate?,
           sdpMid?, sdpMLineIndex?}. События: webrtc_offer / webrtc_answer / webrtc_ice.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if not isinstance(body, dict):
        body = {}
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    raw_peer = str(
        body.get("peer_key") or body.get("peer") or body.get("peer_username")
        or body.get("code") or body.get("to") or body.get("user_key") or ""
    ).strip()
    peer_key = _call_resolve_peer(raw_peer)
    if not peer_key or peer_key == "guest":
        return web.json_response({"ok": False, "error": "Собеседник не найден"}, status=404)
    raw_type = str(body.get("type") or "").strip().lower()
    room = str(body.get("room_id") or body.get("room") or "")[:64]
    if raw_type == "offer":
        event_type = "webrtc_offer"
    elif raw_type == "answer":
        event_type = "webrtc_answer"
    elif raw_type == "ice":
        event_type = "webrtc_ice"
    else:
        return web.json_response({"ok": False, "error": "Неизвестный тип сигнала"}, status=400)
    event = {
        "type": event_type,
        "from": user_key,
        "from_key": user_key,
        "room": room,
    }
    if event_type == "webrtc_ice":
        event["candidate"] = body.get("candidate")
        if body.get("sdpMid") is not None:
            event["sdpMid"] = body.get("sdpMid")
        if body.get("sdpMLineIndex") is not None:
            event["sdpMLineIndex"] = body.get("sdpMLineIndex")
    else:
        event["sdp"] = str(body.get("sdp") or "")
    sid = _call_signal_store(peer_key, event)
    return web.json_response({"ok": True, "id": sid, "to": peer_key})


async def api_calls_signals(request):
    """GET /api/calls/signals?since=<id> — очередь WebRTC-сигналов (резерв для WebSocket)."""
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "signals": []}, status=401)
    try:
        since = int(request.query.get("since") or 0)
    except (TypeError, ValueError):
        since = 0
    now = time.time()
    lst = _CALL_SIGNALS.get(user_key) or []
    alive = [x for x in lst if now - float(x.get("ts") or 0) <= CALL_SIGNAL_TTL_SEC]
    if alive or user_key in _CALL_SIGNALS:
        _CALL_SIGNALS[user_key] = alive
    out = [{k: v for k, v in x.items() if k != "ts"} for x in alive if int(x.get("id") or 0) > since]
    return web.json_response({"ok": True, "signals": out})


async def api_call_page(request):  # noqa: ARG001
    """GET /call.html — собственная страница WebRTC-звонка для WebView приложения.

    Никакого Jitsi: браузерный RTCPeerConnection + getUserMedia + WebSocket
    нашего сервера. Голос/видео идут напрямую между устройствами (P2P),
    сигнализация — через /api/calls/signal и /ws.
    """
    path = os.path.join(BASE_DIR, "call.html")
    try:
        with open(path, "r", encoding="utf-8") as f:
            html = f.read()
    except OSError:
        return web.Response(status=404, text="call.html not found", content_type="text/plain")
    return web.Response(
        text=html,
        content_type="text/html",
        charset="utf-8",
        headers={"Cache-Control": "no-store"},
    )


# ---------------------------------------------------------------------------
# «АльтСвязь 2.0.6»: удаление собственного аккаунта навсегда
# ---------------------------------------------------------------------------
async def api_users_delete(request):
    """POST /api/users/delete — пользователь навсегда удаляет свой аккаунт.

    Удаляет профиль, сессии, устройства, переписки, подписки, истории,
    обращения в поддержку и закрывает все WebSocket-сессии пользователя.
    """
    rate_err = _rate_limited(request)
    if rate_err:
        return web.json_response({"ok": False, "error": rate_err}, status=429)
    user_key, _fp, _ip = _resolve_identity(request)
    if not user_key or user_key == "guest":
        return web.json_response({"ok": False, "error": "Не авторизован"}, status=401)
    conn = _db_conn()
    username = ""
    try:
        try:
            _run_migrations(conn)
        except Exception:  # noqa: BLE001
            pass
        try:
            row = conn.execute(
                "SELECT username, display_name FROM chat_profiles WHERE user_key=?", (user_key,)
            ).fetchone()
            username = (row["username"] or "") if row else ""
        except sqlite3.Error:
            username = ""
        statements = [
            ("DELETE FROM users WHERE user_key=?", (user_key,)),
            ("DELETE FROM user_avatars WHERE user_key=?", (user_key,)),
            ("DELETE FROM chat_profiles WHERE user_key=?", (user_key,)),
            ("DELETE FROM auth_sessions WHERE user_key=?", (user_key,)),
            ("DELETE FROM devices WHERE user_key=?", (user_key,)),
            ("DELETE FROM device_aliases WHERE user_key=?", (user_key,)),
            ("DELETE FROM community_messages WHERE user_key=? OR to_key=?", (user_key, user_key)),
            ("DELETE FROM chat_friends WHERE user_key=? OR friend_key=?", (user_key, user_key)),
            ("DELETE FROM channel_subscribers WHERE user_key=?", (user_key,)),
            ("DELETE FROM room_members WHERE user_key=?", (user_key,)),
            ("DELETE FROM stories WHERE user_id=?", (user_key,)),
            ("DELETE FROM support_chat WHERE user_key=?", (user_key,)),
            ("DELETE FROM support_tickets WHERE user_key=?", (user_key,)),
            ("DELETE FROM max_bindings WHERE user_key=?", (user_key,)),
            ("DELETE FROM chat_reports WHERE reporter_key=? OR target_key=?", (user_key, user_key)),
            ("DELETE FROM dating_profiles WHERE user_key=?", (user_key,)),
        ]
        if username:
            statements.append(("DELETE FROM pro_subscriptions WHERE username=?", (username,)))
            # Упоминания удалённого аккаунта в списках диалогов других людей.
            statements.append(("DELETE FROM chat_friends WHERE LOWER(friend_key)=?", (username.lower(),)))
            statements.append(("DELETE FROM chat_friends WHERE LOWER(user_key)=?", (username.lower(),)))
            statements.append(("DELETE FROM device_aliases WHERE LOWER(alias)=?", (username.lower(),)))
        with _DB_LOCK:
            for sql, args in statements:
                try:
                    conn.execute(sql, args)
                except sqlite3.Error:
                    pass
            conn.commit()
    finally:
        conn.close()
    # Закрываем все живые WebSocket-сессии удалённого аккаунта.
    try:
        loop = asyncio.get_event_loop()
        for ws in list(_WS_CLIENTS.get(user_key, ())):
            try:
                loop.create_task(ws.close())
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        pass
    _WS_CLIENTS.pop(user_key, None)
    try:
        _typing_clear(user_key)
    except Exception:  # noqa: BLE001
        pass
    _call_pop_invite(user_key)
    try:
        _log_activity("account_delete", username, "", "Аккаунт удалён навсегда", ref="auth")
    except Exception:  # noqa: BLE001
        pass
    try:
        schedule_backup(delay=0.0)
    except Exception:  # noqa: BLE001
        pass
    try:
        _SESSION_CACHE.clear()
    except Exception:  # noqa: BLE001
        pass
    return web.json_response({"ok": True, "deleted": True, "note": "Аккаунт удалён навсегда"})


def _make_app():
    app = web.Application(
        middlewares=[_cors_middleware, _security_headers_middleware],
        client_max_size=CLIENT_MAX_SIZE,
    )
    app.on_startup.append(_on_app_startup)
    app.on_cleanup.append(_on_app_cleanup)
    app.router.add_get("/", root_ping)
    app.router.add_get("/api/ping", api_ping)
    app.router.add_get("/api/models", api_models)
    app.router.add_post("/api/chat", api_chat)
    app.router.add_post("/api/ai", api_ai_assist)
    app.router.add_post("/api/build", api_build)
    app.router.add_get("/api/limits", api_limits)
    app.router.add_post("/api/redeem_referral", api_redeem_referral)
    app.router.add_post("/api/pay", api_pay)
    app.router.add_get("/api/payment_result", api_payment_result)
    app.router.add_post("/api/set_owner_key", api_set_owner_key)
    # Чат и Друзья
    app.router.add_post("/api/chat_public", api_chat_public_post)
    app.router.add_get("/api/chat_public", api_chat_public_get)
    # Алиасы для веб-клиента/PWA: общий чат сообщества.
    app.router.add_get("/api/room/messages", api_chat_public_get)
    app.router.add_post("/api/room/messages", api_chat_public_post)
    app.router.add_get("/api/search_people", api_search_people)
    app.router.add_post("/api/friends/add", api_friends_add)
    app.router.add_get("/api/friends", api_friends_list)
    app.router.add_get("/api/chat/people", api_chat_people)
    app.router.add_get("/api/room/members", api_room_members)
    app.router.add_get("/api/chat/search", api_chat_search)
    app.router.add_post("/api/dm", api_dm_post)
    app.router.add_get("/api/dm", api_dm_get)
    app.router.add_get("/api/dm/messages", api_dm_get)
    app.router.add_get("/api/dm/threads", api_dm_threads)
    app.router.add_post("/api/dm/typing", api_dm_typing)
    app.router.add_post("/api/dm/react", api_dm_react)
    # Список чатов: только системные + реальные переписки (с хотя бы 1 сообщением).
    app.router.add_get("/api/chats", api_chats)
    # Алиасы отправки/чтения личных сообщений.
    app.router.add_post("/api/messages/send", api_dm_post)
    # Удаление сообщения: scope="all" (у всех) или scope="self" (только у себя).
    app.router.add_post("/api/messages/delete", api_message_delete)
    app.router.add_get("/api/messages/{peer_id}", api_dm_get_peer)
    # Живое присутствие по heartbeat/offline (алиасы /api/presence/*).
    app.router.add_post("/api/users/heartbeat", api_presence_ping)
    app.router.add_post("/api/users/offline", api_presence_offline)
    # WebSocket: онлайн-присутствие и мгновенная доставка сообщений.
    app.router.add_get("/ws", api_ws)
    # Собственная страница WebRTC-звонка для WebView (без Jitsi и нативных .so).
    app.router.add_get("/call.html", api_call_page)
    # Мгновенный поиск пользователей по @username и имени (в т.ч. пустой запрос).
    app.router.add_get("/api/users/search", api_users_search)
    # Единый мгновенный поиск людей и каналов от 2 символов (АльтСвязь 2.0.6).
    app.router.add_get("/api/search", api_search_all)
    # Живой индикатор «печатает...» (алиас /api/dm/typing).
    app.router.add_post("/api/typing", api_dm_typing)
    # Входящие звонки: сигнал собеседнику, ожидающий звонок, отклонение и WebRTC-сигнализация.
    app.router.add_post("/api/calls/invite", api_calls_invite)
    app.router.add_get("/api/calls/pending", api_calls_pending)
    app.router.add_post("/api/calls/decline", api_calls_decline)
    app.router.add_post("/api/calls/answer", api_calls_answer)
    app.router.add_post("/api/calls/reject", api_calls_reject)
    app.router.add_post("/api/calls/end", api_calls_end)
    app.router.add_get("/api/calls/status", api_calls_status)
    app.router.add_post("/api/calls/signal", api_calls_signal)
    app.router.add_get("/api/calls/signals", api_calls_signals)
    # Удаление собственного аккаунта навсегда.
    app.router.add_post("/api/users/delete", api_users_delete)
    # Облачный бэкап приватного ключа E2EE (PBKDF2-SHA256 -> AES-256-GCM).
    app.router.add_post("/api/e2ee/backup_key", api_e2ee_backup_key)
    # Сквозное шифрование (E2EE): публикация публичного ключа устройства
    app.router.add_post("/api/keys/publish", api_keys_publish)
    # Безопасность диалога: Security Fingerprint (защита от подмены собеседника)
    app.router.add_get("/api/security/fingerprint", api_security_fingerprint)
    # Модерация и поддержка (АльтСвязь)
    app.router.add_post("/api/chat/report", api_chat_report)
    app.router.add_post("/api/support/send", api_support_send)
    app.router.add_get("/api/support/history", api_support_history)
    app.router.add_get("/api/support/messages", api_support_messages_get)
    app.router.add_post("/api/support/messages", api_support_messages_post)
    app.router.add_post("/api/support/reply", api_support_reply)
    app.router.add_post("/api/support/delete", api_support_delete)
    app.router.add_get("/api/support/tickets", api_support_tickets_get)
    app.router.add_get("/api/admin/support/list", api_admin_support_list)
    app.router.add_post("/api/admin/support/answer", api_admin_support_answer)
    # Бесплатное AUTH-подтверждение через MAX-бота (Альт ID)
    app.router.add_post("/api/auth/request", api_auth_request)
    app.router.add_post("/api/auth/confirm", api_auth_confirm)
    app.router.add_get("/api/auth/bot/fetch", api_auth_bot_fetch)
    app.router.add_post("/api/auth/bind", api_auth_bind)
    # Регистрация и вход по Email / @username и паролю
    app.router.add_post("/api/auth/register", api_auth_register)
    app.router.add_post("/api/auth/login", api_auth_login)
    # Единый быстрый вход / автозаполнение без Email и кодов MAX
    app.router.add_post("/api/auth/quick", api_auth_quick)
    # АльтСвязь: @username / PRO / Панель создателя
    app.router.add_get("/api/me", api_me)
    app.router.add_post("/api/admin/user/delete", api_admin_user_delete)
    app.router.add_post("/api/admin/user/verify", api_admin_user_verify)
    app.router.add_get("/api/chat/profile/check", api_profile_check)
    app.router.add_post("/api/chat/profile/set_username", api_set_username)
    app.router.add_post("/api/chat/profile/avatar", api_chat_profile_avatar)
    app.router.add_post("/api/profile/update", api_profile_update)
    app.router.add_post("/api/profile/details", api_profile_details)
    app.router.add_get("/api/user/profile", api_user_profile)
    app.router.add_get("/api/users/profile", api_user_profile)
    # Автоматическая проверка личности (синяя галочка)
    app.router.add_post("/api/verification/auto-check", api_verification_auto_check)
    app.router.add_get("/api/verification/status", api_verification_status)
    # Официальные заявки на галочку (профиль/канал) и очередь модерации
    app.router.add_post("/api/verify/apply", api_verify_apply)
    app.router.add_get("/api/verify/my", api_verify_my)
    app.router.add_get("/api/admin/verify/list", api_admin_verify_list)
    app.router.add_post("/api/admin/verify/review", api_admin_verify_review)
    app.router.add_get("/api/pro/status", api_pro_status)
    app.router.add_post("/api/pro/pay", api_pro_pay)
    app.router.add_get("/api/pro/payment_result", api_pro_payment_result)
    # Webhook ЮKassa: подтверждение оплаты и автоматическая активация Премиума
    app.router.add_post("/api/pro/yookassa/webhook", api_pro_yookassa_webhook)
    app.router.add_post("/api/yookassa/webhook", api_pro_yookassa_webhook)
    app.router.add_get("/api/admin/activity", api_admin_activity)
    app.router.add_post("/api/admin/moderate", api_admin_moderate)
    # Экспорт/импорт всех аккаунтов в 1 клик (создатель)
    app.router.add_get("/api/admin/export-users", api_admin_export_users)
    app.router.add_post("/api/admin/import-users", api_admin_import_users)
    # Официальный канал «СфераЧат · Новости»
    app.router.add_get("/api/channel/posts", api_channel_posts_get)
    app.router.add_post("/api/channel/posts", api_channel_posts_post)
    # Самостоятельная подписка на канал «АльтСвязь · Новости» (без ручного добавления)
    app.router.add_post("/api/channel/subscribe", api_channel_subscribe)
    app.router.add_post("/api/channel/unsubscribe", api_channel_subscribe)
    app.router.add_get("/api/channel/status", api_channel_status)
    app.router.add_get("/api/channel/subscribers", api_channel_subscribers)
    # Онлайн-статусы и пользовательские каналы
    app.router.add_post("/api/chat/ping", api_chat_ping)
    app.router.add_post("/api/chat/offline", api_chat_offline)
    # Живой статус «в сети» и активные устройства
    app.router.add_post("/api/presence/ping", api_presence_ping)
    app.router.add_post("/api/presence/offline", api_presence_offline)
    app.router.add_get("/api/devices", api_devices_list)
    app.router.add_post("/api/devices/terminate-others", api_devices_terminate_others)
    app.router.add_post("/api/devices/link_init", api_devices_link_init)
    app.router.add_get("/api/devices/link_poll", api_devices_link_poll)
    app.router.add_post("/api/devices/link_confirm", api_devices_link_confirm)
    # Вход по QR-коду на новом устройстве: altsvyaz://login?code=NNNNNN
    app.router.add_post("/api/auth/qr/init", api_devices_link_init)
    app.router.add_get("/api/auth/qr/status", api_devices_link_poll)
    app.router.add_post("/api/auth/qr/confirm", api_devices_link_confirm)
    # Защита от подмены возраста (18+): фиксация возраста < 18 и разблокировка создателем.
    app.router.add_post("/api/age/flag-underage", api_age_flag_underage)
    app.router.add_post("/api/admin/age-unblock", api_admin_age_unblock)
    # Восстановление доступа по резервному коду ALT-XXXX-XXXX.
    app.router.add_post("/api/auth/recover", api_auth_reset_password)
    app.router.add_get("/api/auth/devices", api_devices_list)
    app.router.add_post("/api/auth/logout_others", api_devices_terminate_others)
    app.router.add_post("/api/privacy/update", api_privacy_update)
    app.router.add_post("/api/alerts/ack", api_alerts_ack)
    app.router.add_post("/api/auth/reset_password", api_auth_reset_password)
    app.router.add_post("/api/dating/profile", api_dating_profile)
    app.router.add_get("/api/dating/feed", api_dating_feed)
    app.router.add_post("/api/dating/like", api_dating_like)
    app.router.add_post("/api/dating/report", api_dating_report)
    app.router.add_get("/api/channels/catalog", api_channels_catalog_get)
    app.router.add_get("/api/channels", api_channels_get)
    app.router.add_post("/api/channels", api_channels_post)
    # Отзывы
    app.router.add_get("/api/reviews", api_reviews_get)
    app.router.add_post("/api/reviews", api_reviews_post)
    # Истории (Stories) на 24 часа
    app.router.add_get("/api/stories", api_stories_get)
    app.router.add_post("/api/stories", api_stories_post)
    # статические ссылки на результаты
    app.router.add_get("/download/{tail:.*}", api_download)
    return app


def main():
    port = int(os.environ.get("PORT", "8080"))
    if len(sys.argv) > 1 and sys.argv[1] == "--port":
        try:
            port = int(sys.argv[2])
        except (IndexError, ValueError):  # noqa: BLE001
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
    print(f"  DAILY_BUDGET_RUB= {DAILY_BUDGET_RUB}, MAX_TOKENS= {MAX_TOKENS}")
    if not PUBLIC_BASE_URL:
        print("  WARNING: PUBLIC_BASE_URL не задан — ссылки на скачивание и return_url будут неполными.")
    try:
        loop.run_forever()
    except KeyboardInterrupt:
        print("\nОстановлено.")


if __name__ == "__main__":
    main()