"""add unsent columns to report_response table

Revision ID: a3b4c5d6e7f8
Revises: f2a3b4c5d6e7
Create Date: 2026-12-04 10:52:00.000000

Chức năng gỡ tin nhắn kiểu Messenger ("Gỡ với mọi người") trong phần trao đổi
phản hồi báo cáo hằng ngày giữa phụ huynh và giáo viên:
- Thêm cột `is_unsent` (BOOLEAN, NOT NULL, server_default=false).
- Thêm cột `unsent_at` (TIMESTAMPTZ, nullable=True).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a3b4c5d6e7f8"
down_revision: str | Sequence[str] | None = "f2a3b4c5d6e7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Thêm is_unsent và unsent_at vào bảng report_response."""
    op.add_column(
        "report_response",
        sa.Column(
            "is_unsent",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="Tin nhắn đã bị người gửi gỡ hay chưa",
        ),
    )
    op.add_column(
        "report_response",
        sa.Column(
            "unsent_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Thời điểm người gửi gỡ tin nhắn (UTC)",
        ),
    )


def downgrade() -> None:
    """Xóa cột unsent_at và is_unsent khỏi bảng report_response."""
    op.drop_column("report_response", "unsent_at")
    op.drop_column("report_response", "is_unsent")
