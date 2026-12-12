"""
tests/test_class_teachers_display.py
====================================
Kiểm tra toàn bộ API dashboard & admin dashboard trả đầy đủ cả 2 giáo viên phụ trách lớp
(hợp Teacher.class_id + bảng M2M teacher_class, bỏ qua giáo viên inactive).
"""

import uuid
from datetime import date
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.class_data import router as class_data_router
from app.api.dashboard import router as dashboard_router
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.child import Child, ChildStatus
from app.models.report import DailyReport
from app.models.user import Class_, Teacher, TeacherStatus, User, UserRole
from app.services.admin_dashboard_service import (
    get_classes_progress,
    get_daily_reports_by_date,
)

SCHOOL_ID = uuid.uuid4()
CLASS_ID = uuid.uuid4()


def _make_teachers():
    t1 = Teacher(
        teacher_id=uuid.uuid4(),
        school_id=SCHOOL_ID,
        class_id=CLASS_ID,
        full_name="Nguyễn Thị Mai",
        email="mai@kinderlog.vn",
        phone="0901111111",
        status=TeacherStatus.ACTIVE,
    )
    t2 = Teacher(
        teacher_id=uuid.uuid4(),
        school_id=SCHOOL_ID,
        class_id=None,
        full_name="Trần Ngọc An",
        email="an@kinderlog.vn",
        phone="0902222222",
        status=TeacherStatus.ACTIVE,
    )
    t_inactive = Teacher(
        teacher_id=uuid.uuid4(),
        school_id=SCHOOL_ID,
        class_id=CLASS_ID,
        full_name="Cô Đã Nghỉ",
        email="old@kinderlog.vn",
        phone="0903333333",
        status=TeacherStatus.INACTIVE,
    )
    return t1, t2, t_inactive


def test_admin_dashboard_classes_progress_returns_both_active_teachers():
    c = Class_(
        class_id=CLASS_ID,
        school_id=SCHOOL_ID,
        name="Mầm A",
        grade_label="Mầm",
        is_active=True,
    )
    t1, t2, t_inactive = _make_teachers()

    db = MagicMock()
    teacher_q = MagicMock()
    teacher_q.filter.return_value.all.side_effect = [[t1, t_inactive], [t2]]

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            q.order_by.return_value.all.return_value = [c]
        elif model is Teacher:
            return teacher_q
        elif getattr(model, "key", None) == "child_id":
            q.filter.return_value.all.return_value = []
        elif model is DailyReport:
            q.filter.return_value.all.return_value = []
        return q

    db.query.side_effect = _query
    db.execute.return_value.fetchall.return_value = [(t2.teacher_id, CLASS_ID)]

    stats = get_classes_progress(db, target_date=date(2026, 9, 15))
    assert len(stats) == 1
    assert stats[0].teacher_names == ["Nguyễn Thị Mai", "Trần Ngọc An"]
    assert stats[0].teacher_name == "Nguyễn Thị Mai, Trần Ngọc An"


def test_admin_dashboard_daily_reports_returns_both_class_teachers():
    t1, t2, _ = _make_teachers()
    child = Child(
        child_id=uuid.uuid4(),
        class_id=CLASS_ID,
        full_name="Bé An",
        status=ChildStatus.ENROLLED,
    )
    db = MagicMock()
    teacher_q = MagicMock()
    teacher_q.filter.return_value.all.side_effect = [[t1], [t2]]

    def _query(*entities, **kwargs):
        q = MagicMock()
        if len(entities) == 2:
            q.outerjoin.return_value.filter.return_value.order_by.return_value.all.return_value = [
                (child, "Mầm A")
            ]
        elif entities[0] is DailyReport:
            q.options.return_value.filter.return_value.all.return_value = []
        elif entities[0] is Teacher:
            return teacher_q
        else:
            q.scalar.return_value = date(2026, 9, 15)
            q.join.return_value.filter.return_value.scalar.return_value = date(2026, 9, 15)
        return q

    db.query.side_effect = _query
    db.execute.return_value.fetchall.return_value = [(t2.teacher_id, CLASS_ID)]

    resp = get_daily_reports_by_date(db, report_date=date(2026, 9, 15))
    assert len(resp.items) == 1
    item = resp.items[0]
    assert item.class_teacher_names == ["Nguyễn Thị Mai", "Trần Ngọc An"]
    assert item.teacher_name == "Nguyễn Thị Mai, Trần Ngọc An"


