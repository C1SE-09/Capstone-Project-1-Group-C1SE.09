"""
tests/test_class_api.py
=======================
Tests cho API quản lý lớp học (school admin):
- GET /api/admin/classes -> 200, liệt kê kèm sĩ số.
- POST /api/admin/classes -> tạo lớp, chặn tên trống / tên trùng.
- PUT /api/admin/classes/{id} -> sửa, chặn tên trùng, chặn sĩ số < số bé hiện tại.
- DELETE /api/admin/classes/{id} -> CHẶN khi còn học sinh, cho xóa khi hết.
- POST /api/admin/classes/batch-delete -> xóa lớp trống, giữ lại lớp còn bé.
"""

import uuid
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.endpoints.admin import router as admin_router
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.child import Child
from app.models.schedule import Room
from app.models.user import Class_, School, Teacher, User, UserRole

app = FastAPI()
app.include_router(admin_router, prefix="/api")

CLASS_ID = uuid.uuid4()
SCHOOL_ID = uuid.uuid4()


def _make_class(name="Lớp Mầm 1"):
    return Class_(
        class_id=CLASS_ID,
        school_id=SCHOOL_ID,
        name=name,
        grade_label="Mầm",
        room_number="P.101",
        capacity=30,
        is_active=True,
    )


@pytest.fixture()
def mock_db():
    db = MagicMock()
    db.commit = MagicMock()
    db.refresh = MagicMock()
    return db


@pytest.fixture()
def admin_user():
    return User(
        user_id=uuid.uuid4(),
        username="admin",
        password_hash="x",
        role=UserRole.ADMIN,
    )


@pytest.fixture()
def admin_client(mock_db, admin_user):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_user] = lambda: admin_user
    yield TestClient(app)
    app.dependency_overrides.clear()


def _wire_list(mock_db, classes, counts=None):
    """Giả lập: query(Class_) -> danh sách lớp; query(Child) -> count sĩ số."""
    counts = counts or {}

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            q.filter.return_value.order_by.return_value.all.return_value = classes
            q.filter.return_value.first.side_effect = lambda: None
        elif model is Child:
            q.filter.return_value.count.return_value = counts.get("child", 0)
        elif model is School:
            q.first.return_value = School(school_id=SCHOOL_ID, name="Trường Mầm Non", code="MN01")
        elif model is Teacher:
            q.filter.return_value.update.return_value = 0
        return q

    mock_db.query.side_effect = _query


# ── GET /classes ──────────────────────────────────────────────────────────

def test_list_classes_ok(admin_client, mock_db):
    c = _make_class()
    _wire_list(mock_db, [c], {"child": 12})
    resp = admin_client.get("/api/admin/classes")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body) == 1
    assert body[0]["name"] == "Lớp Mầm 1"
    assert body[0]["student_count"] == 12


def test_list_classes_includes_both_teachers(admin_client, mock_db):
    c = _make_class("Lớp Mầm A")
    t1 = Teacher(
        teacher_id=uuid.uuid4(),
        school_id=SCHOOL_ID,
        class_id=c.class_id,
        full_name="Nguyễn Thị Mai",
        email="mai@gmail.com",
        phone="0901000001",
    )
    t2 = Teacher(
        teacher_id=uuid.uuid4(),
        school_id=SCHOOL_ID,
        class_id=None,
        full_name="Trần Ngọc An",
        email="an@gmail.com",
        phone="0901000002",
    )

    teacher_q = MagicMock()
    teacher_q.filter.return_value.all.side_effect = [[t1], [t2]]

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            q.filter.return_value.order_by.return_value.all.return_value = [c]
        elif model is Child:
            q.filter.return_value.count.return_value = 20
        elif model is Teacher:
            return teacher_q
        return q

    mock_db.query.side_effect = _query
    mock_db.execute.return_value.fetchall.return_value = [(t2.teacher_id, c.class_id)]

    resp = admin_client.get("/api/admin/classes")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body) == 1
    assert body[0]["teacher_count"] == 2
    assert body[0]["teacher_names"] == ["Nguyễn Thị Mai", "Trần Ngọc An"]
    assert [t["full_name"] for t in body[0]["teachers"]] == [
        "Nguyễn Thị Mai",
        "Trần Ngọc An",
    ]


