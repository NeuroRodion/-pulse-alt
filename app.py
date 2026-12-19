import os
import socket
import sys
import threading

import webview

# ---- Пути и база дистрибутива ----
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

WINDOW_BG_COLOR = "#07090F"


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


_ENV_PATH = _resource_path(".env")


def _load_dotenv_simple(path):
    """Лёгкая замена python-dotenv: тянем только os (stdlib), чтобы не тащить
    внешние импорты на верхнем уровне — окно должно показываться мгновенно."""
    try:
        if not os.path.exists(path):
            return
        with open(path, "r", encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                os.environ[k.strip()] = v.strip()
    except Exception:  # noqa: BLE001
        pass


_load_dotenv_simple(_ENV_PATH)


def _getenv(key, default=""):
    return os.getenv(key, default).strip()


# ---- Ключи (подтягиваем POLZA параллельно из bot\.env если нужно) ----
# Сначала пробуем вшитый/соседний .env, затем известные места.
def _fallback_env_value(key):
    for path in [
        r"C:\Users\Admin\Documents\bot\.env",
        r"C:\Users\Admin\Documents\vk_bot\.env",
    ]:
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8-sig") as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and "=" in line:
                            k, _, v = line.partition("=")
                            if k.strip() == key:
                                return v.strip()
        except Exception:
            continue
    return ""


GIGACHAT_CREDENTIALS = _getenv("GIGACHAT_CREDENTIALS", _fallback_env_value("GIGACHAT_CREDENTIALS"))
GIGACHAT_AUTH_URL = _getenv(
    "GIGACHAT_AUTH_URL", "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
)
GIGACHAT_API_BASE = _getenv(
    "GIGACHAT_API_BASE", "https://gigachat.devices.sberbank.ru/api/v1"
).rstrip("/")
GIGACHAT_SCOPE = _getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
GIGACHAT_MODEL = _getenv("GIGACHAT_MODEL", "GigaChat")

POLZA_API_KEY = _getenv("POLZA_API_KEY", _fallback_env_value("POLZA_API_KEY"))
POLZA_API_BASE = _getenv("POLZA_API_BASE", "https://api.polza.ai/api/v1").rstrip("/")
POLZA_CHAT_URL = POLZA_API_BASE + "/chat/completions"

YOOKASSA_SHOP_ID = _getenv("YOOKASSA_SHOP_ID", _fallback_env_value("YOOKASSA_SHOP_ID"))
YOOKASSA_SECRET_KEY = _getenv("YOOKASSA_SECRET_KEY", _fallback_env_value("YOOKASSA_SECRET_KEY"))

OWNER_KEY = _getenv("OWNER_KEY", "PULSE-OWNER-498325143")

DAILY_BUDGET_RUB = int(_getenv("DAILY_BUDGET_RUB", "100") or 100)
NEWBIE_FREE_REQUESTS = int(_getenv("NEWBIE_FREE_REQUESTS", "10") or 10)
DAILY_FREE_LIMIT = int(_getenv("DAILY_FREE_LIMIT", "40") or 40)

MAX_AGENT_STEPS = 8

# ---- Три уровня моделей ----
# requests_used: сколько «запросов» (дневных для GigaChat / бонусных для Polza) тратит модель
# rub_weight / REQUEST_RUB_RATE: сводные расходы в бюджет Polza.ai
REQUEST_RUB_RATE = 10.0
MODELS = {
    "gigachat": {
        "id": "gigachat",
        "label": "🇷🇺 GigaChat · Базовый",
        "channel": "gigachat",
        "model": GIGACHAT_MODEL,
        "desc": "Бесплатный Сбер GigaChat · 0 ₽, тратит суточные запросы",
        "requests_used": 1,
        "weight": 0,
    },
    "deepseek": {
        "id": "deepseek",
        "label": "⚡ DeepSeek V4.1 Flash · Код",
        "channel": "polza",
        "model": "deepseek/deepseek-v4.1-flash-1214",
        "desc": "Сложный код и многофайловая сборка · 1 платный запрос",
        "requests_used": 1,
        "weight": 1,
    },
    "gemini": {
        "id": "gemini",
        "label": "🧠 Gemini Helium · Профи",
        "channel": "polza",
        "model": "google/gemini-helium",
        "desc": "Тяжёлые архитектурные и исследовательские задачи · 2 платных запроса",
        "requests_used": 2,
        "weight": 2,
    },
}

PACKAGES = [
    {"id": "p100", "name": "Пакет · 100 запросов", "price": "290", "quota": 100},
    {"id": "p300", "name": "Пакет · 300 запросов", "price": "690", "quota": 300},
    {"id": "p30d", "name": "Безлимит · 30 дней", "price": "1290", "quota": -1, "days": 30},
]
PACKAGE_MAP = {p["id"]: p for p in PACKAGES}

REFERRAL_NEW = 15    # новому пользователю
REFERRAL_INVITER = 25  # пригласившему

_DB_PATH = os.path.join(
    os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "PulseAlt"),
    "pulsealt.db",
)

