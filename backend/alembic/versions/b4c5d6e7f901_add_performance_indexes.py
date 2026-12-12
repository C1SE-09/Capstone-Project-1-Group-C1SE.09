"""add performance indexes for daily queries and admin sorting

Revision ID: b4c5d6e7f901
Revises: a3b4c5d6e7f8
Create Date: 2026-12-12 22:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b4c5d6e7f901"
down_revision: str | Sequence[str] | None = "a3b4c5d6e7f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add composite and sorting indexes to prevent full-table scans under load."""
    op.create_index(
        "ix_voice_record_class_recorded_at",
        "voice_record",
        ["class_id", "recorded_at"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_broadcast_class_report_date",
        "class_broadcast_report",
        ["class_id", "report_date"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_daily_report_child_date",
        "daily_report",
        ["child_id", "report_date"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_daily_report_teacher_date",
        "daily_report",
        ["teacher_id", "report_date"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_child_created_at",
        "child",
        ["created_at"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_parent_created_at",
        "parent",
        ["created_at"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_teacher_created_at",
        "teacher",
        ["created_at"],
        unique=False,
        if_not_exists=True,
    )


def downgrade() -> None:
    """Drop performance indexes."""
    op.drop_index("ix_teacher_created_at", table_name="teacher", if_exists=True)
    op.drop_index("ix_parent_created_at", table_name="parent", if_exists=True)
    op.drop_index("ix_child_created_at", table_name="child", if_exists=True)
    op.drop_index("ix_daily_report_teacher_date", table_name="daily_report", if_exists=True)
    op.drop_index("ix_daily_report_child_date", table_name="daily_report", if_exists=True)
    op.drop_index(
        "ix_broadcast_class_report_date",
        table_name="class_broadcast_report",
        if_exists=True,
    )
    op.drop_index("ix_voice_record_class_recorded_at", table_name="voice_record", if_exists=True)
