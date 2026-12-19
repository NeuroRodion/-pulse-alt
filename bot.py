"""Точка входа для контейнера Bothost.

Импортирует и запускает сервер из web_server.py на порту из переменной
окружения PORT (по умолчанию 8080).
"""

import os
from http.server import ThreadingHTTPServer

from web_server import _Handler

HOST = "0.0.0.0"


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    httpd = ThreadingHTTPServer((HOST, port), _Handler)
    print(f"Пульс Альт · лендинг: http://{HOST}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено.")
        httpd.server_close()


if __name__ == "__main__":
    main()