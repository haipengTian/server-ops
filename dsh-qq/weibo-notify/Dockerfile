FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai

RUN pip install --no-cache-dir aiohttp==3.11.18 \
    && useradd -m -u 1000 appuser

WORKDIR /app
COPY weibo_notify /app/weibo_notify

USER appuser
EXPOSE 18788 18789

CMD ["python", "-m", "weibo_notify.server"]
