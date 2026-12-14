"""Archive integrity verification and derived-cache rebuild utilities.

Verifies that every capture and episode photo recorded in the database exists in the
immutable raw/ archive with a matching SHA-256 checksum, detects orphan raw files,
and deterministically rebuilds all derived/ artifacts from raw/.
"""

import shutil
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.cv.pipeline import DeterministicCVPipeline
from app.models import Capture, Episode, Spot
from app.storage import MediaStorage


@dataclass
class ArchiveAuditReport:
    captures_checked: int = 0
    episode_photos_checked: int = 0
    missing_files: list[str] = field(default_factory=list)
    sha_mismatches: list[str] = field(default_factory=list)
    orphan_raw_files: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.missing_files or self.sha_mismatches)


@dataclass
class RebuildReport:
    captures_rebuilt: int = 0
    episode_thumbs_rebuilt: int = 0
    missing_raw_files: list[str] = field(default_factory=list)


def verify_archive(db: Session, storage: MediaStorage) -> ArchiveAuditReport:
    """Audit every DB media record against immutable raw/ files and check for orphans."""
    report = ArchiveAuditReport()
    referenced_rel_paths: set[str] = set()

    captures = db.scalars(select(Capture)).all()
    for cap in captures:
        report.captures_checked += 1
        referenced_rel_paths.add(cap.raw_path)
        try:
            if not storage.verify_sha256(cap.raw_path, cap.sha256):
                report.sha_mismatches.append(f"capture:{cap.id} ({cap.raw_path})")
        except FileNotFoundError:
            report.missing_files.append(f"capture:{cap.id} ({cap.raw_path})")

    episodes = db.scalars(select(Episode)).all()
    for ep in episodes:
        for photo in ep.photo_paths or []:
            raw_path = photo.get("raw_path")
            expected_sha = photo.get("sha256")
            photo_id = photo.get("photo_id", "unknown")
            if not raw_path or not expected_sha:
                continue
            report.episode_photos_checked += 1
            referenced_rel_paths.add(raw_path)
            try:
                if not storage.verify_sha256(raw_path, expected_sha):
                    report.sha_mismatches.append(f"episode_photo:{photo_id} ({raw_path})")
            except FileNotFoundError:
                report.missing_files.append(f"episode_photo:{photo_id} ({raw_path})")

    if storage.raw_dir.is_dir():
        for file_path in sorted(storage.raw_dir.rglob("*.jpg")):
            rel = file_path.relative_to(storage.root).as_posix()
            if rel not in referenced_rel_paths:
                report.orphan_raw_files.append(rel)

    return report


def rebuild_derived(
    db: Session, storage: MediaStorage, *, purge_first: bool = False
) -> RebuildReport:
    """Deterministically rebuild derived/ thumbnails, calibrated frames, crops, and CV metrics."""
    if purge_first and storage.derived_dir.exists():
        shutil.rmtree(storage.derived_dir)
    storage.derived_dir.mkdir(parents=True, exist_ok=True)

    report = RebuildReport()
    pipeline = DeterministicCVPipeline(storage)

    spots = db.scalars(select(Spot).options(selectinload(Spot.captures))).all()
    for spot in spots:
        for cap in spot.captures:
            try:
                storage.ensure_thumbnail(cap.raw_path)
                cv_out = pipeline.process_capture(
                    person_id=spot.person_id,
                    spot_id=spot.id,
                    capture_id=cap.id,
                    raw_path=cap.raw_path,
                    shot_type=cap.shot_type,
                )
                cap.quality_score = cv_out.quality_score
                cap.px_per_mm = cv_out.px_per_mm
                cap.cv_metrics_json = cv_out.cv_metrics_json
                report.captures_rebuilt += 1
            except FileNotFoundError:
                report.missing_raw_files.append(f"capture:{cap.id} ({cap.raw_path})")

    episodes = db.scalars(select(Episode)).all()
    for ep in episodes:
        for photo in ep.photo_paths or []:
            raw_path = photo.get("raw_path")
            if not raw_path:
                continue
            try:
                storage.ensure_thumbnail(raw_path)
                report.episode_thumbs_rebuilt += 1
            except FileNotFoundError:
                report.missing_raw_files.append(f"episode:{ep.id} ({raw_path})")

    db.commit()
    return report