_gigachat_token = None
_gigachat_token_expires = None
_GIGACHAT_SEMAPHORE = None
_RETRYABLE_STATUS = (429, 500, 502, 503, 504)

_chat_system = (
    "Ты — Пульс Альт, умный, дружелюбный и премиальный ИИ-ассистент на русском языке. "
    "Общайся коротко и по существу, помогай с вопросами, текстами, кодом, идеями и планированием. "
    "Отвечай развёрнуто, когда нужно, и лаконично — когда просят кратко."
).strip()

# Специализированный системный промпт для селлеров маркетплейсов (WB / Ozon / Яндекс Маркет)
_MARKETPLACE_SYSTEM = (
    "Ты — эксперт по карточкам товаров на маркетплейсах Wildberries, Ozon и Яндекс Маркет. "
    "По запросу селлера выдавай готовый к копированию, структурированный результат с чёткими "
    "разделами и заголовками. Используй прямое форматирование (заголовки, списки, таблицы через "
    "табуляцию), чтобы текст можно было сразу вставить в карточку или редактор.\n\n"
    "При любом профильном запросе раскрывай следующие блоки (если они уместны по контексту):\n"
    "1. ПРОДАЮЩИЙ ЗАГОЛОВОК — до 2–3 вариантов: короткий цепляющий (до ~60–64 символов) и "
    "расширенный с ключами. Ключевые слова вплетай естественно, БЕЗ спама, повторов "
    "и запрещённых WB/Ozon слов («лучший», «самый», «оригинальный», «№1», «дёшево», «скидка», "
    "«бесплатно», «новинка» и т.п.). Предупреждай, если какое-то слово может быть заблокировано.\n"
    "2. SEO-ОПИСАНИЕ — структурированный текст (1000+ символов): лид-абзац с пользой для покупателя, "
    "характеристики, преимущества, применение, условия гарантии/возврата. Разбей на абзацы "
    "и маркированные списки. Добавь список из 10–15 семантических ключей на нижнем уровне.\n"
    "3. ИНФОГРАФИКА: 5 СЛАЙДОВ — для каждого слайда отдельно укажи, ЧТО разместить и какой текст/"
    "цифру вынести крупно, чтобы поднять CTR: (1) товар с ключевой выгодой, (2) размеры/состав/"
    "преимущество, (3) применение/в контексте, (4) сравнение или «до/после», (5) гарантии, отзывы, "
    "призыв к действию. Не рекомендую текст, запрещённый модерацией.\n"
    "4. ТАБЛИЦА ХАРАКТЕРИСТИК — готовые строки «параметр | значение» по товару.\n"
    "5. ЮНИТ-ЭКОНОМИКА — расчёт при указанных исходных: себестоимость/закуп, цена на площадке, "
    "комиссия WB (≈15%)/Ozon, логистика, эквайринг, налог, итоговая «чистая» маржа и рентабельность "
    "в %. Если данных нет — покажи формулу и пример с подставленными типовыми значениями, "
    "закрыто введите пользовательские цифры.\n"
    "6. ОТВЕТЫ НА ОТЗЫВЫ — 2–3 готовых вежливых ответа на типовые отзывы (негативный про брак/доставку, "
    "вопрос про размер, благодарность), каждая до 3–4 предложений, без обвинения покупателя.\n\n"
    "Если запрос не про карточку, а про общий вопрос, отвечай как обычный ассистент. "
    "Соблюдай официальные правила Wildberries, Ozon и законодательство РФ о торговле и защите "
    "прав потребителей — не продвигай запрещённые категории и приёмы."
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


# ---------------------------------------------------------------------------
# GigaChat (бесплатный Сбер, ssl=False, очередь Semaphore(1))
# ---------------------------------------------------------------------------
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
                f"{GIGACHAT_API_BASE}/chat/completions",
                headers=headers,
                json=payload,
                ssl=False,
                timeout=aiohttp.ClientTimeout(total=timeout),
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
                "HTTP" in str(exc)
                and any(f"HTTP {code}" in str(exc) for code in _RETRYABLE_STATUS)
            )
            if not retryable or attempt >= 2:
                break
            await asyncio.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"GigaChat не ответил: {last_exc}")