# ── POST /classes ─────────────────────────────────────────────────────────

def test_create_class_ok(admin_client, mock_db):
    school = School(school_id=SCHOOL_ID, name="Trường Mầm Non", code="MN01")

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is School:
            q.first.return_value = school
        else:
            q.filter.return_value.first.return_value = None
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.post("/api/admin/classes", json={"name": "Lớp Chồi 1", "capacity": 25})
    assert resp.status_code == 201, resp.text
    assert mock_db.add.called
    assert mock_db.commit.called


def test_create_class_blank_name_rejected(admin_client, mock_db):
    resp = admin_client.post("/api/admin/classes", json={"name": "   "})
    assert resp.status_code == 400, resp.text


def test_create_class_duplicate_name_rejected(admin_client, mock_db):
    existing = _make_class("Lớp Mầm 1")
    school = School(school_id=SCHOOL_ID, name="Trường Mầm Non", code="MN01")

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is School:
            q.first.return_value = school
        elif model is Class_:
            q.filter.return_value.first.return_value = existing
        else:
            q.filter.return_value.first.return_value = None
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.post("/api/admin/classes", json={"name": "Lớp Mầm 1"})
    assert resp.status_code == 400, resp.text
    assert "đã tồn tại" in resp.json()["detail"]


def test_create_class_duplicate_room_rejected(admin_client, mock_db):
    """Nhập số phòng đã có ở lớp khác -> bị chặn."""
    existing = _make_class("Lớp Mầm 1")  # đang dùng phòng P.101
    school = School(school_id=SCHOOL_ID, name="Trường Mầm Non", code="MN01")
    calls = {"n": 0}

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is School:
            q.first.return_value = school
        elif model is Class_:
            # Lần 1: check trùng tên -> None. Lần 2: check trùng phòng -> existing.
            calls["n"] += 1
            q.filter.return_value.first.return_value = None if calls["n"] == 1 else existing
        else:
            q.filter.return_value.first.return_value = None
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.post(
        "/api/admin/classes", json={"name": "Lớp Chồi 1", "room_number": "P.101"}
    )
    assert resp.status_code == 400, resp.text
    assert "P.101" in resp.json()["detail"]
    assert "Lớp Mầm 1" in resp.json()["detail"]
    assert not mock_db.add.called


def test_create_class_same_room_ok_when_no_conflict(admin_client, mock_db):
    """Số phòng khác với các lớp đã có -> tạo được."""
    school = School(school_id=SCHOOL_ID, name="Trường Mầm Non", code="MN01")

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is School:
            q.first.return_value = school
        else:
            q.filter.return_value.first.return_value = None
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.post(
        "/api/admin/classes", json={"name": "Lớp Chồi 1", "room_number": "P.202"}
    )
    assert resp.status_code == 201, resp.text
    assert mock_db.add.called


# ── PUT /classes/{id} ─────────────────────────────────────────────────────

def test_update_class_ok(admin_client, mock_db):
    c = _make_class()
    calls = {"n": 0}

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            # Lần 1: lookup theo id -> trả về lớp; lần 2: check trùng tên -> None.
            calls["n"] += 1
            q.filter.return_value.first.return_value = c if calls["n"] == 1 else None
        elif model is Child:
            q.filter.return_value.count.return_value = 0
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.put(f"/api/admin/classes/{CLASS_ID}", json={"name": "Lớp Mầm 2"})
    assert resp.status_code == 200, resp.text
    assert c.name == "Lớp Mầm 2"


