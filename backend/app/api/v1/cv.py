from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.v1.captures import get_storage
from app.cv.pipeline import DeterministicCVPipeline
from app.database import get_db
from app.models import Capture, Spot
from app.schemas import AlignedPairRead, QualityCheckResponse
from app.storage import InvalidImageError, MediaStorage

router = APIRouter(tags=["cv"])


@router.post("/cv/quality-check", response_model=QualityCheckResponse)
async def quality_check_preview(
    file: UploadFile = File(...),
    storage: MediaStorage = Depends(get_storage),
) -> QualityCheckResponse:
    """In-memory synchronous quality gate before committing an immutable raw capture."""
    raw_bytes = await file.read()
    try:
        # Reuse JPEG validation without writing anything to raw/ or derived/
        storage._validate_jpeg_bytes(raw_bytes)  # noqa: SLF001
    except InvalidImageError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc

    pipeline = DeterministicCVPipeline(storage)
    qa, cal = pipeline.preview_quality_and_card(raw_bytes)
    return QualityCheckResponse(
        qa=qa,
        marker_detected=cal.marker_detected,
        marker_id=cal.marker_id,
        px_per_mm=cal.px_per_mm,
    )


def _load_spot_pair(
    db: Session, spot_id: str, baseline_id: str, current_id: str
) -> tuple[Spot, Capture, Capture]:
    spot = db.get(Spot, spot_id)
    if spot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")
    baseline = db.get(Capture, baseline_id)
    current = db.get(Capture, current_id)
    if (
        baseline is None
        or current is None
        or baseline.spot_id != spot.id
        or current.spot_id != spot.id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Baseline or current capture not found for this spot",
        )
    return spot, baseline, current


@router.get("/spots/{spot_id}/align", response_model=AlignedPairRead)
def align_spot_captures(
    spot_id: str,
    baseline_id: str = Query(...),
    current_id: str = Query(...),
    force: bool = Query(default=False),
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> AlignedPairRead:
    spot, baseline, current = _load_spot_pair(db, spot_id, baseline_id, current_id)
    pipeline = DeterministicCVPipeline(storage)
    try:
        pair = pipeline.ensure_aligned_pair(
            person_id=spot.person_id,
            spot_id=spot.id,
            baseline_id=baseline.id,
            baseline_raw_path=baseline.raw_path,
            current_id=current.id,
            current_raw_path=current.raw_path,
            force_rebuild=force,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Capture raw file missing"
        ) from exc

    return AlignedPairRead(
        spot_id=spot.id,
        baseline_capture_id=baseline.id,
        current_capture_id=current.id,
        alignment_method=pair.alignment_method,
        alignment_score=pair.alignment_score,
        baseline_aligned_url=f"/api/v1/spots/{spot.id}/aligned/{baseline.id}/{current.id}/t0",
        current_aligned_url=f"/api/v1/spots/{spot.id}/aligned/{baseline.id}/{current.id}/t1",
    )


@router.get("/spots/{spot_id}/aligned/{baseline_id}/{current_id}/{which}")
def get_aligned_capture_image(
    spot_id: str,
    baseline_id: str,
    current_id: str,
    which: Literal["t0", "t1"],
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> FileResponse:
    spot, baseline, current = _load_spot_pair(db, spot_id, baseline_id, current_id)
    pipeline = DeterministicCVPipeline(storage)
    try:
        pair = pipeline.ensure_aligned_pair(
            person_id=spot.person_id,
            spot_id=spot.id,
            baseline_id=baseline.id,
            baseline_raw_path=baseline.raw_path,
            current_id=current.id,
            current_raw_path=current.raw_path,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Capture raw file missing"
        ) from exc

    path = pair.baseline_crop_path if which == "t0" else pair.current_crop_path
    return FileResponse(path=path, media_type="image/jpeg")
