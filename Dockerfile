FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY bot ./bot
COPY data/kb ./data/kb
COPY tests ./tests
RUN useradd -m app && mkdir -p /app/storage && chown app /app/storage
USER app
ENV DB_PATH=/app/storage/bot.sqlite3
VOLUME /app/storage
CMD ["python", "-m", "bot"]