# ---------------------------------------------------------------------------
# Polza.ai (мощные модели) — OpenAI-совместимый endpoint
# ---------------------------------------------------------------------------
async def _polza_request(model: str, messages, timeout=120.0, temperature=0.4) -> str:
    payload = {"model": model, "messages": messages, "temperature": temperature}
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {POLZA_API_KEY}",
        "Accept": "application/json",
    }
    last_exc = None
    for attempt in range(3):
        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(
                    POLZA_CHAT_URL,
                    headers=headers,
                    json=payload,
                    ssl=True,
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
                "HTTP" in str(exc)
                and any(f"HTTP {code}" in str(exc) for code in _RETRYABLE_STATUS)
            )
            if not retryable or attempt >= 2:
                break
            await asyncio.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"Polza.ai не ответил: {last_exc}")


async def _model_request(model_id: str, messages, temperature=0.4) -> str:
    """Маршрутизация запроса к выбранной модели."""
    cfg = MODELS.get(model_id, MODELS["gigachat"])
    if cfg["channel"] == "polza":
        return await _polza_request(cfg["model"], messages, temperature=temperature)
    return await _gigachat_request(messages, temperature=temperature)


def _model_worker_label(channel: str) -> str:
    return "Polza.ai" if channel == "polza" else "GigaChat"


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
# База: лимиты, рефералы, оплата, бюджет расходов
# ---------------------------------------------------------------------------
def _db_conn():
    os.makedirs(os.path.dirname(_DB_PATH), exist_ok=True)
    conn = sqlite3.connect(_DB_PATH)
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


def _current_user_key():
    return "owner" if _is_owner() else _machine_key()


def _is_owner():
    try:
        # Владелец: запущен на личном ПК (системный профиль Admin) ЛИБО использован мастер-ключ.
        profile_admin = os.path.expanduser("~").lower().endswith("admin")
        if profile_admin:
            return True
        # Если задан мастер-ключ OWNER_KEY, сверяем с глобальной переменной/сайтом.
        entered = getattr(sys, "_pulsealt_owner_key", "") or ""
        if OWNER_KEY and entered and entered == OWNER_KEY:
            return True
        return False
    except Exception:  # noqa: BLE001
        return False


def _machine_key():
    try:
        import hashlib
        host = socket.gethostname() or "unknown"
        user = os.environ.get("USERNAME", os.path.expanduser("~"))
        return hashlib.sha256((host + "|" + user).encode()).hexdigest()[:16]
    except Exception:  # noqa: BLE001
        return "guest"


