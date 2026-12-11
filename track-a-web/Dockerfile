# syntax=docker/dockerfile:1
# Multi-stage build: compile the React bundle, then serve it from the FastAPI backend (same origin).

FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim AS backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app/backend
COPY backend/requirements.lock ./
RUN pip install --no-cache-dir --root-user-action=ignore --default-timeout=120 --retries 10 -r requirements.lock
COPY backend/ ./
COPY protocol/ /app/protocol/
RUN useradd --system --uid 10001 --home-dir /app relief && chown -R relief /app

FROM backend AS app
COPY --from=web /web/dist /app/static
USER relief
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health').status==200 else 1)"
CMD ["sh", "-c", "python -m app.bootstrap && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
