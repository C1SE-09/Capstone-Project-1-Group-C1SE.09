"""
tests/test_admin_daily_reports.py
================================
Unit tests cho endpoint GET /api/admin/dashboard/daily-reports
và service get_daily_reports_by_date.
"""

import uuid
from datetime import UTC, date, datetime
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.endpoints.admin_dashboard import router as admin_dashboard_router
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.child import Child, ChildStatus
from app.models.report import (
    ActivityCategory,
    ActivityEntry,
    DailyReport,
    DailyReportStatus,
)
from app.models.user import Teacher, TeacherStatus, User, UserRole
from app.services.admin_dashboard_service import get_daily_reports_by_date

SCHOOL_ID = uuid.uuid4()
CLASS_ID = uuid.uuid4()


def _make_admin_user() -> User:
    return User(
        user_id=uuid.uuid4(),
        username="school_admin",
        password_hash="x",
        role=UserRole.ADMIN,
    )


def _make_db_mock(
    child_rows: list[tuple[Child, str]],
    reports: list[DailyReport],
    teachers: list[Teacher] | None = None,
    latest_date: date | None = date(2026, 9, 15),
) -> MagicMock:
    db = MagicMock()
    teacher_list = teachers or []
    teacher_q = MagicMock()
    teacher_q.filter.return_value.all.return_value = teacher_list

    def _query(*entities, **kwargs):
        q = MagicMock()
        if len(entities) == 2:
            q.outerjoin.return_value.filter.return_value.order_by.return_value.all.return_value = (
                child_rows
            )
            q.outerjoin.return_value.filter.return_value.filter.return_value.order_by.return_value.all.return_value = (
                child_rows
            )
        elif entities[0] is DailyReport:
            q.options.return_value.filter.return_value.all.return_value = reports
        elif entities[0] is Teacher:
            return teacher_q
        else:
            q.join.return_value.filter.return_value.scalar.return_value = latest_date
        return q

    db.query.side_effect = _query
    db.execute.return_value.fetchall.return_value = []
    return db


def test_endpoint_rejects_invalid_status_with_422():
    app = FastAPI()
    app.include_router(admin_dashboard_router, prefix="/api")
    db = _make_db_mock([], [])
    app.dependency_overrides[get_current_user] = _make_admin_user
    app.dependency_overrides[get_db] = lambda: db

    client = TestClient(app)
    res = client.get("/api/admin/dashboard/daily-reports?status=invalid")
    assert res.status_code == 422


def test_endpoint_accepts_valid_status_for_admin():
    app = FastAPI()
    app.include_router(admin_dashboard_router, prefix="/api")
    db = _make_db_mock([], [])
    app.dependency_overrides[get_current_user] = _make_admin_user
    app.dependency_overrides[get_db] = lambda: db

    client = TestClient(app)
    res = client.get("/api/admin/dashboard/daily-reports?status=sent&report_date=2026-09-15")
    assert res.status_code == 200
    body = res.json()
    assert body["report_date"] == "2026-09-15"
    assert body["items"] == []


def test_archived_report_treated_as_missing_not_draft():
    child = Child(
        child_id=uuid.uuid4(),
        class_id=CLASS_ID,
        full_name="Bé An",
        status=ChildStatus.ENROLLED,
    )
    archived_report = DailyReport(
        daily_report_id=uuid.uuid4(),
        child_id=child.child_id,
        report_date=date(2026, 9, 15),
        status=DailyReportStatus.ARCHIVED,
        summary_text="Báo cáo cũ đã lưu trữ",
        activities=[],
    )
    db = _make_db_mock([(child, "Mầm A")], [archived_report])

    resp = get_daily_reports_by_date(db, report_date=date(2026, 9, 15))
    assert resp.total_children == 1
    assert resp.draft_count == 0
    assert resp.sent_count == 0
    assert resp.missing_count == 1
    assert resp.items[0].status == "missing"
    assert resp.items[0].report_id is None


