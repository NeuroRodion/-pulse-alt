# Пульс Альт — публичный бэкенд: развёртывание

Этот документ описывает, как поднять **публичный API-бэкенд** (`server.py`) для
веб/PWA-версии «Пульс Альт» и подключить к нему фронтенд, опубликованный на
GitHub Pages (лендинг + приложение в `app/`).

Облачная версия отличается от десктопной (`app.py` + `PulseAlt.exe`):
работает как обычный веб-сервер (aiohttp), без окна, без выбора локальной
папки и без открытия браузера на сервере. Сборки сохраняются в sandbox-каталог
и выдаются публичными ссылками на скачивание.

---

## 1. Что нужно подготовить

- Сервер/VPS с Linux (рекомендуется) или Windows, куда будете деплоить.
- Домен (или поддомен) для API, например `api.pulsealt.example`
  с настроенным TLS. HTTPS **обязателен** (PWA и браузерный доступ).
- Поддомен (или уже есть) для лендинга/app на GitHub Pages:
  `https://neurorodion.github.io/-pulse-alt/`.
- Рабочие ключи: GigaChat (`GIGACHAT_CREDENTIALS`), Polza.ai (`POLZA_API_KEY`),
  ЮKassa (`YOOKASSA_SHOP_ID` + `YOOKASSA_SECRET_KEY`), мастер-ключ `OWNER_KEY`.

---

## 2. Конфигурация через переменные окружения

Все секреты — только через окружение (`.env` / `Systemd EnvironmentFile` /
`docker-compose env`). Пример пустого шаблона: `deploy/pulsealt.env.example`.

| Переменная | Назначение | Обяз. |
|---|---|---|
| `PUBLIC_BASE_URL` | Публичный адрес бэкенда (например `https://api.pulsealt.example`). Нужен для ссылок на скачивание и `return_url` ЮKassa. | да |
| `PULSEALT_CORS_ORIGINS` | Разрешённые origin фронтенда через запятую. По умолчанию `*`. Для GitHub Pages: `https://neurorodion.github.io` | нет |
| `PULSEALT_DB` | Путь к SQLite (по умолчанию `data/pulsealt.db`) | нет |
| `PULSEALT_SANDBOX` | Каталог облачных сборок | нет |
| `GIGACHAT_CREDENTIALS`, `GIGACHAT_SCOPE`, `GIGACHAT_MODEL` | Бесплатная модель GigaChat | да |
| `POLZA_API_KEY`, `POLZA_API_BASE` | Мощные модели DeepSeek/Gemini | да |
| `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY` | Оплата ЮKassa | по желанию |
| `OWNER_KEY` | Мастер-ключ владельца | да |
| `PULSEALT_WINDOWS_URL` | Прямая ссылка на Windows-архив (кнопка на лендинге) | нет |
| `PORT` | Порт HTTP (по умолчанию `8080`), в Docker задаётся `--port` | нет |

---

## 3. Вариант А: Docker (рекомендуется)

В репозитории есть `Dockerfile` и `requirements-server.txt`. Зависимости минимальны
(`aiohttp` + `python-dotenv`).

```bash
docker build -t pulsealt-backend .
docker run -d --name pulsealt-backend \
  -p 8080:8080 \
  -e PUBLIC_BASE_URL=https://api.pulsealt.example \
  -e GIGACHAT_CREDENTIALS='...' \
  -e POLZA_API_KEY='...' \
  -e YOOKASSA_SHOP_ID='...' \
  -e YOOKASSA_SECRET_KEY='...' \
  -e OWNER_KEY='...' \
  -v pulsealt_data:/app/data \
  -v pulsealt_sandbox:/app/sandbox \
  pulsealt-backend
```

Образ слушает `0.0.0.0:8080`. За реверс-прокси отвечает ваш веб-сервер
(см. раздел 5).

---

## 4. Вариант Б: bare Python (systemd)

```bash
# на сервере (Ubuntu/Debian)
sudo apt update && sudo apt install -y python3-pip
mkdir -p /opt/pulsealt /var/lib/pulsealt
sudo install -m 755 server.py /opt/pulsealt/
sudo cp deploy/pulsealt.env.example /etc/pulsealt.env
# отредактируйте /etc/pulsealt.env, впишите реальные секреты
sudo chmod 600 /etc/pulsealt.env

sudo install -m 644 deploy/pulsealt-backend.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now pulsealt-backend
```

