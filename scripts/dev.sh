#!/usr/bin/env bash
set -euo pipefail

# Local dev runner inside the dev container:
# - FastAPI listens on 127.0.0.1:8000
# - Vite listens on 0.0.0.0:5173 and proxies /api/* -> 127.0.0.1:8000
# Point a dev Cloudflare Tunnel at port 5173 (set DEV_ALLOWED_HOSTS in .env).

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ -f "$ROOT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.env"
  set +a
fi

export STORAGE_ROOT="${STORAGE_ROOT:-$ROOT_DIR/data}"
export DATABASE_URL="${DATABASE_URL:-sqlite:///$ROOT_DIR/data/skin_health_dev.sqlite3}"

mkdir -p "$STORAGE_ROOT/raw" "$STORAGE_ROOT/derived"

echo "Running database migrations..."
(cd "$ROOT_DIR/backend" && uv run alembic upgrade head)

cleanup() {
  echo "Stopping dev servers..."
  kill "${BACKEND_PID:-}" "${FRONTEND_PID:-}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "Starting FastAPI backend on http://127.0.0.1:8000 ..."
(cd "$ROOT_DIR/backend" && uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --proxy-headers) &
BACKEND_PID=$!

echo "Starting Vite PWA frontend on http://0.0.0.0:5173 ..."
(cd "$ROOT_DIR/frontend" && pnpm dev --host 0.0.0.0 --port 5173) &
FRONTEND_PID=$!

wait
