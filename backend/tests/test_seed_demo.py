"""
tests/test_seed_demo.py
=======================
Kiem tra toan ven du lieu chuan trong ``scripts/seed_demo.py``:
- Giu nguyen day du UUID & du lieu goc tu ``backend/seed.sql`` va ``seed_demo.py``
- Du 1 truong, 10 lop, 10 giao vien (1/lop), 235 phu huynh (5 PH co 2 con = 10 be ~4.17%), 240 hoc sinh
- Moi lop co tu 20..25 be
- Du lieu xuyen suot tu 2026-09-01 den today
- Khong trung PK / UniqueConstraint / phong hoc chuc nang
- Dung chuan FK, attendance sync voi don nghi da duyet, va phan loai WHO BMI
- Lop Mam A san sang kich ban demo live ngay hom nay
- ``apply_seed`` hoat dong dung cho ca ``reset=True`` va ``reset=False`` (idempotent, khong ghi de du lieu cu)
- CLI ``--dry-run`` chay thanh cong
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import create_engine, func, select
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

from app.config import get_today
from app.models.attendance import AttendanceRecord, AttendanceStatus
from app.models.base import Base
from app.models.child import Child, Parent, ParentChild
from app.models.health_examination import HealthCategory
from app.models.leave_request import LeaveStatus, LeaveType
from app.models.report import DailyReport
from app.models.schedule import ClassSchedule
from app.models.user import Class_, School, Teacher
from app.services.who_growth import classify_bmi_who
from scripts.seed_demo import (
    ADMIN_USER_ID,
    CLASS_CHOI_A,
    CLASS_CHOI_B,
    CLASS_CHOI_C,
    CLASS_CHOI_D,
    CLASS_LA_A,
    CLASS_LA_B,
    CLASS_LA_C,
    CLASS_MAM_A,
    CLASS_MAM_B,
    CLASS_MAM_C,
    SCHOOL_ID,
    TEACHER_HA,
    TEACHER_HUONG,
    TEACHER_LAN,
    TEACHER_LINH,
    TEACHER_MAI,
    TEACHER_NGOC,
    TEACHER_PHUONG,
    TEACHER_THAO,
    TEACHER_TRANG,
    TEACHER_VY,
    UNEXAMINED_CHILD_INDICES,
    VN_TZ,
    _slug_tokens,
    apply_seed,
    build_dataset,
    get_default_end_date,
    main,
    validate_dataset,
)


@compiles(PG_UUID, "sqlite")
def _compile_pg_uuid_for_sqlite(_type, _compiler, **_kw):
    return "CHAR(32)"

FIXED_START = date(2026, 9, 1)
FIXED_END = date(2026, 12, 10)  # Ngay hom kia (2026-12-12 - 2 ngay)
FIXED_NOW = datetime(2026, 12, 10, 10, 0, 0, tzinfo=timezone.utc)


def test_counts_and_structure():
    ds = build_dataset(start_date=FIXED_START, today=FIXED_END, now=FIXED_NOW)
    validate_dataset(ds, today=FIXED_END)

    assert len(ds.schools) == 1
    assert len(ds.classes) == 10
    assert len(ds.teachers) == 20
    assert len(ds.parents) == 307
    assert len(ds.users) == 328  # 1 admin + 20 teachers + 307 parents
    assert len(ds.children) == 312
    assert len(ds.parent_children) == 312
    assert len(ds.time_slots) == 12
    assert len(ds.subjects) == 9
    assert len(ds.rooms) == 20
    assert len(ds.class_schedules) == 600

    # Du lieu xuyen suot tu 01/09 den 10/12 (4 thang: 9, 10, 11, 12)
    att_dates = {a.date for a in ds.attendance_records}
    rep_dates = {r.report_date for r in ds.daily_reports}
    assert min(att_dates) == FIXED_START
    assert max(att_dates) == FIXED_END
    assert min(rep_dates) == FIXED_START
    assert max(rep_dates) == FIXED_END
    assert {d.month for d in att_dates} == {9, 10, 11, 12}
    assert {d.month for d in rep_dates} == {9, 10, 11, 12}
    # Quoc khanh 02/09 khong co diem danh
    assert date(2026, 9, 2) not in att_dates

    assert len(ds.voice_recording_sessions) >= 700
    assert len(ds.voice_records) >= 800
    assert len(ds.class_broadcast_reports) >= 700
    assert len(ds.daily_reports) >= 14500
    assert len(ds.activity_entries) >= 48000
    assert len(ds.report_responses) >= 200
    assert len(ds.attendance_records) >= 16000
    assert len(ds.leave_requests) >= 200
    assert len(ds.health_examinations) >= 700
    assert len(ds.health_incidents) >= 35
    assert len(ds.bug_reports) == 25
    assert len(ds.bug_report_attachments) == 5
    assert len(ds.bug_report_histories) >= 50


def test_class_distribution_and_siblings():
    ds = build_dataset(start_date=FIXED_START, today=FIXED_END, now=FIXED_NOW)

    per_class: dict[uuid.UUID, int] = {}
    for c in ds.children:
        assert c.class_id is not None
        per_class[c.class_id] = per_class.get(c.class_id, 0) + 1

    assert len(per_class) == 10
    expected_bounds = {"Mầm": (25, 28), "Chồi": (30, 33), "Lá": (35, 38)}
    for cls in ds.classes:
        cnt = per_class[cls.class_id]
        min_sz, max_sz = expected_bounds[cls.grade_label]
        assert min_sz <= cnt <= max_sz, f"Class {cls.name} ({cls.grade_label}) has {cnt} children (expected {min_sz}..{max_sz})"

    teachers_per_class: dict[uuid.UUID, int] = {}
    for t in ds.teachers:
        assert t.class_id is not None
        teachers_per_class[t.class_id] = teachers_per_class.get(t.class_id, 0) + 1
    assert len(teachers_per_class) == 10
    assert all(cnt == 2 for cnt in teachers_per_class.values())

    children_per_parent: dict[uuid.UUID, list[uuid.UUID]] = {}
    for link in ds.parent_children:
        children_per_parent.setdefault(link.parent_id, []).append(link.child_id)
    multi_child_parents = [pid for pid, cids in children_per_parent.items() if len(cids) == 2]
    assert len(multi_child_parents) == 5
    shared_pct = (len(multi_child_parents) * 2) / len(ds.children) * 100
    assert 2.0 <= shared_pct <= 5.0


def test_preserves_original_seed_demo_and_seed_sql_records():
    ds = build_dataset(start_date=FIXED_START, today=FIXED_END, now=FIXED_NOW)

    school = ds.schools[0]
    assert school.school_id == SCHOOL_ID
    assert school.name == "Họa Mi"
    assert school.code == "KG-HCM-01"

    class_by_id = {c.class_id: c for c in ds.classes}
    assert class_by_id[CLASS_MAM_A].name == "Mầm A"
    assert class_by_id[CLASS_MAM_B].name == "Mầm B"
    assert class_by_id[CLASS_CHOI_A].name == "Chồi A"
    assert class_by_id[CLASS_CHOI_B].name == "Chồi B"
    assert class_by_id[CLASS_LA_A].name == "Lá A"
    assert class_by_id[CLASS_MAM_C].name == "Mầm C"
    assert class_by_id[CLASS_CHOI_C].name == "Chồi C"
    assert class_by_id[CLASS_CHOI_D].name == "Chồi D"
    assert class_by_id[CLASS_LA_B].name == "Lá B"
    assert class_by_id[CLASS_LA_C].name == "Lá C"

    teacher_by_id = {t.teacher_id: t for t in ds.teachers}
    assert teacher_by_id[TEACHER_MAI].full_name == "Nguyễn Thị Mai"
    assert teacher_by_id[TEACHER_MAI].email == "shimarin395@gmail.com"
    assert teacher_by_id[TEACHER_LAN].full_name == "Trần Thị Lan"
    assert teacher_by_id[TEACHER_LAN].email == "teacher.lan@hoami.edu.vn"
    original_teachers = {
        TEACHER_MAI, TEACHER_LAN, TEACHER_HUONG, TEACHER_THAO, TEACHER_NGOC,
        TEACHER_PHUONG, TEACHER_TRANG, TEACHER_LINH, TEACHER_HA, TEACHER_VY,
    }
    assert original_teachers.issubset(set(teacher_by_id.keys()))
    assert len(teacher_by_id) == 20
    assert {t.class_id for t in ds.teachers} == {
        CLASS_MAM_A, CLASS_MAM_B, CLASS_CHOI_A, CLASS_CHOI_B, CLASS_LA_A,
        CLASS_MAM_C, CLASS_CHOI_C, CLASS_CHOI_D, CLASS_LA_B, CLASS_LA_C,
    }

    usernames = {u.username: u for u in ds.users}
    assert usernames["admin"].user_id == ADMIN_USER_ID
    assert usernames["comai"].teacher_id == TEACHER_MAI
    assert usernames["colan"].teacher_id == TEACHER_LAN
    assert usernames["cohuong"].teacher_id == TEACHER_HUONG
    assert usernames["cothao"].teacher_id == TEACHER_THAO
    assert usernames["congoc"].teacher_id == TEACHER_NGOC
    assert usernames["cophuong"].teacher_id == TEACHER_PHUONG
    for idx, uname in enumerate(
        ["tuan", "nam", "hung", "thao", "thanh", "dung", "minh", "trong", "tuand", "khang"],
        start=1,
    ):
        assert usernames[uname].user_id == uuid.UUID(f"22222222-0000-0000-0000-{idx:012d}")
        assert usernames[uname].parent_id == uuid.UUID(f"cccccccc-0000-0000-0000-{idx:012d}")

    child_by_id = {c.child_id: c for c in ds.children}
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000001")].full_name == "Trần Gia Bảo"
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000002")].full_name == "Lê Ngọc Ánh"
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000003")].full_name == "Phạm Minh Khang"
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000004")].full_name == "Vũ Thùy Chi"
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000005")].full_name == "Đỗ Đức Anh"
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000010")].full_name == "Ngô Phương Thảo"
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000060")].full_name == "Sầm Thảo Vy"

    # 12 slot, 9 mon, 15 phong goc + 5 phong moi
    slot_ids = {s.slot_id for s in ds.time_slots}
    for i in range(1, 13):
        assert uuid.UUID(f"e0000000-0000-0000-0000-{i:012d}") in slot_ids
    subj_ids = {s.subject_id for s in ds.subjects}
    for i in range(1, 10):
        assert uuid.UUID(f"f0000000-0000-0000-0000-{i:012d}") in subj_ids
    room_ids = {r.room_id for r in ds.rooms}
    for i in range(1, 21):
        assert uuid.UUID(f"10000000-0000-0000-0000-{i:012d}") in room_ids

    # Giu nguyen 15 bug goc, 5 attachment, 34 history goc, 63 exam goc, 8 incident goc, 96 att goc
    bug_ids = {b.bug_report_id for b in ds.bug_reports}
    for i in range(1, 16):
        assert uuid.UUID(f"10000000-0000-0000-0000-{i:012d}") in bug_ids
    att_ids = {a.attachment_id for a in ds.bug_report_attachments}
    for i in range(1, 6):
        assert uuid.UUID(f"b0000000-0000-0000-0000-{i:012d}") in att_ids
    hist_ids = {h.history_id for h in ds.bug_report_histories}
    for i in range(1, 35):
        assert uuid.UUID(f"a0000000-0000-0000-0000-{i:012x}") in hist_ids
    exam_ids = {e.examination_id for e in ds.health_examinations}
    for i in range(1, 64):
        assert uuid.UUID(f"88888888-0000-0000-0000-{i:012d}") in exam_ids
    inc_ids = {inc.incident_id for inc in ds.health_incidents}
    for i in range(1, 9):
        assert uuid.UUID(f"55555555-0000-0000-0000-{i:012d}") in inc_ids
    att_rec_ids = {a.record_id for a in ds.attendance_records}
    for i in range(1, 97):
        assert uuid.UUID(f"41000000-0000-0000-0000-{i:012d}") in att_rec_ids


def test_foreign_keys_and_who_health_classification():
    ds = build_dataset(start_date=FIXED_START, today=FIXED_END, now=FIXED_NOW)

    user_ids = {u.user_id for u in ds.users}
    teacher_ids = {t.teacher_id for t in ds.teachers}
    child_by_id = {c.child_id: c for c in ds.children}
    report_ids = {r.daily_report_id for r in ds.daily_reports}
    session_ids = {s.session_id for s in ds.voice_recording_sessions}
    voice_ids = {v.voice_record_id for v in ds.voice_records}
    broadcast_ids = {b.broadcast_report_id for b in ds.class_broadcast_reports}

    for v in ds.voice_records:
        if v.session_id is not None:
            assert v.session_id in session_ids
    for s in ds.voice_recording_sessions:
        if s.representative_voice_record_id is not None:
            assert s.representative_voice_record_id in voice_ids
    for b in ds.class_broadcast_reports:
        if b.voice_record_id is not None:
            assert b.voice_record_id in voice_ids

    for r in ds.daily_reports:
        assert r.child_id in child_by_id
        assert r.teacher_id in teacher_ids
        if r.source_broadcast_id is not None:
            assert r.source_broadcast_id in broadcast_ids

    for a in ds.activity_entries:
        assert a.daily_report_id in report_ids

    for resp in ds.report_responses:
        assert resp.daily_report_id in report_ids
        assert resp.child_id in child_by_id
        assert resp.author_user_id in user_ids
        if resp.resolved_by_user_id is not None:
            assert resp.resolved_by_user_id in user_ids

    att_by_child_date = {(a.child_id, a.date): a for a in ds.attendance_records}
    for att in ds.attendance_records:
        assert att.child_id in child_by_id
        assert att.teacher_id in teacher_ids

    # Moi don da duyet trong ngay hoc phai khop attendance
    for lr in ds.leave_requests:
        if lr.status != LeaveStatus.APPROVED:
            continue
        cur = lr.from_date
        while cur <= lr.to_date:
            if FIXED_START <= cur <= FIXED_END and cur.weekday() < 5 and not (cur.month == 9 and cur.day == 2):
                rec = att_by_child_date.get((lr.child_id, cur))
                assert rec is not None, f"Missing attendance for approved leave {lr.leave_id} on {cur}"
                if lr.type == LeaveType.LATE:
                    assert rec.status == AttendanceStatus.LATE
                else:
                    assert rec.status == AttendanceStatus.EXCUSED_ABSENT
            cur += timedelta(days=1)

    for exam in ds.health_examinations:
        assert exam.child_id in child_by_id
        if exam.created_by_user_id is not None:
            assert exam.created_by_user_id in user_ids
        assert exam.height is not None and 40 <= exam.height <= 150
        assert exam.weight is not None and 5 <= exam.weight <= 50
        assert exam.bmi is not None and 8 <= exam.bmi <= 40
        child = child_by_id[exam.child_id]
        expected_cat = classify_bmi_who(
            exam.bmi,
            birth_date=child.date_of_birth,
            exam_date=exam.examination_date,
            gender=child.gender,
        )
        assert exam.health_category == expected_cat
        assert exam.health_category in (
            HealthCategory.NORMAL,
            HealthCategory.UNDERWEIGHT,
            HealthCategory.OVERWEIGHT,
        )

    # Giu nguyen dung 5 be chua kham suc khoe de demo Bulk Edit / Excel Import
    examined_children = {e.child_id for e in ds.health_examinations}
    unexamined_expected = {uuid.UUID(f"dddddddd-0000-0000-0000-{i:012d}") for i in UNEXAMINED_CHILD_INDICES}
    assert (set(child_by_id.keys()) - examined_children) == unexamined_expected


def test_cutoff_at_day_before_yesterday_leaves_last_two_days_empty():
    assert get_default_end_date() == get_today() - timedelta(days=2)

    ds = build_dataset(start_date=FIXED_START, today=FIXED_END, now=FIXED_NOW)
    validate_dataset(ds, today=FIXED_END)

    def _vn_date(dt: datetime) -> date:
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc).astimezone(VN_TZ).date()
        return dt.astimezone(VN_TZ).date()

    # 2 ngay gan nhat (11/12 va 12/12) hoan toan khong co du lieu o bat ky bang nao
    last_two_days = {FIXED_END + timedelta(days=1), FIXED_END + timedelta(days=2)}
    assert all(a.date not in last_two_days and a.date <= FIXED_END for a in ds.attendance_records)
    assert all(r.report_date not in last_two_days and r.report_date <= FIXED_END for r in ds.daily_reports)
    assert all(b.report_date not in last_two_days and b.report_date <= FIXED_END for b in ds.class_broadcast_reports)
    assert all(vs.recorded_at not in last_two_days and vs.recorded_at <= FIXED_END for vs in ds.voice_recording_sessions)
    assert all(vr.recorded_at not in last_two_days and vr.recorded_at <= FIXED_END for vr in ds.voice_records)
    assert all(lr.from_date <= FIXED_END and lr.to_date <= FIXED_END for lr in ds.leave_requests)
    assert all(ex.examination_date <= FIXED_END for ex in ds.health_examinations)
    assert all(_vn_date(hi.reported_at) <= FIXED_END for hi in ds.health_incidents)
    assert all(_vn_date(bg.created_at) <= FIXED_END and _vn_date(bg.updated_at) <= FIXED_END for bg in ds.bug_reports)
    assert all(_vn_date(rr.created_at) <= FIXED_END for rr in ds.report_responses)

    # Ngay hom kia (FIXED_END = 10/12, thu 5) co du lieu day du cho ca 10 lop (ke ca Mam A)
    mam_a_children = {c.child_id for c in ds.children if c.class_id == CLASS_MAM_A}
    mam_a_end_att = [a for a in ds.attendance_records if a.class_id == CLASS_MAM_A and a.date == FIXED_END]
    mam_a_end_absent = {
        a.child_id for a in mam_a_end_att if a.status in (AttendanceStatus.ABSENT, AttendanceStatus.EXCUSED_ABSENT)
    }
    mam_a_end_reports = [r for r in ds.daily_reports if r.child_id in mam_a_children and r.report_date == FIXED_END]
    assert len(mam_a_end_att) == len(mam_a_children)
    assert len(mam_a_end_reports) == len(mam_a_children) - len(mam_a_end_absent)

    # Thu nghiem moc cuoi tuan (Thu 7 12/12): khong sinh bao cao cho lop khong diem danh va khong vuot moc
    weekend_end = date(2026, 12, 12)
    ds_weekend = build_dataset(start_date=FIXED_END - timedelta(days=10), today=weekend_end)
    validate_dataset(ds_weekend, today=weekend_end)
    assert all(r.report_date <= weekend_end for r in ds_weekend.daily_reports)


def test_daily_reports_match_attendance_and_vary_across_days():
    ds = build_dataset(start_date=FIXED_START, today=FIXED_END, now=FIXED_NOW)

    absent_keys = {
        (a.child_id, a.date)
        for a in ds.attendance_records
        if a.status in (AttendanceStatus.ABSENT, AttendanceStatus.EXCUSED_ABSENT)
    }
    report_keys = {(r.child_id, r.report_date) for r in ds.daily_reports}

    # 1) Tuyet doi khong co bao cao cho be vang mat (ke ca ngay ket thuc: be 24 Mam B, be 33 Choi A)
    assert not (absent_keys & report_keys)
    assert (uuid.UUID("dddddddd-0000-0000-0000-000000000024"), FIXED_END) not in report_keys
    assert (uuid.UUID("dddddddd-0000-0000-0000-000000000033"), FIXED_END) not in report_keys

    # 2) Moi ngay di hoc <= FIXED_END va moi lop: so bao cao == si so - so vang
    child_class = {c.child_id: c.class_id for c in ds.children}
    enrolled_per_class: dict[uuid.UUID, int] = {}
    for c in ds.children:
        assert c.class_id is not None
        enrolled_per_class[c.class_id] = enrolled_per_class.get(c.class_id, 0) + 1

    past_school_days = sorted({
        a.date for a in ds.attendance_records
        if FIXED_START <= a.date <= FIXED_END and a.date.weekday() < 5
    })
    assert len(past_school_days) >= 60

    day_totals: dict[date, int] = {}
    mam_a_day_counts: list[int] = []
    for d in past_school_days:
        total_for_day = 0
        for cls in ds.classes:
            absent_cnt = sum(1 for cid_k, d_k in absent_keys if d_k == d and child_class.get(cid_k) == cls.class_id)
            rep_cnt = sum(1 for r in ds.daily_reports if r.report_date == d and child_class.get(r.child_id) == cls.class_id)
            assert rep_cnt == enrolled_per_class[cls.class_id] - absent_cnt
            total_for_day += rep_cnt
            if cls.class_id == CLASS_MAM_A:
                mam_a_day_counts.append(rep_cnt)
        day_totals[d] = total_for_day

    # 3) So bao cao hang ngay co chenh lech ro ret giua cac ngay & trong tung lop
    assert max(day_totals.values()) - min(day_totals.values()) >= 20
    assert len(set(day_totals.values())) >= 10
    mam_a_enrolled = enrolled_per_class[CLASS_MAM_A]
    assert any(cnt == mam_a_enrolled for cnt in mam_a_day_counts)
    assert any(mam_a_enrolled - 2 <= cnt <= mam_a_enrolled - 1 for cnt in mam_a_day_counts)
    assert any(cnt <= mam_a_enrolled - 3 for cnt in mam_a_day_counts)


def test_apply_seed_reset_and_upsert_on_sqlite():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    # Dung cua so 14 ngay de chay integration test SQLite nhanh gon ma van du tat ca bang
    ds = build_dataset(
        start_date=FIXED_END - timedelta(days=14),
        today=FIXED_END,
        now=FIXED_NOW,
    )

    with Session() as db:
        apply_seed(db, ds, reset=True)
        db.commit()

        assert db.scalar(select(func.count()).select_from(School)) == 1
        assert db.scalar(select(func.count()).select_from(Class_)) == 10
        assert db.scalar(select(func.count()).select_from(Teacher)) == 20
        assert db.scalar(select(func.count()).select_from(Child)) == 312
        assert db.scalar(select(func.count()).select_from(Parent)) == 307
        assert db.scalar(select(func.count()).select_from(ParentChild)) == 312
        assert db.scalar(select(func.count()).select_from(ClassSchedule)) == 600
        assert db.scalar(select(func.count()).select_from(DailyReport)) == len(ds.daily_reports)
        assert db.scalar(select(func.count()).select_from(AttendanceRecord)) == len(ds.attendance_records)

        # Mo phong du lieu test ban & cap nhat tuy chinh truoc khi chay upsert
        mam_a = db.scalar(select(Class_).where(Class_.class_id == CLASS_MAM_A))
        assert mam_a is not None
        mam_a.room_number = "Phòng Custom Giữ Nguyên"
        mam_a.capacity = 18  # se duoc nang len 28 (Mầm max) de chua du 26 be

        extra_school = School(
            school_id=uuid.uuid4(),
            name="Trường Test Bẩn",
            code="DIRTY-01",
        )
        db.add(extra_school)
        db.commit()

        # Chay upsert (reset=False): khong ghi de du lieu cu, khong sinh trung ban ghi
        apply_seed(db, ds, reset=False)
        db.commit()

        mam_a_after = db.scalar(select(Class_).where(Class_.class_id == CLASS_MAM_A))
        assert mam_a_after is not None
        assert mam_a_after.room_number == "Phòng Custom Giữ Nguyên"
        assert mam_a_after.capacity == 28
        assert db.scalar(select(func.count()).select_from(School)) == 2
        assert db.scalar(select(func.count()).select_from(Child)) == 312
        assert db.scalar(select(func.count()).select_from(DailyReport)) == len(ds.daily_reports)

        # Chay reset=True: don sach du lieu test ban, dua ve dung 1 truong chuan
        apply_seed(db, ds, reset=True)
        db.commit()
        assert db.scalar(select(func.count()).select_from(School)) == 1
        mam_a_reset = db.scalar(select(Class_).where(Class_.class_id == CLASS_MAM_A))
        assert mam_a_reset is not None
        assert mam_a_reset.room_number == "Room 101"


def test_health_exam_height_never_decreases():
    ds = build_dataset(start_date=FIXED_START, today=FIXED_END, now=FIXED_NOW)
    exams_by_child: dict[uuid.UUID, list] = {}
    for ex in ds.health_examinations:
        exams_by_child.setdefault(ex.child_id, []).append(ex)

    for cid, ex_list in exams_by_child.items():
        ex_list.sort(key=lambda x: x.examination_date)
        for prev_ex, cur_ex in zip(ex_list, ex_list[1:]):
            assert cur_ex.height is not None and prev_ex.height is not None
            assert cur_ex.height >= prev_ex.height, (
                f"Height decreased for {cid}: {prev_ex.examination_date} ({prev_ex.height}) -> "
                f"{cur_ex.examination_date} ({cur_ex.height})"
            )

    # Be #2 Le Ngoc Anh (Meo) co 4 dot kham tang deu va ket thuc o 96.5 cm / 13.3 kg
    anh_exams = sorted(
        exams_by_child[uuid.UUID("dddddddd-0000-0000-0000-000000000002")],
        key=lambda x: x.examination_date,
    )
    assert len(anh_exams) == 4
    assert [ex.height for ex in anh_exams] == sorted(ex.height for ex in anh_exams)
    assert anh_exams[-1].height == 96.5
    assert anh_exams[-1].weight == 13.3


def test_mam_a_children_names_and_unique_nicknames():
    ds = build_dataset(start_date=FIXED_START, today=FIXED_END, now=FIXED_NOW)
    child_by_id = {c.child_id: c for c in ds.children}
    expected_mam_a_updates = {
        2: ("Lê Ngọc Ánh", "Mèo"),
        3: ("Phạm Minh Khang", "Nhím"),
        4: ("Vũ Thùy Chi", "Thỏ"),
        16: ("Đinh Hà Liên", "Thốt"),
        64: ("Vũ Hà Vy", "Mimi"),
        66: ("Hà Quỳnh Anh", "Gấu Nhỏ"),
        68: ("Đinh Minh Anh", "Gege"),
        71: ("Đinh Yến Nhi", "Béo"),
        72: ("Hà Ngọc Hân", "Bún"),
    }
    for idx, (exp_name, exp_nick) in expected_mam_a_updates.items():
        c = child_by_id[uuid.UUID(f"dddddddd-0000-0000-0000-{idx:012d}")]
        assert (c.full_name, c.nickname) == (exp_name, exp_nick)

    mam_a_children = [c for c in ds.children if c.class_id == CLASS_MAM_A]
    assert len(mam_a_children) == 26
    assert len({c.nickname for c in mam_a_children}) == 26


def test_unique_names_nicknames_and_parent_usernames():
    ds = build_dataset(start_date=FIXED_START, today=FIXED_END, now=FIXED_NOW)

    # 1. Khong trung ho ten hoc sinh & phu huynh toan truong
    assert len({c.full_name for c in ds.children}) == len(ds.children)
    assert len({p.full_name for p in ds.parents}) == len(ds.parents)

    # 2. Khong trung biet danh trong tung lop & can bang gioi tinh/ho o 9 lop con lai
    by_class: dict[uuid.UUID, list] = {}
    for c in ds.children:
        assert c.class_id is not None
        by_class.setdefault(c.class_id, []).append(c)

    for cid, kids in by_class.items():
        assert len({k.nickname for k in kids}) == len(kids)
        if cid != CLASS_MAM_A:
            males = sum(1 for k in kids if k.gender == "male")
            females = sum(1 for k in kids if k.gender == "female")
            assert males >= int(len(kids) * 0.35)
            assert females >= int(len(kids) * 0.35)
            assert len({k.full_name.split()[0] for k in kids}) >= 10

    # 3. Tai khoan phu huynh (p_idx > 10): khong dung phXXX; khong trung ten thi chi lay ten, trung thi them ten dem
    user_by_pid = {u.parent_id: u for u in ds.users if u.parent_id is not None}
    reserved_non_parent = {u.username for u in ds.users if u.parent_id is None}
    reserved_top10 = {
        user_by_pid[uuid.UUID(f"cccccccc-0000-0000-0000-{i:012d}")].username
        for i in range(1, 11)
    }
    reserved = reserved_non_parent | reserved_top10

    given_counts: dict[str, int] = {}
    for p in ds.parents:
        toks = _slug_tokens(p.full_name)
        given_counts[toks[-1]] = given_counts.get(toks[-1], 0) + 1

    for p in ds.parents:
        p_idx = int(str(p.parent_id).split("-")[-1])
        uname = user_by_pid[p.parent_id].username
        assert not re.fullmatch(r"ph\d+", uname), f"Unexpected phXXX username: {uname}"
        if p_idx <= 10:
            continue
        toks = _slug_tokens(p.full_name)
        given = toks[-1]
        if given_counts[given] == 1 and given not in reserved:
            assert uname == given
        else:
            assert uname != given
            assert uname.endswith(given)


def test_cli_dry_run_exits_zero(capsys):
    exit_code = main(["--dry-run", "--start-date", "2026-09-01"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "KinderLog Demo Seed Summary" in captured.out
    assert "2026-09-01" in captured.out
    assert get_default_end_date().isoformat() in captured.out
    assert "[dry-run]" in captured.out

