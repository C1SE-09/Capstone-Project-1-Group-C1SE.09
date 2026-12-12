"""
tests/test_parent_api.py
========================
Tests cho API phụ huynh self-service:
- GET /api/parent/{id} trả về trường relationship
- PUT /api/parent/{id} cập nhật số điện thoại (auth-scoped)
"""

import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
from app.api.dashboard import router as dashboard_router
from app.api.parent import router as parent_router
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.child import Child, Parent
from app.models.user import Class_, Teacher, User, UserRole
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.error_handlers import register_error_handlers

app = FastAPI()
register_error_handlers(app)
app.include_router(dashboard_router)
app.include_router(parent_router)

PARENT_A = uuid.uuid4()
PARENT_B = uuid.uuid4()


def _make_parent(parent_id: uuid.UUID, phone: str = "0912000001") -> Parent:
    parent = Parent(
        parent_id=parent_id,
        full_name="Trần Văn Tuấn",
        phone=phone,
        email="parent.tuan@gmail.com",
    )
    # Gán instance attr để test chạy được trước khi model có cột relationship
    parent.relationship_ = "Bố"
    return parent


def _make_child(parent_id: uuid.UUID) -> Child:
    child = Child(
        child_id=uuid.uuid4(),
        parent_id=parent_id,
        class_id=uuid.uuid4(),
        full_name="Trần Gia Bảo",
        nickname="Bảo",
        gender="male",
    )
    child.medical_allergies = "Đậu phộng"
    return child


def _make_class(class_id: uuid.UUID) -> Class_:
    class_ = Class_(class_id=class_id, name="Mầm A")
    class_.room_number = "Phòng 1"
    return class_


def _make_teacher(class_id: uuid.UUID) -> Teacher:
    teacher = Teacher(
        teacher_id=uuid.uuid4(),
        class_id=class_id,
        full_name="Cô Nguyễn Thị Mai",
        email="co.mai@kinderlog.vn",
    )
    teacher.phone = "0987654321"
    return teacher


@pytest.fixture()
def parent_user():
    return User(
        user_id=uuid.uuid4(),
        username="parent.tuan",
        password_hash="x",
        role=UserRole.PARENT,
        parent_id=PARENT_A,
    )


@pytest.fixture()
def admin_user():
    return User(
        user_id=uuid.uuid4(),
        username="admin",
        password_hash="x",
        role=UserRole.ADMIN,
    )


@pytest.fixture()
def mock_db():
    db = MagicMock()
    db.commit = MagicMock()
    return db


@pytest.fixture()
def client(mock_db, parent_user):
    app.dependency_overrides[get_db] = lambda: mock_db
    app.dependency_overrides[get_current_user] = lambda: parent_user
    yield TestClient(app)
    app.dependency_overrides.clear()


class TestGetParent:
    """GET /api/parent/{id}"""

    def test_get_parent_returns_relationship(self, client, mock_db):
        parent = _make_parent(PARENT_A)
        mock_db.query.return_value.filter.return_value.first.return_value = parent
        resp = client.get(f"/api/parent/{PARENT_A}")
        assert resp.status_code == 200, resp.text
        assert resp.json().get("relationship") == "Bố"

    def test_get_parent_returns_created_at(self, client, mock_db):
        """Màn Tài khoản tính 'N ngày cùng con' từ mốc này."""
        parent = _make_parent(PARENT_A)
        parent.created_at = datetime(2026, 6, 8, 9, 30, tzinfo=timezone.utc)
        mock_db.query.return_value.filter.return_value.first.return_value = parent
        resp = client.get(f"/api/parent/{PARENT_A}")
        assert resp.status_code == 200, resp.text
        assert str(resp.json().get("created_at", "")).startswith("2026-06-08")


