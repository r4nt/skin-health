from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.v1.captures import get_storage
from app.config import get_settings
from app.cv.egress import EgressPolicyViolationError, StrictEgressSanitizer
from app.cv.embeddings import (
    compute_ugly_duckling_zscore,
    cosine_drift,
    get_embedding_provider,
    get_or_compute_capture_embedding,
)
from app.cv.pipeline import DeterministicCVPipeline
from app.cv.vlm import VLMNotConfiguredError, get_vlm_provider
from app.database import get_db
from app.models import AnalysisRun, Capture, Spot
from app.schemas import AnalysisRunCreate, AnalysisRunRead, SpotEmbeddingDriftRead
from app.storage import MediaStorage

router = APIRouter(tags=["analysis"])


def _ensure_crop_for_capture(
    pipeline: DeterministicCVPipeline, person_id: str, spot_id: str, capture: Capture
):
    crop_path = pipeline.crop_path_for(person_id, spot_id, capture.id)
    if not crop_path.is_file():
        pipeline.process_capture(
            person_id=person_id,
            spot_id=spot_id,
            capture_id=capture.id,
            raw_path=capture.raw_path,
            shot_type=capture.shot_type,
        )
    if not crop_path.is_file():
        return pipeline.storage.resolve_raw_path(capture.raw_path)
    return crop_path


def _compute_embedding_signals(
    db: Session,
    storage: MediaStorage,
    pipeline: DeterministicCVPipeline,
    spot: Spot,
    baseline: Capture,
    current: Capture,
) -> tuple[str, float, float | None, int]:
    settings = get_settings()
    provider = get_embedding_provider(settings)

    crop_t0 = _ensure_crop_for_capture(pipeline, spot.person_id, spot.id, baseline)
    crop_t1 = _ensure_crop_for_capture(pipeline, spot.person_id, spot.id, current)

    vec_t0 = get_or_compute_capture_embedding(
        storage, provider, spot.person_id, spot.id, baseline.id, crop_t0
    )
    vec_t1 = get_or_compute_capture_embedding(
        storage, provider, spot.person_id, spot.id, current.id, crop_t1
    )
    drift = cosine_drift(vec_t0, vec_t1)

    # Compute intra-person "ugly duckling" outlier z-score against other active spots
    peer_stmt = (
        select(Spot)
        .options(selectinload(Spot.captures))
        .where(
            Spot.person_id == spot.person_id,
            Spot.id != spot.id,
            Spot.status.in_(("active", "monitoring")),
        )
    )
    peer_vecs: list[list[float]] = []
    for peer in db.scalars(peer_stmt).all():
        peer_closeups = [c for c in peer.captures if c.shot_type == "closeup"]
        if not peer_closeups:
            continue
        latest_peer_cap = max(peer_closeups, key=lambda c: c.captured_at)
        try:
            peer_crop = _ensure_crop_for_capture(
                pipeline, spot.person_id, peer.id, latest_peer_cap
            )
            peer_vecs.append(
                get_or_compute_capture_embedding(
                    storage, provider, spot.person_id, peer.id, latest_peer_cap.id, peer_crop
                )
            )
        except FileNotFoundError:
            continue

    zscore = compute_ugly_duckling_zscore(vec_t1, peer_vecs)
    return provider.model_id, drift, zscore, len(peer_vecs)


