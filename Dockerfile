# Agent Mira (AIML-66) - production image for Render or any Docker host.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

COPY backend/requirements.txt backend/requirements-lock.txt backend/
RUN pip install -r backend/requirements.txt -c backend/requirements-lock.txt

COPY backend/app backend/app
COPY configs configs
COPY data data
COPY frontend frontend
COPY evaluation evaluation

RUN useradd --create-home --uid 10001 mira && chown -R mira /app/data /app/evaluation
USER mira

EXPOSE 8000
# Render sets $PORT. --proxy-headers so client IPs (sign-in throttling) come from the X-Forwarded-For header.
CMD ["sh", "-c", "python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
