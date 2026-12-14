import re

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.v1.captures import get_storage
from app.database import get_db
from app.models import Episode, Person, Spot
from app.pdf_export import (
    build_episode_handoff_pdf,
    build_person_annual_handoff_pdf,
    build_spot_handoff_pdf,
)
from app.storage import MediaStorage

router = APIRouter(tags=["exports"])


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.strip()).strip("-").lower()
    return cleaned[:48] or "report"


@router.get("/spots/{spot_id}/export.pdf")
def export_spot_pdf(
    spot_id: str,
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> Response:
    stmt = (
        select(Spot)
        .options(
            selectinload(Spot.person),
            selectinload(Spot.captures),
            selectinload(Spot.analysis_runs),
        )
        .where(Spot.id == spot_id)
    )
    spot = db.scalars(stmt).first()
    if spot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")

    pdf_bytes = build_spot_handoff_pdf(
        person=spot.person,
        spot=spot,
        captures=list(spot.captures),
        analysis_runs=list(spot.analysis_runs),
        storage=storage,
    )
    filename = f"skin-health-spot-{_slug(spot.label)}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/episodes/{episode_id}/export.pdf")
def export_episode_pdf(
    episode_id: str,
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> Response:
    stmt = (
        select(Episode)
        .options(selectinload(Episode.person))
        .where(Episode.id == episode_id)
    )
    episode = db.scalars(stmt).first()
    if episode is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Episode not found")

    pdf_bytes = build_episode_handoff_pdf(
        person=episode.person,
        episode=episode,
        storage=storage,
    )
    filename = f"skin-health-episode-{_slug(episode.body_region)}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/people/{person_id}/export.pdf")
def export_person_annual_pdf(
    person_id: str,
    db: Session = Depends(get_db),
    storage: MediaStorage = Depends(get_storage),
) -> Response:
    stmt = (
        select(Person)
        .options(
            selectinload(Person.spots).selectinload(Spot.captures),
            selectinload(Person.spots).selectinload(Spot.analysis_runs),
        )
        .where(Person.id == person_id)
    )
    person = db.scalars(stmt).first()
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")

    pdf_bytes = build_person_annual_handoff_pdf(
        person=person,
        spots=list(person.spots),
        storage=storage,
    )
    filename = f"skin-health-annual-{_slug(person.display_name)}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