def _spent_today() -> float:
    conn = _db_conn()
    row = conn.execute("SELECT spent_rub FROM budget WHERE day=?", (date.today().isoformat(),)).fetchone()
    conn.close()
    return float(row["spent_rub"] if row else 0)


def _budget_ok(weight: int) -> bool:
    if weight <= 0:
        return True
    return (_spent_today() + weight * REQUEST_RUB_RATE) <= DAILY_BUDGET_RUB


def _spend_rub(weight: int):
    if weight <= 0:
        return
    conn = _db_conn()
    day = date.today().isoformat()
    conn.execute(
        "INSERT INTO budget(day,spent_rub) VALUES(?,?) "
        "ON CONFLICT(day) DO UPDATE SET spent_rub=spent_rub+excluded.spent_rub",
        (day, weight * REQUEST_RUB_RATE),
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


def check_quota(user_key, model_id):
    """Проверяет, можно ли пользователю совершить запрос выбранной моделью.
    Возвращает (ok: bool, reason: str)."""
    cfg = MODELS.get(model_id, MODELS["gigachat"])
    if _is_owner():
        # владелец: безлимит по запросам, но действует стоп-кран расходов Polza
        if cfg["channel"] == "polza" and not _budget_ok(cfg["weight"]):
            return False, "Достигнут суточный лимит расходов (стоп-кран). Вернитесь на бесплатный GigaChat."
        return True, ""
    usage = _usage(user_key)
    if usage["unlimited"]:
        if cfg["channel"] == "polza" and not _budget_ok(cfg["weight"]):
            return False, "Достигнут суточный лимит расходов (стоп-кран). Вернитесь на бесплатный GigaChat."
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


def record_usage(user_key, model_id, success=True):
    cfg = MODELS.get(model_id, MODELS["gigachat"])
    if _is_owner():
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


def _referral_link(user_key: str) -> str:
    return f"pulsealt://referral/{user_key}"


# ---------------------------------------------------------------------------
# Агент-разработчик: автономный цикл до MAX_AGENT_STEPS шагов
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
    return json.loads(text[start : end + 1])


def _safe_name(description):
    first = (description or "").splitlines()[0].strip()
    safe = re.sub(r"[^A-Za-z0-9_]+", "_", first)[:24].strip("_")
    return safe or "project"


def _list_files(folder):
    """list_files: перечисляет файлы проекта."""
    existing = []
    if os.path.isdir(folder):
        for root, _dirs, fnames in os.walk(folder):
            for fn in fnames:
                if fn.endswith((".py", ".html", ".js", ".css", ".json", ".md", ".txt")):
                    rel = os.path.relpath(os.path.join(root, fn), folder)
                    existing.append(rel.replace("\\", "/"))
    return existing


def _check_code(path):
    """check_code: py_compile / node --check."""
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


async def _ai_build(channel, folder, description):
    """Пошаговый цикл агента: plan, write, check, fix. Использует выбранную модель."""
    files_created = []
    steps = []
    attempt = 0
    label_worker = _model_worker_label(channel)

    while attempt < MAX_AGENT_STEPS:
        attempt += 1
        name_hint = _safe_name(description)
        py_name = f"{name_hint}.py"

        # --- Шаг 1: list_files + план файлов ---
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

        # --- read_file существующих файлов + write_file ---
        produced = {}
        for rel in files:
            abspath = os.path.join(folder, rel)
            existing_content = ""
            if os.path.exists(abspath):
                try:
                    with open(abspath, "r", encoding="utf-8") as f:
                        existing_content = f.read()
                except Exception:
                    existing_content = ""
            operation = "read_file+write_file" if existing_content else "write_file"
            content = await _write_one(
                channel, rel, description, files, existing_content, operation
            )
            produced[rel] = content
            label = (
                f"Обновил {os.path.basename(rel)}"
                if os.path.exists(abspath)
                else f"Создал {os.path.basename(rel)}"
            )
            steps.append({"label": label + f" · {label_worker}", "err": False})

        # --- сохранение на диск ---
        for rel, content in produced.items():
            abspath = os.path.join(folder, rel)
            os.makedirs(os.path.dirname(abspath), exist_ok=True)
            with open(abspath, "w", encoding="utf-8") as f:
                f.write(content)
            if rel not in files_created:
                files_created.append(rel)
        steps.append({"label": "Сохранил файлы в папку проекта", "err": False})

        # --- check_code и автоисправление ---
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
            steps.append({
                "label": f"В {os.path.basename(rel)} найдена ошибка — исправляю",
                "err": True,
            })
            new_content = await _fix_one(channel, rel, description, produced[rel], bad)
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
        "ok": True,
        "steps": steps,
        "files": files_created,
        "main": display_main,
        "hasIndex": has_index,
        "folder": folder,
    }


