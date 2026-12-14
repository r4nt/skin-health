from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    TypeDecorator,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def new_uuid() -> str:
    return str(uuid4())


def utc_now() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Timezone-aware UTC datetime portable across PostgreSQL and SQLite."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class Person(Base):
    __tablename__ = "people"
    __table_args__ = (
        CheckConstraint(
            "skin_type_fitz IS NULL OR (skin_type_fitz >= 1 AND skin_type_fitz <= 6)",
            name="ck_people_fitzpatrick_range",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    birth_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    skin_type_fitz: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    spots: Mapped[list["Spot"]] = relationship(back_populates="person")
    episodes: Mapped[list["Episode"]] = relationship(back_populates="person")


class Spot(Base):
    __tablename__ = "spots"
    __table_args__ = (
        CheckConstraint(
            "body_side IN ('front', 'back', 'left', 'right')",
            name="ck_spots_body_side",
        ),
        CheckConstraint("map_x >= 0.0 AND map_x <= 1.0", name="ck_spots_map_x_bounds"),
        CheckConstraint("map_y >= 0.0 AND map_y <= 1.0", name="ck_spots_map_y_bounds"),
        CheckConstraint(
            "status IN ('active', 'monitoring', 'resolved', 'excised', 'archived')",
            name="ck_spots_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    person_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("people.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    body_side: Mapped[str] = mapped_column(String(16), nullable=False)
    map_x: Mapped[float] = mapped_column(Float, nullable=False)
    map_y: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    derm_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    person: Mapped["Person"] = relationship(back_populates="spots")
    captures: Mapped[list["Capture"]] = relationship(
        back_populates="spot",
        order_by="Capture.captured_at.desc()",
    )
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(
        back_populates="spot",
        order_by="AnalysisRun.created_at.desc()",
    )


class Capture(Base):
    __tablename__ = "captures"
    __table_args__ = (
        CheckConstraint(
            "shot_type IN ('overview', 'closeup')",
            name="ck_captures_shot_type",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    spot_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("spots.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    captured_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, index=True
    )
    shot_type: Mapped[str] = mapped_column(String(16), nullable=False)
    raw_path: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    px_per_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    cv_metrics_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    user_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    spot: Mapped["Spot"] = relationship(back_populates="captures")


class Episode(Base):
    __tablename__ = "episodes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    person_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("people.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    started_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), nullable=False, default=utc_now, index=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    body_region: Mapped[str] = mapped_column(String(120), nullable=False)
    symptoms: Mapped[str] = mapped_column(Text, nullable=False)
    suspected_triggers: Mapped[str | None] = mapped_column(Text, nullable=True)
    treatments_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    photo_paths: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    person: Mapped["Person"] = relationship(back_populates="episodes")


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    spot_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("spots.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    baseline_capture_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("captures.id", ondelete="RESTRICT"),
        nullable=False,
    )
    current_capture_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("captures.id", ondelete="RESTRICT"),
        nullable=False,
    )
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False)
    tool_inputs_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    result_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, default=utc_now)

    spot: Mapped["Spot"] = relationship(back_populates="analysis_runs")
