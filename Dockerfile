# Stage 1: Build React/Vite frontend
FROM node:22-slim AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: Production Python backend + Chromium for PDF exports
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATABASE_PATH=/app/data/ai_times.db \
    CHROME_BIN=/usr/bin/chromium \
    HOST=0.0.0.0 \
    PORT=8080 \
    WEB_CONCURRENCY=1

# Install Chromium + fonts for print-grade broadsheet and magazine PDF rendering
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium \
    fonts-liberation \
    fonts-noto-core \
    fonts-dejavu-core \
    ca-certificates \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Run as non-root user for security
RUN useradd -m -u 1000 appuser

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist
COPY .env.example ./

RUN mkdir -p /app/data /app/exports && chown -R appuser:appuser /app
USER appuser

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS "http://127.0.0.1:${PORT}/api/ready" || exit 1

# Keep WEB_CONCURRENCY=1 by default when using local SQLite (WAL handles concurrent async reads).
# Set WEB_CONCURRENCY>1 only when backed by an external database or read-mostly replicas.
CMD ["sh", "-c", "exec uvicorn backend.app:app --host ${HOST:-0.0.0.0} --port ${PORT:-8080} --workers ${WEB_CONCURRENCY:-1}"]