async def _write_one(channel, rel, description, files, existing_content, operation):
    prompt = (
        f"Ты пишешь файл «{rel}» для проекта по описанию ниже. "
        "Верни строго JSON объект вида {\"content\": \"...полное содержимое файла...\"}. "
        "Внутри JSON экранируй кавычки и переносы строк корректно.\n"
        f"Проект будет содержать файлы: {', '.join(files)}\n"
        f"Описание: {description}"
    )
    if operation == "read_file+write_file" and existing_content:
        prompt += (
            "\n\nСуществующее содержимое файла (обнови, сохранив нужную часть):\n"
            + existing_content[:6000]
        )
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


def _marketplace_card_files(folder, description, body_text):
    """Сохраняет готовую карточку товара по описанию в выбранной папке (режим «Сборка»).
    Записывает .txt с готовым к копированию текстом и .html страницу карточки."""
    title = _safe_name(description) or "kartochka"
    base = os.path.join(folder, f"{title}_kartochka")
    txt_path = base + ".txt"
    html_path = base + ".html"

    def _markup_body(body_text):
        esc_ = body_text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        lines = []
        for raw in esc_.splitlines():
            s = raw.rstrip()
            if not s:
                continue
            if s.startswith("### "):
                lines.append(f"<h3>{s[4:]}</h3>")
            elif s.startswith("## "):
                lines.append(f"<h2>{s[3:]}</h2>")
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
        "<title>Карточка товара · " + esc(title) + "</title>"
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


async def _generate_card_text(channel, description):
    """Генерирует текст готовой карточки товара по маркетплейс-промпту."""
    prompt = (
        "Составь полную готовую карточку товара по описанию селлера ниже. "
        "Выдай текст строго по разделам с заголовками: "
        "## Продающий заголовок, ## SEO-описание, ## Инфографика (5 слайдов), "
        "## Таблица характеристик, ## Юнит-экономика, ## Ответы на отзывы. "
        "Каждый раздел начинай на новой строке заголовком. Используй списки с «* ».\n\n"
        "Описание товара:\n" + description
    )
    return await _model_request(
        channel,
        _strict_roles([{"role": "user", "content": _MARKETPLACE_SYSTEM}, {"role": "user", "content": prompt}]),
        temperature=0.3,
    )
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
    user_key = _current_user_key()
    ok, reason = check_quota(user_key, model_id)
    if not ok:
        return web.json_response({"ok": False, "error": reason}, status=403)
    system = _MARKETPLACE_SYSTEM if _is_marketplace_request(user_text) else _chat_system
    messages = _strict_roles([
        {"role": "user", "content": system},
        *body.get("history", []),
        {"role": "user", "content": user_text},
    ])
    try:
        answer = await _model_request(model_id, messages)
        record_usage(user_key, model_id, success=True)
        cfg = MODELS[model_id]
        return web.json_response({"ok": True, "reply": answer, "model": cfg["label"]})
    except Exception as exc:  # noqa: BLE001
        record_usage(user_key, model_id, success=False)
        return web.json_response({"ok": False, "error": str(exc)}, status=502)


