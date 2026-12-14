import hashlib
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.captures import get_storage
from app.database import get_db
from app.models import Episode, Person, new_uuid
from app.schemas import EpisodeCreate, EpisodePhotoRecord, EpisodeRead, EpisodeUpdate, TreatmentItem
from app.storage import InvalidImageError, MediaStorage, StorageError

router = APIRouter(tags=["episodes"])


def _to_episode_read(episode: Episode) -> EpisodeRead:
    treatments = [TreatmentItem.model_validate(item) for item in (episode.treatments_json or [])]
    photos: list[EpisodePhotoRecord] = []
    for raw_item in episode.photo_paths or []:
        rec = EpisodePhotoRecord.model_validate(raw_item)
        rec.raw_url = f"/api/v1/episodes/{episode.id}/photos/{rec.photo_id}?variant=raw"
        rec.thumb_url = f"/api/v1/episodes/{episode.id}/photos/{rec.photo_id}?variant=thumb"
        photos.append(rec)

    return EpisodeRead(
        id=episode.id,
        person_id=episode.person_id,
        started_at=episode.started_at,
        resolved_at=episode.resolved_at,
        body_region=episode.body_region,
        symptoms=episode.symptoms,
        suspected_triggers=episode.suspected_triggers,
        treatments_json=treatments,
        photo_paths=photos,
    )


@router.get("/people/{person_id}/episodes", response_model=list[EpisodeRead])
def list_person_episodes(person_id: str, db: Session = Depends(get_db)) -> list[EpisodeRead]:
    if db.get(Person, person_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")
    stmt = (
        select(Episode)
        .where(Episode.person_id == person_id)
        .order_by(Episode.started_at.desc())
    )
    return [_to_episode_read(ep) for ep in db.scalars(stmt).all()]


@router.post(
    "/people/{person_id}/episodes",
    response_model=EpisodeRead,
    status_code=status.HTTP_201_CREATED,
)
def create_episode(
    person_id: str, payload: EpisodeCreate, db: Session = Depends(get_db)
) -> EpisodeRead:
    if db.get(Person, person_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")

    started = payload.started_at if payload.started_at is not None else datetime.now(UTC)
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)

    episode = Episode(
        person_id=person_id,
        started_at=started,
        resolved_at=payload.resolved_at,
        body_region=payload.body_region.strip(),
        symptoms=payload.symptoms.strip(),
        suspected_triggers=(
            payload.suspected_triggers.strip() if payload.suspected_triggers else None
        ),
        treatments_json=[t.model_dump() for t in payload.treatments_json],
        photo_paths=[],
    )
    db.add(episode)
    db.commit()
    db.refresh(episode)
    return _to_episode_read(episode)


@router.get("/episodes/{episode_id}", response_model=EpisodeRead)
def get_episode(episode_id: str, db: Session = Depends(get_db)) -> EpisodeRead:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Episode not found")
    return _to_episode_read(episode)


@router.patch("/episodes/{episode_id}", response_model=EpisodeRead)
def update_episode(
    episode_id: str, payload: EpisodeUpdate, db: Session = Depends(get_db)
) -> EpisodeRead:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Episode not found")

    updates = payload.model_dump(exclude_unset=True)
    if "treatments_json" in updates and updates["treatments_json"] is not None:
        updates["treatments_json"] = [
            TreatmentItem.model_validate(item).model_dump() for item in updates["treatments_json"]
        ]
    for field, value in updates.items():
        setattr(episode, field, value)
    db.commit()
    db.refresh(episode)
    return _to_episode_read(episode)


@router.post(
    "/episodes/{episode_id}/photos",
    response_model=EpisodeRead,
    status_code=status.HTTP_201_CREATED,
)
async def add_episode_photo(
    episode_id: str,
    file: UploadFile = File(...),
    caption: str | None = Form(default=None),
    captured_at: datetime | None = Form(default=None),
    client_sha256: str | None = Form(default=None),
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> EpisodeRead:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Episode not found")

    raw_bytes = await file.read()
    if client_sha256:
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if client_sha256.lower().strip() != actual_sha:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="SHA-256 mismatch between client upload and received payload.",
            )

    photo_id = new_uuid()
    try:
        stored = storage.save_episode_photo(
            person_id=episode.person_id,
            episode_id=episode.id,
            photo_id=photo_id,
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

    ts = captured_at if captured_at is not None else datetime.now(UTC)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)

    entry = {
        "photo_id": photo_id,
        "raw_path": stored.raw_path,
        "sha256": stored.sha256,
        "captured_at": ts.isoformat(),
        "caption": caption.strip() if caption else None,
    }
    # Assign a new list so SQLAlchemy reliably tracks JSON column changes
    episode.photo_paths = [*(episode.photo_paths or []), entry]
    db.commit()
    db.refresh(episode)
    return _to_episode_read(episode)


@router.get("/episodes/{episode_id}/photos/{photo_id}")
def get_episode_photo(
    episode_id: str,
    photo_id: str,
    variant: Literal["raw", "thumb"] = Query(default="thumb"),
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> FileResponse:
    episode = db.get(Episode, episode_id)
    if episode is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Episode not found")

    match = next(
        (item for item in (episode.photo_paths or []) if item.get("photo_id") == photo_id),
        None,
    )
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Episode photo not found")

    try:
        if variant == "raw":
            image_path = storage.resolve_raw_path(match["raw_path"])
        else:
            image_path = storage.ensure_thumbnail(match["raw_path"])
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Episode photo file missing"
        ) from exc

    return FileResponse(path=image_path, media_type="image/jpeg")