Для ручного запуска в окружении, где есть `.env`:

```bash
python -c "import pip; from pathlib import Path; Path('requirements-server.txt')"
pip install -r requirements-server.txt
python server.py --port 8080
```

Проверка:
```bash
curl http://127.0.0.1:8080/api/ping
# => {"ok": true, "status": "alive", ...}
```

---

## 5. Реверс-прокси (nginx) + TLS

Пример конфигурации nginx (поставьте реальный домен):

```nginx
server {
  listen 443 ssl http2;
  server_name api.pulsealt.example;
  ssl_certificate     /etc/letsencrypt/live/api.pulsealt.example/fullchain.pem;
  ssl_certificate_key /etc/letsencrypt/live/api.pulsealt.example/privkey.pem;

  client_max_body_size 20m;

  location / {
    proxy_pass http://127.0.0.1:8080;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_read_timeout 300s;
  }
}
```

Сертификат — через `certbot`.
`proxy_read_timeout 300s` нужен, т.к. сборка проекта может идти до ~2 минут.

---

## 6. Подключение фронтенда (GitHub Pages)

1. Опубликуйте репозиторий на GitHub Pages (ветка `gh-pages`, как сейчас).
   Лендинг — корень (`index.html`), приложение — `app/index.html`.

2. Укажите адрес бэкенда в `index.html` (и в `app/index.html`):

   ```html
   <script>
   window.PULSEALT_API_BASE='https://api.pulsealt.example';
   </script>
   ```

3. Убедитесь, что в `PULSEALT_CORS_ORIGINS` на бэкенде перечислен origin
   фронтенда: `https://neurorodion.github.io`.

4. Кнопки на лендинге уже ведут: Windows → GitHub Releases,
   Android/iPhone → `app/` (PWA).

---

## 7. Публичная PWA-установка

- Приложение `app/index.html` содержит `manifest.json` и `sw.js` (в корне
  репозитория, обслуживаются на `/‑pulse‑alt/`).
- **Android (Chrome):** открыть `https://neurorodion.github.io/-pulse-alt/app/`,
  меню «⋮» → «Установить приложение» (или баннер установки).
- **iPhone (Safari):** «Поделиться» → «На экран "Домой"».

Важно: PWA устанавливается на телефон только при **HTTPS** и при наличии
service worker, который фактически зарегистрировался. Если сборка front-части
показывает консольную ошибку SW — значит ресурсы `sw.js`/`manifest.json`
недоступны по абсолютному пути (проверьте URL `/‑pulse‑alt/sw.js`).

---

## 8. Проверка API (curl)

Замените `USER_KEY` на подписанный в браузере ключ (тот, что фронтенд кладёт
в `X-User-Key`). Без заголовка сервер считает пользователя `guest`.

```bash
API=https://api.pulsealt.example
RU='-H "Content-Type: application/json" -H "X-User-Key: test1"'

# живость
curl -s $API/api/ping
# модели и лимиты
curl -s $RU $API/api/models
# чат
curl -s $RU -d '{"message":"привет","model":"gigachat"}' $API/api/chat
# сборка (облако)
curl -s $RU -d '{"description":"сайт-визитка","model":"deepseek"}' $API/api/build
# лимиты/рефералка/пакеты
curl -s $RU $API/api/limits
```

---

## 9. Ограничения облачной версии

- Сборка выполняется в **sandbox-каталоге** на сервере; результаты отдаются
  по ссылкам скачивания. Папку на своём ПК выбрать нельзя (это десктопная фича).
- «Открыть сайт в браузере» и «Выбрать папку» на мобильном отключены —
  вместо них ссылка «Скачать ZIP» и «📂 Результат».
- Пользователи определяются по подпись-ключу из `localStorage` браузера и
  не синхронизируются между устройствами (для простой версии).
- ЮKassa `return_url` указывает на `PUBLIC_BASE_URL/payment.html`. Проверка
  успешного платежа — по вебхуку/`GET /api/payment_result?payment_id=` (демо).
  Для продакшена настройте вебхук ЮKassa на `/api/payment_result`.