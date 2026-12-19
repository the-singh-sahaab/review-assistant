# syntax=docker/dockerfile:1

FROM node:22-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8080
WORKDIR /app

# Headless OpenCV (RapidOCR) and onnxruntime need these shared libraries.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/sh litflow

COPY backend/requirements.txt backend/requirements.txt
RUN python -m pip install --upgrade pip \
    && python -m pip install -r backend/requirements.txt

COPY backend ./backend
COPY --from=frontend /build/frontend/dist ./frontend/dist
RUN chown -R litflow:litflow /app
USER litflow

# Cache MiniLM embeddings at build time so the hosted worker never downloads
# models at runtime. The file stays in the image, not in Git.
RUN python -m backend.services.vector_store

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/config' % os.environ.get('PORT', '8080'), timeout=4)"

# One worker: quotas, per-tab WebSocket channels and workspace provisioning use
# process-local state (workspaces themselves live in Postgres + Supabase Storage).
CMD ["sh", "-c", "exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1 --proxy-headers"]
