FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py bot.py index.html landing.html manifest.json call.html ./
EXPOSE 8080
CMD ["python", "server.py"]