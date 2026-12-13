"""Tests for excluding absent children from classwide daily report drafts."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.teacher import router as teacher_router
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.attendance import AttendanceRecord, AttendanceStatus
from app.models.base import Base
from app.models.child import Child, ChildStatus
from app.models.report import (
    ActivityEntry,
    DailyReport,
    VoiceRecord,
    VoiceRecordScope,
    VoiceRecordStatus,
)
from app.models.user import Class_, School, Teacher, User, UserRole
from app.services.draft_report_service import create_classwide_drafts


@compiles(PG_UUID, "sqlite")
def _compile_pg_uuid_for_sqlite(_type, _compiler, **_kw):
    return "CHAR(32)"


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as session:
        yield session


def _setup_class_fixture(db, *, report_date: date):
    school = School(school_id=uuid.uuid4(), name="Trường Hoa Mai", code="HM-01")
    cls = Class_(
        class_id=uuid.uuid4(),
        school_id=school.school_id,
        name="Mầm A",
        grade_label="Mầm",
        capacity=25,
    )
    teacher = Teacher(
        teacher_id=uuid.uuid4(),
        school_id=school.school_id,
        class_id=cls.class_id,
        full_name="Cô Mai",
        email="mai@hoamai.edu.vn",
    )
    user = User(
        user_id=uuid.uuid4(),
        username="comai",
        password_hash="x",
        role=UserRole.TEACHER,
        teacher_id=teacher.teacher_id,
    )
    voice = VoiceRecord(
        voice_record_id=uuid.uuid4(),
        teacher_id=teacher.teacher_id,
        class_id=cls.class_id,
        scope=VoiceRecordScope.WHOLE_CLASS,
        audio_url="seed://voice.m4a",
        status=VoiceRecordStatus.COMPLETED,
        extraction_result={
            "class_wide_extraction": {
                "meals": "Cả lớp ăn hết suất cơm trưa.",
                "sleeping": "Ngủ trưa ngoan 120 phút.",
                "activities": "Vẽ tranh chủ đề mùa thu.",
            },
            "child_extractions": {},
        },
        recorded_at=report_date,
    )
    db.add_all([school, cls, teacher, user, voice])
    db.flush()
    return cls, teacher, user, voice


def test_create_classwide_drafts_skips_absent_and_excused_absent(db_session):
    today = date(2026, 12, 12)
    cls, teacher, _, voice = _setup_class_fixture(db_session, report_date=today)

    c_present = Child(child_id=uuid.uuid4(), class_id=cls.class_id, full_name="Bé Có Mặt", status=ChildStatus.ENROLLED)
    c_late = Child(child_id=uuid.uuid4(), class_id=cls.class_id, full_name="Bé Đi Trễ", status=ChildStatus.ENROLLED)
    c_absent = Child(child_id=uuid.uuid4(), class_id=cls.class_id, full_name="Bé Vắng KP", status=ChildStatus.ENROLLED)
    c_excused = Child(child_id=uuid.uuid4(), class_id=cls.class_id, full_name="Bé Vắng CP", status=ChildStatus.ENROLLED)
    c_withdrawn = Child(child_id=uuid.uuid4(), class_id=cls.class_id, full_name="Bé Nghỉ Học", status=ChildStatus.WITHDRAWN)
    c_unmarked = Child(child_id=uuid.uuid4(), class_id=cls.class_id, full_name="Bé Chưa Điểm Danh", status=ChildStatus.ENROLLED)
    db_session.add_all([c_present, c_late, c_absent, c_excused, c_withdrawn, c_unmarked])
    db_session.flush()

    db_session.add_all([
        AttendanceRecord(child_id=c_present.child_id, class_id=cls.class_id, date=today, status=AttendanceStatus.PRESENT),
        AttendanceRecord(child_id=c_late.child_id, class_id=cls.class_id, date=today, status=AttendanceStatus.LATE),
        AttendanceRecord(child_id=c_absent.child_id, class_id=cls.class_id, date=today, status=AttendanceStatus.ABSENT),
        AttendanceRecord(child_id=c_excused.child_id, class_id=cls.class_id, date=today, status=AttendanceStatus.EXCUSED_ABSENT),
    ])
    db_session.commit()

    res = create_classwide_drafts(
        db=db_session,
        class_id=cls.class_id,
        voice_record_id=voice.voice_record_id,
        teacher_id=teacher.teacher_id,
        class_wide_extraction={"meals": "Ăn hết suất", "activities": "Học vẽ"},
        report_date=today,
    )

    assert res["count"] == 3
    assert set(res["child_id_to_report_id"].keys()) == {
        str(c_present.child_id),
        str(c_late.child_id),
        str(c_unmarked.child_id),
    }
    assert res["skipped_absent_count"] == 2
    assert set(res["skipped_absent_child_ids"]) == {
        str(c_absent.child_id),
        str(c_excused.child_id),
    }

    saved_child_ids = set(db_session.scalars(select(DailyReport.child_id)).all())
    assert saved_child_ids == {c_present.child_id, c_late.child_id, c_unmarked.child_id}


def test_create_classwide_drafts_all_absent_returns_zero_without_error(db_session):
    today = date(2026, 12, 12)
    cls, teacher, _, voice = _setup_class_fixture(db_session, report_date=today)

    c1 = Child(child_id=uuid.uuid4(), class_id=cls.class_id, full_name="Bé 1", status=ChildStatus.ENROLLED)
    c2 = Child(child_id=uuid.uuid4(), class_id=cls.class_id, full_name="Bé 2", status=ChildStatus.ENROLLED)
    db_session.add_all([c1, c2])
    db_session.flush()

    db_session.add_all([
        AttendanceRecord(child_id=c1.child_id, class_id=cls.class_id, date=today, status=AttendanceStatus.ABSENT),
        AttendanceRecord(child_id=c2.child_id, class_id=cls.class_id, date=today, status=AttendanceStatus.EXCUSED_ABSENT),
    ])
    db_session.commit()

    res = create_classwide_drafts(
        db=db_session,
        class_id=cls.class_id,
        voice_record_id=voice.voice_record_id,
        teacher_id=teacher.teacher_id,
        class_wide_extraction={"meals": "Ăn hết suất"},
        report_date=today,
    )

    assert res["count"] == 0
    assert res["draft_report_ids"] == []
    assert res["child_id_to_report_id"] == {}
    assert res["skipped_absent_count"] == 2
    assert set(res["skipped_absent_child_ids"]) == {str(c1.child_id), str(c2.child_id)}
    assert db_session.scalars(select(DailyReport)).all() == []


def test_create_classwide_drafts_only_checks_target_report_date(db_session):
    today = date(2026, 12, 12)
    yesterday = today - timedelta(days=1)
    cls, teacher, _, voice = _setup_class_fixture(db_session, report_date=today)

    c1 = Child(child_id=uuid.uuid4(), class_id=cls.class_id, full_name="Bé 1", status=ChildStatus.ENROLLED)
    db_session.add(c1)
    db_session.flush()

    # Hom qua vang, hom nay di hoc -> van duoc tao bao cao hom nay
    db_session.add_all([
        AttendanceRecord(child_id=c1.child_id, class_id=cls.class_id, date=yesterday, status=AttendanceStatus.ABSENT),
        AttendanceRecord(child_id=c1.child_id, class_id=cls.class_id, date=today, status=AttendanceStatus.PRESENT),
    ])
    db_session.commit()

    res = create_classwide_drafts(
        db=db_session,
        class_id=cls.class_id,
        voice_record_id=voice.voice_record_id,
        teacher_id=teacher.teacher_id,
        class_wide_extraction={"meals": "Ăn ngoan"},
        report_date=today,
    )

    assert res["count"] == 1
    assert res["skipped_absent_count"] == 0


def test_classwide_drafts_keep_child_override_merged_with_classwide(db_session):
    """Duyệt cả lớp sau khi bé đã có phần riêng không được xoá mất phần riêng của bé."""
    today = date(2026, 12, 12)
    cls, teacher, _, voice = _setup_class_fixture(db_session, report_date=today)

    child = Child(
        child_id=uuid.uuid4(),
        class_id=cls.class_id,
        full_name="Vũ Ngọc Diệp",
        status=ChildStatus.ENROLLED,
    )
    db_session.add(child)
    db_session.flush()

    res = create_classwide_drafts(
        db=db_session,
        class_id=cls.class_id,
        voice_record_id=voice.voice_record_id,
        teacher_id=teacher.teacher_id,
        class_wide_extraction={"sleeping": "ngủ trưa say", "meals": "ăn cơm ngon"},
        child_overrides={
            str(child.child_id): {"sleeping": "ngủ không ngon", "health": "sốt nhẹ"}
        },
        report_date=today,
    )
    assert res["count"] == 1

    report = db_session.query(DailyReport).filter(
        DailyReport.child_id == child.child_id
    ).one()
    entries = {
        e.category.value: e.description
        for e in db_session.query(ActivityEntry).filter(
            ActivityEntry.daily_report_id == report.daily_report_id
        )
    }
    # Bé thắng khi mâu thuẫn, cộng dồn khi bổ sung
    assert entries["nap"] == "ngủ không ngon"
    assert entries["meal"] == "ăn cơm ngon"
    assert entries["health"] == "sốt nhẹ"


def test_approve_item_classwide_endpoint_excludes_absent(db_session, monkeypatch):
    today = date(2026, 12, 12)
    monkeypatch.setattr("app.services.draft_report_service.get_today", lambda: today)

    cls, teacher, user, voice = _setup_class_fixture(db_session, report_date=today)
    user.teacher = teacher

    c_present = Child(child_id=uuid.uuid4(), class_id=cls.class_id, full_name="Bé Có Mặt", status=ChildStatus.ENROLLED)
    c_absent = Child(child_id=uuid.uuid4(), class_id=cls.class_id, full_name="Bé Vắng", status=ChildStatus.ENROLLED)
    db_session.add_all([c_present, c_absent])
    db_session.flush()

    db_session.add_all([
        AttendanceRecord(child_id=c_present.child_id, class_id=cls.class_id, date=today, status=AttendanceStatus.PRESENT),
        AttendanceRecord(child_id=c_absent.child_id, class_id=cls.class_id, date=today, status=AttendanceStatus.EXCUSED_ABSENT),
    ])
    db_session.commit()

    app = FastAPI()
    app.include_router(teacher_router)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: user

    with TestClient(app) as client:
        resp = client.post(
            "/api/teacher/reports/approve-item",
            json={
                "voice_record_id": str(voice.voice_record_id),
                "teacher_id": str(teacher.teacher_id),
                "kind": "classwide",
                "class_id": str(cls.class_id),
            },
        )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["kind"] == "classwide"
    assert body["count"] == 1
    assert list(body["child_id_to_report_id"].keys()) == [str(c_present.child_id)]
    assert body["skipped_absent_count"] == 1
    assert body["skipped_absent_child_ids"] == [str(c_absent.child_id)]
