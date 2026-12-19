# Пульс Альт

Умный ИИ-напарник для создания сайтов, ботов, кода и продающих карточек
Wildberries / Ozon. Работает локально, доступны 3 модели (GigaChat, DeepSeek, Gemini).

## Структура

- `app.py` — сервер и логика приложения (чат, сборка, карточки WB/Ozon, лимиты,
  реферальная программа, оплата ЮKassa).
- `index.html` — интерфейс приложения «Пульс Альт» (также используется как PWA).
- `landing.html` — официальный сайт-лендинг (кобальтово-золотая палитра,
  космический фон, 3D-сфера, интерактивное превью, тарифы).
- `web_server.py` — локальный сервер лендинга (раздача сайта и сборка
  `PulseAlt_Windows.zip` на лету).

## Лендинг

Запуск локального сервера лендинга:

```bash
python web_server.py [--port 8000]
```

| Маршрут | Назначение |
|---|---|
| `/` | Лендинг |
| `/download/windows` | Собирает и отдаёт `PulseAlt_Windows.zip` из `dist/PulseAlt` |
| `/download/android` | Мобильная установка Android |
| `/app` | Мобильная PWA-версия приложения |

Для раздачи Windows-сборки перед запуском соберите приложение в `dist/PulseAlt`
(PyInstaller) или укажите отдельный релиз на GitHub Releases.

## Сборка приложения (PyInstaller)

```bash
pip install pyinstaller
pyinstaller PulseAlt.spec
```

Собранный EXE появится в `dist/PulseAlt/PulseAlt.exe`.

## Безопасность

Файл `.env` содержит ключи API и секреты — он не попадает в репозиторий
(см. `.gitignore`). Создайте свой `.env` по образцу структуры приложения:
`GIGACHAT_CREDENTIALS`, `POLZA_API_KEY`, `YOOKASSA_SHOP_ID`, `YOOKASSA_SECRET_KEY`
и др.

## Licence

© 2026 Пульс Альт. Все права защищены.