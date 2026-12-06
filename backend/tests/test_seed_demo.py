"""
tests/test_seed_demo.py
=======================
Kiem tra toan ven du lieu chuan trong ``scripts/seed_demo.py``:
- Giu nguyen day du UUID & du lieu goc tu ``backend/seed.sql``
- Du 1 truong, 5 lop, 5 giao vien (1/lop), 55 phu huynh (5 PH co 2 con), 60 hoc sinh
- Khong trung PK / UniqueConstraint / phong hoc chuc nang
- Dung chuan FK va phan loai WHO BMI
- Lop Mam A san sang kich ban demo live ngay hom nay
- CLI ``--dry-run`` chay thanh cong
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from app.models.health_examination import HealthCategory
from app.models.leave_request import LeaveStatus, LeaveType
from app.models.report import DailyReportStatus
from app.services.who_growth import classify_bmi_who
from scripts.seed_demo import (
    ADMIN_USER_ID,
    CLASS_CHOI_A,
    CLASS_CHOI_B,
    CLASS_LA_A,
    CLASS_MAM_A,
    CLASS_MAM_B,
    SCHOOL_ID,
    TEACHER_HUONG,
    TEACHER_LAN,
    TEACHER_MAI,
    TEACHER_NGOC,
    TEACHER_THAO,
    build_dataset,
    main,
    validate_dataset,
)

FIXED_TODAY = date(2026, 12, 6)
FIXED_NOW = datetime(2026, 12, 6, 13, 0, 0, tzinfo=timezone.utc)


def test_counts_and_structure():
    ds = build_dataset(today=FIXED_TODAY, now=FIXED_NOW)
    validate_dataset(ds, today=FIXED_TODAY)

    assert len(ds.schools) == 1
    assert len(ds.classes) == 5
    assert len(ds.teachers) == 5
    assert len(ds.parents) == 55
    assert len(ds.users) == 61
    assert len(ds.children) == 60
    assert len(ds.parent_children) == 60
    assert len(ds.time_slots) == 12
    assert len(ds.subjects) == 9
    assert len(ds.rooms) == 15
    assert len(ds.class_schedules) == 300
    assert len(ds.daily_reports) >= 95
    assert len(ds.activity_entries) >= 300
    assert len(ds.report_responses) == 12
    assert len(ds.attendance_records) >= 90
    assert len(ds.leave_requests) == 16
    assert len(ds.health_examinations) >= 60
    assert len(ds.health_incidents) == 8
    assert len(ds.bug_reports) == 15
    assert len(ds.bug_report_attachments) == 5
    assert len(ds.bug_report_histories) == 34


def test_preserves_original_seed_sql_records():
    ds = build_dataset(today=FIXED_TODAY, now=FIXED_NOW)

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

    teacher_by_id = {t.teacher_id: t for t in ds.teachers}
    assert teacher_by_id[TEACHER_MAI].full_name == "Nguyễn Thị Mai"
    assert teacher_by_id[TEACHER_MAI].email == "shimarin395@gmail.com"
    assert teacher_by_id[TEACHER_LAN].full_name == "Trần Thị Lan"
    assert teacher_by_id[TEACHER_LAN].email == "teacher.lan@hoami.edu.vn"
    assert {t.class_id for t in ds.teachers} == {
        CLASS_MAM_A,
        CLASS_MAM_B,
        CLASS_CHOI_A,
        CLASS_CHOI_B,
        CLASS_LA_A,
    }
    assert len({TEACHER_MAI, TEACHER_LAN, TEACHER_HUONG, TEACHER_THAO, TEACHER_NGOC}) == 5

    usernames = {u.username: u for u in ds.users}
    assert usernames["admin"].user_id == ADMIN_USER_ID
    assert usernames["comai"].teacher_id == TEACHER_MAI
    assert usernames["colan"].teacher_id == TEACHER_LAN
    for idx, uname in enumerate(
        ["tuan", "nam", "hung", "thao", "thanh", "dung", "minh", "trong", "tuand", "khang"],
        start=1,
    ):
        assert usernames[uname].user_id == uuid.UUID(f"22222222-0000-0000-0000-{idx:012d}")
        assert usernames[uname].parent_id == uuid.UUID(f"cccccccc-0000-0000-0000-{idx:012d}")

    # 10 tre goc + 10 lien ket goc
    child_by_id = {c.child_id: c for c in ds.children}
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000001")].full_name == "Trần Gia Bảo"
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000002")].full_name == "Lê Ngọc Ánh"
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000003")].full_name == "Phạm Minh Khang"
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000004")].full_name == "Vũ Thùy Chi"
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000005")].full_name == "Đỗ Đức Anh"
    assert child_by_id[uuid.UUID("dddddddd-0000-0000-0000-000000000010")].full_name == "Ngô Phương Thảo"

    # 12 slot, 9 mon, 12 phong goc, 120 tiet Mam A + Mam B
    slot_ids = {s.slot_id for s in ds.time_slots}
    for i in range(1, 13):
        assert uuid.UUID(f"e0000000-0000-0000-0000-{i:012d}") in slot_ids
    subj_ids = {s.subject_id for s in ds.subjects}
    for i in range(1, 10):
        assert uuid.UUID(f"f0000000-0000-0000-0000-{i:012d}") in subj_ids
    room_ids = {r.room_id for r in ds.rooms}
    for i in range(1, 13):
        assert uuid.UUID(f"10000000-0000-0000-0000-{i:012d}") in room_ids

    mam_schedules = [
        s for s in ds.class_schedules if s.class_id in (CLASS_MAM_A, CLASS_MAM_B)
    ]
    assert len(mam_schedules) == 120

    # 9 bug report + 5 attachment + 22 history goc (hex 0001..0016)
    bug_ids = {b.bug_report_id for b in ds.bug_reports}
    for i in range(1, 10):
        assert uuid.UUID(f"10000000-0000-0000-0000-{i:012d}") in bug_ids
    att_ids = {a.attachment_id for a in ds.bug_report_attachments}
    for i in range(1, 6):
        assert uuid.UUID(f"b0000000-0000-0000-0000-{i:012d}") in att_ids
    hist_ids = {h.history_id for h in ds.bug_report_histories}
    for i in range(1, 23):
        assert uuid.UUID(f"a0000000-0000-0000-0000-{i:012x}") in hist_ids

    # 7 health exam + 2 health incident goc
    exam_ids = {e.examination_id for e in ds.health_examinations}
    for i in range(1, 8):
        assert uuid.UUID(f"88888888-0000-0000-0000-{i:012d}") in exam_ids
    inc_ids = {i.incident_id for i in ds.health_incidents}
    for i in range(1, 3):
        assert uuid.UUID(f"55555555-0000-0000-0000-{i:012d}") in inc_ids


def test_class_distribution_and_siblings():
    ds = build_dataset(today=FIXED_TODAY, now=FIXED_NOW)

    per_class: dict[uuid.UUID, int] = {}
    for c in ds.children:
        assert c.class_id is not None
        per_class[c.class_id] = per_class.get(c.class_id, 0) + 1
    assert per_class == {
        CLASS_MAM_A: 12,
        CLASS_MAM_B: 12,
        CLASS_CHOI_A: 12,
        CLASS_CHOI_B: 12,
        CLASS_LA_A: 12,
    }

    children_per_parent: dict[uuid.UUID, list[uuid.UUID]] = {}
    for link in ds.parent_children:
        children_per_parent.setdefault(link.parent_id, []).append(link.child_id)
    multi_child_parents = [pid for pid, cids in children_per_parent.items() if len(cids) == 2]
    assert len(multi_child_parents) == 5


def test_foreign_keys_and_who_health_classification():
    ds = build_dataset(today=FIXED_TODAY, now=FIXED_NOW)

    user_ids = {u.user_id for u in ds.users}
    teacher_ids = {t.teacher_id for t in ds.teachers}
    child_by_id = {c.child_id: c for c in ds.children}
    report_ids = {r.daily_report_id for r in ds.daily_reports}

    for r in ds.daily_reports:
        assert r.child_id in child_by_id
        assert r.teacher_id in teacher_ids

    for a in ds.activity_entries:
        assert a.daily_report_id in report_ids

    for resp in ds.report_responses:
        assert resp.daily_report_id in report_ids
        assert resp.child_id in child_by_id
        assert resp.author_user_id in user_ids
        if resp.resolved_by_user_id is not None:
            assert resp.resolved_by_user_id in user_ids

    for att in ds.attendance_records:
        assert att.child_id in child_by_id
        assert att.teacher_id in teacher_ids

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

    # Co it nhat 5 be chua kham suc khoe de demo Bulk Edit / Excel Import
    examined_children = {e.child_id for e in ds.health_examinations}
    assert len(child_by_id) - len(examined_children) == 5


def test_live_demo_readiness_and_7_day_trends():
    ds = build_dataset(today=FIXED_TODAY, now=FIXED_NOW)

    mam_a_children = {c.child_id for c in ds.children if c.class_id == CLASS_MAM_A}

    # 7 ngay bao cao deu co du lieu (T-6..T)
    report_dates = {r.report_date for r in ds.daily_reports}
    for offset in range(7):
        expected_date = FIXED_TODAY - timedelta(days=offset)
        assert expected_date in report_dates

    # Lop Mam A hom nay chua co bao cao va chua diem danh
    assert not [r for r in ds.daily_reports if r.child_id in mam_a_children and r.report_date == FIXED_TODAY]
    assert not [a for a in ds.attendance_records if a.class_id == CLASS_MAM_A and a.date == FIXED_TODAY]

    # Lop Mam B hom nay 12/12 SENT
    mam_b_children = {c.child_id for c in ds.children if c.class_id == CLASS_MAM_B}
    mam_b_today = [r for r in ds.daily_reports if r.child_id in mam_b_children and r.report_date == FIXED_TODAY]
    assert len(mam_b_today) == 12
    assert all(r.status == DailyReportStatus.SENT for r in mam_b_today)

    # Lop Mam A hom nay co dung 2 don PENDING (1 single_day + 1 late)
    pending_mam_a = [
        lr for lr in ds.leave_requests
        if lr.class_id == CLASS_MAM_A and lr.from_date == FIXED_TODAY and lr.status == LeaveStatus.PENDING
    ]
    assert len(pending_mam_a) == 2
    assert {lr.type for lr in pending_mam_a} == {LeaveType.SINGLE_DAY, LeaveType.LATE}


def test_cli_dry_run_exits_zero(capsys):
    exit_code = main(["--dry-run"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "KinderLog Demo Seed Summary" in captured.out
    assert "[dry-run]" in captured.out