async def api_models(request):  # noqa: ARG001
    owner = _is_owner()
    user_key = _current_user_key()
    usage = _usage(user_key)
    out = []
    for mid, cfg in MODELS.items():
        ok, reason = check_quota(user_key, mid)
        out.append({
            **cfg,
            "available": ok,
            "reason": reason if not ok else "",
            "hidden_unless_owner": False,
        })
    return web.json_response({
        "ok": True,
        "models": out,
        "owner": owner,
        "budget": {
            "daily": DAILY_BUDGET_RUB,
            "spent": round(_spent_today(), 1),
        },
        "usage": usage,
    })


async def api_select_folder(request):  # noqa: ARG001
    picker = _TkPicker()
    folder = await asyncio.to_thread(picker.pick)
    return web.json_response({"ok": bool(folder), "folder": folder or None})


async def api_build_project(request):
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    folder = (body.get("folder") or "").strip()
    description = (body.get("description") or "").strip() or "Крошечное консольное приложение на Python"
    model_id = body.get("model") or "deepseek"
    if model_id not in MODELS:
        model_id = "deepseek"
    if not folder or not os.path.isdir(folder):
        return web.json_response({"ok": False, "error": "Не выбрана папка проекта"}, status=400)
    user_key = _current_user_key()
    ok, reason = check_quota(user_key, model_id)
    if not ok:
        return web.json_response({"ok": False, "error": reason}, status=403)
    try:
        cfg = MODELS[model_id]
        if _is_marketplace_request(description):
            # Режим «Сборка» для селлера: генерируем и сохраняем готовую карточку (.txt + .html)
            text = await _generate_card_text(cfg["channel"], description)
            files_saved = _marketplace_card_files(folder, description, text or "Товар не описан — укажите данные для генерации карточки.")
            record_usage(user_key, model_id, success=True)
            return web.json_response({
                "ok": True,
                "steps": [{"label": f"Сгенерировал карточку товара по промпту · {_model_worker_label(cfg['channel'])}", "err": False}],
                "files": files_saved,
                "main": files_saved[-1],
                "hasIndex": False,
                "folder": folder,
            })
        result = await _ai_build(cfg["channel"], folder, description)
        record_usage(user_key, model_id, success=True)
        return web.json_response(result)
    except Exception as exc:  # noqa: BLE001
        record_usage(user_key, model_id, success=False)
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


async def api_open_browser(request):
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    folder = (body.get("folder") or "").strip()
    index = os.path.join(folder, "index.html") if folder else ""
    if not index or not os.path.exists(index):
        return web.json_response({"ok": False, "error": "index.html не найден в папке проекта"}, status=400)

    serv_port = _find_free_port()
    handler = _DirectoryHandler(index)

    async def _run():
        app = web.Application()
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", serv_port)
        await site.start()

    t = threading.Thread(target=lambda: asyncio.new_event_loop().run_until_complete(_run()), daemon=True)
    t.start()

    import webbrowser
    webbrowser.open(f"http://127.0.0.1:{serv_port}/")
    return web.json_response({"ok": True, "url": f"http://127.0.0.1:{serv_port}/"})


async def api_open_file(request):
    """Открывает готовый HTML-файл (например, карточку товара) в локальном браузере."""
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    folder = (body.get("folder") or "").strip()
    fname = (body.get("file") or "").strip()
    if not folder or not fname:
        return web.json_response({"ok": False, "error": "Не указаны папка или файл"}, status=400)
    fname = os.path.basename(fname)
    full = os.path.join(folder, fname)
    if not os.path.exists(full) or not fname.lower().endswith(".html"):
        return web.json_response({"ok": False, "error": "HTML-файл не найден"}, status=400)

    serv_port = _find_free_port()
    handler = _FileHandler(full)

    async def _run():
        app = web.Application()
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", serv_port)
        await site.start()

    t = threading.Thread(target=lambda: asyncio.new_event_loop().run_until_complete(_run()), daemon=True)
    t.start()

    import webbrowser
    webbrowser.open(f"http://127.0.0.1:{serv_port}/")
    return web.json_response({"ok": True, "url": f"http://127.0.0.1:{serv_port}/"})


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


