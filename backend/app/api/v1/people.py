from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Person
from app.schemas import PersonCreate, PersonRead, PersonUpdate

router = APIRouter(prefix="/people", tags=["people"])


@router.get("", response_model=list[PersonRead])
def list_people(db: Session = Depends(get_db)) -> list[Person]:
    stmt = select(Person).order_by(Person.created_at.asc(), Person.display_name.asc())
    return list(db.scalars(stmt).all())


@router.post("", response_model=PersonRead, status_code=status.HTTP_201_CREATED)
def create_person(payload: PersonCreate, db: Session = Depends(get_db)) -> Person:
    person = Person(
        display_name=payload.display_name.strip(),
        birth_year=payload.birth_year,
        skin_type_fitz=payload.skin_type_fitz,
    )
    db.add(person)
    db.commit()
    db.refresh(person)
    return person


@router.get("/{person_id}", response_model=PersonRead)
def get_person(person_id: str, db: Session = Depends(get_db)) -> Person:
    person = db.get(Person, person_id)
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")
    return person


@router.patch("/{person_id}", response_model=PersonRead)
def update_person(
    person_id: str, payload: PersonUpdate, db: Session = Depends(get_db)
) -> Person:
    person = db.get(Person, person_id)
    if person is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Person not found")
    updates = payload.model_dump(exclude_unset=True)
    if "display_name" in updates and updates["display_name"] is not None:
        updates["display_name"] = updates["display_name"].strip()
    for field, value in updates.items():
        setattr(person, field, value)
    db.commit()
    db.refresh(person)
    return person
