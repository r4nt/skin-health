#!/usr/bin/env bash
set -euo pipefail

# Rebuild all derived/ artifacts (thumbnails, calibrated images, crops, CV metrics)
# from the immutable raw/ archive. Pass --purge to delete derived/ first.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -f "$ROOT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.env"
  set +a
fi

PURGE_FLAG="False"
if [[ "${1:-}" == "--purge" ]]; then
  PURGE_FLAG="True"
fi

cd "$ROOT_DIR/backend"
exec uv run python -c "
import sys
from app.archive_ops import rebuild_derived
from app.config import get_settings
from app.database import get_session_factory
from app.storage import MediaStorage

settings = get_settings()
storage = MediaStorage(settings.resolved_storage_root, settings.max_upload_bytes)
with get_session_factory()() as db:
    report = rebuild_derived(db, storage, purge_first=${PURGE_FLAG})

print(f'Captures rebuilt:        {report.captures_rebuilt}')
print(f'Episode thumbs rebuilt:  {report.episode_thumbs_rebuilt}')
print(f'Missing raw files:       {len(report.missing_raw_files)}')
for item in report.missing_raw_files:
    print(f'  [MISSING] {item}')
sys.exit(0 if not report.missing_raw_files else 1)
"