class TestGetParentPrimaryChild:
    """GET /api/parent/{id}/child — bổ sung liên hệ GVCN + phòng cho màn parent."""

    def _wire(self, mock_db, parent, child, class_, teachers):
        teacher_list = teachers if isinstance(teachers, list) else [teachers]
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            parent,
            class_,
        ]
        mock_db.query.return_value.filter.return_value.order_by.return_value.all.return_value = [child]
        mock_db.query.return_value.filter.return_value.all.return_value = teacher_list
        mock_db.execute.return_value.fetchall.return_value = []

    def test_child_payload_includes_teacher_contact_and_room(self, client, mock_db):
        parent = _make_parent(PARENT_A)
        child = _make_child(PARENT_A)
        class_ = _make_class(child.class_id)
        teacher = _make_teacher(class_.class_id)
        self._wire(mock_db, parent, child, class_, [teacher])

        resp = client.get(f"/api/parent/{PARENT_A}/child")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["teacher_id"] == str(teacher.teacher_id)
        assert body["teacher_phone"] == "0987654321"
        assert body["room_number"] == "Phòng 1"
        # Giữ nguyên phần frontend đang dùng
        assert body["class_name"] == "Mầm A"
        assert body["teacher_name"] == "Cô Nguyễn Thị Mai"
        assert body["teacher_names"] == ["Cô Nguyễn Thị Mai"]
        assert len(body["teachers"]) == 1
        assert "children" in body
        assert len(body["children"]) == 1
        assert body["children"][0]["child"]["child_id"] == str(child.child_id)

    def test_child_payload_includes_both_class_teachers(self, client, mock_db):
        parent = _make_parent(PARENT_A)
        child = _make_child(PARENT_A)
        class_ = _make_class(child.class_id)
        t1 = _make_teacher(class_.class_id)
        t1.full_name = "Cô Nguyễn Thị Mai"
        t2 = Teacher(
            teacher_id=uuid.uuid4(),
            class_id=None,
            full_name="Cô Trần Ngọc An",
            email="co.an@kinderlog.vn",
            phone="0987000111",
        )

        teacher_q = MagicMock()
        teacher_q.filter.return_value.all.side_effect = [[t1], [t2]]

        def _query(model, *args, **kwargs):
            q = MagicMock()
            if model is Parent:
                q.filter.return_value.first.return_value = parent
            elif model is Child:
                q.filter.return_value.order_by.return_value.all.return_value = [child]
            elif model is Class_:
                q.filter.return_value.first.return_value = class_
            elif model is Teacher:
                return teacher_q
            return q

        mock_db.query.side_effect = _query
        mock_db.execute.return_value.fetchall.return_value = [(t2.teacher_id,)]

        resp = client.get(f"/api/parent/{PARENT_A}/child")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["teacher_name"] == "Cô Nguyễn Thị Mai, Cô Trần Ngọc An"
        assert body["teacher_names"] == ["Cô Nguyễn Thị Mai", "Cô Trần Ngọc An"]
        assert [t["full_name"] for t in body["teachers"]] == [
            "Cô Nguyễn Thị Mai",
            "Cô Trần Ngọc An",
        ]
        assert body["teachers"][1]["phone"] == "0987000111"
        assert body["children"][0]["teacher_names"] == [
            "Cô Nguyễn Thị Mai",
            "Cô Trần Ngọc An",
        ]

    def test_child_payload_multiple_children_uses_cached_class(self, client, mock_db):
        parent = _make_parent(PARENT_A)
        child1 = _make_child(PARENT_A)
        child2 = _make_child(PARENT_A)
        child2.full_name = "Lê Ngọc Ánh"
        child2.class_id = child1.class_id  # Cùng lớp
        class_ = _make_class(child1.class_id)
        teacher = _make_teacher(class_.class_id)

        mock_db.query.return_value.filter.return_value.first.side_effect = [
            parent,
            class_,
        ]
        mock_db.query.return_value.filter.return_value.order_by.return_value.all.return_value = [
            child1,
            child2,
        ]
        mock_db.query.return_value.filter.return_value.all.return_value = [teacher]
        mock_db.execute.return_value.fetchall.return_value = []

        resp = client.get(f"/api/parent/{PARENT_A}/child")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert len(body["children"]) == 2
        names = [c["child"]["full_name"] for c in body["children"]]
        assert "Trần Gia Bảo" in names
        assert "Lê Ngọc Ánh" in names


