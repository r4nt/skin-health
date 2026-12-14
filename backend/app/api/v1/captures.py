import hashlib
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.cv.pipeline import DeterministicCVPipeline
from app.database import get_db
from app.models import Capture, Spot, new_uuid
from app.schemas import CaptureRead, CaptureUpdate, ShotType
from app.storage import InvalidImageError, MediaStorage, StorageError

router = APIRouter(tags=["captures"])


def get_storage() -> MediaStorage:
    settings = get_settings()
    return MediaStorage(
        storage_root=settings.resolved_storage_root,
        max_upload_bytes=settings.max_upload_bytes,
    )


def _to_capture_read(capture: Capture) -> CaptureRead:
    cal_meta = (capture.cv_metrics_json or {}).get("calibration") or {}
    has_calibrated = bool(cal_meta.get("marker_detected"))
    is_closeup = capture.shot_type == "closeup"
    return CaptureRead(
        id=capture.id,
        spot_id=capture.spot_id,
        captured_at=capture.captured_at,
        shot_type=capture.shot_type,  # type: ignore[arg-type]
        raw_path=capture.raw_path,
        sha256=capture.sha256,
        px_per_mm=capture.px_per_mm,
        quality_score=capture.quality_score,
        cv_metrics_json=capture.cv_metrics_json,
        user_notes=capture.user_notes,
        is_archived=capture.is_archived,
        raw_url=f"/api/v1/captures/{capture.id}/image?variant=raw",
        thumb_url=f"/api/v1/captures/{capture.id}/image?variant=thumb",
        calibrated_url=(
            f"/api/v1/captures/{capture.id}/image?variant=calibrated" if has_calibrated else None
        ),
        crop_url=f"/api/v1/captures/{capture.id}/image?variant=crop" if is_closeup else None,
    )


@router.get("/spots/{spot_id}/captures", response_model=list[CaptureRead])
def list_spot_captures(
    spot_id: str,
    shot_type: ShotType | None = Query(default=None),
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[CaptureRead]:
    if db.get(Spot, spot_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")

    stmt = (
        select(Capture)
        .where(Capture.spot_id == spot_id)
        .order_by(Capture.captured_at.desc())
    )
    if not include_archived:
        stmt = stmt.where(Capture.is_archived.is_(False))
    if shot_type is not None:
        stmt = stmt.where(Capture.shot_type == shot_type)
    captures = db.scalars(stmt).all()
    return [_to_capture_read(c) for c in captures]


@router.patch("/captures/{capture_id}", response_model=CaptureRead)
def update_capture(
    capture_id: str,
    payload: CaptureUpdate,
    db: Session = Depends(get_db),
) -> CaptureRead:
    capture = db.get(Capture, capture_id)
    if capture is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Capture not found")
    updates = payload.model_dump(exclude_unset=True)
    if "user_notes" in updates and updates["user_notes"] is not None:
        cleaned = updates["user_notes"].strip()
        updates["user_notes"] = cleaned or None
    for field, value in updates.items():
        setattr(capture, field, value)
    db.commit()
    db.refresh(capture)
    return _to_capture_read(capture)


@router.post(
    "/spots/{spot_id}/captures",
    response_model=CaptureRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_capture(
    spot_id: str,
    shot_type: ShotType = Form(...),
    file: UploadFile = File(...),
    captured_at: datetime | None = Form(default=None),
    user_notes: str | None = Form(default=None),
    client_sha256: str | None = Form(default=None),
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> CaptureRead:
    spot = db.get(Spot, spot_id)
    if spot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")

    raw_bytes = await file.read()
    if client_sha256:
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if client_sha256.lower().strip() != actual_sha:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="SHA-256 mismatch between client upload and received payload.",
            )

    capture_id = new_uuid()
    try:
        stored = storage.save_spot_capture(
            person_id=spot.person_id,
            spot_id=spot.id,
            capture_id=capture_id,
            data=raw_bytes,
        )
    except InvalidImageError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    except StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
        ) from exc

    # Run synchronous deterministic CV pipeline (QA gate, ArUco scale/WB, lesion metrics)
    pipeline = DeterministicCVPipeline(storage)
    cv_out = pipeline.process_capture(
        person_id=spot.person_id,
        spot_id=spot.id,
        capture_id=capture_id,
        raw_path=stored.raw_path,
        shot_type=shot_type,
    )

    ts = captured_at if captured_at is not None else datetime.now(UTC)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)

    capture = Capture(
        id=capture_id,
        spot_id=spot.id,
        captured_at=ts,
        shot_type=shot_type,
        raw_path=stored.raw_path,
        sha256=stored.sha256,
        px_per_mm=cv_out.px_per_mm,
        quality_score=cv_out.quality_score,
        cv_metrics_json=cv_out.cv_metrics_json,
        user_notes=user_notes.strip() if user_notes else None,
    )
    db.add(capture)
    db.commit()
    db.refresh(capture)
    return _to_capture_read(capture)


@router.post("/captures/{capture_id}/reprocess-cv", response_model=CaptureRead)
def reprocess_capture_cv(
    capture_id: str,
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> CaptureRead:
    capture = db.get(Capture, capture_id)
    if capture is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Capture not found")
    spot = db.get(Spot, capture.spot_id)
    if spot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")

    pipeline = DeterministicCVPipeline(storage)
    try:
        cv_out = pipeline.process_capture(
            person_id=spot.person_id,
            spot_id=spot.id,
            capture_id=capture.id,
            raw_path=capture.raw_path,
            shot_type=capture.shot_type,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Capture raw file missing"
        ) from exc

    capture.quality_score = cv_out.quality_score
    capture.px_per_mm = cv_out.px_per_mm
    capture.cv_metrics_json = cv_out.cv_metrics_json
    db.commit()
    db.refresh(capture)
    return _to_capture_read(capture)


@router.get("/captures/{capture_id}/image")
def get_capture_image(
    capture_id: str,
    variant: Literal["raw", "thumb", "calibrated", "crop"] = Query(default="thumb"),
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> FileResponse:
    capture = db.get(Capture, capture_id)
    if capture is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Capture not found")

    try:
        if variant == "raw":
            image_path = storage.resolve_raw_path(capture.raw_path)
        elif variant == "thumb":
            image_path = storage.ensure_thumbnail(capture.raw_path)
        else:
            spot = db.get(Spot, capture.spot_id)
            if spot is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")
            pipeline = DeterministicCVPipeline(storage)
            target = (
                pipeline.calibrated_path_for(spot.person_id, spot.id, capture.id)
                if variant == "calibrated"
                else pipeline.crop_path_for(spot.person_id, spot.id, capture.id)
            )
            if not target.is_file():
                pipeline.process_capture(
                    person_id=spot.person_id,
                    spot_id=spot.id,
                    capture_id=capture.id,
                    raw_path=capture.raw_path,
                    shot_type=capture.shot_type,
                )
            image_path = target if target.is_file() else storage.resolve_raw_path(capture.raw_path)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Capture media file missing"
        ) from exc

    return FileResponse(path=image_path, media_type="image/jpeg")