def test_update_class_duplicate_room_rejected(admin_client, mock_db):
    c = _make_class("Lớp Mầm 1")
    other_class = _make_class("Lớp Mầm 2")
    other_class.class_id = uuid.uuid4()
    other_class.room_number = "Room 102"
    calls = {"n": 0}

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            calls["n"] += 1
            # Lần 1: lookup c; lần 2: check duplicate room -> trả về other_class
            q.filter.return_value.first.return_value = c if calls["n"] == 1 else other_class
        elif model is Child:
            q.filter.return_value.count.return_value = 0
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.put(f"/api/admin/classes/{CLASS_ID}", json={"room_number": "Room 102"})
    assert resp.status_code == 400, resp.text
    assert "đã được sử dụng" in resp.json()["detail"]


def test_update_class_capacity_below_students_rejected(admin_client, mock_db):
    c = _make_class()

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            q.filter.return_value.first.return_value = c
        elif model is Child:
            q.filter.return_value.count.return_value = 20
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.put(f"/api/admin/classes/{CLASS_ID}", json={"capacity": 10})
    assert resp.status_code == 400, resp.text


def test_update_class_duplicate_room_overwrite_rejected(admin_client, mock_db):
    """Sửa lớp sang phòng đã có ở lớp khác -> bị chặn, không ghi đè."""
    c = _make_class("Lớp Mầm 1")  # đang dùng phòng P.101
    # Lớp KHÁC (class_id khác) cũng dùng phòng P.101.
    other = _make_class("Lớp Chồi 1")
    other.class_id = uuid.uuid4()
    calls = {"n": 0}

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            calls["n"] += 1
            # Lần 1: lookup lớp theo id -> c. Lần 2: check trùng phòng -> other.
            q.filter.return_value.first.return_value = c if calls["n"] == 1 else other
        elif model is Child:
            q.filter.return_value.count.return_value = 0
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.put(f"/api/admin/classes/{CLASS_ID}", json={"room_number": "P.101"})
    assert resp.status_code == 400, resp.text
    assert "P.101" in resp.json()["detail"]


def test_update_class_keep_own_room_ok(admin_client, mock_db):
    """Sửa lớp mà giữ nguyên phòng của chính nó -> không bị chặn trùng."""
    c = _make_class("Lớp Mầm 1")  # đang dùng phòng P.101
    calls = {"n": 0}

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            calls["n"] += 1
            # Lần 1: lookup lớp -> c. Lần 2: check trùng phòng -> chính nó (bị bỏ qua).
            q.filter.return_value.first.return_value = c
        elif model is Child:
            q.filter.return_value.count.return_value = 0
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.put(f"/api/admin/classes/{CLASS_ID}", json={"room_number": "P.101"})
    assert resp.status_code == 200, resp.text
    assert c.room_number == "P.101"


def test_update_class_can_clear_capacity(admin_client, mock_db):
    """Bỏ trống sĩ số tối đa (lớp không thuộc khối Mầm/Chồi/Lá) -> phải xóa được (set NULL)."""
    c = _make_class()
    c.grade_label = None

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            q.filter.return_value.first.return_value = c
        elif model is Child:
            q.filter.return_value.count.return_value = 20
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.put(f"/api/admin/classes/{CLASS_ID}", json={"capacity": None})
    assert resp.status_code == 200, resp.text
    assert c.capacity is None


def test_update_class_can_clear_grade_and_room(admin_client, mock_db):
    """Bỏ trống khối/phòng -> phải xóa được."""
    c = _make_class()

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            q.filter.return_value.first.return_value = c
        elif model is Child:
            q.filter.return_value.count.return_value = 0
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.put(
        f"/api/admin/classes/{CLASS_ID}",
        json={"grade_label": None, "room_number": None},
    )
    assert resp.status_code == 200, resp.text
    assert c.grade_label is None
    assert c.room_number is None


