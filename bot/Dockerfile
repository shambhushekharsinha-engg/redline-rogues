# Production Telegram Bot Worker Container (runs alongside API on AWS EC2 / ECS)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
COPY bot/requirements.txt /app/bot/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt -r /app/bot/requirements.txt

COPY backend /app/backend
COPY bot /app/bot
COPY shared /app/shared

RUN mkdir -p /app/data

CMD ["python", "/app/bot/bot.py"]
