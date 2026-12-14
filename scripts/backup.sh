#!/usr/bin/env bash
set -euo pipefail

# Encrypted backup helper for skin-health.
# Backs up ONLY the database dump and the immutable raw/ archive (skipping rebuildable derived/).
#
# Usage:
#   # Local encrypted restic snapshot (requires RESTIC_REPOSITORY & RESTIC_PASSWORD in env/.env):
#   ./scripts/backup.sh
#   # Dry-run / dump-only mode (writes timestamped DB dump into BACKUP_STAGE_DIR without restic):
#   BACKUP_MODE=dump_only ./scripts/backup.sh

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="${SKIN_HEALTH_ENV_FILE:-$ROOT_DIR/.env}"
if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ENV_FILE"
  set +a
fi

STORAGE_ROOT="${SKIN_HEALTH_DATA_DIR:-${STORAGE_ROOT:-$ROOT_DIR/data}}"
RAW_DIR="$STORAGE_ROOT/raw"
BACKUP_STAGE_DIR="${BACKUP_STAGE_DIR:-$ROOT_DIR/backups}"
BACKUP_MODE="${BACKUP_MODE:-restic}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"

mkdir -p "$BACKUP_STAGE_DIR"

echo "[1/3] Verifying immutable raw/ SHA-256 archive integrity..."
if [[ "${SKIP_VERIFY:-0}" != "1" ]]; then
  "$ROOT_DIR/scripts/verify-archive.sh"
fi

echo "[2/3] Creating database snapshot..."
DUMP_FILE=""
if [[ "${DATABASE_URL:-}" == postgresql* ]]; then
  DUMP_FILE="$BACKUP_STAGE_DIR/skin-health-pg-$STAMP.sql.gz"
  if command -v docker >/dev/null 2>&1 && docker compose ps --status running db >/dev/null 2>&1; then
    docker compose exec -T db pg_dump -U "${POSTGRES_USER:-skinhealth}" "${POSTGRES_DB:-skinhealth}" \
      | gzip -9 > "$DUMP_FILE"
  elif command -v pg_dump >/dev/null 2>&1; then
    PG_CONN="${DATABASE_URL/postgresql+psycopg:\/\//postgresql://}"
    pg_dump "$PG_CONN" | gzip -9 > "$DUMP_FILE"
  else
    echo "ERROR: Neither running docker compose db nor pg_dump is available." >&2
    exit 1
  fi
else
  RAW_DB_URL="${DATABASE_URL:-}"
  SQLITE_FILE="${RAW_DB_URL#sqlite:///}"
  SQLITE_FILE="${SQLITE_FILE:-$ROOT_DIR/data/skin_health_dev.sqlite3}"
  if [[ ! -f "$SQLITE_FILE" ]]; then
    echo "ERROR: SQLite database file not found at $SQLITE_FILE" >&2
    exit 1
  fi
  DUMP_FILE="$BACKUP_STAGE_DIR/skin-health-sqlite-$STAMP.sqlite3"
  sqlite3 "$SQLITE_FILE" ".backup '$DUMP_FILE'"
fi
chmod 600 "$DUMP_FILE"
echo "Database snapshot written to $DUMP_FILE"

if [[ "$BACKUP_MODE" == "dump_only" ]]; then
  echo "[3/3] BACKUP_MODE=dump_only complete (skipped restic). Store $DUMP_FILE + $RAW_DIR safely."
  exit 0
fi

echo "[3/3] Running encrypted restic backup of raw/ + DB snapshot (excluding derived/)..."
if ! command -v restic >/dev/null 2>&1; then
  echo "ERROR: restic not found. Install restic or run with BACKUP_MODE=dump_only." >&2
  exit 1
fi
: "${RESTIC_REPOSITORY:?Set RESTIC_REPOSITORY in environment or .env}"
: "${RESTIC_PASSWORD:?Set RESTIC_PASSWORD (or RESTIC_PASSWORD_FILE) in environment or .env}"

restic backup \
  --tag skin-health \
  --exclude "**/derived/**" \
  "$RAW_DIR" \
  "$DUMP_FILE"

echo "Encrypted restic snapshot completed successfully."