def test_update_class_omitting_capacity_keeps_old_value(admin_client, mock_db):
    """Không gửi field capacity -> giữ nguyên sĩ số cũ."""
    c = _make_class()

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            calls = getattr(_query, "calls", {"n": 0})
            _query.calls = calls
            calls["n"] += 1
            q.filter.return_value.first.return_value = c if calls["n"] == 1 else None
        elif model is Child:
            q.filter.return_value.count.return_value = 0
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.put(f"/api/admin/classes/{CLASS_ID}", json={"name": "Lớp Mầm 2"})
    assert resp.status_code == 200, resp.text
    assert c.capacity == 30


# ── DELETE /classes/{id} ──────────────────────────────────────────────────

def test_delete_class_blocked_when_has_students(admin_client, mock_db):
    """Quy tắc: còn học sinh thì KHÔNG cho xóa."""
    c = _make_class()

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            q.filter.return_value.first.return_value = c
        elif model is Child:
            q.filter.return_value.count.return_value = 5
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.delete(f"/api/admin/classes/{CLASS_ID}")
    assert resp.status_code == 400, resp.text
    assert "còn 5 học sinh" in resp.json()["detail"]
    assert c.is_active is True


def test_delete_class_ok_when_empty(admin_client, mock_db):
    c = _make_class()

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            q.filter.return_value.first.return_value = c
        elif model is Child:
            q.filter.return_value.count.return_value = 0
        elif model is Teacher:
            q.filter.return_value.update.return_value = 0
        return q

    mock_db.query.side_effect = _query
    mock_db.execute = MagicMock()
    resp = admin_client.delete(f"/api/admin/classes/{CLASS_ID}")
    assert resp.status_code == 200, resp.text
    assert c.is_active is False


# ── POST /classes/batch-delete ────────────────────────────────────────────

