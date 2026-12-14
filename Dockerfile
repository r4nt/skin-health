# Multi-stage production Dockerfile for skin-health
# Builds the TypeScript/Vite PWA and bundles it with the Python/FastAPI backend
# on a single origin (port 8000) for clean Cloudflare Tunnel ingress.

FROM node:22-slim AS frontend-builder
WORKDIR /build/frontend
RUN corepack enable && corepack prepare pnpm@12 --activate
COPY frontend/package.json frontend/pnpm-workspace.yaml frontend/pnpm-lock.yaml* ./
RUN pnpm install --frozen-lockfile || pnpm install
COPY frontend/ ./
RUN pnpm build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_SYSTEM_PYTHON=1 \
    STORAGE_ROOT=/data \
    FRONTEND_DIST_DIR=/app/frontend_dist

WORKDIR /app

# Install uv for reproducible dependency installation
COPY --from=ghcr.io/astral-sh/uv:0.7 /uv /usr/local/bin/uv

COPY backend/pyproject.toml backend/uv.lock* ./backend/
RUN cd /app/backend && uv pip install --system --no-cache .

COPY backend/ ./backend/
COPY --from=frontend-builder /build/frontend/dist ./frontend_dist/

# Create non-root user and mount point for private data
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /data/raw /data/derived \
    && chown -R appuser:appuser /app /data

USER appuser
WORKDIR /app/backend

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')" || exit 1

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
