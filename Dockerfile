# Пульс Альт — публичный бэкенд (server.py)
# Собирается в минимальный образ python:3.12-slim.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080

WORKDIR /app

# Копируем зависимости отдельно для кеша.
COPY requirements-server.txt ./
RUN pip install --no-cache-dir -r requirements-server.txt

# Код сервера.
COPY server.py ./

# Каталоги для данных (монтируются томом).
RUN mkdir -p /app/data /app/sandbox

# Возможность подмонтировать data/sandbox снаружи.
VOLUME ["/app/data", "/app/sandbox"]

ENV PULSEALT_DB=/app/data/pulsealt.db \
    PULSEALT_SANDBOX=/app/sandbox

EXPOSE 8080

CMD ["python", "server.py", "--port", "8080"]