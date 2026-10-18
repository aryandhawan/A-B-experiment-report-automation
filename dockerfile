FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1


RUN groupadd --system appgroup \
 && useradd --system --gid appgroup --no-create-home appuser

WORKDIR /app


COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
 && pip install --no-cache-dir -r requirements.txt


COPY --chown=appuser:appgroup . .

USER appuser

EXPOSE 8000


CMD ["sh", "-c", "exec uvicorn chat_service:app --host 0.0.0.0 --port ${PORT:-8000}"]