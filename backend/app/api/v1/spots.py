from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import Person, Spot
from app.schemas import BodySide, SpotCreate, SpotRead, SpotStatus, SpotUpdate

router = APIRouter(tags=["spots"])


def _to_spot_read(spot: Spot) -> SpotRead:
    visible_caps = [c for c in spot.captures if not c.is_archived]
    last_cap = max((c.captured_at for c in visible_caps), default=None)
    return SpotRead(
        id=spot.id,
        person_id=spot.person_id,
        label=spot.label,
        body_side=spot.body_side,  # type: ignore[arg-type]
        map_x=spot.map_x,
        map_y=spot.map_y,
        status=spot.status,  # type: ignore[arg-type]
        derm_notes=spot.derm_notes,
        created_at=spot.created_at,
        capture_count=len(visible_caps),
        last_captured_at=last_cap,
    )


@router.get("/people/{person_id}/spots", response_model=list[SpotRead])
def list_person_spots(
    person_id: str,
    body_side: BodySide | None = Query(default=None),
    spot_status: SpotStatus | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
) -> list[SpotRead]:
    if db.get(Person, person_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")

    stmt = (
        select(Spot)
        .options(selectinload(Spot.captures))
        .where(Spot.person_id == person_id)
        .order_by(Spot.created_at.desc())
    )
    if body_side is not None:
        stmt = stmt.where(Spot.body_side == body_side)
    if spot_status is not None:
        stmt = stmt.where(Spot.status == spot_status)

    spots = db.scalars(stmt).all()
    return [_to_spot_read(s) for s in spots]


@router.post(
    "/people/{person_id}/spots",
    response_model=SpotRead,
    status_code=status.HTTP_201_CREATED,
)
def create_spot(
    person_id: str, payload: SpotCreate, db: Session = Depends(get_db)
) -> SpotRead:
    if db.get(Person, person_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")

    spot = Spot(
        person_id=person_id,
        label=payload.label.strip(),
        body_side=payload.body_side,
        map_x=payload.map_x,
        map_y=payload.map_y,
        status=payload.status,
        derm_notes=payload.derm_notes,
    )
    db.add(spot)
    db.commit()
    db.refresh(spot)
    spot.captures = []
    return _to_spot_read(spot)


@router.get("/spots/{spot_id}", response_model=SpotRead)
def get_spot(spot_id: str, db: Session = Depends(get_db)) -> SpotRead:
    stmt = select(Spot).options(selectinload(Spot.captures)).where(Spot.id == spot_id)
    spot = db.scalars(stmt).first()
    if spot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")
    return _to_spot_read(spot)


@router.patch("/spots/{spot_id}", response_model=SpotRead)
def update_spot(
    spot_id: str, payload: SpotUpdate, db: Session = Depends(get_db)
) -> SpotRead:
    stmt = select(Spot).options(selectinload(Spot.captures)).where(Spot.id == spot_id)
    spot = db.scalars(stmt).first()
    if spot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spot not found")

    updates = payload.model_dump(exclude_unset=True)
    if "label" in updates and updates["label"] is not None:
        updates["label"] = updates["label"].strip()
    for field, value in updates.items():
        setattr(spot, field, value)
    db.commit()
    db.refresh(spot)
    return _to_spot_read(spot)
