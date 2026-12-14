import os

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.calibration_card import generate_calibration_card_svg
from app.config import get_settings
from app.database import get_db
from app.reminders import build_reminders_ics, get_due_reminders
from app.schemas import DueReminderItem, HealthResponse

router = APIRouter(tags=["tools"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    settings = get_settings()
    root = settings.resolved_storage_root
    root.mkdir(parents=True, exist_ok=True)
    return HealthResponse(
        status="ok",
        storage_writable=os.access(root, os.W_OK),
        cf_access_enabled=settings.cf_access_enabled,
        vlm_configured=settings.vlm_configured,
        vlm_model_id=settings.vlm_model_id,
    )


@router.get("/reminders/due", response_model=list[DueReminderItem])
def list_due_reminders(
    days: int | None = Query(default=None, ge=1, le=730),
    person_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[DueReminderItem]:
    interval = days if days is not None else get_settings().default_checkin_days
    return get_due_reminders(db=db, interval_days=interval, person_id=person_id)


@router.get("/reminders/due.ics")
def export_due_reminders_ics(
    days: int | None = Query(default=None, ge=1, le=730),
    person_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Response:
    interval = days if days is not None else get_settings().default_checkin_days
    items = get_due_reminders(db=db, interval_days=interval, person_id=person_id)
    ics_content = build_reminders_ics(items, interval_days=interval)
    return Response(
        content=ics_content,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="skin-health-checkins.ics"'},
    )


@router.get("/calibration-card.svg")
def calibration_card_svg() -> Response:
    svg = generate_calibration_card_svg()
    return Response(content=svg, media_type="image/svg+xml; charset=utf-8")
