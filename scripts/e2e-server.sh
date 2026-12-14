#!/usr/bin/env bash
set -euo pipefail

# Launches an isolated single-origin FastAPI + built PWA instance for Playwright E2E tests
# using a temporary SQLite DB and storage dir (never touches dev data).

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP_DIR="$(mktemp -d -t skin-health-e2e-XXXXXX)"
cleanup() {
  rm -rf "$TMP_DIR"
}
trap cleanup EXIT INT TERM

export DATABASE_URL="sqlite:///$TMP_DIR/e2e.sqlite3"
export STORAGE_ROOT="$TMP_DIR/storage"
export FRONTEND_DIST_DIR="$ROOT_DIR/frontend/dist"
export VLM_PROVIDER="local_stub"
export CF_ACCESS_TEAM_DOMAIN=""
export CF_ACCESS_AUD=""

mkdir -p "$STORAGE_ROOT/raw" "$STORAGE_ROOT/derived"

cd "$ROOT_DIR/backend"
uv run alembic upgrade head
exec uv run uvicorn app.main:app --host 127.0.0.1 --port 8123