@router.get("/spots/{spot_id}/analysis-runs", response_model=list[AnalysisRunRead])
def list_analysis_runs(spot_id: str, db: Session = Depends(get_db)) -> list[AnalysisRun]:
    if db.get(Spot, spot_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")
    stmt = (
        select(AnalysisRun)
        .where(AnalysisRun.spot_id == spot_id)
        .order_by(AnalysisRun.created_at.desc())
    )
    return list(db.scalars(stmt).all())


@router.get("/spots/{spot_id}/embedding-drift", response_model=SpotEmbeddingDriftRead)
def get_spot_embedding_drift(
    spot_id: str,
    baseline_id: str = Query(...),
    current_id: str = Query(...),
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> SpotEmbeddingDriftRead:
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
    if baseline.shot_type != "closeup" or current.shot_type != "closeup":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Embedding drift requires closeup captures.",
        )

    pipeline = DeterministicCVPipeline(storage)
    model_id, drift, zscore, peer_count = _compute_embedding_signals(
        db, storage, pipeline, spot, baseline, current
    )
    return SpotEmbeddingDriftRead(
        spot_id=spot.id,
        baseline_capture_id=baseline.id,
        current_capture_id=current.id,
        embedding_model_id=model_id,
        embedding_drift_score=drift,
        ugly_duckling_zscore=zscore,
        peer_spots_compared=peer_count,
    )


@router.post(
    "/spots/{spot_id}/analysis-runs",
    response_model=AnalysisRunRead,
    status_code=status.HTTP_201_CREATED,
)
def create_analysis_run(
    spot_id: str,
    payload: AnalysisRunCreate,
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> AnalysisRun:
    spot = db.get(Spot, spot_id)
    if spot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")

    baseline = db.get(Capture, payload.baseline_capture_id)
    current = db.get(Capture, payload.current_capture_id)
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

    settings = get_settings()
    try:
        vlm = get_vlm_provider(settings)
    except VLMNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    pipeline = DeterministicCVPipeline(storage)
    crop_t0 = _ensure_crop_for_capture(pipeline, spot.person_id, spot.id, baseline)
    crop_t1 = _ensure_crop_for_capture(pipeline, spot.person_id, spot.id, current)

    aligned = pipeline.ensure_aligned_pair(
        person_id=spot.person_id,
        spot_id=spot.id,
        baseline_id=baseline.id,
        baseline_raw_path=baseline.raw_path,
        current_id=current.id,
        current_raw_path=current.raw_path,
    )

    emb_model_id, drift, zscore, _ = _compute_embedding_signals(
        db, storage, pipeline, spot, baseline, current
    )

    b_les = (baseline.cv_metrics_json or {}).get("lesion") or {}
    c_les = (current.cv_metrics_json or {}).get("lesion") or {}

    diam_delta: float | None = None
    if b_les.get("major_axis_mm") is not None and c_les.get("major_axis_mm") is not None:
        diam_delta = round(float(c_les["major_axis_mm"] - b_les["major_axis_mm"]), 3)

    area_pct: float | None = None
    if b_les.get("area_mm2") and c_les.get("area_mm2") is not None:
        area_pct = round(
            float(((c_les["area_mm2"] - b_les["area_mm2"]) / b_les["area_mm2"]) * 100.0), 2
        )

    days_between = round(
        abs((current.captured_at - baseline.captured_at).total_seconds()) / 86400.0, 1
    )

    raw_tool_inputs = {
        "days_between_captures": days_between,
        "baseline_px_per_mm": baseline.px_per_mm,
        "current_px_per_mm": current.px_per_mm,
        "baseline_quality_score": baseline.quality_score,
        "current_quality_score": current.quality_score,
        "baseline_lesion_metrics": b_les,
        "current_lesion_metrics": c_les,
        "diameter_change_mm": diam_delta,
        "area_change_pct": area_pct,
        "embedding_model_id": emb_model_id,
        "embedding_drift_score": drift,
        "ugly_duckling_zscore": zscore,
        "alignment_method": aligned.alignment_method,
        "alignment_score": aligned.alignment_score,
    }

    sanitizer = StrictEgressSanitizer()
    try:
        sanitized = sanitizer.prepare_vlm_payload(
            spot_id=spot.id,
            baseline_capture_id=baseline.id,
            current_capture_id=current.id,
            baseline_crop_path=crop_t0,
            current_crop_path=crop_t1,
            tool_inputs=raw_tool_inputs,
            baseline_shot_type=baseline.shot_type,
            current_shot_type=current.shot_type,
        )
    except EgressPolicyViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    result = vlm.analyze_pair(sanitized)

    run = AnalysisRun(
        spot_id=spot.id,
        baseline_capture_id=baseline.id,
        current_capture_id=current.id,
        model_id=vlm.model_id,
        prompt_version=vlm.prompt_version,
        tool_inputs_json=sanitized.tool_inputs,
        result_json=result.model_dump(),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run
