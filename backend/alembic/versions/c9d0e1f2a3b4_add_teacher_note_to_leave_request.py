"""add teacher_note column to leave_request table

Revision ID: c9d0e1f2a3b4
Revises: a3b4c5d6e7f8
Create Date: 2026-12-11 21:10:00.000000

Thêm ghi chú của giáo viên khi duyệt đơn xin nghỉ / báo đi trễ:
- Thêm cột `teacher_note` (VARCHAR(500), nullable=True) vào bảng `leave_request`.
- Giữ nguyên enum/cột lịch sử để đảm bảo an toàn dữ liệu trên production.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c9d0e1f2a3b4"
down_revision: str | Sequence[str] | None = "a3b4c5d6e7f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Thêm teacher_note vào bảng leave_request."""
    op.add_column(
        "leave_request",
        sa.Column(
            "teacher_note",
            sa.String(length=500),
            nullable=True,
            comment="Ghi chú của giáo viên khi duyệt đơn",
        ),
    )


def downgrade() -> None:
    """Xóa cột teacher_note khỏi bảng leave_request."""
    op.drop_column("leave_request", "teacher_note")
