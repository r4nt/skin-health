from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Person, Spot
from app.schemas import DueReminderItem

ACTIVE_REMINDER_STATUSES = ("active", "monitoring")


def get_due_reminders(
    db: Session,
    interval_days: int = 180,
    person_id: str | None = None,
    now: datetime | None = None,
) -> list[DueReminderItem]:
    current_time = now or datetime.now(UTC)
    stmt = (
        select(Spot)
        .options(selectinload(Spot.person), selectinload(Spot.captures))
        .where(Spot.status.in_(ACTIVE_REMINDER_STATUSES))
    )
    if person_id:
        stmt = stmt.where(Spot.person_id == person_id)

    spots = db.scalars(stmt).all()
    due_items: list[DueReminderItem] = []

    for spot in spots:
        person: Person = spot.person
        visible_caps = [c for c in spot.captures if not c.is_archived]
        last_captured = max((c.captured_at for c in visible_caps), default=None)
        if last_captured is None:
            due_at = spot.created_at
            never_captured = True
        else:
            due_at = last_captured + timedelta(days=interval_days)
            never_captured = False

        if due_at <= current_time:
            days_overdue = max(0, int((current_time - due_at).total_seconds() // 86400))
            due_items.append(
                DueReminderItem(
                    spot_id=spot.id,
                    person_id=spot.person_id,
                    person_name=person.display_name,
                    spot_label=spot.label,
                    body_side=spot.body_side,  # type: ignore[arg-type]
                    status=spot.status,  # type: ignore[arg-type]
                    last_captured_at=last_captured,
                    due_at=due_at,
                    days_overdue=days_overdue,
                    never_captured=never_captured,
                )
            )

    due_items.sort(key=lambda item: (-item.days_overdue, item.person_name, item.spot_label))
    return due_items


def _ics_escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def build_reminders_ics(items: list[DueReminderItem], interval_days: int) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//skin-health//Check-in Reminders//EN",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:skin-health Check-ins",
    ]
    for item in items:
        due_date = item.due_at.astimezone(UTC).strftime("%Y%m%d")
        end_date = (item.due_at.astimezone(UTC) + timedelta(days=1)).strftime("%Y%m%d")
        summary = _ics_escape(f"Skin check-in: {item.person_name} — {item.spot_label}")
        desc = _ics_escape(
            f"Routine {interval_days}-day skin photo check-in ({item.body_side} side). "
            "Take overview + close-up shots with your calibration card."
        )
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:skin-health-spot-{item.spot_id}-{due_date}@local",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{due_date}",
                f"DTEND;VALUE=DATE:{end_date}",
                f"SUMMARY:{summary}",
                f"DESCRIPTION:{desc}",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
