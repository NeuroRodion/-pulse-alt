"""Пульс Альт — лендинг сервер.

Локальный статический сервер для официального сайта-лендинга «Пульс Альт».

Запуск:
    python web_server.py [--port 8000]

Маршруты:
    GET /                     — лендинг (landing.html)
    GET /download/windows     — собирает и отдаёт PulseAlt_Windows.zip из dist/PulseAlt
    GET /download/android     — мобильная установка: редирект или простой сообщатор
    GET /app                  — мобильная PWA-версия приложения (index.html)

Файлы: landing.html (сайт), index.html (UI приложения, PWA), app.py (сервер приложения).
Никаких платных сторонних вызовов (Polza.ai и т.п.) сервер лендинга не делает.
"""

from __future__ import annotations

import io
import os
import sys
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LANDING = os.path.join(BASE_DIR, "landing.html")
APP_UI = os.path.join(BASE_DIR, "index.html")
DISTRO_DIR = os.path.join(BASE_DIR, "dist", "PulseAlt")
ZIP_NAME = "PulseAlt_Windows.zip"

ANDROID_API_BASE = os.environ.get("PULSEALT_ANDROID_UPLOAD_URL", "")

CONTENT = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".svg": "image/svg+xml",
}


def _build_zip(limit_mb: int = 500) -> tuple[io.BytesIO | None, str]:
    """Упаковывает dist/PulseAlt в ZIP в памяти. Возвращает (buffer, error)."""
    if not os.path.isdir(DISTRO_DIR):
        return None, f"Бинарная сборка не найдена: {DISTRO_DIR}"
    buf = io.BytesIO()
    total = 0
    try:
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _dirs, files in os.walk(DISTRO_DIR):
                for fn in files:
                    full = os.path.join(root, fn)
                    rel = os.path.relpath(full, DISTRO_DIR)
                    size = os.path.getsize(full)
                    if limit_mb and total + size > limit_mb * 1024 * 1024:
                        return None, f"Сборка больше {limit_mb} МБ — раздайте через GitHub Releases."
                    zf.write(full, rel.replace(os.sep, "/"))
                    total += size
        buf.seek(0)
        return buf, ""
    except Exception as exc:  # noqa: BLE001
        return None, f"Не удалось собрать ZIP: {exc}"


class _Handler(BaseHTTPRequestHandler):
    server_version = "PulseAltLanding/1.0"

    def _serve_file(self, path: str, ctype: str | None = None):
        if not os.path.isfile(path):
            self._send_text(404, "404 Not Found", "text/plain; charset=utf-8")
            return
        ext = os.path.splitext(path)[1].lower()
        ctype = ctype or CONTENT.get(ext, "application/octet-stream")
        with open(path, "rb") as f:
            body = f.read()
        self._send_bytes(200, body, ctype)

    def _send_bytes(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, code: int, text: str, ctype: str = "text/plain; charset=utf-8"):
        self._send_bytes(code, text.encode("utf-8"), ctype)

    def _redirect(self, url: str):
        self.send_response(302)
        self.send_header("Location", url)
        self.end_headers()

    def _index(self, path: str):
        if path in ("/", "/index.html", "/landing.html"):
            self._serve_file(LANDING)
            return True
        if path.startswith("/landing"):
            self._serve_file(LANDING)
            return True
        return False

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        try:
            if self._index(path):
                return

            if path == "/download/windows":
                buf, err = _build_zip()
                if buf is None:
                    self._send_text(500, f"Ошибка: {err}")
                    return
                body = buf.getvalue()
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", f'attachment; filename="{ZIP_NAME}"')
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return

            if path == "/download/android":
                if ANDROID_API_BASE:
                    self._redirect(ANDROID_API_BASE)
                else:
                    self._send_text(
                        200,
                        "Мобильная установка Android: скачайте последний APK. "
                        "Установите флаг «разрешить установку из неизвестных источников» на устройстве. "
                        "Ссылка появится после публикации сборки.",
                        "text/html; charset=utf-8",
                    )
                return

            if path == "/app":
                # Мобильная PWA-версия приложения.
                self._serve_file(APP_UI, "text/html; charset=utf-8")
                return

            # Статические ассеты рядом с лендингом (manifest.json, иконки и т.п.)
            static_candidate = os.path.normpath(os.path.join(BASE_DIR, path.lstrip("/")))
            if os.path.abspath(static_candidate).startswith(os.path.abspath(BASE_DIR)) and os.path.isfile(
                static_candidate
            ):
                self._serve_file(static_candidate)
                return

            self._send_text(404, "404 Not Found", "text/html; charset=utf-8")
        except BrokenPipeError:
            pass
        except Exception as exc:  # noqa: BLE001
            try:
                self._send_text(500, f"Ошибка сервера: {exc}")
            except Exception:  # noqa: BLE001
                pass

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))


def main():
    port = int(os.environ.get("PORT", "8000"))
    if len(sys.argv) > 1 and sys.argv[1] == "--port":
        try:
            port = int(sys.argv[2])
        except (IndexError, ValueError):
            print("Использование: python web_server.py [--port 8000]")
            sys.exit(1)
    host = "0.0.0.0"
    httpd = ThreadingHTTPServer((host, port), _Handler)
    print(f"Server listening on {host}:{port}")
    print(f"  landing.html:     {os.path.exists(LANDING)}")
    print(f"  dist/PulseAlt:    {os.path.isdir(DISTRO_DIR)}  (→ /download/windows)")
    print(f"  index.html (PWA): {os.path.exists(APP_UI)}  (→ /app)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено.")
        httpd.server_close()


if __name__ == "__main__":
    main()