"""Точка входа для контейнера Bothost.

Запускает облачный бэкенд из server.py на порту из переменной окружения
PORT (по умолчанию 8080). Без импорта app.py и webview.
"""

import os
import sys

import server


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    sys.argv = ["server.py", "--port", str(port)]
    server.main()


if __name__ == "__main__":
    main()