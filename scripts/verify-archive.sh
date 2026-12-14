#!/usr/bin/env bash
set -euo pipefail

# Verify SHA-256 integrity of every DB-referenced capture/episode photo in raw/.
# Exits 0 if all referenced raw files exist and match their SHA-256 digests, 1 otherwise.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -f "$ROOT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.env"
  set +a
fi

cd "$ROOT_DIR/backend"
exec uv run python -c "
import sys
from app.archive_ops import verify_archive
from app.config import get_settings
from app.database import get_session_factory
from app.storage import MediaStorage

settings = get_settings()
storage = MediaStorage(settings.resolved_storage_root, settings.max_upload_bytes)
with get_session_factory()() as db:
    report = verify_archive(db, storage)

print(f'Captures verified:       {report.captures_checked}')
print(f'Episode photos verified: {report.episode_photos_checked}')
print(f'Missing raw files:       {len(report.missing_files)}')
print(f'SHA-256 mismatches:      {len(report.sha_mismatches)}')
print(f'Orphan raw files:        {len(report.orphan_raw_files)}')
for label, items in [
    ('MISSING', report.missing_files),
    ('SHA MISMATCH', report.sha_mismatches),
    ('ORPHAN', report.orphan_raw_files),
]:
    for item in items:
        print(f'  [{label}] {item}')
sys.exit(0 if report.ok else 1)
"
