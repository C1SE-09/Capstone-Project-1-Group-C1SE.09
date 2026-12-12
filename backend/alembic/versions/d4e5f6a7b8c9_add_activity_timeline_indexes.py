"""add composite indexes for activity timeline and child reports queries

Revision ID: d4e5f6a7b8c9
Revises: b4c5d6e7f901
Create Date: 2026-12-12 23:25:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "b4c5d6e7f901"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add composite (child_id, created_at) indexes for daily_report and voice_record."""
    op.create_index(
        "ix_daily_report_child_created_at",
        "daily_report",
        ["child_id", "created_at"],
        unique=False,
        if_not_exists=True,
    )
    op.create_index(
        "ix_voice_record_child_created_at",
        "voice_record",
        ["child_id", "created_at"],
        unique=False,
        if_not_exists=True,
    )


def downgrade() -> None:
    """Drop composite (child_id, created_at) indexes."""
    op.drop_index(
        "ix_voice_record_child_created_at",
        table_name="voice_record",
        if_exists=True,
    )
    op.drop_index(
        "ix_daily_report_child_created_at",
        table_name="daily_report",
        if_exists=True,
    )