def test_batch_delete_keeps_classes_with_students(admin_client, mock_db):
    full = _make_class("Lớp Mầm 1")
    empty_id = uuid.uuid4()
    empty = Class_(
        class_id=empty_id, school_id=SCHOOL_ID, name="Lớp Chồi 1", is_active=True,
    )

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is Class_:
            calls = getattr(_query, "calls", {"n": 0})
            _query.calls = calls
            calls["n"] += 1
            q.filter.return_value.first.return_value = full if calls["n"] == 1 else empty
        elif model is Child:
            # lớp đầu còn 3 bé, lớp sau hết
            q.filter.return_value.count.side_effect = None
            q.filter.return_value.count.return_value = 0
            counts = getattr(_query, "counts", {"n": 0})
            _query.counts = counts
            counts["n"] += 1
            q.filter.return_value.count.return_value = 3 if counts["n"] == 1 else 0
        elif model is Teacher:
            q.filter.return_value.update.return_value = 0
        elif model is Room:
            q.filter.return_value.update.return_value = 0
        return q

    mock_db.query.side_effect = _query
    mock_db.execute = MagicMock()
    resp = admin_client.post(
        "/api/admin/classes/batch-delete",
        json={"ids": [str(CLASS_ID), str(empty_id)]},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["deleted_count"] == 1
    assert len(body["blocked"]) == 1
    assert full.is_active is True
    assert empty.is_active is False


# ── Định mức sĩ số theo khối (min + 0..3) & tối đa 2 cô/lớp ──────────────

@pytest.mark.parametrize(
    ("grade", "expected_default"),
    [("Mầm", 28), ("Chồi", 33), ("Lá", 38)],
)
def test_create_class_auto_fills_grade_capacity_default(admin_client, mock_db, grade, expected_default):
    school = School(school_id=SCHOOL_ID, name="Trường Mầm Non", code="MN01")

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is School:
            q.first.return_value = school
        else:
            q.filter.return_value.first.return_value = None
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.post(
        "/api/admin/classes",
        json={"name": f"Lớp {grade} Mới", "grade_label": grade},
    )
    assert resp.status_code == 201, resp.text
    created_cls = mock_db.add.call_args[0][0]
    assert created_cls.capacity == expected_default


@pytest.mark.parametrize(
    ("grade", "bad_cap"),
    [("Mầm", 24), ("Mầm", 29), ("Chồi", 29), ("Chồi", 34), ("Lá", 34), ("Lá", 39)],
)
def test_create_class_out_of_grade_range_rejected(admin_client, mock_db, grade, bad_cap):
    school = School(school_id=SCHOOL_ID, name="Trường Mầm Non", code="MN01")

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is School:
            q.first.return_value = school
        else:
            q.filter.return_value.first.return_value = None
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.post(
        "/api/admin/classes",
        json={"name": f"Lớp {grade} Lỗi", "grade_label": grade, "capacity": bad_cap},
    )
    assert resp.status_code == 400, resp.text
    assert not mock_db.add.called


@pytest.mark.parametrize(
    ("grade", "valid_cap"),
    [("Mầm", 25), ("Mầm", 28), ("Chồi", 30), ("Chồi", 33), ("Lá", 35), ("Lá", 38)],
)
def test_create_class_valid_grade_range_accepted(admin_client, mock_db, grade, valid_cap):
    school = School(school_id=SCHOOL_ID, name="Trường Mầm Non", code="MN01")

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is School:
            q.first.return_value = school
        else:
            q.filter.return_value.first.return_value = None
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.post(
        "/api/admin/classes",
        json={"name": f"Lớp {grade} OK", "grade_label": grade, "capacity": valid_cap},
    )
    assert resp.status_code == 201, resp.text


def test_create_teacher_blocked_when_class_already_has_two_teachers(admin_client, mock_db):
    school = School(school_id=SCHOOL_ID, name="Trường Mầm Non", code="MN01")
    classroom = _make_class("Lớp Mầm A")
    t1 = Teacher(teacher_id=uuid.uuid4(), school_id=SCHOOL_ID, class_id=CLASS_ID, full_name="Cô 1", email="c1@gmail.com")
    t2 = Teacher(teacher_id=uuid.uuid4(), school_id=SCHOOL_ID, class_id=CLASS_ID, full_name="Cô 2", email="c2@gmail.com")

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is School:
            q.first.return_value = school
        elif model is Class_:
            q.filter.return_value.first.return_value = classroom
        elif model is Teacher:
            q.filter.return_value.first.return_value = None
            q.filter.return_value.all.return_value = [t1, t2]
        else:
            q.filter.return_value.first.return_value = None
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.post(
        "/api/admin/teachers",
        json={
            "full_name": "Nguyễn Thị Ba",
            "email": "co3@gmail.com",
            "phone": "0901234567",
            "class_ids": [str(CLASS_ID)],
        },
    )
    assert resp.status_code == 400, resp.text
    assert "đủ 2 giáo viên" in resp.json()["detail"]
    assert not mock_db.add.called


def test_create_teacher_allowed_when_class_has_one_teacher(admin_client, mock_db):
    school = School(school_id=SCHOOL_ID, name="Trường Mầm Non", code="MN01")
    classroom = _make_class("Lớp Mầm A")
    t1 = Teacher(teacher_id=uuid.uuid4(), school_id=SCHOOL_ID, class_id=CLASS_ID, full_name="Cô 1", email="c1@gmail.com")

    def _query(model, *args, **kwargs):
        q = MagicMock()
        if model is School:
            q.first.return_value = school
        elif model is Class_:
            q.filter.return_value.first.return_value = classroom
        elif model is Teacher:
            q.filter.return_value.first.return_value = None
            q.filter.return_value.all.return_value = [t1]
        else:
            q.filter.return_value.first.return_value = None
        return q

    mock_db.query.side_effect = _query
    resp = admin_client.post(
        "/api/admin/teachers",
        json={
            "full_name": "Nguyễn Thị Hai",
            "email": "co2@gmail.com",
            "phone": "0901234568",
            "class_ids": [str(CLASS_ID)],
        },
    )
    assert resp.status_code == 201, resp.text
    assert mock_db.add.called