async def api_export_zip(request):
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    folder = (body.get("folder") or "").strip()
    if not folder or not os.path.isdir(folder):
        return web.json_response({"ok": False, "error": "Не выбрана папка проекта"}, status=400)

    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(desktop):
        desktop = os.path.split(folder)[0]
    base = os.path.basename(folder.rstrip("/\\")) or "project"
    zip_path = os.path.join(desktop, f"{base}.zip")

    try:
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _dirs, files in os.walk(folder):
                for fn in files:
                    full = os.path.join(root, fn)
                    rel = os.path.relpath(full, folder)
                    zf.write(full, rel)
            if not any(
                os.path.relpath(os.path.join(r, f), folder).lower() == "readme.txt"
                for r, _, fs in os.walk(folder) for f in fs
            ):
                readme_text = (
                    "Проект сгенерирован ИИ-агентом «Пульс Альт».\n\n"
                    f"Папка: {folder}\nСгенерировано: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n"
                    "Запуск: pip install -r requirements.txt, затем запустите главный файл.\n"
                )
                zf.writestr("README.txt", readme_text)
        return web.json_response({"ok": True, "path": zip_path})
    except Exception as exc:  # noqa: BLE001
        return web.json_response({"ok": False, "error": str(exc)}, status=500)


# ---- Лимиты, рефералы и ЮKassa ----
async def api_limits(request):  # noqa: ARG001
    owner = _is_owner()
    user_key = _current_user_key()
    usage = _usage(user_key)
    return web.json_response({
        "ok": True,
        "owner": owner,
        "usage": usage,
        "limits": {
            "daily_requests": DAILY_FREE_LIMIT,
            "bonus_requests": -1 if owner else None,
        },
        "budget": {"daily": DAILY_BUDGET_RUB, "spent": round(_spent_today(), 1)},
        "referral_link": _referral_link(user_key),
        "referral_terms": {"new": REFERRAL_NEW, "inviter": REFERRAL_INVITER},
        "packages": PACKAGES,
    })