class TestUpdateParentPhone:
    """PUT /api/parent/{id}"""

    def test_update_own_phone_success(self, client, mock_db):
        parent = _make_parent(PARENT_A)
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            parent,  # lookup theo id
            None,  # kiểm tra SĐT trùng
        ]
        resp = client.put(f"/api/parent/{PARENT_A}", json={"phone": "0987654321"})
        assert resp.status_code == 200, resp.text
        assert parent.phone == "0987654321"
        assert mock_db.commit.called

    def test_update_own_profile_with_email_and_relationship_success(self, client, mock_db):
        parent = _make_parent(PARENT_A)
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            parent,  # lookup theo id
            None,  # kiểm tra SĐT trùng
            None,  # kiểm tra email trùng
        ]
        resp = client.put(
            f"/api/parent/{PARENT_A}",
            json={
                "phone": "0987654321",
                "email": "tuan.new@gmail.com",
                "relationship": "Mẹ",
            },
        )
        assert resp.status_code == 200, resp.text
        assert parent.phone == "0987654321"
        assert parent.email == "tuan.new@gmail.com"
        assert parent.relationship == "Mẹ"
        assert mock_db.commit.called

    def test_update_other_parent_forbidden(self, client):
        resp = client.put(f"/api/parent/{PARENT_B}", json={"phone": "0987654321"})
        assert resp.status_code == 403

    def test_update_invalid_phone_rejected(self, client):
        resp = client.put(f"/api/parent/{PARENT_A}", json={"phone": "12345"})
        assert resp.status_code == 422
        data = resp.json()
        assert "Số điện thoại" in data["detail"]

    def test_update_duplicate_phone_conflict(self, client, mock_db):
        parent = _make_parent(PARENT_A)
        other = _make_parent(PARENT_B, phone="0987654321")
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            parent,  # lookup theo id
            other,  # SĐT đã tồn tại ở parent khác
        ]
        resp = client.put(f"/api/parent/{PARENT_A}", json={"phone": "0987654321"})
        assert resp.status_code == 409
        assert not mock_db.commit.called

    def test_update_missing_parent_404(self, client, mock_db):
        mock_db.query.return_value.filter.return_value.first.side_effect = [None]
        resp = client.put(f"/api/parent/{PARENT_A}", json={"phone": "0987654321"})
        assert resp.status_code == 404

    def test_admin_can_update_any_parent(self, client, mock_db, admin_user):
        app.dependency_overrides[get_current_user] = lambda: admin_user
        parent = _make_parent(PARENT_B, phone="0912000002")
        mock_db.query.return_value.filter.return_value.first.side_effect = [
            parent,
            None,
        ]
        resp = client.put(f"/api/parent/{PARENT_B}", json={"phone": "0987654321"})
        assert resp.status_code == 200, resp.text
        assert parent.phone == "0987654321"

    def test_update_requires_auth(self, mock_db):
        app.dependency_overrides[get_db] = lambda: mock_db
        # Không override get_current_user → phải 401
        test_client = TestClient(app)
        resp = test_client.put(f"/api/parent/{PARENT_A}", json={"phone": "0987654321"})
        assert resp.status_code == 401
        app.dependency_overrides.clear()

    def test_update_child_info_success(self, client, mock_db):
        child = _make_child(PARENT_A)
        mock_db.query.return_value.filter.return_value.first.return_value = child
        payload = {
            "full_name": "Trần Minh Quân",
            "nickname": "Quân Quân",
            "gender": "male",
            "date_of_birth": "2022-05-10",
            "medical_allergies": "Không có",
        }
        resp = client.put(f"/api/parent/{PARENT_A}/child/{child.child_id}", json=payload)
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["child"]["full_name"] == "Trần Minh Quân"
        assert data["child"]["nickname"] == "Quân Quân"
        assert child.full_name == "Trần Minh Quân"
        assert child.nickname == "Quân Quân"
        assert mock_db.commit.called

    def test_update_child_info_wrong_parent_forbidden(self, client, mock_db):
        child = _make_child(PARENT_B)  # Child belongs to Parent B
        mock_db.query.return_value.filter.return_value.first.return_value = child
        payload = {"full_name": "Hack Name"}
        resp = client.put(f"/api/parent/{PARENT_A}/child/{child.child_id}", json=payload)
        assert resp.status_code == 403

    def test_update_child_info_not_found(self, client, mock_db):
        mock_db.query.return_value.filter.return_value.first.return_value = None
        resp = client.put(f"/api/parent/{PARENT_A}/child/{uuid.uuid4()}", json={"full_name": "Test"})
        assert resp.status_code == 404

    def test_update_child_info_out_of_age_range_rejected(self, client, mock_db):
        child = _make_child(PARENT_A)
        mock_db.query.return_value.filter.return_value.first.return_value = child

        too_young = client.put(
            f"/api/parent/{PARENT_A}/child/{child.child_id}",
            json={"date_of_birth": "2026-01-01"},
        )
        assert too_young.status_code == 400
        assert "2 đến 6 tuổi" in too_young.json()["detail"]

        too_old = client.put(
            f"/api/parent/{PARENT_A}/child/{child.child_id}",
            json={"date_of_birth": "2018-01-01"},
        )
        assert too_old.status_code == 400
        assert "2 đến 6 tuổi" in too_old.json()["detail"]