def test_status_counts_and_filtering():
    t = Teacher(
        teacher_id=uuid.uuid4(),
        school_id=SCHOOL_ID,
        class_id=CLASS_ID,
        full_name="Cô Mai",
        email="mai@kinderlog.vn",
        phone="0901111111",
        status=TeacherStatus.ACTIVE,
    )
    c_read = Child(child_id=uuid.uuid4(), class_id=CLASS_ID, full_name="An", status=ChildStatus.ENROLLED)
    c_sent = Child(child_id=uuid.uuid4(), class_id=CLASS_ID, full_name="Bình", status=ChildStatus.ENROLLED)
    c_draft = Child(child_id=uuid.uuid4(), class_id=CLASS_ID, full_name="Chi", status=ChildStatus.ENROLLED)
    c_missing = Child(child_id=uuid.uuid4(), class_id=CLASS_ID, full_name="Dũng", status=ChildStatus.ENROLLED)

    now = datetime(2026, 9, 15, 10, 0, tzinfo=UTC)
    r_read = DailyReport(
        daily_report_id=uuid.uuid4(),
        child_id=c_read.child_id,
        teacher=t,
        report_date=date(2026, 9, 15),
        status=DailyReportStatus.READ,
        sent_at=now,
        read_at=now,
        activities=[
            ActivityEntry(category=ActivityCategory.MEAL, title="Bữa trưa", description="Ăn hết", entry_order=0)
        ],
    )
    r_sent = DailyReport(
        daily_report_id=uuid.uuid4(),
        child_id=c_sent.child_id,
        teacher=t,
        report_date=date(2026, 9, 15),
        status=DailyReportStatus.SENT,
        sent_at=now,
        activities=[],
    )
    r_draft = DailyReport(
        daily_report_id=uuid.uuid4(),
        child_id=c_draft.child_id,
        teacher=t,
        report_date=date(2026, 9, 15),
        status=DailyReportStatus.DRAFT,
        activities=[],
    )

    child_rows = [(c_read, "Mầm A"), (c_sent, "Mầm A"), (c_draft, "Mầm A"), (c_missing, "Mầm A")]
    reports = [r_read, r_sent, r_draft]

    db_sent = _make_db_mock(child_rows, reports, teachers=[t])
    resp_sent = get_daily_reports_by_date(db_sent, report_date=date(2026, 9, 15), status="sent")
    assert resp_sent.total_children == 4
    assert resp_sent.sent_count == 2
    assert resp_sent.draft_count == 1
    assert resp_sent.missing_count == 1
    assert {it.child_name for it in resp_sent.items} == {"An", "Bình"}

    db_read = _make_db_mock(child_rows, reports, teachers=[t])
    resp_read = get_daily_reports_by_date(db_read, report_date=date(2026, 9, 15), status="read")
    assert [it.child_name for it in resp_read.items] == ["An"]

    db_draft = _make_db_mock(child_rows, reports, teachers=[t])
    resp_draft = get_daily_reports_by_date(db_draft, report_date=date(2026, 9, 15), status="draft")
    assert [it.child_name for it in resp_draft.items] == ["Chi"]

    db_missing = _make_db_mock(child_rows, reports, teachers=[t])
    resp_missing = get_daily_reports_by_date(db_missing, report_date=date(2026, 9, 15), status="missing")
    assert [it.child_name for it in resp_missing.items] == ["Dũng"]


def test_search_matches_full_name_and_nickname():
    c1 = Child(
        child_id=uuid.uuid4(),
        class_id=CLASS_ID,
        full_name="Nguyễn Minh Khang",
        nickname="Bắp",
        status=ChildStatus.ENROLLED,
    )
    c2 = Child(
        child_id=uuid.uuid4(),
        class_id=CLASS_ID,
        full_name="Trần Bảo Ngọc",
        nickname="Sóc",
        status=ChildStatus.ENROLLED,
    )
    child_rows = [(c1, "Mầm A"), (c2, "Mầm A")]

    db_name = _make_db_mock(child_rows, [])
    resp_name = get_daily_reports_by_date(db_name, report_date=date(2026, 9, 15), search="khang")
    assert [it.child_name for it in resp_name.items] == ["Nguyễn Minh Khang"]

    db_nick = _make_db_mock(child_rows, [])
    resp_nick = get_daily_reports_by_date(db_nick, report_date=date(2026, 9, 15), search="sóc")
    assert [it.child_name for it in resp_nick.items] == ["Trần Bảo Ngọc"]