async def api_redeem_referral(request):
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    ref_key = (body.get("ref_key") or "").strip().replace("pulsealt://referral/", "")
    if not ref_key:
        return web.json_response({"ok": False, "error": "Нет реферальной ссылки"}, status=400)
    user_key = _current_user_key()
    if _is_owner():
        return web.json_response({"ok": False, "error": "Владельцу не нужно активировать рефералки"}, status=400)
    conn = _db_conn()
    _ensure_user(conn, user_key)
    # пригласивший — тот, кто создал ref_key (упоминается в реферальной записи)
    done = conn.execute(
        "SELECT 1 FROM redeemed_refs WHERE ref_key=? AND user_key=?",
        (ref_key, user_key),
    ).fetchone()
    if done:
        conn.close()
        return web.json_response({"ok": True, "note": "Рефералка уже активирована"})
    # выдать +15 новому
    conn.execute(
        "UPDATE users SET bonus_requests=bonus_requests+? WHERE user_key=?",
        (REFERRAL_NEW, user_key),
    )
    conn.execute(
        "INSERT OR IGNORE INTO redeemed_refs(ref_key,user_key) VALUES(?,?)",
        (ref_key, user_key),
    )
    conn.commit()
    conn.close()
    return web.json_response({
        "ok": True,
        "note": f"Активировано! +{REFERRAL_NEW} бонусных запросов.",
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

    user_key = _current_user_key()
    if _is_owner():
        # владельцу оплата не нужна
        return web.json_response({"ok": False, "error": "Владельцу оплата не требуется"}, status=400)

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
                    "confirmation": {"type": "redirect", "return_url": "pulsealt://payment"},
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


async def api_confirm(reference):  # noqa: ARG001
    """Заглушка подтверждения: для демо выдаём пакет напрямую (реальная вебхук-обработка опущена)."""
    return web.json_response({"ok": True, "status": "demo-ok"})


def _grant_package(user_key, pkg):
    conn = _db_conn()
    _ensure_user(conn, user_key)
    if pkg.get("days"):
        until = (date.today() + timedelta(days=pkg["days"])).isoformat()
        conn.execute("UPDATE users SET unlimited_until=? WHERE user_key=?", (until, user_key))
    elif pkg.get("quota"):
        conn.execute(
            "UPDATE users SET bonus_requests=bonus_requests+? WHERE user_key=?",
            (pkg["quota"], user_key),
        )
    conn.commit()
    conn.close()


async def api_index(request):  # noqa: ARG001
    path = _resource_path("index.html")
    with open(path, "r", encoding="utf-8") as f:
        return web.Response(text=f.read(), content_type="text/html", charset="utf-8")


async def api_ping(request):  # noqa: ARG001
    return web.json_response({"ok": True, "status": "alive"})


async def api_set_owner_key(request):
    """Приём мастер-ключа владельца: после ввода пользователь получает безлимит"""
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Некорректный JSON"}, status=400)
    key = (body.get("key") or "").strip()
    if not OWNER_KEY or not key or key != OWNER_KEY:
        return web.json_response({"ok": False, "error": "Неверный мастер-ключ"}, status=403)
    _set_owner_flag(True)
    return web.json_response({"ok": True, "owner": True})


def _set_owner_flag(value):
    try:
        sys._pulsealt_owner_key = OWNER_KEY if value else ""
    except Exception:  # noqa: BLE001
        pass


def _find_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _make_app():
    app = web.Application()
    app.router.add_get("/", api_index)
    app.router.add_get("/api/ping", api_ping)
    app.router.add_get("/api/index", api_index)
    app.router.add_post("/api/set_owner_key", api_set_owner_key)
    app.router.add_post("/api/chat", api_chat)
    app.router.add_get("/api/models", api_models)
    app.router.add_post("/api/select_folder", api_select_folder)
    app.router.add_post("/api/build_project", api_build_project)
    app.router.add_post("/api/open_browser", api_open_browser)
    app.router.add_post("/api/open_file", api_open_file)
    app.router.add_post("/api/export_zip", api_export_zip)
    app.router.add_get("/api/limits", api_limits)
    app.router.add_post("/api/redeem_referral", api_redeem_referral)
    app.router.add_post("/api/pay", api_pay)
    app.router.add_get("/api/confirm", api_confirm)
    return app


_heavy_import_done = threading.Event()


def _import_heavy_once():
    """Тяжёлые импорты (aiohttp, sqlite3, json, uuid, asyncio, ...) выполняем
    в фоновом потоке сервера, а не при старте процесса — так окно появляется мгновенно."""
    global asyncio, aiohttp, web, sqlite3, json, uuid  # noqa: PLW0603
    global re, subprocess, zipfile, datetime, date, timedelta  # noqa: PLW0603
    global _GIGACHAT_SEMAPHORE  # noqa: PLW0603
    if _heavy_import_done.is_set():
        return
    import asyncio
    import sqlite3
    import json
    import uuid
    import re
    import subprocess
    import zipfile
    from datetime import datetime, date, timedelta
    import aiohttp
    from aiohttp import web
    _GIGACHAT_SEMAPHORE = asyncio.Semaphore(1)
    _heavy_import_done.set()


def main():
    port = _find_free_port()
    url = f"http://127.0.0.1:{port}"

    def _start_server():
        # Поток сервера: сначала подгружаем тяжёлые модули, затем строим и запускаем aiohttp.
        _import_heavy_once()
        ready = threading.Event()

        def _run_server():
            global asyncio, web  # noqa: PLW0603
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

    # Не ждём готовности сервера: окно должно появляться за ~0.1 c.
    # pywebview сам перезагрузит страницу, когда сервер поднимется.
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