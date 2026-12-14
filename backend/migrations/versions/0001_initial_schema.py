"""Initial skin-health relational schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-14 00:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "people",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("birth_year", sa.Integer(), nullable=True),
        sa.Column("skin_type_fitz", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "skin_type_fitz IS NULL OR (skin_type_fitz >= 1 AND skin_type_fitz <= 6)",
            name="ck_people_fitzpatrick_range",
        ),
    )

    op.create_table(
        "spots",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column(
            "person_id",
            sa.String(length=36),
            sa.ForeignKey("people.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("body_side", sa.String(length=16), nullable=False),
        sa.Column("map_x", sa.Float(), nullable=False),
        sa.Column("map_y", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column("derm_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "body_side IN ('front', 'back', 'left', 'right')",
            name="ck_spots_body_side",
        ),
        sa.CheckConstraint("map_x >= 0.0 AND map_x <= 1.0", name="ck_spots_map_x_bounds"),
        sa.CheckConstraint("map_y >= 0.0 AND map_y <= 1.0", name="ck_spots_map_y_bounds"),
        sa.CheckConstraint(
            "status IN ('active', 'monitoring', 'resolved', 'excised', 'archived')",
            name="ck_spots_status",
        ),
    )
    op.create_index("ix_spots_person_id", "spots", ["person_id"])

    op.create_table(
        "captures",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column(
            "spot_id",
            sa.String(length=36),
            sa.ForeignKey("spots.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("shot_type", sa.String(length=16), nullable=False),
        sa.Column("raw_path", sa.String(length=512), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("px_per_mm", sa.Float(), nullable=True),
        sa.Column("quality_score", sa.Float(), nullable=True),
        sa.Column("cv_metrics_json", sa.JSON(), nullable=True),
        sa.Column("user_notes", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "shot_type IN ('overview', 'closeup')",
            name="ck_captures_shot_type",
        ),
    )
    op.create_index("ix_captures_spot_id", "captures", ["spot_id"])
    op.create_index("ix_captures_captured_at", "captures", ["captured_at"])

    op.create_table(
        "episodes",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column(
            "person_id",
            sa.String(length=36),
            sa.ForeignKey("people.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("body_region", sa.String(length=120), nullable=False),
        sa.Column("symptoms", sa.Text(), nullable=False),
        sa.Column("suspected_triggers", sa.Text(), nullable=True),
        sa.Column("treatments_json", sa.JSON(), nullable=False),
        sa.Column("photo_paths", sa.JSON(), nullable=False),
    )
    op.create_index("ix_episodes_person_id", "episodes", ["person_id"])
    op.create_index("ix_episodes_started_at", "episodes", ["started_at"])

    op.create_table(
        "analysis_runs",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column(
            "spot_id",
            sa.String(length=36),
            sa.ForeignKey("spots.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "baseline_capture_id",
            sa.String(length=36),
            sa.ForeignKey("captures.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "current_capture_id",
            sa.String(length=36),
            sa.ForeignKey("captures.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("model_id", sa.String(length=128), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
        sa.Column("tool_inputs_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_analysis_runs_spot_id", "analysis_runs", ["spot_id"])


def downgrade() -> None:
    op.drop_index("ix_analysis_runs_spot_id", table_name="analysis_runs")
    op.drop_table("analysis_runs")
    op.drop_index("ix_episodes_started_at", table_name="episodes")
    op.drop_index("ix_episodes_person_id", table_name="episodes")
    op.drop_table("episodes")
    op.drop_index("ix_captures_captured_at", table_name="captures")
    op.drop_index("ix_captures_spot_id", table_name="captures")
    op.drop_table("captures")
    op.drop_index("ix_spots_person_id", table_name="spots")
    op.drop_table("spots")
    op.drop_table("people")