def test_class_dashboard_and_teacher_classes_and_class_teachers_return_both_teachers():
    c = Class_(
        class_id=CLASS_ID,
        school_id=SCHOOL_ID,
        name="Mầm A",
        grade_label="Mầm",
        is_active=True,
    )
    t1, t2, _ = _make_teachers()
    admin_user = User(
        user_id=uuid.uuid4(),
        username="admin",
        password_hash="x",
        role=UserRole.ADMIN,
    )
    db = MagicMock()
    teacher_q_dash = MagicMock()
    teacher_q_dash.filter.return_value.all.side_effect = [[t1], [t2]]

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            q.filter.return_value.first.return_value = c
        elif model is Child:
            q.filter.return_value.order_by.return_value.all.return_value = []
            q.filter.return_value.all.return_value = []
        elif model is DailyReport:
            q.filter.return_value.all.return_value = []
        elif model is Teacher:
            return teacher_q_dash
        return q

    db.query.side_effect = _query

    app = FastAPI()
    app.include_router(dashboard_router)
    app.include_router(class_data_router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: admin_user

    with TestClient(app) as client:
        # 1. GET /api/class/{class_id}/dashboard
        db.execute.return_value.fetchall.return_value = [(t2.teacher_id,)]
        dash_resp = client.get(f"/api/class/{CLASS_ID}/dashboard")
        assert dash_resp.status_code == 200, dash_resp.text
        dash = dash_resp.json()
        assert dash["teacher_names"] == ["Nguyễn Thị Mai", "Trần Ngọc An"]
        assert dash["teacher_name"] == "Nguyễn Thị Mai, Trần Ngọc An"
        assert [t["full_name"] for t in dash["teachers"]] == [
            "Nguyễn Thị Mai",
            "Trần Ngọc An",
        ]

        # 2. GET /api/class/{class_id}/teachers
        teacher_q_list = MagicMock()
        teacher_q_list.filter.return_value.all.side_effect = [[t1], [t2]]

        def _query_teachers(model, *args, **kwargs):
            q = MagicMock()
            if model is Class_:
                q.filter.return_value.first.return_value = c
            elif model is Teacher:
                return teacher_q_list
            return q

        db.query.side_effect = _query_teachers
        db.execute.return_value.fetchall.return_value = [(t2.teacher_id,)]
        teachers_resp = client.get(f"/api/class/{CLASS_ID}/teachers")
        assert teachers_resp.status_code == 200, teachers_resp.text
        assert [t["full_name"] for t in teachers_resp.json()["teachers"]] == [
            "Nguyễn Thị Mai",
            "Trần Ngọc An",
        ]

        # 3. GET /api/teacher/{teacher_id}/classes (cho giáo viên thứ 2 qua teacher_class)
        teacher_q_classes = MagicMock()
        teacher_q_classes.filter.return_value.first.return_value = t2
        teacher_q_classes.filter.return_value.all.side_effect = [[t1], [t2]]

        def _query_teacher_classes(model, *args, **kwargs):
            q = MagicMock()
            if model is Teacher:
                return teacher_q_classes
            elif model is Class_:
                q.filter.return_value.first.return_value = c
            elif model is Child:
                q.filter.return_value.all.return_value = []
            elif model is DailyReport:
                q.filter.return_value.all.return_value = []
            return q

        db.query.side_effect = _query_teacher_classes
        db.execute.return_value.fetchall.side_effect = [
            [(CLASS_ID,)],
            [(t2.teacher_id,)],
        ]
        tc_resp = client.get(f"/api/teacher/{t2.teacher_id}/classes")
        assert tc_resp.status_code == 200, tc_resp.text
        classes_body = tc_resp.json()["classes"]
        assert len(classes_body) == 1
        assert classes_body[0]["teacher_names"] == ["Nguyễn Thị Mai", "Trần Ngọc An"]
        assert classes_body[0]["teacher_name"] == "Nguyễn Thị Mai, Trần Ngọc An"
