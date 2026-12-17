"""
scripts/seed_demo.py
====================
Script nap du lieu chuan (deterministic, khong random) cho moi truong Demo / Bao ve.

Giu nguyen toan bo ban ghi & UUID goc tu ``backend/seed.sql`` va ``seed_demo.py``
ban dau, dong thoi mo rong len quy mo toan truong xuyen suot tu ``2026-09-01``
toi ngay hien tai:
  - 1 truong (Hoa Mi)
  - 10 lop (Mam A..C, Choi A..D, La A..C), moi lop capacity=25
  - 10 giao vien chu nhiem (1 co / lop) + 10 tai khoan teacher
  - 240 hoc sinh (23..25 be / lop — nam trong khoang 20..25 be/lop)
  - 235 phu huynh (giu nguyen 5 phu huynh co 2 con hoc khac lop = 10 be ~4.17%)
  - Day du du lieu nghiep vu xuyen suot tu 2026-09-01 den hom nay:
    Room (20), TimeSlot (12), Subject (9), ClassSchedule (600),
    VoiceRecordingSession, VoiceRecord, ClassBroadcastReport,
    DailyReport, ActivityEntry, ReportResponse,
    AttendanceRecord, LeaveRequest, HealthExamination (3 dot WHO BMI),
    HealthIncident, BugReport (25), BugReportAttachment (5), BugReportHistory (54).

Usage:
    cd backend
    python -m scripts.seed_demo --dry-run
    python -m scripts.seed_demo --start-date 2026-09-01
    python -m scripts.seed_demo --start-date 2026-09-01 --reset --yes
"""

from __future__ import annotations

import argparse
import sys
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

import sqlalchemy as sa
from sqlalchemy import inspect, select, text, update
from sqlalchemy.orm import Session

from app.config import get_today
from app.core.child_validation import validate_child_dob
from app.core.database import SessionLocal
from app.models.attendance import AttendanceRecord, AttendanceStatus
from app.models.bug_report import (
    BugCategory,
    BugReport,
    BugReportAttachment,
    BugReportHistory,
    BugSeverity,
    BugStatus,
)
from app.models.child import Child, ChildStatus, Parent, ParentChild, ParentStatus
from app.models.health_examination import HealthCategory, HealthExamination
from app.models.health_incident import HealthIncident, HealthIncidentType
from app.models.leave_request import LeaveRequest, LeaveStatus, LeaveType
from app.models.report import (
    ActivityCategory,
    ActivityEntry,
    BroadcastReportStatus,
    ClassBroadcastReport,
    DailyReport,
    DailyReportStatus,
    DailyReportType,
    VoiceRecord,
    VoiceRecordingSession,
    VoiceRecordingSessionStatus,
    VoiceRecordScope,
    VoiceRecordStatus,
)
from app.models.report_response import ReportResponse, ResponseAuthorRole
from app.models.schedule import ClassSchedule, Room, Subject, TimeSlot
from app.models.user import (
    Class_,
    School,
    SchoolStatus,
    Teacher,
    TeacherStatus,
    User,
    UserRole,
    UserStatus,
)
from app.services.who_growth import classify_bmi_who

# Password mac dinh cho tat ca user demo: "123456"
DEFAULT_PASSWORD_HASH = "$2b$12$TkaOWed2gmZwMOYzn3zHt.cTK7wQjAkvhy0gSDTPovjxZ9A/8k.PW"
DEFAULT_START_DATE = date(2026, 9, 1)
DEFAULT_END_DAYS_AGO = 2
VN_TZ = timezone(timedelta(hours=7))


def get_default_end_date() -> date:
    """Mac dinh dung o ngay hom kia (hom nay - 2 ngay theo gio VN) de chua trong 2 ngay gan nhat."""
    return get_today() - timedelta(days=DEFAULT_END_DAYS_AGO)


def _anchor_now_for_date(target_date: date) -> datetime:
    """Moc thoi gian 17:00+07 (10:00 UTC) cua target_date de moi timestamp nam tron trong <= target_date."""
    return datetime(target_date.year, target_date.month, target_date.day, 10, 0, 0, tzinfo=timezone.utc)

SCHOOL_ID = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001")
ADMIN_USER_ID = uuid.UUID("99999999-0000-0000-0000-000000000001")

# 5 lop goc tu seed_demo v1
CLASS_MAM_A = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001")
CLASS_MAM_B = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000002")
CLASS_CHOI_A = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000003")
CLASS_CHOI_B = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000004")
CLASS_LA_A = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000005")
# 5 lop mo rong -> tong 10 lop
CLASS_MAM_C = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000006")
CLASS_CHOI_C = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000007")
CLASS_CHOI_D = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000008")
CLASS_LA_B = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000009")
CLASS_LA_C = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000010")

# 10 giao vien goc (co 1 / lop)
TEACHER_MAI = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000001")
TEACHER_LAN = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000002")
TEACHER_HUONG = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000003")
TEACHER_THAO = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000004")
TEACHER_NGOC = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000005")
TEACHER_PHUONG = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000006")
TEACHER_TRANG = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000007")
TEACHER_LINH = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000008")
TEACHER_HA = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000009")
TEACHER_VY = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000010")
# 10 giao vien thu 2 (co 2 / lop) -> tong 20 giao vien (moi lop 2 co)
TEACHER_AN = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000011")
TEACHER_CHAU = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000012")
TEACHER_DIEP = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000013")
TEACHER_GIANG = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000014")
TEACHER_HAN = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000015")
TEACHER_NHI = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000016")
TEACHER_QUYNH = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000017")
TEACHER_THU = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000018")
TEACHER_TRUC = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000019")
TEACHER_YEN = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000020")

USER_MAI = uuid.UUID("11111111-0000-0000-0000-000000000001")
USER_LAN = uuid.UUID("11111111-0000-0000-0000-000000000002")
USER_HUONG = uuid.UUID("11111111-0000-0000-0000-000000000003")
USER_THAO = uuid.UUID("11111111-0000-0000-0000-000000000004")
USER_NGOC = uuid.UUID("11111111-0000-0000-0000-000000000005")
USER_PHUONG = uuid.UUID("11111111-0000-0000-0000-000000000006")
USER_TRANG = uuid.UUID("11111111-0000-0000-0000-000000000007")
USER_LINH = uuid.UUID("11111111-0000-0000-0000-000000000008")
USER_HA = uuid.UUID("11111111-0000-0000-0000-000000000009")
USER_VY = uuid.UUID("11111111-0000-0000-0000-000000000010")
USER_AN = uuid.UUID("11111111-0000-0000-0000-000000000011")
USER_CHAU = uuid.UUID("11111111-0000-0000-0000-000000000012")
USER_DIEP = uuid.UUID("11111111-0000-0000-0000-000000000013")
USER_GIANG = uuid.UUID("11111111-0000-0000-0000-000000000014")
USER_HAN = uuid.UUID("11111111-0000-0000-0000-000000000015")
USER_NHI = uuid.UUID("11111111-0000-0000-0000-000000000016")
USER_QUYNH = uuid.UUID("11111111-0000-0000-0000-000000000017")
USER_THU = uuid.UUID("11111111-0000-0000-0000-000000000018")
USER_TRUC = uuid.UUID("11111111-0000-0000-0000-000000000019")
USER_YEN = uuid.UUID("11111111-0000-0000-0000-000000000020")

# Subject UUIDs (tu seed.sql)
SUBJ_REC = uuid.UUID("f0000000-0000-0000-0000-000000000001")
SUBJ_PHY = uuid.UUID("f0000000-0000-0000-0000-000000000002")
SUBJ_MEAL = uuid.UUID("f0000000-0000-0000-0000-000000000003")
SUBJ_VIE = uuid.UUID("f0000000-0000-0000-0000-000000000004")
SUBJ_ART = uuid.UUID("f0000000-0000-0000-0000-000000000005")
SUBJ_MUS = uuid.UUID("f0000000-0000-0000-0000-000000000006")
SUBJ_PLAY = uuid.UUID("f0000000-0000-0000-0000-000000000007")
SUBJ_SLEEP = uuid.UUID("f0000000-0000-0000-0000-000000000008")
SUBJ_SKI = uuid.UUID("f0000000-0000-0000-0000-000000000009")

# Dinh muc si so theo khoi: toi thieu + chenh lech 0..3 be
GRADE_SIZE_BOUNDS: dict[str, tuple[int, int]] = {
    "Mầm": (25, 28),
    "Chồi": (30, 33),
    "Lá": (35, 38),
}

# Si so muc tieu cho 10 lop (Mam 25..28, Choi 30..33, La 35..38 -> tong 312 be)
CLASS_TARGET_SIZES: dict[uuid.UUID, int] = {
    CLASS_MAM_A: 26,
    CLASS_MAM_B: 25,
    CLASS_CHOI_A: 31,
    CLASS_CHOI_B: 32,
    CLASS_LA_A: 36,
    CLASS_MAM_C: 27,
    CLASS_CHOI_C: 30,
    CLASS_CHOI_D: 33,
    CLASS_LA_B: 35,
    CLASS_LA_C: 37,
}

# 5 be giu nguyen chua kham suc khoe de demo Bulk Edit / Nhap Excel
UNEXAMINED_CHILD_INDICES: set[int] = {4, 5, 47, 48, 60}

# Thu tu xoa bang khi --reset (giu nguyen admin_user va alembic_version)
RESET_DELETE_ORDER: tuple[str, ...] = (
    "medication_log",
    "medication_request",
    "medication_requests",
    "report_response",
    "activity_entry",
    "daily_report",
    "class_broadcast_report",
    "voice_record",
    "voice_recording_session",
    "attendance_record",
    "leave_request",
    "health_examinations",
    "health_incident",
    "class_schedule",
    "room",
    "subject",
    "time_slot",
    "bug_report_attachment",
    "bug_report_history",
    "bug_report",
    "device_tokens",
    "parent_child",
    "teacher_class",
    "child",
    "users",
    "parent",
    "teacher",
    "class",
    "school",
)


def _uuid(prefix: str, index: int) -> uuid.UUID:
    return uuid.UUID(f"{prefix}-0000-0000-0000-{index:012d}")


def _parent_id(idx: int) -> uuid.UUID:
    return _uuid("cccccccc", idx)


def _parent_user_id(idx: int) -> uuid.UUID:
    return _uuid("22222222", idx)


def _child_id(idx: int) -> uuid.UUID:
    return _uuid("dddddddd", idx)


def _link_id(idx: int) -> uuid.UUID:
    return _uuid("eeeeeeee", idx)


def _slot_id(idx: int) -> uuid.UUID:
    return _uuid("e0000000", idx)


def _room_id(idx: int) -> uuid.UUID:
    return _uuid("10000000", idx)


def _bug_id(idx: int) -> uuid.UUID:
    return _uuid("10000000", idx)


def _attach_id(idx: int) -> uuid.UUID:
    return _uuid("b0000000", idx)


def _history_id(idx: int) -> uuid.UUID:
    return uuid.UUID(f"a0000000-0000-0000-0000-{idx:012x}")


def _exam_id(idx: int) -> uuid.UUID:
    return _uuid("88888888", idx)


def _incident_id(idx: int) -> uuid.UUID:
    return _uuid("55555555", idx)


def _report_id(idx: int) -> uuid.UUID:
    return _uuid("31000000", idx)


def _activity_id(idx: int) -> uuid.UUID:
    return _uuid("32000000", idx)


def _response_id(idx: int) -> uuid.UUID:
    return _uuid("33000000", idx)


def _attendance_id(idx: int) -> uuid.UUID:
    return _uuid("41000000", idx)


def _leave_id(idx: int) -> uuid.UUID:
    return _uuid("42000000", idx)


def _session_id(idx: int) -> uuid.UUID:
    return _uuid("61000000", idx)


def _voice_id(idx: int) -> uuid.UUID:
    return _uuid("62000000", idx)


def _broadcast_id(idx: int) -> uuid.UUID:
    return _uuid("63000000", idx)


# ---------------------------------------------------------------------------
# Du lieu goc tuong minh: 55 phu huynh + 60 hoc sinh (giu nguyen 100%)
# ---------------------------------------------------------------------------

# (idx, full_name, phone, email, relationship, username)
# 1..10 giu nguyen hoan toan tu backend/seed.sql; 11..55 giu nguyen tu seed_demo v1
PARENT_SPECS: list[tuple[int, str, str, str, str, str]] = [
    (1, "Trần Văn Tuấn", "0912000001", "parent.tuan@gmail.com", "Bố", "tuan"),
    (2, "Lê Hoàng Nam", "0912000002", "parent.nam@gmail.com", "Bố", "nam"),
    (3, "Phạm Quốc Hùng", "0912000003", "parent.hung@gmail.com", "Bố", "hung"),
    (4, "Đặng Thanh Thảo", "0912000004", "parent.thao@gmail.com", "Mẹ", "thao"),
    (5, "Đỗ Văn Thành", "0912000005", "parent.thanh@gmail.com", "Bố", "thanh"),
    (6, "Nguyễn Quang Dũng", "0912000006", "parent.dung@gmail.com", "Bố", "dung"),
    (7, "Hoàng Nhật Minh", "0912000007", "parent.minh@gmail.com", "Bố", "minh"),
    (8, "Bùi Đức Trọng", "0912000008", "parent.trong@gmail.com", "Bố", "trong"),
    (9, "Dương Đình Tuấn", "0912000009", "parent.tuan.d@gmail.com", "Bố", "tuand"),
    (10, "Ngô Bá Khang", "0912000010", "parent.khang@gmail.com", "Bố", "khang"),
    (11, "Võ Minh Hải", "0912000011", "parent.hai@gmail.com", "Bố", "hai"),
    (12, "Trương Thị Kim Anh", "0912000012", "parent.kimanh@gmail.com", "Mẹ", "kimanh"),
    (13, "Huỳnh Tấn Phát", "0912000013", "parent.phat@gmail.com", "Bố", "phat"),
    (14, "Phan Thị Thu Hà", "0912000014", "parent.thuha@gmail.com", "Mẹ", "thuha"),
    (15, "Lý Văn Sơn", "0912000015", "parent.son@gmail.com", "Bố", "son"),
    (16, "Đinh Ngọc Tú", "0912000016", "parent.tu@gmail.com", "Mẹ", "ngoctu"),
    (17, "Mai Xuân Trường", "0912000017", "parent.truong@gmail.com", "Bố", "truong"),
    (18, "Cao Thị Bích Ngọc", "0912000018", "parent.bichngoc@gmail.com", "Mẹ", "bichngoc"),
    (19, "Tạ Hoàng Long", "0912000019", "parent.long@gmail.com", "Bố", "hoanglong"),
    (20, "Châu Mỹ Duyên", "0912000020", "parent.duyen@gmail.com", "Mẹ", "duyen"),
    (21, "Hồ Văn Bình", "0912000021", "parent.binh@gmail.com", "Bố", "binh"),
    (22, "Vương Thị Hồng Nhung", "0912000022", "parent.nhung@gmail.com", "Mẹ", "nhung"),
    (23, "Lương Thế Vinh", "0912000023", "parent.vinh@gmail.com", "Bố", "vinh"),
    (24, "Kiều Thị Thanh Tâm", "0912000024", "parent.tam@gmail.com", "Mẹ", "thanhtam"),
    (25, "Nguyễn Văn Khoa", "0912000025", "parent.khoa@gmail.com", "Bố", "khoa"),
    (26, "Trần Thị Minh Châu", "0912000026", "parent.chau@gmail.com", "Mẹ", "minhchau"),
    (27, "Lê Quang Huy", "0912000027", "parent.quanghuy@gmail.com", "Bố", "quanghuy"),
    (28, "Phạm Thị Hồng Hạnh", "0912000028", "parent.hanh@gmail.com", "Mẹ", "honghanh"),
    (29, "Vũ Mạnh Cường", "0912000029", "parent.cuong@gmail.com", "Bố", "cuong"),
    (30, "Đoàn Thị Phương Uyên", "0912000030", "parent.uyen@gmail.com", "Mẹ", "uyen"),
    (31, "Bùi Anh Tuấn", "0912000031", "parent.anhtuan@gmail.com", "Bố", "anhtuan"),
    (32, "Hoàng Thị Lan Anh", "0912000032", "parent.lananh@gmail.com", "Mẹ", "lananh"),
    (33, "Đặng Quốc Bảo", "0912000033", "parent.quocbao@gmail.com", "Bố", "quocbao"),
    (34, "Ngô Thị Diệu Linh", "0912000034", "parent.dieulinh@gmail.com", "Mẹ", "dieulinh"),
    (35, "Dương Văn Hiếu", "0912000035", "parent.hieu@gmail.com", "Bố", "hieu"),
    (36, "Tô Thị Thanh Nhàn", "0912000036", "parent.nhan@gmail.com", "Mẹ", "thanhnhan"),
    (37, "Trịnh Công Minh", "0912000037", "parent.congminh@gmail.com", "Bố", "congminh"),
    (38, "Lâm Thị Kim Tuyến", "0912000038", "parent.tuyen@gmail.com", "Mẹ", "kimtuyen"),
    (39, "Hà Quang Trung", "0912000039", "parent.trung@gmail.com", "Bố", "trung"),
    (40, "Nguyễn Thị Kiều Oanh", "0912000040", "parent.oanh@gmail.com", "Mẹ", "oanh"),
    (41, "Phùng Đức Thắng", "0912000041", "parent.thang@gmail.com", "Bố", "thang"),
    (42, "Đào Thị Thu Trang", "0912000042", "parent.trang@gmail.com", "Mẹ", "trang"),
    (43, "Nghiêm Xuân Tú", "0912000043", "parent.xuantu@gmail.com", "Bố", "xuantu"),
    (44, "Tăng Thị Mỹ Lệ", "0912000044", "parent.myle@gmail.com", "Mẹ", "myle"),
    (45, "Quách Văn Tài", "0912000045", "parent.tai@gmail.com", "Bố", "tai"),
    (46, "Chu Thị Bích Phượng", "0912000046", "parent.phuong@gmail.com", "Mẹ", "bichphuong"),
    (47, "Lục Văn Hoàng", "0912000047", "parent.hoang@gmail.com", "Bố", "vanhoang"),
    (48, "Mạc Thị Minh Thư", "0912000048", "parent.thu@gmail.com", "Mẹ", "minhthu"),
    (49, "Thái Bảo Quốc", "0912000049", "parent.quoc@gmail.com", "Bố", "baoquoc"),
    (50, "Âu Dương Thanh Mai", "0912000050", "parent.thanhmai@gmail.com", "Mẹ", "thanhmai"),
    (51, "Khổng Minh Triết", "0912000051", "parent.triet@gmail.com", "Bố", "triet"),
    (52, "Diệp Thị Tuyết Nhi", "0912000052", "parent.tuyetnhi@gmail.com", "Mẹ", "tuyetnhi"),
    (53, "Từ Văn Đạt", "0912000053", "parent.dat@gmail.com", "Bố", "dat"),
    (54, "La Thị Bảo Châu", "0912000054", "parent.baochau@gmail.com", "Mẹ", "baochau"),
    (55, "Sầm Quốc Khánh", "0912000055", "parent.khanh@gmail.com", "Bố", "quockhanh"),
]

# (idx, parent_idx, class_id, full_name, nickname, dob, gender, medical_allergies, care_notes)
# 1..10 giu nguyen hoan toan tu backend/seed.sql; 11..60 giu nguyen tu seed_demo v1
# 5 phu huynh co 2 con khac lop: tuan(1->1,25), nam(2->2,37), hung(3->3,49), thao(4->4,26), dung(6->6,50)
CHILD_SPECS: list[tuple[int, int, uuid.UUID, str, str, date, str, str, str | None]] = [
    # --- Lop Mam A (12 be goc) ---
    (1, 1, CLASS_MAM_A, "Trần Gia Bảo", "Bảo Bảo", date(2021, 3, 15), "male", "Không có", "Bé thích đọc truyện tranh trước giờ ngủ trưa"),
    (2, 2, CLASS_MAM_A, "Lê Ngọc Ánh", "Mèo", date(2021, 5, 20), "female", "Dị ứng đậu phộng", "Tránh tuyệt đối các món có lạc, bơ đậu phộng"),
    (3, 3, CLASS_MAM_A, "Phạm Minh Khang", "Nhím", date(2021, 7, 10), "male", "Dị ứng tôm cua, hải sản", "Thay khẩu phần tôm cua bằng thịt nạc/cá đồng"),
    (4, 4, CLASS_MAM_A, "Vũ Thùy Chi", "Thỏ", date(2021, 9, 12), "female", "Không có", None),
    (5, 5, CLASS_MAM_A, "Đỗ Đức Anh", "Mít", date(2021, 11, 5), "male", "Viêm mũi dị ứng thời tiết", "Nhắc bé đeo khẩu trang khi trời trở gió"),
    (11, 11, CLASS_MAM_A, "Võ Thiên Ân", "Sóc Nâu", date(2021, 2, 11), "male", "Không có", None),
    (12, 12, CLASS_MAM_A, "Trương Bảo Trâm", "Bắp", date(2021, 4, 3), "female", "Dị ứng sữa bò tươi", "Dùng sữa hạt do gia đình gửi kèm"),
    (13, 13, CLASS_MAM_A, "Huỳnh Gia Hưng", "Ken", date(2021, 6, 18), "male", "Không có", None),
    (14, 14, CLASS_MAM_A, "Phan Tuệ Nhi", "Mây", date(2021, 8, 22), "female", "Không có", "Bé ăn chậm, cần động viên nhẹ nhàng"),
    (15, 15, CLASS_MAM_A, "Lý Minh Quân", "Bin", date(2021, 10, 9), "male", "Dị ứng trứng gà", "Không ăn trứng trong bữa sáng và bữa xế"),
    (16, 16, CLASS_MAM_A, "Đinh Hà Liên", "Thốt", date(2021, 12, 1), "female", "Không có", None),
    (17, 17, CLASS_MAM_A, "Mai Đăng Khôi", "Coca", date(2021, 1, 27), "male", "Không có", None),
    # --- Lop Mam B (12 be goc) ---
    (6, 6, CLASS_MAM_B, "Nguyễn Gia Huy", "Bơ", date(2021, 2, 18), "male", "Không có", None),
    (7, 7, CLASS_MAM_B, "Hoàng Bảo Ngọc", "Bông", date(2021, 4, 22), "female", "Dị ứng phấn hoa", "Hạn chế tiếp xúc khu vực bồn hoa nhiều phấn"),
    (8, 8, CLASS_MAM_B, "Bùi Khánh Linh", "Sushi", date(2021, 6, 30), "female", "Không dung nạp lactose", "Uống sữa không lactose vào bữa xế"),
    (9, 9, CLASS_MAM_B, "Dương Tuấn Kiệt", "Sóc", date(2021, 8, 14), "male", "Không có", None),
    (10, 10, CLASS_MAM_B, "Ngô Phương Thảo", "Bé Na", date(2021, 10, 25), "female", "Không có", None),
    (18, 18, CLASS_MAM_B, "Cao Minh Nhật", "Sữa", date(2021, 3, 8), "male", "Không có", None),
    (19, 19, CLASS_MAM_B, "Tạ Ngọc Diệp", "Chip", date(2021, 5, 17), "female", "Không có", None),
    (20, 20, CLASS_MAM_B, "Châu Phúc Thịnh", "Tôm", date(2021, 7, 29), "male", "Dị ứng mực, bạch tuộc", None),
    (21, 21, CLASS_MAM_B, "Hồ An Nhiên", "Cún", date(2021, 9, 4), "female", "Không có", None),
    (22, 22, CLASS_MAM_B, "Vương Quốc Anh", "Leo", date(2021, 11, 19), "male", "Không có", None),
    (23, 23, CLASS_MAM_B, "Lương Thảo My", "Mina", date(2021, 1, 14), "female", "Dị ứng kiwi", None),
    (24, 24, CLASS_MAM_B, "Kiều Hoàng Bách", "Bắp Cải", date(2021, 12, 12), "male", "Không có", None),
    # --- Lop Choi A (12 be goc) ---
    (25, 1, CLASS_CHOI_A, "Trần Gia Hân", "Hân Hân", date(2020, 2, 10), "female", "Không có", "Chị gái của bé Trần Gia Bảo (Mầm A)"),
    (26, 4, CLASS_CHOI_A, "Đặng Minh Quân", "Gấu", date(2020, 4, 15), "male", "Không có", "Anh trai của bé Vũ Thùy Chi (Mầm A)"),
    (27, 25, CLASS_CHOI_A, "Nguyễn Bảo Châu", "Bông Gòn", date(2020, 6, 5), "female", "Dị ứng hải sản có vỏ", None),
    (28, 26, CLASS_CHOI_A, "Trần Minh Triết", "Tít", date(2020, 8, 21), "male", "Không có", None),
    (29, 27, CLASS_CHOI_A, "Lê Phương Nghi", "Nấm", date(2020, 10, 12), "female", "Không có", None),
    (30, 28, CLASS_CHOI_A, "Phạm Đức Thịnh", "Khoai", date(2020, 12, 2), "male", "Không có", None),
    (31, 29, CLASS_CHOI_A, "Vũ Ngọc Hân", "Cam", date(2020, 3, 24), "female", "Dị ứng đậu nành", None),
    (32, 30, CLASS_CHOI_A, "Đoàn Hải Đăng", "Bi", date(2020, 5, 19), "male", "Không có", None),
    (33, 31, CLASS_CHOI_A, "Bùi Gia Linh", "Linh Đan", date(2020, 7, 11), "female", "Không có", None),
    (34, 32, CLASS_CHOI_A, "Hoàng Anh Khoa", "Kaka", date(2020, 9, 28), "male", "Không có", None),
    (35, 33, CLASS_CHOI_A, "Đặng Khả Hân", "Mèo", date(2020, 11, 7), "female", "Dị ứng lông thú", None),
    (36, 34, CLASS_CHOI_A, "Ngô Đức Phúc", "Pooh", date(2020, 1, 30), "male", "Không có", None),
    # --- Lop Choi B (12 be goc) ---
    (37, 2, CLASS_CHOI_B, "Lê Hoàng Phúc", "Cà Rốt", date(2020, 3, 14), "male", "Dị ứng đậu phộng", "Anh trai của bé Lê Ngọc Ánh (Mầm A)"),
    (38, 35, CLASS_CHOI_B, "Dương Bảo An", "Táo", date(2020, 5, 8), "female", "Không có", None),
    (39, 36, CLASS_CHOI_B, "Tô Minh Khôi", "Sumo", date(2020, 7, 22), "male", "Không có", None),
    (40, 37, CLASS_CHOI_B, "Trịnh Ngọc Mai", "Búp Bê", date(2020, 9, 16), "female", "Không có", None),
    (41, 38, CLASS_CHOI_B, "Lâm Gia Bảo", "Tiger", date(2020, 11, 23), "male", "Dị ứng cá thu", None),
    (42, 39, CLASS_CHOI_B, "Hà Minh Anh", "Bơ Sáp", date(2020, 2, 4), "female", "Không có", None),
    (43, 40, CLASS_CHOI_B, "Nguyễn Thiên Phúc", "Sóc Con", date(2020, 4, 29), "male", "Không có", None),
    (44, 41, CLASS_CHOI_B, "Phùng Ngọc Quỳnh", "Dâu", date(2020, 6, 17), "female", "Không có", None),
    (45, 42, CLASS_CHOI_B, "Đào Tuấn Hưng", "Tôm Hùm", date(2020, 8, 9), "male", "Không có", None),
    (46, 43, CLASS_CHOI_B, "Nghiêm Thảo Chi", "Mochi", date(2020, 10, 26), "female", "Không có", None),
    (47, 44, CLASS_CHOI_B, "Tăng Hoàng Nam", "Na", date(2020, 12, 15), "male", "Không có", None),
    (48, 45, CLASS_CHOI_B, "Quách Minh Ngọc", "Bống Bống", date(2020, 1, 20), "female", "Dị ứng thời tiết lạnh", None),
    # --- Lop La A (12 be goc) ---
    (49, 3, CLASS_LA_A, "Phạm Thảo Nhi", "Cốm", date(2019, 3, 6), "female", "Dị ứng hải sản", "Chị gái của bé Phạm Minh Khang (Mầm A)"),
    (50, 6, CLASS_LA_A, "Nguyễn Khánh An", "An An", date(2019, 5, 11), "female", "Không có", "Chị gái của bé Nguyễn Gia Huy (Mầm B)"),
    (51, 46, CLASS_LA_A, "Chu Minh Hiếu", "Hiếu Béo", date(2019, 7, 19), "male", "Không có", None),
    (52, 47, CLASS_LA_A, "Lục Gia Hân", "Suri", date(2019, 9, 2), "female", "Không có", None),
    (53, 48, CLASS_LA_A, "Mạc Đức Anh", "Bin Bon", date(2019, 11, 14), "male", "Dị ứng mật ong", None),
    (54, 49, CLASS_LA_A, "Thái Bảo Thy", "Kẹo", date(2019, 2, 25), "female", "Không có", None),
    (55, 50, CLASS_LA_A, "Âu Minh Quang", "Quang Tèo", date(2019, 4, 18), "male", "Không có", None),
    (56, 51, CLASS_LA_A, "Khổng Ngọc Diệp", "Bánh Mì", date(2019, 6, 27), "female", "Không có", None),
    (57, 52, CLASS_LA_A, "Diệp Hoàng Long", "Rồng Con", date(2019, 8, 5), "male", "Dị ứng thuốc kháng sinh nhóm Penicillin", "Lưu ý đặc biệt với phòng y tế"),
    (58, 53, CLASS_LA_A, "Từ Bảo Trân", "Sò", date(2019, 10, 13), "female", "Không có", None),
    (59, 54, CLASS_LA_A, "La Quốc Việt", "Việt Cồ", date(2019, 12, 21), "male", "Không có", None),
    (60, 55, CLASS_LA_A, "Sầm Thảo Vy", "Mít Mật", date(2019, 1, 9), "female", "Không có", None),
]

# Nguon sinh tu dong 180 be + 180 phu huynh mo rong (idx 61..240 & p_idx 56..235)
_SURNAMES = [
    "Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Huỳnh", "Phan", "Vũ", "Võ", "Đặng",
    "Bùi", "Đỗ", "Hồ", "Ngô", "Dương", "Lý", "Trương", "Đinh", "Đoàn", "Mai",
    "Lâm", "Trịnh", "Tạ", "Châu", "Vương", "Lương", "Cao", "Hà", "Phùng", "Đào",
]
_MALE_GIVEN = [
    "Minh Khôi", "Gia Huy", "Hoàng Nam", "Anh Tuấn", "Đức Minh", "Quốc Bảo",
    "Bảo Long", "Thiên Phúc", "Đăng Khoa", "Tuấn Kiệt", "Hải Đăng", "Nhật Minh",
    "Quang Vinh", "Trung Kiên", "Khánh Duy", "Gia Hưng", "Minh Trí", "Bảo An",
    "Hữu Nghĩa", "Hoàng Quân", "Ngọc Sơn", "Thái Bình", "Phúc Lâm", "Việt Hoàng",
    "Minh Nhật", "Gia Bảo", "Thành Đạt", "Anh Kiệt", "Quốc Huy", "Đức Anh",
    "Tuấn Anh", "Huy Hoàng", "Minh Đức", "Tấn Phát", "Thiên Ân", "Bảo Lâm",
    "Khánh Hưng", "Nguyên Khang", "Vĩnh Khang", "Chí Thanh",
]
_FEMALE_GIVEN = [
    "Ngọc Hân", "Bảo Ngọc", "Khánh Linh", "Thùy Dương", "Minh Anh", "Tuệ Nhi",
    "Phương Thảo", "Gia Hân", "Hà Vy", "Bảo Trâm", "An Nhiên", "Thanh Trúc",
    "Nhã Uyên", "Khả Hân", "Diệu Anh", "Tường Vy", "Thảo My", "Ngọc Diệp",
    "Quỳnh Anh", "Yến Nhi", "Cát Tường", "Mộc Miên", "Hạ Vy", "Ái Linh",
    "Bảo Anh", "Thảo Nhi", "Gia Linh", "Minh Thư", "Khánh An", "Ngọc Ánh",
    "Thanh Hà", "Hoài An", "Tuyết Nhi", "Kiều Anh", "Thùy Linh", "Linh Đan",
    "Trúc Linh", "Phương Nghi", "Bảo Châu", "Nhật Hạ",
]
_MALE_NICKNAMES = [
    "Bắp", "Bin", "Bo", "Bơ", "Cà Phê", "Cáo", "Chíp", "Cò", "Cu Tí", "Đậu",
    "Gạo", "Gấu", "Hổ", "Kem", "Ken", "Khoai", "Kẹo", "Leo", "Mít", "Milo",
    "Mun", "Nấm", "Ốc", "Pin", "Pooh", "Sóc", "Sữa", "Tép", "Tít", "Tôm",
    "Bánh Mì", "Bánh Bao", "Bí Ngô", "Bờm", "Cà Rốt", "Chanh", "Cốm", "Cún",
    "Dừa", "Đu Đủ", "Khoai Tây", "Mật", "Na", "Sư Tử", "Xoài",
]
_FEMALE_NICKNAMES = [
    "Bánh Bao", "Bí Ngô", "Bông", "Bống", "Bơ", "Cam", "Cherry", "Chip", "Cốm", "Cún",
    "Dâu", "Đậu Đỏ", "Gạo", "Hạt Dẻ", "Kẹo", "Kiwi", "Lạc", "Mây", "Mèo", "Mina",
    "Mít", "Mochi", "Na", "Nấm", "Nhím", "Sò", "Su", "Suri", "Thỏ", "Xoài",
    "Bơ Sáp", "Bưởi", "Cà Chua", "Cacao", "Chanh", "Dứa", "Đào", "Kem",
    "Khoai", "Mận", "Milo", "Ổi", "Pudding", "Táo", "Trà Sữa",
]
_PARENT_MALE_GIVEN = [
    "Văn Hùng", "Quốc Tuấn", "Minh Đức", "Hoàng Long", "Thanh Hải", "Anh Dũng",
    "Đức Thắng", "Quang Huy", "Xuân Trường", "Ngọc Sơn", "Trung Hiếu", "Công Minh",
    "Minh Triết", "Hoàng Phúc", "Gia Khánh", "Đức Tài", "Thanh Tùng", "Quốc Việt",
    "Văn Đạt", "Bảo Lâm", "Thái Sơn", "Nhật Quang", "Tuấn Kiệt", "Hải Nam",
    "Anh Khoa", "Trí Dũng", "Hữu Phước", "Chí Thành", "Đăng Khôi", "Thiên Ân",
    "Tấn Lộc", "Khắc Duy", "Vĩnh Hưng", "Bá Kiên", "Mạnh Quân", "Ngọc Thịnh",
    "Phúc An", "Trọng Nghĩa", "Sỹ Nguyên", "Thế Bảo", "Đình Phong", "Khánh Toàn",
    "Việt Cường",
]
_PARENT_FEMALE_GIVEN = [
    "Thị Lan", "Thu Hà", "Ngọc Mai", "Thanh Tâm", "Kim Anh", "Phương Linh",
    "Bích Ngọc", "Minh Châu", "Thùy Trang", "Diệu Hương", "Tuyết Nhi", "Hồng Nhung",
    "Mỹ Duyên", "Lan Phương", "Thanh Vân", "Ngọc Bích", "Thu Thủy", "Kim Oanh",
    "Phương Thảo", "Minh Nguyệt", "Thùy Dung", "Khánh Vân", "Bảo Yến", "Ánh Tuyết",
    "Quỳnh Như", "Hồng Hạnh", "Hoài Thu", "Ngọc Diệp", "Thanh Thúy", "Thảo Vy",
    "Yến Chi", "Cẩm Tú", "Kiều Diễm", "Mai Trinh", "Tường Vi", "Gia Hân",
    "Mỹ Lệ", "Thanh Hiền", "Bích Trâm", "Ngọc Quyên", "Hải Yến", "Thu Uyên",
    "Kim Ngân",
]
_ALLERGY_PROFILES: list[tuple[str, str | None]] = [
    ("Dị ứng tôm, hải sản có vỏ", "Thay thế món hải sản bằng thịt nạc hoặc cá đồng"),
    ("Dị ứng đậu phộng", "Tránh tuyệt đối các món có lạc và dầu đậu phộng"),
    ("Không dung nạp lactose", "Dùng sữa hạt hoặc sữa không lactose vào bữa xế"),
    ("Dị ứng trứng gà", "Không dùng trứng trong khẩu phần bữa sáng và bữa xế"),
    ("Dị ứng thời tiết giao mùa", "Nhắc bé giữ ấm cổ và uống nhiều nước ấm"),
    ("Dị ứng sữa bò tươi", "Gia đình gửi sữa hạt riêng hàng ngày"),
]

# Giu nguyen 14 be bo sung lop Mam A (c_idx 61..74) khop 100% voi Postgres online
_MAM_A_EXTRA_SPECS: list[tuple[int, str, str, int, int, str]] = [
    (61, "Vũ Ngọc Diệp", "Bống", 6, 23, "female"),
    (62, "Đinh Hạ Vy", "Cherry", 12, 6, "female"),
    (63, "Hà Thùy Dương", "Cún Nhỏ", 6, 16, "female"),
    (64, "Vũ Hà Vy", "Mimi", 12, 26, "female"),
    (65, "Đinh Khả Hân", "Kiwi", 6, 9, "female"),
    (66, "Hà Quỳnh Anh", "Gấu Nhỏ", 12, 19, "female"),
    (67, "Vũ Ái Linh", "Mochi", 6, 2, "female"),
    (68, "Đinh Minh Anh", "Gege", 12, 12, "female"),
    (69, "Hà Bảo Trâm", "Suri Nhỏ", 6, 22, "female"),
    (70, "Vũ Diệu Anh", "Bánh Bao", 12, 5, "female"),
    (71, "Đinh Yến Nhi", "Béo", 6, 15, "female"),
    (72, "Hà Ngọc Hân", "Bún", 12, 25, "female"),
    (73, "Vũ Tuệ Nhi", "Cún", 6, 8, "female"),
    (74, "Đinh An Nhiên", "Gạo", 12, 18, "female"),
]


def _slug_tokens(full_name: str) -> list[str]:
    """Chuyen ho ten tieng Viet thanh danh sach token ASCII thuong (khong dau)."""
    normalized = unicodedata.normalize("NFKD", full_name.replace("đ", "d").replace("Đ", "D"))
    ascii_only = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return [tok for tok in "".join(ch.lower() if ch.isalnum() else " " for ch in ascii_only).split() if tok]


def _assign_parent_accounts(
    all_parent_specs: list[tuple[int, str, str, str, str, str]],
    reserved_usernames: set[str],
) -> list[tuple[int, str, str, str, str, str]]:
    """Sinh username theo ten cho phu huynh (p_idx > 10): khong trung thi chi lay ten, trung thi them ten dem."""
    given_counts: dict[str, int] = {}
    mid1_counts: dict[str, int] = {}
    mid2_counts: dict[str, int] = {}

    for _, full_name, *_ in all_parent_specs:
        tokens = _slug_tokens(full_name)
        if not tokens:
            continue
        given_counts[tokens[-1]] = given_counts.get(tokens[-1], 0) + 1
        if len(tokens) >= 2:
            mid1 = "".join(tokens[-2:])
            mid1_counts[mid1] = mid1_counts.get(mid1, 0) + 1
        if len(tokens) >= 3:
            mid2 = "".join(tokens[-3:])
            mid2_counts[mid2] = mid2_counts.get(mid2, 0) + 1

    used_usernames = set(reserved_usernames)
    used_emails: set[str] = {email for p_idx, _, _, email, _, _ in all_parent_specs if p_idx <= 55 and email}
    result: list[tuple[int, str, str, str, str, str]] = []

    for p_idx, full_name, phone, email, rel, orig_username in all_parent_specs:
        if p_idx <= 10:
            used_usernames.add(orig_username)
            result.append((p_idx, full_name, phone, email, rel, orig_username))
            continue

        tokens = _slug_tokens(full_name)
        given = tokens[-1]
        mid1 = "".join(tokens[-2:]) if len(tokens) >= 2 else given
        mid2 = "".join(tokens[-3:]) if len(tokens) >= 3 else mid1
        full_slug = "".join(tokens)

        chosen: str | None = None
        if given_counts.get(given, 0) == 1 and given not in used_usernames:
            chosen = given
        elif len(tokens) >= 2 and mid1_counts.get(mid1, 0) == 1 and mid1 not in used_usernames:
            chosen = mid1
        elif len(tokens) >= 3 and mid2_counts.get(mid2, 0) == 1 and mid2 not in used_usernames:
            chosen = mid2
        elif full_slug not in used_usernames:
            chosen = full_slug
        else:
            suffix = 2
            while f"{full_slug}{suffix}" in used_usernames:
                suffix += 1
            chosen = f"{full_slug}{suffix}"

        used_usernames.add(chosen)

        if p_idx <= 55 and email:
            final_email = email
        else:
            cand_email = f"parent.{chosen}@gmail.com"
            if cand_email in used_emails:
                cand_email = f"parent.{chosen}{p_idx}@gmail.com"
            used_emails.add(cand_email)
            final_email = cand_email

        result.append((p_idx, full_name, phone, final_email, rel, chosen))

    return result


def _generate_extra_families(
    class_grades: dict[uuid.UUID, str],
    ref_today: date,
) -> tuple[list[tuple[int, str, str, str, str, str]], list[tuple[int, int, uuid.UUID, str, str, date, str, str, str | None]]]:
    """Sinh deterministic 252 phu huynh (56..307) + 252 be (61..312), dam bao khong trung ho ten, biet danh trong lop va can bang gioi tinh."""
    existing_per_class: dict[uuid.UUID, int] = {}
    used_nicknames_by_class: dict[uuid.UUID, set[str]] = {cid: set() for cid in CLASS_TARGET_SIZES}
    for _, _, cid, _, nick, *_ in CHILD_SPECS:
        existing_per_class[cid] = existing_per_class.get(cid, 0) + 1
        used_nicknames_by_class.setdefault(cid, set()).add(nick)

    used_parent_names: set[str] = {p[1] for p in PARENT_SPECS}
    used_child_names: set[str] = {c[3] for c in CHILD_SPECS}

    grade_birth_year = {
        "Mầm": ref_today.year - 3,
        "Chồi": ref_today.year - 4,
        "Lá": ref_today.year - 5,
    }
    extra_parents: list[tuple[int, str, str, str, str, str]] = []
    extra_children: list[tuple[int, int, uuid.UUID, str, str, date, str, str, str | None]] = []

    p_idx = 55
    c_idx = 60
    class_order = [
        CLASS_MAM_A,
        CLASS_MAM_B,
        CLASS_CHOI_A,
        CLASS_CHOI_B,
        CLASS_LA_A,
        CLASS_MAM_C,
        CLASS_CHOI_C,
        CLASS_CHOI_D,
        CLASS_LA_B,
        CLASS_LA_C,
    ]

    def _pick_unique_parent_name(preferred_surname: str, rel: str, seed_val: int) -> str:
        p_pool = _PARENT_MALE_GIVEN if rel == "Bố" else _PARENT_FEMALE_GIVEN
        n_p = len(p_pool)
        for attempt in range(n_p):
            p_given = p_pool[(seed_val + attempt) % n_p]
            cand = f"{preferred_surname} {p_given}"
            if cand not in used_parent_names:
                used_parent_names.add(cand)
                return cand
        for s_off in range(len(_SURNAMES)):
            alt_surname = _SURNAMES[(seed_val + s_off) % len(_SURNAMES)]
            for attempt in range(n_p):
                p_given = p_pool[(seed_val + attempt) % n_p]
                cand = f"{alt_surname} {p_given}"
                if cand not in used_parent_names:
                    used_parent_names.add(cand)
                    return cand
        raise ValueError(f"Het to hop ten phu huynh duy nhat cho p_idx={p_idx}")

    for class_pos, cid in enumerate(class_order):
        needed = CLASS_TARGET_SIZES[cid] - existing_per_class.get(cid, 0)
        birth_year = grade_birth_year.get(class_grades[cid], 2021)
        class_nicks = used_nicknames_by_class[cid]

        if cid == CLASS_MAM_A:
            assert needed == len(_MAM_A_EXTRA_SPECS)
            for spec_idx, child_name, nickname, month, day, gender in _MAM_A_EXTRA_SPECS:
                p_idx += 1
                c_idx += 1
                assert c_idx == spec_idx
                used_child_names.add(child_name)
                class_nicks.add(nickname)
                surname = child_name.split()[0]
                dob = date(birth_year, month, day)
                if c_idx % 7 == 0:
                    allergies, care_notes = _ALLERGY_PROFILES[c_idx % len(_ALLERGY_PROFILES)]
                else:
                    allergies, care_notes = "Không có", None

                rel = "Bố" if p_idx % 2 == 1 else "Mẹ"
                parent_name = _pick_unique_parent_name(surname, rel, p_idx * 5 + class_pos * 7)
                extra_parents.append((p_idx, parent_name, f"0912{p_idx:06d}", "", rel, ""))
                extra_children.append((c_idx, p_idx, cid, child_name, nickname, dob, gender, allergies, care_notes))
            continue

        for slot in range(needed):
            p_idx += 1
            c_idx += 1
            gender = "male" if c_idx % 2 == 0 else "female"
            given_pool = _MALE_GIVEN if gender == "male" else _FEMALE_GIVEN
            nick_pool = _MALE_NICKNAMES if gender == "male" else _FEMALE_NICKNAMES

            n_sur = len(_SURNAMES)
            n_giv = len(given_pool)
            child_name = ""
            surname = _SURNAMES[0]
            for attempt in range(n_sur * n_giv):
                s_idx = (c_idx * 7 + class_pos * 11 + attempt) % n_sur
                g_idx = (c_idx * 5 + class_pos * 13 + attempt * 3 + (attempt // n_sur)) % n_giv
                cand_sur = _SURNAMES[s_idx]
                cand_name = f"{cand_sur} {given_pool[g_idx]}"
                if cand_name not in used_child_names:
                    surname = cand_sur
                    child_name = cand_name
                    used_child_names.add(cand_name)
                    break
            if not child_name:
                raise ValueError(f"Het to hop ten hoc sinh duy nhat cho c_idx={c_idx}")

            n_nick = len(nick_pool)
            nickname = ""
            for offset in range(n_nick):
                cand_nick = nick_pool[(c_idx * 7 + slot * 3 + offset) % n_nick]
                if cand_nick not in class_nicks:
                    nickname = cand_nick
                    break
            if not nickname:
                for suffix in ("Nhỏ", "Con"):
                    for offset in range(n_nick):
                        cand_nick = f"{nick_pool[(c_idx * 7 + offset) % n_nick]} {suffix}"
                        if cand_nick not in class_nicks:
                            nickname = cand_nick
                            break
                    if nickname:
                        break
            class_nicks.add(nickname)

            month = ((c_idx * 5 + slot) % 12) + 1
            day = ((c_idx * 7 + slot * 3) % 27) + 1
            dob = date(birth_year, month, day)

            if c_idx % 7 == 0:
                allergies, care_notes = _ALLERGY_PROFILES[c_idx % len(_ALLERGY_PROFILES)]
            else:
                allergies, care_notes = "Không có", None

            rel = "Bố" if p_idx % 2 == 1 else "Mẹ"
            parent_name = _pick_unique_parent_name(surname, rel, p_idx * 5 + class_pos * 7)

            extra_parents.append((p_idx, parent_name, f"0912{p_idx:06d}", "", rel, ""))
            extra_children.append((c_idx, p_idx, cid, child_name, nickname, dob, gender, allergies, care_notes))

    return extra_parents, extra_children


# ---------------------------------------------------------------------------
# Thoi khoa bieu & Phong hoc (600 tiet = 10 lop x 5 ngay x 12 tiet)
# ---------------------------------------------------------------------------

TIME_SLOT_SPECS: list[tuple[int, str, str, str]] = [
    (1, "7h00 - 7h30", "07:00", "07:30"),
    (2, "7h30 - 8h00", "07:30", "08:00"),
    (3, "8h10 - 8h40", "08:10", "08:40"),
    (4, "8h40 - 9h00", "08:40", "09:00"),
    (5, "9h00 - 9h45", "09:00", "09:45"),
    (6, "9h45 - 10h30", "09:45", "10:30"),
    (7, "10h30 - 11h30", "10:30", "11:30"),
    (8, "11h30 - 14h00", "11:30", "14:00"),
    (9, "14h00 - 14h30", "14:00", "14:30"),
    (10, "14h30 - 15h00", "14:30", "15:00"),
    (11, "15h00 - 16h00", "15:00", "16:00"),
    (12, "16h00 - 17h00", "16:00", "17:00"),
]

SUBJECT_SPECS: list[tuple[uuid.UUID, str, str, str, str]] = [
    (SUBJ_REC, "Đón & Trả trẻ", "REC", "#FF9800", "Đón trẻ, quản chơi tự do, trao đổi phụ huynh"),
    (SUBJ_PHY, "Thể dục & Vận động", "PHY", "#4CAF50", "Thể dục buổi sáng, vận động thể chất"),
    (SUBJ_MEAL, "Ăn uống", "MEAL", "#FF5722", "Ăn sáng, ăn giữa giờ, ăn trưa, ăn xế"),
    (SUBJ_VIE, "Tiếng Việt", "VIE", "#2196F3", "Rèn luyện kỹ năng ngôn ngữ Tiếng Việt, làm quen chữ cái và kể chuyện"),
    (SUBJ_ART, "Mỹ thuật & Tạo hình", "ART", "#E91E63", "Vẽ tranh, nặn đất màu, dán giấy"),
    (SUBJ_MUS, "Âm nhạc & Vận động", "MUS", "#9C27B0", "Hát, nghe nhạc, vận động theo nhạc"),
    (SUBJ_PLAY, "Vui chơi & Ngoài trời", "PLAY", "#00BCD4", "Hoạt động vui chơi góc, vận động ngoài trời, quan sát tự nhiên"),
    (SUBJ_SLEEP, "Vệ sinh & Ngủ trưa", "SLEEP", "#607D8B", "Vệ sinh cá nhân, rửa tay, ngủ trưa"),
    (SUBJ_SKI, "Kỹ năng sống", "SKI", "#8BC34A", "Rèn luyện kỹ năng tự phục vụ, giao tiếp lễ phép"),
]

# (idx, class_id, name, room_type, capacity, is_shared)
ROOM_SPECS: list[tuple[int, uuid.UUID | None, str, str, int, bool]] = [
    (1, CLASS_MAM_A, "Phòng học Mầm A", "CLASSROOM", 28, False),
    (2, CLASS_MAM_B, "Phòng học Mầm B", "CLASSROOM", 28, False),
    (3, None, "Phòng Mỹ thuật & Tạo hình", "FUNCTIONAL", 38, False),
    (4, None, "Phòng Âm nhạc & Vận động", "FUNCTIONAL", 38, False),
    (5, None, "Phòng Thể chất & Đa năng", "FUNCTIONAL", 38, False),
    (6, None, "Phòng Tin học / Đa phương tiện", "FUNCTIONAL", 38, False),
    (7, None, "Sân cỏ", "OUTDOOR", 60, True),
    (8, None, "Sân trường", "OUTDOOR", 100, True),
    (9, None, "Khu vui chơi cát nước", "OUTDOOR", 40, True),
    (10, None, "Vườn cổ tích & Khám phá", "OUTDOOR", 40, True),
    (11, None, "Nhà ăn & Bếp bán trú", "COMMON", 80, True),
    (12, None, "Phòng y tế", "COMMON", 10, True),
    # 3 phong rieng tu seed_demo v1
    (13, CLASS_CHOI_A, "Phòng học Chồi A", "CLASSROOM", 33, False),
    (14, CLASS_CHOI_B, "Phòng học Chồi B", "CLASSROOM", 33, False),
    (15, CLASS_LA_A, "Phòng học Lá A", "CLASSROOM", 38, False),
    # 5 phong rieng cho 5 lop moi
    (16, CLASS_MAM_C, "Phòng học Mầm C", "CLASSROOM", 28, False),
    (17, CLASS_CHOI_C, "Phòng học Chồi C", "CLASSROOM", 33, False),
    (18, CLASS_CHOI_D, "Phòng học Chồi D", "CLASSROOM", 33, False),
    (19, CLASS_LA_B, "Phòng học Lá B", "CLASSROOM", 38, False),
    (20, CLASS_LA_C, "Phòng học Lá C", "CLASSROOM", 38, False),
]

# Slot 3 (8h10 - 8h40) cua 10 lop tu Thu 2..Thu 6 — dam bao khong trung phong chuc nang!
SLOT3_CURRICULUM: dict[tuple[uuid.UUID, int], tuple[uuid.UUID, str, str, str]] = {
    # Mam A (giu nguyen y het backend/seed.sql)
    (CLASS_MAM_A, 2): (SUBJ_VIE, "Hoạt động có chủ đích", "Giáo viên tổ chức giờ học rèn luyện kỹ năng Tiếng Việt cho trẻ theo kế hoạch chương trình giáo dục độ tuổi", "Phòng học Mầm A"),
    (CLASS_MAM_A, 3): (SUBJ_ART, "Hoạt động có chủ đích (Mỹ thuật)", "Giáo viên tổ chức giờ học vẽ tranh nét đơn giản và nặn đất màu", "Phòng Mỹ thuật & Tạo hình"),
    (CLASS_MAM_A, 4): (SUBJ_MUS, "Hoạt động có chủ đích (Âm nhạc)", "Giáo viên tổ chức giờ học hát và vận động nhịp điệu", "Phòng Âm nhạc & Vận động"),
    (CLASS_MAM_A, 5): (SUBJ_SKI, "Hoạt động có chủ đích (Kỹ năng)", "Rèn luyện kỹ năng rửa tay đúng cách và xếp hàng trật tự", "Phòng học Mầm A"),
    (CLASS_MAM_A, 6): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Giáo viên tổ chức đọc truyện cổ tích Tiếng Việt và kể chuyện theo tranh", "Phòng học Mầm A"),
    # Mam B (giu nguyen y het backend/seed.sql)
    (CLASS_MAM_B, 2): (SUBJ_SKI, "Hoạt động có chủ đích (Kỹ năng)", "Rèn luyện kỹ năng chào hỏi, cất dép và đồ dùng ngăn nắp", "Phòng học Mầm B"),
    (CLASS_MAM_B, 3): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Rèn luyện kỹ năng nghe nói Tiếng Việt và làm quen các sự vật xung quanh", "Phòng học Mầm B"),
    (CLASS_MAM_B, 4): (SUBJ_ART, "Hoạt động có chủ đích (Mỹ thuật)", "Giáo viên tổ chức giờ học vẽ tranh và tạo hình thủ công", "Phòng Mỹ thuật & Tạo hình"),
    (CLASS_MAM_B, 5): (SUBJ_MUS, "Hoạt động có chủ đích (Âm nhạc)", "Giáo viên tổ chức giờ học hát và làm quen các nhạc cụ gõ", "Phòng Âm nhạc & Vận động"),
    (CLASS_MAM_B, 6): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Giáo viên tổ chức đọc truyện cổ tích Tiếng Việt và kể chuyện theo tranh", "Phòng học Mầm B"),
    # Choi A
    (CLASS_CHOI_A, 2): (SUBJ_ART, "Hoạt động có chủ đích (Mỹ thuật)", "Cắt dán hình học và tô màu bức tranh gia đình", "Phòng Mỹ thuật & Tạo hình"),
    (CLASS_CHOI_A, 3): (SUBJ_MUS, "Hoạt động có chủ đích (Âm nhạc)", "Tập hát múa theo chủ đề thiên nhiên và gõ phách nhịp", "Phòng Âm nhạc & Vận động"),
    (CLASS_CHOI_A, 4): (SUBJ_PHY, "Hoạt động có chủ đích (Thể chất)", "Bật xa 30cm, đi thăng bằng trên vạch thẳng và trò chơi tiếp sức", "Phòng Thể chất & Đa năng"),
    (CLASS_CHOI_A, 5): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Làm quen chữ cái O, Ô, Ơ và kể chuyện sáng tạo theo tranh", "Phòng học Chồi A"),
    (CLASS_CHOI_A, 6): (SUBJ_SKI, "Hoạt động có chủ đích (Kỹ năng)", "Thực hành tự gấp quần áo, giữ vệ sinh góc học tập", "Phòng học Chồi A"),
    # Choi B
    (CLASS_CHOI_B, 2): (SUBJ_MUS, "Hoạt động có chủ đích (Âm nhạc)", "Nghe nhạc dân ca và vận động minh họa theo giai điệu", "Phòng Âm nhạc & Vận động"),
    (CLASS_CHOI_B, 3): (SUBJ_SKI, "Hoạt động có chủ đích (Kỹ năng)", "Kỹ năng hợp tác nhóm và chia sẻ đồ chơi cùng bạn", "Phòng học Chồi B"),
    (CLASS_CHOI_B, 4): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Đọc đồng dao, phân biệt thanh điệu và mở rộng vốn từ", "Phòng học Chồi B"),
    (CLASS_CHOI_B, 5): (SUBJ_ART, "Hoạt động có chủ đích (Mỹ thuật)", "Nặn con vật quen thuộc và trang trí khung ảnh", "Phòng Mỹ thuật & Tạo hình"),
    (CLASS_CHOI_B, 6): (SUBJ_PHY, "Hoạt động có chủ đích (Thể chất)", "Ném bóng vào rổ và vượt chướng ngại vật an toàn", "Phòng Thể chất & Đa năng"),
    # La A
    (CLASS_LA_A, 2): (SUBJ_PHY, "Hoạt động có chủ đích (Thể chất)", "Chạy thay đổi tốc độ theo hiệu lệnh và nhảy lò cò", "Phòng Thể chất & Đa năng"),
    (CLASS_LA_A, 3): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Nhận biết chữ cái, ghép vần đơn giản chuẩn bị vào lớp 1", "Phòng học Lá A"),
    (CLASS_LA_A, 4): (SUBJ_SKI, "Hoạt động có chủ đích (Kỹ năng)", "Kỹ năng phòng tránh nguy hiểm và gọi người lớn khi cần trợ giúp", "Phòng học Lá A"),
    (CLASS_LA_A, 5): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Tập tô nét cơ bản và kể lại câu chuyện đã nghe", "Phòng học Lá A"),
    (CLASS_LA_A, 6): (SUBJ_ART, "Hoạt động có chủ đích (Mỹ thuật)", "Xé dán phong cảnh quê hương và pha màu nước", "Phòng Mỹ thuật & Tạo hình"),
    # Mam C (phong hoc Mam C + Tin hoc Thu 2)
    (CLASS_MAM_C, 2): (SUBJ_PLAY, "Hoạt động có chủ đích (Khám phá số)", "Trò chơi tương tác nhận biết màu sắc và hình khối trên màn hình lớn", "Phòng Tin học / Đa phương tiện"),
    (CLASS_MAM_C, 3): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Nghe kể chuyện Chú Gà Trống và tập phát âm tròn vành rõ chữ", "Phòng học Mầm C"),
    (CLASS_MAM_C, 4): (SUBJ_SKI, "Hoạt động có chủ đích (Kỹ năng)", "Tập tự xúc ăn gọn gàng và cất khăn lau mặt đúng chỗ", "Phòng học Mầm C"),
    (CLASS_MAM_C, 5): (SUBJ_ART, "Hoạt động có chủ đích (Tạo hình)", "Xếp dán hoa nhiều màu và nặn quả tròn đơn giản", "Phòng học Mầm C"),
    (CLASS_MAM_C, 6): (SUBJ_MUS, "Hoạt động có chủ đích (Âm nhạc)", "Hát múa theo nhịp bài Cháu Yêu Bà và gõ phách gỗ", "Phòng Âm nhạc & Vận động"),
    # Choi C (phong hoc Choi C + The chat Thu 3 + Tin hoc Thu 4)
    (CLASS_CHOI_C, 2): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Đọc thơ về gia đình và mở rộng vốn từ miêu tả", "Phòng học Chồi C"),
    (CLASS_CHOI_C, 3): (SUBJ_PHY, "Hoạt động có chủ đích (Thể chất)", "Trò chơi vượt chướng ngại vật và chuyền bóng theo hàng", "Phòng Thể chất & Đa năng"),
    (CLASS_CHOI_C, 4): (SUBJ_PLAY, "Hoạt động có chủ đích (Khám phá)", "Xem phim khoa học thiếu nhi về thế giới động vật", "Phòng Tin học / Đa phương tiện"),
    (CLASS_CHOI_C, 5): (SUBJ_SKI, "Hoạt động có chủ đích (Kỹ năng)", "Thực hành kỹ năng giao tiếp lễ phép và nói lời cảm ơn", "Phòng học Chồi C"),
    (CLASS_CHOI_C, 6): (SUBJ_ART, "Hoạt động có chủ đích (Mỹ thuật)", "Vẽ tranh chủ đề ngôi trường mầm non yêu dấu", "Phòng học Chồi C"),
    # Choi D (phong hoc Choi D + Tin hoc Thu 3 + The chat Thu 5)
    (CLASS_CHOI_D, 2): (SUBJ_SKI, "Hoạt động có chủ đích (Kỹ năng)", "Tập xếp đồ dùng học tập gọn gàng và hợp tác nhóm", "Phòng học Chồi D"),
    (CLASS_CHOI_D, 3): (SUBJ_PLAY, "Hoạt động có chủ đích (Khám phá)", "Ghép hình logic và phân loại sự vật trên bảng tương tác", "Phòng Tin học / Đa phương tiện"),
    (CLASS_CHOI_D, 4): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Nhận diện chữ cái E, Ê và kể lại câu chuyện theo tranh", "Phòng học Chồi D"),
    (CLASS_CHOI_D, 5): (SUBJ_PHY, "Hoạt động có chủ đích (Thể chất)", "Bật nhảy liên tục qua 5 vòng và giữ thăng bằng", "Phòng Thể chất & Đa năng"),
    (CLASS_CHOI_D, 6): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Đọc đồng dao vui và phân biệt âm đầu gần giống nhau", "Phòng học Chồi D"),
    # La B (phong hoc La B + Tin hoc Thu 5)
    (CLASS_LA_B, 2): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Tập ghép vần đơn giản và nhận diện bảng chữ cái Tiếng Việt", "Phòng học Lá B"),
    (CLASS_LA_B, 3): (SUBJ_SKI, "Hoạt động có chủ đích (Kỹ năng)", "Kỹ năng tự phục vụ và chuẩn bị tâm thế vào lớp 1", "Phòng học Lá B"),
    (CLASS_LA_B, 4): (SUBJ_ART, "Hoạt động có chủ đích (Tạo hình)", "Cắt dán mô hình đồng hồ và tô màu sáng tạo", "Phòng học Lá B"),
    (CLASS_LA_B, 5): (SUBJ_PLAY, "Hoạt động có chủ đích (Toán - Tin)", "Làm quen phép đếm trong phạm vi 20 qua trò chơi tương tác", "Phòng Tin học / Đa phương tiện"),
    (CLASS_LA_B, 6): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Tập tô nét thanh nét đậm và kể chuyện sáng tạo", "Phòng học Lá B"),
    # La C (phong hoc La C + Tin hoc Thu 6)
    (CLASS_LA_C, 2): (SUBJ_ART, "Hoạt động có chủ đích (Tạo hình)", "Vẽ tranh phong cảnh thiên nhiên bốn mùa", "Phòng học Lá C"),
    (CLASS_LA_C, 3): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Đọc diễn cảm bài thơ ngắn và nhận biết dấu thanh", "Phòng học Lá C"),
    (CLASS_LA_C, 4): (SUBJ_SKI, "Hoạt động có chủ đích (Kỹ năng)", "Kỹ năng xử lý tình huống khi đi lạc và nhớ số điện thoại bố mẹ", "Phòng học Lá C"),
    (CLASS_LA_C, 5): (SUBJ_VIE, "Hoạt động có chủ đích (Tiếng Việt)", "Hoàn thành bài tập nối chữ cái với hình ảnh tương ứng", "Phòng học Lá C"),
    (CLASS_LA_C, 6): (SUBJ_PLAY, "Hoạt động có chủ đích (Khám phá)", "Trò chơi tư duy logic và quan sát thế giới tự nhiên", "Phòng Tin học / Đa phương tiện"),
}

# Phan bo phong chuc nang o Slot 5 (09:00-09:45) cho 5 lop moi (cac lop cu dung phong rieng)
_SLOT5_FUNCTIONAL_OVERRIDES: dict[tuple[uuid.UUID, int], tuple[uuid.UUID, str, str, str]] = {
    (CLASS_MAM_C, 3): (SUBJ_ART, "Hoạt động tạo hình", "Nặn đất màu và vẽ nét cơ bản tại phòng Mỹ thuật", "Phòng Mỹ thuật & Tạo hình"),
    (CLASS_CHOI_C, 2): (SUBJ_MUS, "Cảm thụ âm nhạc", "Vận động theo nhịp điệu bài hát thiếu nhi", "Phòng Âm nhạc & Vận động"),
    (CLASS_CHOI_D, 4): (SUBJ_PHY, "Vận động cơ bản", "Trò chơi vận động phối hợp tay mắt", "Phòng Thể chất & Đa năng"),
    (CLASS_LA_B, 5): (SUBJ_ART, "Hoạt động tạo hình", "Sáng tạo tranh xé dán từ giấy màu", "Phòng Mỹ thuật & Tạo hình"),
    (CLASS_LA_C, 4): (SUBJ_MUS, "Cảm thụ âm nhạc", "Hát tập thể và làm quen nhạc cụ gõ", "Phòng Âm nhạc & Vận động"),
}


# ---------------------------------------------------------------------------
# Data container & Calendar Helpers
# ---------------------------------------------------------------------------


@dataclass
class SeedDataset:
    schools: list[School]
    classes: list[Class_]
    teachers: list[Teacher]
    parents: list[Parent]
    users: list[User]
    children: list[Child]
    parent_children: list[ParentChild]
    time_slots: list[TimeSlot]
    subjects: list[Subject]
    rooms: list[Room]
    class_schedules: list[ClassSchedule]
    voice_recording_sessions: list[VoiceRecordingSession]
    voice_records: list[VoiceRecord]
    class_broadcast_reports: list[ClassBroadcastReport]
    daily_reports: list[DailyReport]
    activity_entries: list[ActivityEntry]
    report_responses: list[ReportResponse]
    attendance_records: list[AttendanceRecord]
    leave_requests: list[LeaveRequest]
    health_examinations: list[HealthExamination]
    health_incidents: list[HealthIncident]
    bug_reports: list[BugReport]
    bug_report_attachments: list[BugReportAttachment]
    bug_report_histories: list[BugReportHistory]


def _school_days(start_date: date, end_date: date) -> list[date]:
    """Tra ve danh sach cac ngay di hoc (Thu 2..Thu 6, tru Quoc khanh 02/09)."""
    days: list[date] = []
    cur = start_date
    while cur <= end_date:
        if cur.weekday() < 5 and not (cur.month == 9 and cur.day == 2):
            days.append(cur)
        cur += timedelta(days=1)
    return days


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------


def _build_schedules(now: datetime) -> list[ClassSchedule]:
    """Xay dung 600 tiet TKB tuong minh cho 10 lop (Thu 2..Thu 6, 12 tiet/ngay)."""
    class_meta = [
        (CLASS_MAM_A, "fa000000", TEACHER_MAI, "Phòng học Mầm A"),
        (CLASS_MAM_B, "fb000000", TEACHER_LAN, "Phòng học Mầm B"),
        (CLASS_CHOI_A, "fc000000", TEACHER_HUONG, "Phòng học Chồi A"),
        (CLASS_CHOI_B, "fd000000", TEACHER_THAO, "Phòng học Chồi B"),
        (CLASS_LA_A, "fe000000", TEACHER_NGOC, "Phòng học Lá A"),
        (CLASS_MAM_C, "f1000000", TEACHER_PHUONG, "Phòng học Mầm C"),
        (CLASS_CHOI_C, "f2000000", TEACHER_TRANG, "Phòng học Chồi C"),
        (CLASS_CHOI_D, "f3000000", TEACHER_LINH, "Phòng học Chồi D"),
        (CLASS_LA_B, "f4000000", TEACHER_HA, "Phòng học Lá B"),
        (CLASS_LA_C, "f5000000", TEACHER_VY, "Phòng học Lá C"),
    ]
    schedules: list[ClassSchedule] = []
    for class_id, uuid_prefix, teacher_id, home_room in class_meta:
        for day in range(2, 7):
            s3_subj, s3_act, s3_content, s3_room = SLOT3_CURRICULUM[(class_id, day)]
            s5_override = _SLOT5_FUNCTIONAL_OVERRIDES.get((class_id, day))
            if s5_override:
                s5_subj, s5_act, s5_content, s5_room = s5_override
            else:
                s5_subj = SUBJ_PLAY
                s5_act = "Hoạt động vui chơi"
                s5_content = "Giáo viên tổ chức cho trẻ hoạt động vui chơi theo kế hoạch"
                s5_room = home_room

            day_rows: list[tuple[int, uuid.UUID, str, str, str]] = [
                (1, SUBJ_REC, "Đón trẻ", "Cô quản trẻ chơi tự do. Cô trao đổi với phụ huynh những thông tin cần thiết", home_room),
                (2, SUBJ_PHY, "Tập thể dục - Ăn sáng", "7h30 Thể dục buổi sáng. 7h40 Ăn sáng", "Sân trường"),
                (3, s3_subj, s3_act, s3_content, s3_room),
                (4, SUBJ_MEAL, "Ăn giữa giờ - Vệ sinh", "Trẻ uống nước trái cây hoặc ăn nhẹ giữa giờ. Trẻ đi vệ sinh", home_room),
                (5, s5_subj, s5_act, s5_content, s5_room),
                (6, SUBJ_PLAY, "Hoạt động ngoài trời", "Vận động phát triển thể chất, trò chơi dân gian. Quan sát các hiện tượng tự nhiên và thiên nhiên", "Sân cỏ"),
                (7, SUBJ_MEAL, "Ăn trưa", "Trẻ vệ sinh, rửa tay và ăn cơm trưa", home_room),
                (8, SUBJ_SLEEP, "Ngủ trưa", "Trẻ vệ sinh cá nhân, thay đồ và ngủ trưa", home_room),
                (9, SUBJ_PHY, "Hoạt động nhẹ", "Trẻ thức giấc, vận động nhẹ theo nhạc", home_room),
                (10, SUBJ_MEAL, "Ăn xế", "Trẻ ăn xế. Vệ sinh sau giờ ăn xế", home_room),
                (11, SUBJ_PLAY, "Sinh hoạt ngoại khóa - Hoạt động vui chơi", "Trẻ tham gia các hoạt động ngoại khóa, phát triển năng khiếu - Giáo viên tổ chức cho trẻ sinh hoạt vui chơi theo kế hoạch", "Sân trường"),
                (12, SUBJ_REC, "Trả trẻ", "Cô quản trẻ chơi tự do. Cô trao đổi với phụ huynh những sinh hoạt trong ngày của trẻ tại nhóm lớp", home_room),
            ]
            for slot_idx, subj_id, act_name, content, room_name in day_rows:
                schedules.append(
                    ClassSchedule(
                        schedule_id=uuid.UUID(f"{uuid_prefix}-0000-0000-{day:04d}-{slot_idx:012d}"),
                        class_id=class_id,
                        subject_id=subj_id,
                        slot_id=_slot_id(slot_idx),
                        teacher_id=teacher_id,
                        day_of_week=day,
                        activity_name=act_name,
                        content=content,
                        room_name=room_name,
                        is_active=True,
                        created_at=now,
                        updated_at=now,
                    )
                )
    return schedules


def _build_leave_requests(
    start_date: date,
    today: date,
    now: datetime,
    children: list[Child],
    child_by_idx: dict[int, Child],
    class_teacher_user: dict[uuid.UUID, uuid.UUID],
    school_days: list[date],
    protected_present_keys: set[tuple[uuid.UUID, date]] | None = None,
) -> tuple[list[LeaveRequest], dict[tuple[uuid.UUID, date], LeaveRequest]]:
    """Xay dung 16 don goc + lich su don xin nghi / di tre xuyen suot tu start_date den today."""
    # (idx, child_idx, ltype, from_off, to_off, eta, status, reason, after_cutoff, reviewer_uid, reject_reason)
    specs: list[tuple[int, int, LeaveType, int, int, time | None, LeaveStatus, str, bool, uuid.UUID | None, str | None]] = [
        # --- 2 DON PENDING HOM NAY CHO LOP MAM A (MOI CHO KICH BAN LIVE) ---
        (1, 2, LeaveType.SINGLE_DAY, 0, 0, None, LeaveStatus.PENDING, "Bé Mèo sáng nay hơi mệt, gia đình xin cho bé nghỉ 1 ngày đi khám tổng quát.", False, None, None),
        (2, 3, LeaveType.LATE, 0, 0, time(8, 30), LeaveStatus.PENDING, "Sáng nay ba đưa Khang đi lấy kết quả xét nghiệm dị ứng, 8h30 đến lớp ạ.", False, None, None),
        # --- Cac don da duyet / tu choi / huy & don lop khac ---
        (3, 14, LeaveType.SINGLE_DAY, -3, -3, None, LeaveStatus.APPROVED, "Xin cho bé Mây nghỉ đi khám răng định kỳ.", False, USER_MAI, None),
        (4, 15, LeaveType.LATE, -2, -2, time(8, 30), LeaveStatus.APPROVED, "Đoạn đường Nguyễn Văn Cừ kẹt xe, xin đến muộn 8h30.", True, USER_MAI, None),
        (5, 1, LeaveType.SINGLE_DAY, -5, -5, None, LeaveStatus.CANCELLED, "Gia đình đổi kế hoạch về quê nên hủy đơn, bé vẫn đi học bình thường.", False, None, None),
        (6, 4, LeaveType.MULTI_DAY, -10, -9, None, LeaveStatus.APPROVED, "Bé Thỏ về quê nội thăm ông bà 2 ngày.", False, USER_MAI, None),
        (7, 13, LeaveType.SINGLE_DAY, -7, -7, None, LeaveStatus.REJECTED, "Xin nghỉ buổi chiều đi chơi sớm nhưng gửi nhầm cả ngày.", True, USER_MAI, "Phụ huynh gửi nhầm ngày, đã trao đổi trực tiếp qua điện thoại."),
        (8, 24, LeaveType.SINGLE_DAY, 0, 0, None, LeaveStatus.APPROVED, "Gia đình có việc bận xin cho Bắp Cải nghỉ hôm nay.", False, USER_LAN, None),
        (9, 9, LeaveType.LATE, 0, 0, time(8, 15), LeaveStatus.APPROVED, "Bé Sóc đi đo mắt buổi sáng, 8h15 vào lớp.", False, USER_LAN, None),
        (10, 20, LeaveType.MULTI_DAY, -2, -1, None, LeaveStatus.APPROVED, "Bé Tôm nghỉ cùng gia đình 2 ngày.", False, USER_LAN, None),
        (11, 33, LeaveType.SINGLE_DAY, 0, 0, None, LeaveStatus.APPROVED, "Bé Linh Đan xin nghỉ dự tiệc gia đình.", False, USER_HUONG, None),
        (12, 36, LeaveType.LATE, 0, 0, time(8, 20), LeaveStatus.APPROVED, "Ba kẹt họp sáng, đưa bé Pooh đến muộn 8h20.", True, USER_HUONG, None),
        (13, 48, LeaveType.SINGLE_DAY, 0, 0, None, LeaveStatus.APPROVED, "Bé Bống Bống ho nhẹ, nghỉ ở nhà theo dõi.", False, USER_THAO, None),
        (14, 58, LeaveType.LATE, 0, 0, time(8, 10), LeaveStatus.APPROVED, "Trời mưa lớn, mẹ đưa bé Sò đến muộn 10 phút.", False, USER_NGOC, None),
        (15, 60, LeaveType.MULTI_DAY, -1, 0, None, LeaveStatus.APPROVED, "Bé Mít Mật nghỉ phép 2 ngày đi du lịch cùng gia đình.", False, USER_NGOC, None),
        (16, 11, LeaveType.SINGLE_DAY, 0, 0, None, LeaveStatus.PENDING, "Xin phép cho bé Sóc Nâu nghỉ để tiêm vắc-xin cúm.", False, None, None),
    ]

    requests: list[LeaveRequest] = []
    occupied_dates: set[tuple[uuid.UUID, date]] = set()
    approved_by_child_date: dict[tuple[uuid.UUID, date], LeaveRequest] = {}

    def _register_leave(lr: LeaveRequest) -> None:
        requests.append(lr)
        cur = lr.from_date
        while cur <= lr.to_date:
            occupied_dates.add((lr.child_id, cur))
            if lr.status == LeaveStatus.APPROVED:
                approved_by_child_date[(lr.child_id, cur)] = lr
            cur += timedelta(days=1)

    for idx, c_idx, ltype, from_off, to_off, eta, status, reason, after_cutoff, reviewer_uid, rej_reason in specs:
        child = child_by_idx[c_idx]
        assert child.parent_id is not None and child.class_id is not None
        f_date = today + timedelta(days=from_off)
        t_date = today + timedelta(days=to_off)
        base_dt = (now + timedelta(days=min(0, from_off))).replace(hour=0, minute=5, second=0, microsecond=0)
        action_dt = base_dt + timedelta(minutes=25) if reviewer_uid is not None else None
        lr = LeaveRequest(
            leave_id=_leave_id(idx),
            child_id=child.child_id,
            parent_id=child.parent_id,
            class_id=child.class_id,
            type=ltype,
            from_date=f_date,
            to_date=t_date,
            expected_arrival_time=eta,
            meal_warning_acknowledged=True,
            reason=reason,
            contact_phone=f"0912{c_idx:06d}" if c_idx <= 55 else "0912000001",
            submitted_after_cutoff=after_cutoff,
            status=status,
            approved_by=reviewer_uid,
            reject_reason=rej_reason,
            action_at=action_dt,
            created_at=base_dt,
            updated_at=action_dt or base_dt,
        )
        _register_leave(lr)

    # Bo sung don lich su tu start_date den today - 1 cho toan bo 240 be
    single_reasons = [
        "Bé hơi sốt nhẹ từ tối qua, gia đình xin cho bé nghỉ theo dõi tại nhà.",
        "Gia đình có việc hiếu hỉ ở quê, xin phép cho bé nghỉ 1 ngày.",
        "Bé có lịch khám răng định kỳ buổi sáng cùng mẹ.",
        "Bé ho nhẹ và sổ mũi, bố mẹ xin cho bé nghỉ ngơi thêm.",
        "Gia đình đưa bé đi tiêm chủng nhắc lại theo lịch hẹn.",
    ]
    multi_reasons = [
        "Gia đình có chuyến du lịch cùng ông bà, xin cho bé nghỉ 2 ngày.",
        "Bé về quê nội thăm gia đình cuối tuần kéo dài.",
        "Bé bị cảm cúm nhẹ, bác sĩ khuyên nghỉ ngơi 2 ngày tại nhà.",
    ]
    late_reasons = [
        "Buổi sáng trời mưa lớn và kẹt xe, gia đình đưa bé đến muộn.",
        "Bé đi xét nghiệm máu định kỳ buổi sáng, 8h30 vào lớp.",
        "Bố bận họp đột xuất sáng nay nên đưa bé tới lớp muộn hơn thường lệ.",
    ]

    lr_idx = len(specs)
    past_days = [d for d in school_days if start_date <= d < today]
    total_children = len(children)

    for day_idx, d in enumerate(past_days):
        # Khoang 3 don moi ngay hoc (~210 don trong 3 thang)
        for slot in range(3):
            c_pos = (day_idx * 17 + slot * 79) % total_children
            child = children[c_pos]
            assert child.parent_id is not None and child.class_id is not None

            # Tranh vung da co don handcrafted
            if (child.child_id, d) in occupied_dates:
                continue

            mod = (day_idx + slot * 3) % 10
            protected = protected_present_keys or set()
            if mod < 5:
                if (child.child_id, d) in protected:
                    continue
                ltype = LeaveType.SINGLE_DAY
                t_date = d
                eta = None
                reason = single_reasons[(day_idx + slot) % len(single_reasons)]
            elif mod < 7 and day_idx + 1 < len(past_days):
                if (child.child_id, d) in protected:
                    continue
                next_d = past_days[day_idx + 1]
                if (
                    (next_d - d).days <= 3
                    and (child.child_id, next_d) not in occupied_dates
                    and (child.child_id, next_d) not in protected
                ):
                    ltype = LeaveType.MULTI_DAY
                    t_date = next_d
                    eta = None
                    reason = multi_reasons[(day_idx + slot) % len(multi_reasons)]
                else:
                    ltype = LeaveType.SINGLE_DAY
                    t_date = d
                    eta = None
                    reason = single_reasons[(day_idx + slot) % len(single_reasons)]
            else:
                ltype = LeaveType.LATE
                t_date = d
                eta = time(8, 15 + ((day_idx + slot) % 3) * 10)
                reason = late_reasons[(day_idx + slot) % len(late_reasons)]

            st_mod = (day_idx * 7 + slot * 5) % 20
            if st_mod < 16:
                status = LeaveStatus.APPROVED
                reviewer_uid = class_teacher_user[child.class_id]
                rej_reason = None
            elif st_mod < 18:
                status = LeaveStatus.CANCELLED
                reviewer_uid = None
                rej_reason = None
            else:
                status = LeaveStatus.REJECTED
                reviewer_uid = class_teacher_user[child.class_id]
                rej_reason = "Phụ huynh liên hệ lại báo bé vẫn đi học bình thường."

            lr_idx += 1
            days_diff = (today - d).days
            created_dt = (now - timedelta(days=days_diff)).replace(hour=0, minute=5, second=0, microsecond=0)
            action_dt = created_dt + timedelta(minutes=25) if reviewer_uid is not None else None
            lr = LeaveRequest(
                leave_id=_leave_id(lr_idx),
                child_id=child.child_id,
                parent_id=child.parent_id,
                class_id=child.class_id,
                type=ltype,
                from_date=d,
                to_date=t_date,
                expected_arrival_time=eta,
                meal_warning_acknowledged=True,
                reason=reason,
                contact_phone=None,
                submitted_after_cutoff=(day_idx + slot) % 6 == 0,
                status=status,
                approved_by=reviewer_uid,
                reject_reason=rej_reason,
                action_at=action_dt,
                created_at=created_dt,
                updated_at=action_dt or created_dt,
            )
            _register_leave(lr)

    return requests, approved_by_child_date


def _build_attendance(
    start_date: date,
    today: date,
    now: datetime,
    children: list[Child],
    child_by_idx: dict[int, Child],
    class_teacher: dict[uuid.UUID, uuid.UUID],
    approved_leave_by_child_date: dict[tuple[uuid.UUID, date], LeaveRequest],
    school_days: list[date],
    protected_present_keys: set[tuple[uuid.UUID, date]] | None = None,
) -> tuple[list[AttendanceRecord], set[tuple[uuid.UUID, date]]]:
    """Xay dung 96 ban ghi goc + diem danh xuyen suot tu start_date den today."""
    records: list[AttendanceRecord] = []
    seen_att: set[tuple[uuid.UUID, date]] = set()
    absent_keys: set[tuple[uuid.UUID, date]] = set()
    att_idx = 0

    def _append_record(
        child: Child,
        rec_date: date,
        status: AttendanceStatus,
        check_in: time | None = None,
        eta: time | None = None,
        note: str | None = None,
        source_leave_id: uuid.UUID | None = None,
    ) -> None:
        nonlocal att_idx
        att_idx += 1
        assert child.class_id is not None
        days_diff = (today - rec_date).days
        base_dt = (now - timedelta(days=days_diff)).replace(hour=0, minute=45, second=0, microsecond=0)
        records.append(
            AttendanceRecord(
                record_id=_attendance_id(att_idx),
                child_id=child.child_id,
                class_id=child.class_id,
                date=rec_date,
                status=status,
                check_in_time=check_in,
                expected_arrival_time=eta,
                note=note,
                teacher_id=class_teacher[child.class_id],
                source_leave_id=source_leave_id,
                created_at=base_dt,
                updated_at=base_dt,
            )
        )
        seen_att.add((child.child_id, rec_date))
        if status in (AttendanceStatus.ABSENT, AttendanceStatus.EXCUSED_ABSENT):
            absent_keys.add((child.child_id, rec_date))

    def _add_handcrafted(
        child_idx: int,
        days_ago: int,
        status: AttendanceStatus,
        check_in: time | None = None,
        eta: time | None = None,
        note: str | None = None,
    ) -> None:
        child = child_by_idx[child_idx]
        rec_date = today - timedelta(days=days_ago)
        matched_leave = approved_leave_by_child_date.get((child.child_id, rec_date))
        _append_record(
            child=child,
            rec_date=rec_date,
            status=status,
            check_in=check_in,
            eta=eta,
            note=note,
            source_leave_id=matched_leave.leave_id if matched_leave else None,
        )

    # --- 96 ban ghi goc tu seed_demo v1 ---
    # Mam A: T-3, T-2, T-1 (12 be goc x 3 ngay = 36 dong); hom nay Mam A 0 dong!
    mam_a_indices = [1, 2, 3, 4, 5, 11, 12, 13, 14, 15, 16, 17]
    for days_ago in (3, 2, 1):
        for c_idx in mam_a_indices:
            if days_ago == 3 and c_idx == 14:
                _add_handcrafted(c_idx, days_ago, AttendanceStatus.EXCUSED_ABSENT, note="Phụ huynh xin nghỉ đi khám răng")
            elif days_ago == 2 and c_idx == 15:
                _add_handcrafted(c_idx, days_ago, AttendanceStatus.LATE, check_in=time(8, 25), eta=time(8, 30), note="Kẹt xe buổi sáng")
            elif days_ago == 1 and c_idx == 17:
                _add_handcrafted(c_idx, days_ago, AttendanceStatus.ABSENT, note="Nghỉ chưa rõ lý do, cô đã gọi điện hỏi thăm")
            else:
                _add_handcrafted(c_idx, days_ago, AttendanceStatus.PRESENT, check_in=time(7, 35))

    # Mam B: T-1 (12 dong) + T-0 (12 dong)
    mam_b_indices = [6, 7, 8, 9, 10, 18, 19, 20, 21, 22, 23, 24]
    for c_idx in mam_b_indices:
        if c_idx == 20:
            _add_handcrafted(c_idx, 1, AttendanceStatus.EXCUSED_ABSENT, note="Nghỉ về quê cùng gia đình")
        else:
            _add_handcrafted(c_idx, 1, AttendanceStatus.PRESENT, check_in=time(7, 40))

    for c_idx in mam_b_indices:
        if c_idx == 9:
            _add_handcrafted(c_idx, 0, AttendanceStatus.LATE, check_in=time(8, 15), eta=time(8, 15), note="Ba đưa đi khám mắt buổi sáng")
        elif c_idx == 24:
            _add_handcrafted(c_idx, 0, AttendanceStatus.EXCUSED_ABSENT, note="Xin nghỉ phép 1 ngày")
        else:
            _add_handcrafted(c_idx, 0, AttendanceStatus.PRESENT, check_in=time(7, 30))

    # Choi A: T-0 (12 be goc)
    for c_idx in range(25, 37):
        if c_idx == 33:
            _add_handcrafted(c_idx, 0, AttendanceStatus.EXCUSED_ABSENT, note="Xin nghỉ đi đám cưới người thân")
        elif c_idx == 36:
            _add_handcrafted(c_idx, 0, AttendanceStatus.LATE, check_in=time(8, 20), eta=time(8, 20), note="Đến muộn có báo trước")
        else:
            _add_handcrafted(c_idx, 0, AttendanceStatus.PRESENT, check_in=time(7, 35))

    # Choi B: T-0 (12 be goc)
    for c_idx in range(37, 49):
        if c_idx == 47:
            _add_handcrafted(c_idx, 0, AttendanceStatus.ABSENT, note="Chưa thấy phụ huynh đưa trẻ đến lớp")
        elif c_idx == 48:
            _add_handcrafted(c_idx, 0, AttendanceStatus.EXCUSED_ABSENT, note="Xin nghỉ ho nhẹ")
        else:
            _add_handcrafted(c_idx, 0, AttendanceStatus.PRESENT, check_in=time(7, 40))

    # La A: T-0 (12 be goc)
    for c_idx in range(49, 61):
        if c_idx == 58:
            _add_handcrafted(c_idx, 0, AttendanceStatus.LATE, check_in=time(8, 10), eta=time(8, 10), note="Đến muộn 10 phút")
        elif c_idx == 60:
            _add_handcrafted(c_idx, 0, AttendanceStatus.EXCUSED_ABSENT, note="Nghỉ phép 2 ngày")
        else:
            _add_handcrafted(c_idx, 0, AttendanceStatus.PRESENT, check_in=time(7, 30))

    # --- Bo sung diem danh xuyen suot tu start_date den today cho toan bo 240 be ---
    class_idx_map = {cid: idx for idx, cid in enumerate(CLASS_TARGET_SIZES.keys())}
    weekday_base_abs = {0: 5, 1: 2, 2: 2, 3: 3, 4: 6}  # Mon=5%, Tue/Wed=2%, Thu=3%, Fri=6%
    flu_wave_days = {14, 15, 16, 33, 34, 35, 51, 52, 53, 66, 67}
    protected = protected_present_keys or set()

    for day_idx, d in enumerate(school_days):
        if d < start_date or d > today:
            continue

        daily_base = weekday_base_abs.get(d.weekday(), 3)
        if day_idx % 9 == 4:
            daily_base += 4  # Ngay mua lon
        if day_idx in flu_wave_days:
            daily_base += 8  # Dot cam cum nhe theo mua
        elif day_idx % 7 == 1:
            daily_base = max(0, daily_base - 2)  # Ngay di hoc day du

        for c_pos, child in enumerate(children):
            if (child.child_id, d) in seen_att:
                continue

            matched_leave = approved_leave_by_child_date.get((child.child_id, d))
            if matched_leave is not None:
                if matched_leave.type == LeaveType.LATE:
                    eta = matched_leave.expected_arrival_time or time(8, 20)
                    _append_record(
                        child, d, AttendanceStatus.LATE,
                        check_in=eta, eta=eta,
                        note="Đến muộn có đơn xin phép",
                        source_leave_id=matched_leave.leave_id,
                    )
                else:
                    _append_record(
                        child, d, AttendanceStatus.EXCUSED_ABSENT,
                        note="Nghỉ có phép theo đơn phụ huynh",
                        source_leave_id=matched_leave.leave_id,
                    )
                continue

            if (child.child_id, d) in protected:
                minute = 15 + (c_pos * 5 + day_idx * 3) % 30
                _append_record(
                    child, d, AttendanceStatus.PRESENT,
                    check_in=time(7, minute),
                )
                continue

            cls_idx = class_idx_map.get(child.class_id, 0) if child.class_id else 0
            class_offset = ((cls_idx * 7 + day_idx * 5) % 8) - 2  # -2% .. +5%
            abs_pct = max(0, min(22, daily_base + class_offset))

            h = (c_pos * 37 + day_idx * 53 + cls_idx * 19) % 100
            if h < abs_pct:
                if (c_pos + day_idx) % 3 == 0:
                    _append_record(
                        child, d, AttendanceStatus.ABSENT,
                        note="Nghỉ chưa rõ lý do, cô đã gọi điện hỏi thăm",
                    )
                else:
                    _append_record(
                        child, d, AttendanceStatus.EXCUSED_ABSENT,
                        note="Phụ huynh gọi điện xin nghỉ phép",
                    )
            elif h < abs_pct + 4:
                minute = 5 + (c_pos + day_idx) % 30
                _append_record(
                    child, d, AttendanceStatus.LATE,
                    check_in=time(8, minute),
                    eta=time(8, minute),
                    note="Đến muộn buổi sáng",
                )
            else:
                minute = 10 + (c_pos * 7 + day_idx * 3) % 40
                _append_record(
                    child, d, AttendanceStatus.PRESENT,
                    check_in=time(7, minute),
                )

    return records, absent_keys


def _build_voice_and_broadcasts(
    start_date: date,
    today: date,
    now: datetime,
    classes: list[Class_],
    children_by_class: dict[uuid.UUID, list[Child]],
    class_teacher: dict[uuid.UUID, uuid.UUID],
    absent_keys: set[tuple[uuid.UUID, date]],
    handcrafted_report_keys: set[tuple[uuid.UUID, date]],
    school_days: list[date],
) -> tuple[
    list[VoiceRecordingSession],
    list[VoiceRecord],
    list[ClassBroadcastReport],
    dict[tuple[uuid.UUID, date], uuid.UUID],
]:
    """Sinh phien ghi am, ban ghi am & bao cao chung lop cho moi ngay hoc (tru Mam A hom nay)."""
    sessions: list[VoiceRecordingSession] = []
    voice_records: list[VoiceRecord] = []
    broadcasts: list[ClassBroadcastReport] = []
    exception_broadcast_map: dict[tuple[uuid.UUID, date], uuid.UUID] = {}

    sess_idx = 0
    voice_idx = 0
    bcast_idx = 0

    meals_pool = [
        "Cả lớp ăn hết suất cơm trưa thịt bằm bí đỏ, canh rau ngót và sữa chua bữa xế.",
        "Các bé dùng hết khẩu phần cơm cá hồi sốt cà chua, canh chua và uống đủ sữa chiều.",
        "Bữa sáng cháo thịt bằm, bữa trưa cơm sườn non rim mặn ngọt, xế ăn bánh flan.",
        "Các con ăn ngon miệng món thịt kho trứng cút, canh cải xanh và tráng miệng dưa hấu.",
    ]
    nap_pool = [
        "Cả lớp ngủ trưa ngoan và sâu giấc từ 11h45 đến 13h50.",
        "Các bé vào giấc ngủ nhanh, ngủ đủ 2 tiếng trưa trong phòng thoáng mát.",
        "Đa số các bé ngủ sâu giấc, cô theo dõi giữ ấm nhẹ nhàng.",
    ]
    act_pool = [
        "Các con tham gia tích cực giờ học chủ đích buổi sáng và vận động ngoài sân cỏ.",
        "Lớp hoàn thành hoạt động tạo hình, đọc thơ và chơi góc xây dựng rất đoàn kết.",
        "Các bé hào hứng hát múa theo nhạc, luyện kỹ năng tự phục vụ và xếp hàng.",
    ]

    for day_idx, d in enumerate(school_days):
        if d < start_date or d > today:
            continue
        days_diff = (today - d).days
        rec_dt = (now - timedelta(days=days_diff)).replace(hour=8, minute=45, second=0, microsecond=0)
        sent_dt = (now - timedelta(days=days_diff)).replace(hour=9, minute=15, second=0, microsecond=0)

        for cls_idx, cls in enumerate(classes):
            teacher_id = class_teacher[cls.class_id]
            cls_children = children_by_class[cls.class_id]
            attending = [c for c in cls_children if (c.child_id, d) not in absent_keys]
            if not attending:
                continue

            sess_idx += 1
            voice_idx += 1
            bcast_idx += 1
            sid = _session_id(sess_idx)
            vid = _voice_id(voice_idx)
            bid = _broadcast_id(bcast_idx)

            meals_txt = meals_pool[(day_idx + cls_idx) % len(meals_pool)]
            nap_txt = nap_pool[(day_idx + cls_idx) % len(nap_pool)]
            act_txt = act_pool[(day_idx + cls_idx) % len(act_pool)]
            transcript = (
                f"Báo cáo lớp {cls.name} ngày {d.strftime('%d/%m/%Y')}: "
                f"{meals_txt} {nap_txt} {act_txt}"
            )

            sessions.append(
                VoiceRecordingSession(
                    session_id=sid,
                    teacher_id=teacher_id,
                    class_id=cls.class_id,
                    child_id=None,
                    scope=VoiceRecordScope.WHOLE_CLASS,
                    recorded_at=d,
                    status=VoiceRecordingSessionStatus.MERGED,
                    merged_transcript=transcript,
                    representative_voice_record_id=vid,
                    created_at=rec_dt,
                    updated_at=sent_dt,
                )
            )
            voice_records.append(
                VoiceRecord(
                    voice_record_id=vid,
                    teacher_id=teacher_id,
                    child_id=None,
                    class_id=cls.class_id,
                    session_id=sid,
                    clip_order=0,
                    scope=VoiceRecordScope.WHOLE_CLASS,
                    audio_url=f"seed://voice/{vid}.m4a",
                    audio_duration=float(38 + ((day_idx + cls_idx) % 28)),
                    file_size_bytes=420_000 + ((day_idx + cls_idx) % 15) * 18_000,
                    raw_transcript=transcript,
                    edited_transcript=None,
                    transcription=transcript,
                    status=VoiceRecordStatus.COMPLETED,
                    error_message=None,
                    stt_dispatch_attempts=1,
                    last_stt_dispatch_at=rec_dt,
                    extraction_result={
                        "meals": meals_txt,
                        "sleeping": nap_txt,
                        "health": "Sức khỏe cả lớp ổn định, thân nhiệt bình thường.",
                        "activities": act_txt,
                        "mood": "Các bé vui vẻ, hòa đồng cùng bạn.",
                    },
                    recorded_at=d,
                    created_at=rec_dt,
                    updated_at=rec_dt,
                )
            )

            # Tach ~2 be chua co bao cao handcrafted thanh exception report
            included_ids: list[str] = []
            excluded_ids: list[str] = []
            for c_pos, c in enumerate(attending):
                is_handcrafted = (c.child_id, d) in handcrafted_report_keys
                is_exc = (
                    d < today
                    and not is_handcrafted
                    and (c_pos + day_idx) % 10 == 0
                )
                if is_exc:
                    excluded_ids.append(str(c.child_id))
                    exception_broadcast_map[(c.child_id, d)] = bid
                else:
                    included_ids.append(str(c.child_id))

            broadcasts.append(
                ClassBroadcastReport(
                    broadcast_report_id=bid,
                    voice_record_id=vid,
                    class_id=cls.class_id,
                    teacher_id=teacher_id,
                    report_date=d,
                    common_meals=meals_txt,
                    common_sleeping=nap_txt,
                    common_health="Sức khỏe các bé trong lớp ổn định.",
                    common_activities=act_txt,
                    common_mood="Các bé vui vẻ, hợp tác tốt với cô và bạn.",
                    common_notes="Phụ huynh kiểm tra cặp sách và dặn thêm nếu bé có lưu ý đặc biệt.",
                    included_child_ids=included_ids,
                    excluded_child_ids=excluded_ids,
                    status=BroadcastReportStatus.SENT,
                    sent_at=sent_dt,
                    created_at=rec_dt,
                    updated_at=sent_dt,
                )
            )

            # Moi lop 1 ban ghi am don le (SINGLE_CHILD) moi tuan
            if d.weekday() == (cls_idx % 5) and attending:
                target_child = attending[(day_idx + cls_idx) % len(attending)]
                voice_idx += 1
                svid = _voice_id(voice_idx)
                s_transcript = (
                    f"Ghi chú riêng cho bé {target_child.nickname or target_child.full_name}: "
                    "Hôm nay bé ăn hết suất, tham gia phát biểu tích cực và ngủ trưa ngoan."
                )
                voice_records.append(
                    VoiceRecord(
                        voice_record_id=svid,
                        teacher_id=teacher_id,
                        child_id=target_child.child_id,
                        class_id=None,
                        session_id=None,
                        clip_order=None,
                        scope=VoiceRecordScope.SINGLE_CHILD,
                        audio_url=f"seed://voice/{svid}.m4a",
                        audio_duration=float(22 + (day_idx % 16)),
                        file_size_bytes=260_000 + (day_idx % 10) * 12_000,
                        raw_transcript=s_transcript,
                        edited_transcript=None,
                        transcription=s_transcript,
                        status=VoiceRecordStatus.COMPLETED,
                        error_message=None,
                        stt_dispatch_attempts=1,
                        last_stt_dispatch_at=rec_dt,
                        extraction_result={
                            "meals": "Bé ăn hết suất ăn chính và bữa xế.",
                            "sleeping": "Ngủ trưa ngoan 120 phút.",
                            "health": "Bình thường.",
                            "activities": "Tích cực phát biểu và chơi hòa đồng.",
                            "mood": "Vui vẻ.",
                        },
                        recorded_at=d,
                        created_at=rec_dt,
                        updated_at=rec_dt,
                    )
                )

    return sessions, voice_records, broadcasts, exception_broadcast_map


def _handcrafted_present_attendance_keys(today: date, child_by_idx: dict[int, Child]) -> set[tuple[uuid.UUID, date]]:
    """Tap (child_id, date) cua cac ban ghi diem danh PRESENT/LATE co dinh trong _build_attendance."""
    keys: set[tuple[uuid.UUID, date]] = set()
    mam_a_indices = [1, 2, 3, 4, 5, 11, 12, 13, 14, 15, 16, 17]
    for days_ago in (3, 2, 1):
        d = today - timedelta(days=days_ago)
        for c_idx in mam_a_indices:
            if (days_ago == 3 and c_idx == 14) or (days_ago == 1 and c_idx == 17):
                continue
            keys.add((child_by_idx[c_idx].child_id, d))

    mam_b_indices = [6, 7, 8, 9, 10, 18, 19, 20, 21, 22, 23, 24]
    for c_idx in mam_b_indices:
        if c_idx != 20:
            keys.add((child_by_idx[c_idx].child_id, today - timedelta(days=1)))
        if c_idx != 24:
            keys.add((child_by_idx[c_idx].child_id, today))

    for c_idx in range(25, 37):
        if c_idx != 33:
            keys.add((child_by_idx[c_idx].child_id, today))
    for c_idx in range(37, 49):
        if c_idx not in (47, 48):
            keys.add((child_by_idx[c_idx].child_id, today))
    for c_idx in range(49, 61):
        if c_idx != 60:
            keys.add((child_by_idx[c_idx].child_id, today))
    return keys


def _handcrafted_past_report_keys(today: date, child_by_idx: dict[int, Child]) -> set[tuple[uuid.UUID, date]]:
    """Tap (child_id, report_date) cua cac bao cao qua khu (T-6..T-1) trong seed_demo v1."""
    pairs = [
        # T-6
        (1, 6), (2, 6), (3, 6), (6, 6), (7, 6), (25, 6), (26, 6), (37, 6), (49, 6), (50, 6),
        # T-5
        (1, 5), (4, 5), (5, 5), (8, 5), (9, 5), (27, 5), (28, 5), (38, 5), (51, 5), (52, 5),
        # T-4
        (1, 4), (2, 4), (11, 4), (12, 4), (10, 4), (29, 4), (39, 4), (40, 4), (53, 4), (54, 4),
        # T-3
        (1, 3), (3, 3), (4, 3), (13, 3), (18, 3), (30, 3), (41, 3), (42, 3), (55, 3), (56, 3),
        # T-2
        (2, 2), (5, 2), (14, 2), (15, 2), (19, 2), (25, 2), (31, 2), (43, 2), (57, 2), (58, 2),
        # T-1
        (1, 1), (2, 1), (3, 1), (4, 1), (5, 1), (6, 1), (25, 1), (37, 1), (49, 1), (59, 1),
    ]
    return {(child_by_idx[c_idx].child_id, today - timedelta(days=off)) for c_idx, off in pairs}


def _handcrafted_report_keys(today: date, child_by_idx: dict[int, Child]) -> set[tuple[uuid.UUID, date]]:
    """Tap (child_id, report_date) cua bo bao cao goc trong seed_demo v1."""
    keys = _handcrafted_past_report_keys(today, child_by_idx)
    pairs: list[tuple[int, int]] = []
    # T-0
    pairs.extend((c, 0) for c in (6, 7, 8, 9, 10, 18, 19, 20, 21, 22, 23, 24))
    pairs.extend((c, 0) for c in range(25, 37))
    pairs.extend((c, 0) for c in range(37, 47))
    pairs.extend((c, 0) for c in range(49, 58))
    keys.update((child_by_idx[c_idx].child_id, today - timedelta(days=off)) for c_idx, off in pairs)
    return keys


def _build_reports_and_responses(
    start_date: date,
    today: date,
    now: datetime,
    children: list[Child],
    child_by_idx: dict[int, Child],
    class_teacher: dict[uuid.UUID, uuid.UUID],
    class_teacher_user: dict[uuid.UUID, uuid.UUID],
    parent_user_by_parent_id: dict[uuid.UUID, uuid.UUID],
    absent_keys: set[tuple[uuid.UUID, date]],
    exception_broadcast_map: dict[tuple[uuid.UUID, date], uuid.UUID],
    school_days: list[date],
) -> tuple[list[DailyReport], list[ActivityEntry], list[ReportResponse]]:
    """Xay dung 103 DailyReport goc + toan bo bao cao 3 thang + phan hoi."""
    report_specs: list[tuple[int, int, DailyReportStatus, str, str, str, str, tuple[ActivityCategory, str, str, str] | None]] = [
        # --- T-6 (10 bao cao) ---
        (1, 6, DailyReportStatus.READ, "Bé Bảo Bảo hôm nay ngoan, ăn hết suất và vui vẻ cùng bạn.", "Ăn hết suất cơm trưa và 1 hộp sữa chua bữa xế.", "Ngủ sâu từ 11h45 đến 13h50.", "Tham gia ghép chữ cái và trả lời đúng câu hỏi của cô.", (ActivityCategory.BEHAVIOR, "Thái độ học", "Tập trung, biết chia sẻ đồ chơi với bạn.", "smile")),
        (2, 6, DailyReportStatus.READ, "Bé Mèo vui chơi hào hứng, thực đơn đã đổi sang suất không đậu phộng.", "Ăn hết 2/3 bát cơm, dùng suất riêng an toàn dị ứng.", "Ngủ ngoan 120 phút.", "Tô màu bức tranh hoa hướng dương rất khéo.", None),
        (3, 6, DailyReportStatus.READ, "Bé Nhím ăn ngon miệng, chạy nhảy ngoài sân rất khỏe.", "Ăn hết suất thịt bằm bí đỏ, uống đủ nước.", "Ngủ trưa đúng giờ.", "Chơi cầu trượt và đá bóng cùng nhóm bạn.", (ActivityCategory.PLAY, "Ngoài trời", "Chơi đá bóng phối hợp tốt với các bạn.", "play")),
        (6, 6, DailyReportStatus.READ, "Bé Bơ tích cực phát biểu trong giờ kể chuyện buổi sáng.", "Ăn hết suất cơm và canh rau ngót.", "Ngủ trưa ngon giấc.", "Nhớ tên các nhân vật trong truyện Chú Gà Trống.", None),
        (7, 6, DailyReportStatus.READ, "Bé Bông ngoan, hạn chế chơi gần bồn hoa nên không bị hắt hơi.", "Ăn tốt bữa sáng và bữa trưa.", "Ngủ đủ giấc.", "Hát theo nhịp bài Cháu Yêu Bà rất tự tin.", None),
        (25, 6, DailyReportStatus.READ, "Bé Gia Hân chăm chỉ, biết giúp cô thu dọn bút màu sau giờ học.", "Ăn sạch khẩu phần cơm trưa và canh chua.", "Ngủ trưa 2 tiếng.", "Cắt dán hình ngôi nhà nhiều màu sắc.", (ActivityCategory.BEHAVIOR, "Kỹ năng tự phục vụ", "Tự cất khay cơm và gấp khăn gọn gàng.", "star")),
        (26, 6, DailyReportStatus.READ, "Bé Gấu vận động khỏe, ăn xế hết ly sinh tố bơ.", "Ăn hết suất trưa và xế.", "Ngủ ngoan.", "Hoàn thành bài tập đi thăng bằng.", None),
        (37, 6, DailyReportStatus.READ, "Bé Cà Rốt ăn ngon với suất riêng không lạc, vui vẻ cả ngày.", "Ăn hết suất ăn trưa.", "Ngủ trưa sâu giấc.", "Tập hát bài Cả Nhà Thương Nhau.", None),
        (49, 6, DailyReportStatus.READ, "Bé Cốm tích cực luyện chữ cái và kể lại truyện rất mạch lạc.", "Ăn hết khẩu phần dinh dưỡng.", "Ngủ đúng giờ quy định.", "Viết đúng nét cong tròn và chữ O.", None),
        (50, 6, DailyReportStatus.READ, "Bé An An hòa đồng, thích chơi góc xây dựng cùng các bạn.", "Ăn tốt, uống hết sữa buổi xế.", "Ngủ ngoan 120 phút.", "Xây mô hình công viên xanh cùng tổ.", None),
        # --- T-5 (10 bao cao) ---
        (1, 5, DailyReportStatus.READ, "Bé Bảo Bảo tích cực tham gia trò chơi dân gian ngoài sân cỏ.", "Ăn hết 1 bát cơm đầy và trái cây tráng miệng.", "Ngủ từ 11h40 đến 13h50.", "Nhận biết 5 hình khối cơ bản.", None),
        (4, 5, DailyReportStatus.READ, "Bé Thỏ hôm nay vẽ tranh rất đẹp và biết nhường bạn bút sáp.", "Ăn ngoan, không bỏ thừa thức ăn.", "Ngủ trưa ngoan.", "Vẽ đàn cá nhiều màu sắc.", (ActivityCategory.PLAY, "Vui chơi góc", "Chơi bác sĩ rất nhập vai cùng bạn Mèo.", "play")),
        (5, 5, DailyReportStatus.READ, "Bé Mít sức khỏe ổn định, mũi khô ráo, ăn ngủ tốt.", "Ăn hết suất súp gà và cơm trưa.", "Ngủ ngoan 115 phút.", "Xếp hàng trật tự khi đi rửa tay.", (ActivityCategory.HEALTH, "Sức khỏe", "Không còn sổ mũi, thân nhiệt 36.6°C bình thường.", "heart")),
        (8, 5, DailyReportStatus.READ, "Bé Sushi dùng sữa không lactose buổi xế, bụng êm, chơi vui.", "Ăn hết cơm cá hồi áp chảo và rau củ.", "Ngủ trưa ngoan.", "Hát vang bài Con Cò Bé Bé.", None),
        (9, 5, DailyReportStatus.READ, "Bé Sóc chạy nhảy khỏe, tự xúc ăn gọn gàng.", "Ăn hết suất ăn.", "Ngủ sâu giấc.", "Chơi ném vòng vào đích chính xác.", None),
        (27, 5, DailyReportStatus.READ, "Bé Bông Gòn hôm nay hào hứng với tiết học âm nhạc.", "Ăn suất không hải sản rất ngon miệng.", "Ngủ trưa đủ giấc.", "Gõ phách đúng nhịp bài Em Yêu Trường Em.", None),
        (28, 5, DailyReportStatus.READ, "Bé Tít tập trung làm quen chữ cái và giúp bạn dọn đồ chơi.", "Ăn hết cơm và uống nước cam.", "Ngủ trưa ngoan.", "Nhận diện đúng chữ A, Ă, Â.", None),
        (38, 5, DailyReportStatus.READ, "Bé Táo hoạt bát, tự tin kể về gia đình trước lớp.", "Ăn ngon miệng, hết suất xế.", "Ngủ ngoan.", "Thực hành kỹ năng chào hỏi lễ phép.", None),
        (51, 5, DailyReportStatus.READ, "Bé Hiếu Béo vận động hăng say trong giờ thể chất.", "Ăn hết cơm và thêm canh.", "Ngủ sâu.", "Chạy tiếp sức cùng đội rất nhiệt tình.", None),
        (52, 5, DailyReportStatus.READ, "Bé Suri ngoan ngoãn, thích hoạt động tạo hình xé dán.", "Ăn sạch suất trưa.", "Ngủ đủ 2 giờ.", "Hoàn thành bức tranh cây xanh.", None),
        # --- T-4 (10 bao cao) ---
        (1, 4, DailyReportStatus.READ, "Bé Bảo Bảo thích thú giờ âm nhạc, hát rõ lời và đúng nhịp.", "Ăn hết cháo thịt bằm sáng và cơm trưa.", "Ngủ ngoan từ 11h45 đến 13h55.", "Hát bài Một Con Vịt và múa minh họa.", None),
        (2, 4, DailyReportStatus.READ, "Bé Mèo vui vẻ, tự xúc hết phần súp buổi sáng.", "Ăn hết súp gà và cơm trưa không đậu phộng.", "Ngủ sâu giấc.", "Làm quen bài hát Chú Voi Con Ở Bản Đôn.", None),
        (11, 4, DailyReportStatus.READ, "Bé Sóc Nâu năng động, chơi hòa đồng với cả lớp.", "Ăn hết cơm trưa và sữa chua.", "Ngủ ngoan.", "Chơi xếp hình khối gỗ sáng tạo.", None),
        (12, 4, DailyReportStatus.READ, "Bé Bắp uống sữa hạt gia đình gửi vào bữa xế, tiêu hóa tốt.", "Ăn hết khẩu phần thịt kho trứng cút.", "Ngủ sâu 120 phút.", "Nghe kể chuyện Cây Khế rất chăm chú.", None),
        (10, 4, DailyReportStatus.READ, "Bé Na vui vẻ, biết tự mang gối vào chỗ ngủ.", "Ăn ngoan, hết suất xế.", "Ngủ trưa ngoan.", "Tập nặn quả cam bằng đất nặn.", None),
        (29, 4, DailyReportStatus.READ, "Bé Nấm học giỏi, nhớ được các loài động vật dưới nước.", "Ăn hết cơm và canh bí đao.", "Ngủ đủ giấc.", "Phân loại các con vật sống trên cạn và dưới nước.", None),
        (39, 4, DailyReportStatus.READ, "Bé Sumo ăn khỏe, vui chơi ngoài trời tích cực.", "Ăn hết suất cơm và tráng miệng chuối.", "Ngủ sâu.", "Chơi kéo co cùng bạn.", None),
        (40, 4, DailyReportStatus.READ, "Bé Búp Bê khéo tay trong giờ vẽ tự do.", "Ăn vừa đủ suất.", "Ngủ ngoan.", "Vẽ ngôi nhà và vườn hoa.", None),
        (53, 4, DailyReportStatus.READ, "Bé Bin Bon không dùng món có mật ong, sức khỏe rất tốt.", "Ăn hết suất bún mọc sáng và cơm trưa.", "Ngủ đúng giờ.", "Ghép vần đơn giản theo thẻ chữ.", None),
        (54, 4, DailyReportStatus.READ, "Bé Kẹo tự giác hoàn thành phiếu bài tập tô nét.", "Ăn sạch phần ăn.", "Ngủ ngoan.", "Tô nét móc xuôi gọn gàng.", None),
        # --- T-3 (10 bao cao) ---
        (1, 3, DailyReportStatus.READ, "Bé Bảo Bảo học kỹ năng rửa tay 6 bước rất chuẩn.", "Ăn hết suất cơm gà xé và canh rau.", "Ngủ trưa ngoan.", "Thực hành rửa tay bằng xà phòng trước khi ăn.", None),
        (3, 3, DailyReportStatus.READ, "Bé Nhím ngoan, tự xếp dép ngay ngắn lên kệ.", "Ăn suất thay thế thịt heo bằm hết sạch.", "Ngủ trưa 120 phút.", "Xếp hàng trật tự khi di chuyển ra sân.", None),
        (4, 3, DailyReportStatus.READ, "Bé Thỏ vui tươi, biết giúp bạn cài nút áo sau giờ ngủ.", "Ăn hết cơm và bánh flan xế.", "Ngủ ngon giấc.", "Thực hành kỹ năng tự mặc áo khoác.", None),
        (13, 3, DailyReportStatus.READ, "Bé Ken hào hứng với trò chơi vận động ném bóng.", "Ăn hết suất cơm trưa.", "Ngủ sâu.", "Ném bóng trúng đích 4/5 lần.", None),
        (18, 3, DailyReportStatus.READ, "Bé Sữa hôm nay ăn rất nhanh và sạch sẽ.", "Ăn hết 1 bát cơm và uống hết hộp sữa.", "Ngủ ngoan.", "Chơi góc bán hàng cùng bạn Bơ.", None),
        (30, 3, DailyReportStatus.READ, "Bé Khoai tập trung khi nghe cô hướng dẫn lắp ráp lego.", "Ăn hết suất trưa và xế.", "Ngủ đủ giấc.", "Lắp ghép mô hình xe cứu hỏa.", None),
        (41, 3, DailyReportStatus.READ, "Bé Tiger dùng thực đơn thay thế cá thu an toàn, chơi vui.", "Ăn hết suất thịt bò xào rau củ.", "Ngủ ngon.", "Nhận biết màu sắc qua trò chơi phân loại.", None),
        (42, 3, DailyReportStatus.READ, "Bé Bơ Sáp hát rất hay, mạnh dạn biểu diễn trước lớp.", "Ăn ngon miệng.", "Ngủ trưa ngoan.", "Biểu diễn văn nghệ cùng nhóm bạn.", None),
        (55, 3, DailyReportStatus.READ, "Bé Quang Tèo nhanh nhẹn, hoàn thành tốt bài tập đếm số.", "Ăn hết khẩu phần.", "Ngủ sâu.", "Đếm đúng từ 1 đến 20 và nhận mặt số.", None),
        (56, 3, DailyReportStatus.READ, "Bé Bánh Mì chăm chỉ luyện viết và biết chia sẻ đồ dùng.", "Ăn hết suất cơm và trái cây.", "Ngủ đúng giờ.", "Tập viết các chữ cái nhóm tròn.", None),
        # --- T-2 (10 bao cao) ---
        (2, 2, DailyReportStatus.READ, "Bé Mèo vui vẻ suốt buổi, biết tự uống nước đầy đủ.", "Ăn hết suất cơm trưa an toàn không đậu phộng.", "Ngủ ngon 125 phút.", "Nghe đọc truyện cổ tích Tấm Cám.", None),
        (5, 2, DailyReportStatus.READ, "Bé Mít hắt hơi nhẹ buổi sáng nhưng chiều đã hoàn toàn khỏe.", "Ăn hết 3/4 bát cơm và uống hết sữa xế.", "Ngủ sâu giấc.", "Tham gia đọc thơ cùng lớp.", (ActivityCategory.HEALTH, "Theo dõi mũi họng", "Uống nhiều nước ấm, không sốt.", "heart")),
        (14, 2, DailyReportStatus.READ, "Bé Mây tiến bộ rõ rệt, hôm nay tự xúc ăn hết suất.", "Tự xúc hết suất cơm và tráng miệng dưa hấu.", "Ngủ trưa ngoan.", "Kể lại tình tiết truyện theo tranh.", None),
        (15, 2, DailyReportStatus.READ, "Bé Bin ăn suất không trứng, chơi đùa vui vẻ.", "Ăn hết cơm sườn non và canh bí đỏ.", "Ngủ đủ giấc.", "Tập tô màu bức tranh gia đình.", None),
        (19, 2, DailyReportStatus.READ, "Bé Chip ngoan, lễ phép chào cô khi bố mẹ đến đón.", "Ăn hết suất ăn.", "Ngủ ngoan.", "Chơi trò chơi vận động ngoài trời.", None),
        (25, 2, DailyReportStatus.READ, "Bé Gia Hân rất thích tiết kể chuyện sáng tạo buổi sáng.", "Ăn sạch khẩu phần trưa và xế.", "Ngủ sâu.", "Kể chuyện đóng vai cùng các bạn trong tổ.", None),
        (31, 2, DailyReportStatus.SENT, "Bé Cam ăn uống cẩn thận với thực đơn không đậu nành.", "Ăn hết cơm trưa và chè đậu xanh (suất riêng).", "Ngủ đủ giấc.", "Vẽ bức tranh vườn hoa mùa xuân.", None),
        (43, 2, DailyReportStatus.READ, "Bé Sóc Con thích thú với hoạt động quan sát cây xanh.", "Ăn hết phần cơm.", "Ngủ ngoan.", "Quan sát và tưới nước cho cây góc thiên nhiên.", None),
        (57, 2, DailyReportStatus.READ, "Bé Rồng Con khỏe mạnh, tự giác chuẩn bị đồ dùng cá nhân.", "Ăn hết 2 bát cơm nhỏ và trái cây.", "Ngủ sâu.", "Thực hành kỹ năng giữ an toàn khi tham gia giao thông.", None),
        (58, 2, DailyReportStatus.SENT, "Bé Sò năng nổ tham gia trò chơi tập thể cuối buổi.", "Ăn ngon miệng.", "Ngủ ngoan.", "Phối hợp tốt trong trò chơi truyền bóng.", None),
        # --- T-1 (10 bao cao) ---
        (1, 1, DailyReportStatus.SENT, "Bé Bảo Bảo chơi rất ngoan, giúp cô phát hộp sữa cho các bạn.", "Ăn hết suất phở gà sáng, cơm trưa và sữa xế.", "Ngủ ngon từ 11h45 đến 13h50.", "Nhận biết chữ cái và đọc thơ lưu loát.", (ActivityCategory.BEHAVIOR, "Tích cực giúp cô", "Chủ động phụ cô chia thìa và khăn cho bạn.", "star")),
        (2, 1, DailyReportStatus.SENT, "Bé Mèo vui khỏe, cuối giờ hơi mệt nhẹ do chạy nhảy nhiều.", "Ăn hết suất cơm trưa, ăn xế hết bánh flan.", "Ngủ được 90 phút.", "Kể chuyện theo tranh cùng cô Mai.", (ActivityCategory.HEALTH, "Theo dõi cuối ngày", "Bé hơi mệt nhẹ lúc 16h, đã cho nghỉ ngơi và uống nước.", "heart")),
        (3, 1, DailyReportStatus.READ, "Bé Nhím ngoan, thích nhất hoạt động ngoài trời.", "Ăn suất thay thế thịt heo kho tàu hết sạch.", "Ngủ sâu giấc.", "Tham gia trò chơi kéo co cùng các bạn Mầm A.", None),
        (4, 1, DailyReportStatus.SENT, "Bé Thỏ tự tin đứng lên hát tặng cả lớp bài Cháu Lên Ba.", "Ăn hết cơm trưa và uống hết sữa.", "Ngủ ngoan 120 phút.", "Tập hát và múa minh họa.", None),
        (5, 1, DailyReportStatus.SENT, "Bé Mít mũi đã hết chảy, ăn ngủ rất tốt.", "Ăn ngon miệng, hết khẩu phần.", "Ngủ sâu giấc.", "Tập xếp khối gỗ thành tháp cao.", None),
        (6, 1, DailyReportStatus.READ, "Bé Bơ hào hứng tham gia hoạt động ngoài trời ở sân cỏ.", "Ăn hết cơm và canh mồng tơi.", "Ngủ trưa ngon.", "Chơi trò chơi Rồng rắn lên mây.", None),
        (25, 1, DailyReportStatus.SENT, "Bé Gia Hân hoàn thành xuất sắc bức tranh xé dán.", "Ăn hết khẩu phần dinh dưỡng.", "Ngủ đủ giấc.", "Xé dán bức tranh hoa hướng dương.", None),
        (37, 1, DailyReportStatus.SENT, "Bé Cà Rốt vui vẻ, ăn suất không đậu phộng an toàn.", "Ăn hết cơm và trái cây xế.", "Ngủ ngoan.", "Học kỹ năng chào hỏi lễ phép.", None),
        (49, 1, DailyReportStatus.SENT, "Bé Cốm tích cực luyện tập đọc chữ cái chuẩn bị vào lớp 1.", "Ăn hết phần ăn trưa và xế.", "Ngủ đúng giờ.", "Ghép chữ cái và tô màu chữ A.", None),
        (59, 1, DailyReportStatus.SENT, "Bé Việt Cồ nhanh nhẹn, giúp bạn sắp xếp đồ chơi.", "Ăn hết 1 bát cơm đầy.", "Ngủ sâu.", "Chơi lắp ráp mô hình robot.", None),
    ]

    # --- T-0 (Hom nay): Mam A = 0%; Mam B = SENT; Choi A = 8 READ + SENT; Choi B = SENT + DRAFT; La A = SENT + DRAFT ---
    today_specs: list[tuple[int, DailyReportStatus, str]] = [
        # Mam B (12 be goc)
        (6, DailyReportStatus.SENT, "Bé Bơ hôm nay ăn hết suất cơm trưa, ngủ ngoan và chơi vui cùng lớp Mầm B."),
        (7, DailyReportStatus.SENT, "Bé Bông sức khỏe ổn định, vui chơi nhẹ nhàng trong lớp."),
        (8, DailyReportStatus.SENT, "Bé Sushi dùng sữa không lactose buổi xế, ăn ngon và ngủ sâu."),
        (9, DailyReportStatus.SENT, "Bé Sóc tích cực phát biểu trong giờ học buổi sáng."),
        (10, DailyReportStatus.SENT, "Bé Na hôm nay rất ngoan, tự xúc ăn gọn gàng."),
        (18, DailyReportStatus.SENT, "Bé Sữa hào hứng tham gia trò chơi tập thể buổi chiều."),
        (19, DailyReportStatus.SENT, "Bé Chip vui vẻ, hát rất hay trong giờ sinh hoạt."),
        (20, DailyReportStatus.SENT, "Bé Tôm dùng khẩu phần thịt bằm an toàn, chơi rất khỏe."),
        (21, DailyReportStatus.SENT, "Bé Cún ngủ trưa ngoan, ăn hết suất bánh xế."),
        (22, DailyReportStatus.SENT, "Bé Leo chạy nhảy khỏe khoắn trong giờ vận động."),
        (23, DailyReportStatus.SENT, "Bé Mina vui chơi hòa đồng, tránh món có kiwi."),
        (24, DailyReportStatus.SENT, "Bé Bắp Cải ngoan, giúp cô xếp gối sau giờ ngủ trưa."),
        # Choi A (12 be goc)
        (25, DailyReportStatus.READ, "Bé Gia Hân hôm nay dẫn nhóm đọc đồng dao rất tự tin."),
        (26, DailyReportStatus.READ, "Bé Gấu ăn hết suất trưa và hoàn thành bài vẽ nhanh nhất lớp."),
        (27, DailyReportStatus.READ, "Bé Bông Gòn ăn suất thay thế an toàn, chơi góc xây dựng rất vui."),
        (28, DailyReportStatus.READ, "Bé Tít tập trung học chữ và chia sẻ đồ chơi cùng bạn."),
        (29, DailyReportStatus.READ, "Bé Nấm ngoan ngoãn, ngủ trưa đủ 2 giờ."),
        (30, DailyReportStatus.READ, "Bé Khoai tự giác dọn bàn sau bữa ăn trưa."),
        (31, DailyReportStatus.READ, "Bé Cam dùng suất không đậu nành, vui khỏe cả ngày."),
        (32, DailyReportStatus.READ, "Bé Bi hoạt bát trong giờ vận động sân cỏ."),
        (33, DailyReportStatus.SENT, "Bé Linh Đan hát múa rất dẻo trong giờ âm nhạc."),
        (34, DailyReportStatus.SENT, "Bé Kaka hoàn thành tốt bài tập ghép hình."),
        (35, DailyReportStatus.SENT, "Bé Mèo sức khỏe tốt, ăn ngon và ngủ ngoan."),
        (36, DailyReportStatus.SENT, "Bé Pooh vui vẻ, hòa đồng với bạn bè."),
        # Choi B (10/12 be goc: 47, 48 de trong)
        (37, DailyReportStatus.SENT, "Bé Cà Rốt hôm nay học kỹ năng xếp hàng rất ngoan."),
        (38, DailyReportStatus.SENT, "Bé Táo tự tin kể chuyện trước lớp Chồi B."),
        (39, DailyReportStatus.SENT, "Bé Sumo ăn khỏe, uống đủ nước sau giờ thể dục."),
        (40, DailyReportStatus.SENT, "Bé Búp Bê vẽ tranh phong cảnh rất sáng tạo."),
        (41, DailyReportStatus.SENT, "Bé Tiger dùng suất thịt gà thay thế cá thu an toàn."),
        (42, DailyReportStatus.SENT, "Bé Bơ Sáp vui chơi ngoan, tự cất cặp sách ngăn nắp."),
        (43, DailyReportStatus.SENT, "Bé Sóc Con tích cực tưới cây góc thiên nhiên."),
        (44, DailyReportStatus.SENT, "Bé Dâu ăn hết suất cơm và trái cây buổi xế."),
        (45, DailyReportStatus.DRAFT, "Bản nháp: Bé Tôm Hùm hôm nay ngoan, đang chờ cô Thảo rà soát trước khi gửi."),
        (46, DailyReportStatus.DRAFT, "Bản nháp: Bé Mochi hoàn thành bài thủ công, chờ cô Thảo cập nhật thêm."),
        # La A (9/12 be goc: 58, 59, 60 de trong)
        (49, DailyReportStatus.SENT, "Bé Cốm hôm nay tập tô chữ cái rất đẹp, cô Ngọc khen ngợi."),
        (50, DailyReportStatus.SENT, "Bé An An vui chơi đoàn kết, tự giác giữ vệ sinh cá nhân."),
        (51, DailyReportStatus.SENT, "Bé Hiếu Béo tham gia chạy tiếp sức rất nhiệt tình."),
        (52, DailyReportStatus.SENT, "Bé Suri hoàn thành bài ghép vần nhanh và chính xác."),
        (53, DailyReportStatus.SENT, "Bé Bin Bon ăn uống an toàn, học tập chăm chỉ."),
        (54, DailyReportStatus.SENT, "Bé Kẹo lễ phép, giúp cô sắp xếp vở tập tô."),
        (55, DailyReportStatus.DRAFT, "Bản nháp: Bé Quang Tèo hoàn thành bài toán đếm, chờ cô Ngọc gửi."),
        (56, DailyReportStatus.DRAFT, "Bản nháp: Bé Bánh Mì hoạt động tốt, chờ cô Ngọc hoàn thiện."),
        (57, DailyReportStatus.DRAFT, "Bản nháp: Bé Rồng Con ăn ngủ ngoan, chờ cô Ngọc xác nhận."),
    ]

    reports: list[DailyReport] = []
    activities: list[ActivityEntry] = []
    seen_reports: set[tuple[uuid.UUID, date]] = set()
    report_idx = 0
    activity_idx = 0

    mam_a_report_by_key: dict[tuple[int, int], uuid.UUID] = {}
    historical_report_refs: list[tuple[DailyReport, Child]] = []

    def _emit_report(
        child: Child,
        r_date: date,
        status: DailyReportStatus,
        summary: str,
        meal_desc: str,
        nap_desc: str,
        learn_desc: str,
        extra_entry: tuple[ActivityCategory, str, str, str] | None,
        *,
        report_type: DailyReportType = DailyReportType.INDIVIDUAL,
        source_broadcast_id: uuid.UUID | None = None,
        child_idx_for_map: int | None = None,
        days_ago_for_map: int | None = None,
    ) -> None:
        nonlocal report_idx, activity_idx
        report_idx += 1
        assert child.class_id is not None
        teacher_id = class_teacher[child.class_id]
        rid = _report_id(report_idx)
        days_diff = (today - r_date).days
        base_dt = now - timedelta(days=days_diff)
        is_sent_or_read = status in (DailyReportStatus.SENT, DailyReportStatus.READ)
        sent_dt = base_dt.replace(hour=9, minute=30, second=0, microsecond=0) if is_sent_or_read else None
        read_dt = base_dt.replace(hour=11, minute=15, second=0, microsecond=0) if status == DailyReportStatus.READ else None

        rep = DailyReport(
            daily_report_id=rid,
            teacher_id=teacher_id,
            child_id=child.child_id,
            source_broadcast_id=source_broadcast_id,
            report_type=report_type,
            report_date=r_date,
            summary_text=summary,
            status=status,
            published_at=r_date if is_sent_or_read else None,
            sent_at=sent_dt,
            read_at=read_dt,
            created_at=base_dt,
            updated_at=read_dt or sent_dt or base_dt,
        )
        reports.append(rep)
        seen_reports.add((child.child_id, r_date))

        if child_idx_for_map is not None and days_ago_for_map is not None and child.class_id == CLASS_MAM_A:
            mam_a_report_by_key[(child_idx_for_map, days_ago_for_map)] = rid
        elif r_date < today and is_sent_or_read:
            historical_report_refs.append((rep, child))

        entries: list[tuple[ActivityCategory, str, str, str]] = [
            (ActivityCategory.MEAL, "Bữa ăn", meal_desc, "meal_fork"),
            (ActivityCategory.NAP, "Giấc ngủ trưa", nap_desc, "sleep_moon"),
            (ActivityCategory.LEARNING, "Hoạt động học tập", learn_desc, "book_open"),
        ]
        if extra_entry is not None:
            entries.append(extra_entry)

        for order, (cat, title, desc, icon) in enumerate(entries, start=1):
            activity_idx += 1
            activities.append(
                ActivityEntry(
                    activity_entry_id=_activity_id(activity_idx),
                    daily_report_id=rid,
                    category=cat,
                    title=title,
                    description=desc,
                    entry_order=order,
                    icon_code=icon,
                    created_at=base_dt,
                    updated_at=base_dt,
                )
            )

    for c_idx, days_ago, status, summary, meal_d, nap_d, learn_d, extra in report_specs:
        child = child_by_idx[c_idx]
        r_date = today - timedelta(days=days_ago)
        assert (child.child_id, r_date) not in absent_keys, f"Be {c_idx} bi vang vao ngay {r_date}"
        _emit_report(
            child=child,
            r_date=r_date,
            status=status,
            summary=summary,
            meal_desc=meal_d,
            nap_desc=nap_d,
            learn_desc=learn_d,
            extra_entry=extra,
            child_idx_for_map=c_idx,
            days_ago_for_map=days_ago,
        )

    for c_idx, status, summary in today_specs:
        child = child_by_idx[c_idx]
        if (child.child_id, today) in absent_keys:
            continue
        _emit_report(
            child=child,
            r_date=today,
            status=status,
            summary=summary,
            meal_desc="Ăn hết suất ăn trưa và bữa xế theo thực đơn trường.",
            nap_desc="Ngủ trưa ngoan từ 11h45 đến 13h50.",
            learn_desc="Tham gia đầy đủ giờ học chủ đích và hoạt động vui chơi cùng lớp.",
            extra_entry=None,
        )

    # Bo sung bao cao tren ngay ket thuc (neu la ngay di hoc trong tuan) cho toan bo 10 lop
    if today.weekday() < 5:
        for c_pos, child in enumerate(children):
            if (child.child_id, today) in seen_reports:
                continue
            if (child.child_id, today) in absent_keys:
                continue

            nick = child.nickname or child.full_name
            if child.class_id in (CLASS_MAM_A, CLASS_MAM_B):
                st = DailyReportStatus.SENT
                summary = f"Bé {nick} hôm nay ăn hết suất cơm trưa, ngủ ngoan và chơi vui cùng lớp."
            elif child.class_id in (CLASS_CHOI_A, CLASS_CHOI_C, CLASS_LA_B):
                st = DailyReportStatus.READ if c_pos % 3 == 0 else DailyReportStatus.SENT
                summary = f"Bé {nick} tích cực tham gia giờ học buổi sáng, ăn ngủ đúng giờ và vui vẻ với bạn."
            else:
                st = DailyReportStatus.DRAFT if c_pos % 5 == 4 else DailyReportStatus.SENT
                summary = (
                    f"Bản nháp: Bé {nick} ăn ngủ tốt, đang chờ giáo viên rà soát gửi phụ huynh."
                    if st == DailyReportStatus.DRAFT
                    else f"Bé {nick} hôm nay ngoan, hoàn thành tốt hoạt động tạo hình và vận động ngoài trời."
                )

            _emit_report(
                child=child,
                r_date=today,
                status=st,
                summary=summary,
                meal_desc="Ăn hết khẩu phần ăn trưa và sữa bữa xế theo thực đơn trường.",
                nap_desc="Ngủ trưa ngoan từ 11h45 đến 13h50.",
                learn_desc="Tham gia tích cực giờ học chủ đích và vui chơi góc cùng bạn.",
                extra_entry=None,
            )

    # Bo sung toan bo bao cao lich su tu start_date den today - 1
    meal_templates = [
        "Ăn hết suất cơm trưa thịt bằm bí đỏ và uống hết sữa xế.",
        "Ăn ngoan khẩu phần cơm cá hồi sốt cà chua và tráng miệng trái cây.",
        "Tự xúc ăn gọn gàng hết bát cơm, uống đủ nước ấm trong ngày.",
        "Dùng hết súp buổi sáng, cơm sườn non buổi trưa và bánh flan xế.",
    ]
    nap_templates = [
        "Ngủ sâu giấc từ 11h45 đến 13h50.",
        "Ngủ trưa ngoan 120 phút, dậy tỉnh táo.",
        "Vào giấc ngủ nhanh, ngủ ngon cùng các bạn.",
    ]
    learn_templates = [
        "Tích cực tham gia giờ học kể chuyện và nhận biết hình khối.",
        "Hoàn thành bức tranh tô màu và chơi góc xây dựng rất khéo.",
        "Hát múa tự tin trong giờ âm nhạc, biết chia sẻ đồ chơi cùng bạn.",
        "Tham gia vận động ngoài sân cỏ sôi nổi và xếp hàng trật tự.",
    ]
    extra_pool: list[tuple[ActivityCategory, str, str, str]] = [
        (ActivityCategory.BEHAVIOR, "Thái độ học", "Tập trung lắng nghe cô và giúp bạn dọn đồ chơi.", "star"),
        (ActivityCategory.PLAY, "Hoạt động ngoài trời", "Chơi trò chơi vận động phối hợp nhóm rất hào hứng.", "play"),
        (ActivityCategory.HEALTH, "Sức khỏe", "Thân nhiệt ổn định, bé vui vẻ linh hoạt suốt cả ngày.", "heart"),
    ]

    for day_idx, d in enumerate(school_days):
        if d < start_date or d >= today:
            continue
        for c_pos, child in enumerate(children):
            if (child.child_id, d) in seen_reports or (child.child_id, d) in absent_keys:
                continue

            nick = child.nickname or child.full_name
            exc_bcast_id = exception_broadcast_map.get((child.child_id, d))
            rtype = DailyReportType.EXCEPTION if exc_bcast_id else DailyReportType.INDIVIDUAL
            st = DailyReportStatus.READ if (c_pos + day_idx) % 4 != 0 else DailyReportStatus.SENT
            summary = (
                f"Bé {nick} hôm nay ngoan, ăn ngủ đúng giờ và tham gia hào hứng các hoạt động của lớp."
                if not exc_bcast_id
                else f"Ghi chú riêng cho bé {nick}: Bé cần cô nhắc nhẹ ăn chậm hơn nhưng vẫn hoàn thành tốt suất ăn và vui chơi ngoan."
            )
            extra = extra_pool[(c_pos + day_idx) % len(extra_pool)] if (c_pos + day_idx) % 3 == 0 else None
            _emit_report(
                child=child,
                r_date=d,
                status=st,
                summary=summary,
                meal_desc=meal_templates[(c_pos + day_idx) % len(meal_templates)],
                nap_desc=nap_templates[(c_pos + day_idx) % len(nap_templates)],
                learn_desc=learn_templates[(c_pos + day_idx) % len(learn_templates)],
                extra_entry=extra,
                report_type=rtype,
                source_broadcast_id=exc_bcast_id,
            )

    # --- 12 ReportResponse goc cho lop Mam A ---
    response_specs: list[tuple[int, int, int, uuid.UUID, str, str, bool, bool, int]] = [
        (1, 1, 6, _parent_user_id(1), ResponseAuthorRole.PARENT.value, "Cảm ơn cô Mai, ở nhà Bảo cũng nhắc chuyện kể trên lớp suốt ạ.", True, True, 18),
        (2, 1, 6, USER_MAI, ResponseAuthorRole.TEACHER.value, "Dạ Bảo ngoan và tiếp thu nhanh lắm ạ, ba yên tâm nhé!", True, True, 19),
        (3, 2, 6, _parent_user_id(2), ResponseAuthorRole.PARENT.value, "Cảm ơn cô đã đổi phần ăn không đậu phộng giúp bé Mèo.", True, True, 19),
        (4, 2, 6, USER_MAI, ResponseAuthorRole.TEACHER.value, "Dạ nhà trường luôn ghi chú kỹ dị ứng của bé ạ.", True, True, 20),
        (5, 3, 6, _parent_user_id(3), ResponseAuthorRole.PARENT.value, "Cuối tuần này bé có lịch tiêm nhắc lại, đầu tuần em báo cô sau ạ.", True, True, 20),
        (6, 5, 5, _parent_user_id(5), ResponseAuthorRole.PARENT.value, "Mừng quá mũi bé Mít đã đỡ hẳn, cảm ơn cô Mai chăm bé.", True, True, 19),
        (7, 5, 5, USER_MAI, ResponseAuthorRole.TEACHER.value, "Dạ bé hợp tác xịt mũi nước muối sinh lý rất ngoan ạ.", True, True, 20),
        (8, 1, 3, _parent_user_id(1), ResponseAuthorRole.PARENT.value, "Về nhà bé tự rửa tay 6 bước hướng dẫn cho cả nhà xem luôn cô ơi.", True, True, 18),
        (9, 4, 3, _parent_user_id(4), ResponseAuthorRole.PARENT.value, "Cảm ơn cô Mai đã rèn nếp tự lập cho bé Thỏ ạ.", True, True, 19),
        (10, 14, 2, _parent_user_id(14), ResponseAuthorRole.PARENT.value, "Mẹ mừng quá vì hôm nay bé Mây tự xúc hết cơm rồi!", True, True, 18),
        # 2 phan hoi chua doc (is_read=False) de hien badge cho co Mai
        (11, 1, 1, _parent_user_id(1), ResponseAuthorRole.PARENT.value, "Cô ơi ngày mai cho em dặn mang thêm áo khoác mỏng trong cặp cho Bảo nhé.", False, False, 19),
        (12, 2, 1, _parent_user_id(2), ResponseAuthorRole.PARENT.value, "Cô Mai ơi tối nay bé Mèo ngủ ngon, mai bé xin nghỉ một hôm đi khám tổng quát ạ.", False, False, 20),
    ]

    responses: list[ReportResponse] = []
    for resp_idx, c_idx, days_ago, author_uid, role_str, content, is_read, is_resolved, hour in response_specs:
        child = child_by_idx[c_idx]
        rep_id = mam_a_report_by_key[(c_idx, days_ago)]
        created = (now - timedelta(days=days_ago)).replace(hour=hour - 7, minute=10, second=0, microsecond=0)
        responses.append(
            ReportResponse(
                response_id=_response_id(resp_idx),
                daily_report_id=rep_id,
                child_id=child.child_id,
                author_user_id=author_uid,
                author_role=role_str,
                content=content,
                is_read=is_read,
                is_resolved=is_resolved,
                resolved_at=created + timedelta(minutes=30) if is_resolved else None,
                resolved_by_user_id=USER_MAI if is_resolved else None,
                created_at=created,
                updated_at=created,
            )
        )

    # Bo sung phan hoi lich su cho cac lop trong 3 thang
    parent_msgs = [
        "Cảm ơn cô giáo đã chăm sóc bé chu đáo hôm nay ạ.",
        "Ở nhà bé kể rất vui về giờ học vẽ và hát múa trên lớp!",
        "Nhờ cô lưu ý giúp gia đình nhắc bé uống thêm nước ấm vào buổi chiều ạ.",
        "Mừng quá hôm nay thấy bé ăn hết suất và ngủ trưa ngoan.",
    ]
    teacher_replies = [
        "Dạ cảm ơn phụ huynh, ở lớp bé hợp tác rất ngoan ạ!",
        "Dạ vâng, cô đã ghi chú và theo dõi thêm cho bé rồi ạ.",
        "Cảm ơn ba mẹ đã phối hợp cùng cô để rèn nếp cho bé nhé!",
    ]
    resp_idx = len(response_specs)
    # Chon toi da ~180 bao cao lich su trai deu 3 thang (tranh dung them phan hoi T-1 cua Mam A)
    step = max(1, len(historical_report_refs) // 180)
    for idx_ref in range(0, len(historical_report_refs), step):
        rep, child = historical_report_refs[idx_ref]
        if child.class_id == CLASS_MAM_A and (today - rep.report_date).days <= 6:
            continue
        assert child.parent_id is not None and child.class_id is not None
        p_uid = parent_user_by_parent_id[child.parent_id]
        t_uid = class_teacher_user[child.class_id]
        days_diff = (today - rep.report_date).days
        p_created = (now - timedelta(days=days_diff)).replace(hour=11, minute=30, second=0, microsecond=0)
        is_recent_unread = days_diff == 1 and child.class_id != CLASS_MAM_A and (idx_ref % 3 == 0)

        resp_idx += 1
        responses.append(
            ReportResponse(
                response_id=_response_id(resp_idx),
                daily_report_id=rep.daily_report_id,
                child_id=child.child_id,
                author_user_id=p_uid,
                author_role=ResponseAuthorRole.PARENT.value,
                content=parent_msgs[idx_ref % len(parent_msgs)],
                is_read=not is_recent_unread,
                is_resolved=not is_recent_unread,
                resolved_at=(p_created + timedelta(minutes=25)) if not is_recent_unread else None,
                resolved_by_user_id=t_uid if not is_recent_unread else None,
                created_at=p_created,
                updated_at=p_created,
            )
        )
        if not is_recent_unread and idx_ref % 2 == 0:
            resp_idx += 1
            t_created = p_created + timedelta(minutes=20)
            responses.append(
                ReportResponse(
                    response_id=_response_id(resp_idx),
                    daily_report_id=rep.daily_report_id,
                    child_id=child.child_id,
                    author_user_id=t_uid,
                    author_role=ResponseAuthorRole.TEACHER.value,
                    content=teacher_replies[idx_ref % len(teacher_replies)],
                    is_read=True,
                    is_resolved=True,
                    resolved_at=t_created,
                    resolved_by_user_id=t_uid,
                    created_at=t_created,
                    updated_at=t_created,
                )
            )

    return reports, activities, responses


def _build_health_exams(
    start_date: date,
    today: date,
    now: datetime,
    children: list[Child],
    child_by_idx: dict[int, Child],
    class_grades: dict[uuid.UUID, str],
) -> list[HealthExamination]:
    """Xay dung 63 ban ghi goc + 3 dot kham dinh ky trong 3 thang (giu 5 be chua kham)."""
    specs: list[tuple[int, int, int, float, float, str, uuid.UUID]] = [
        (1, 1, 60, 98.5, 15.2, "Khám đầu năm: Bé phát triển thể lực tốt, linh hoạt, thị lực 10/10.", _parent_user_id(1)),
        (2, 1, 30, 99.5, 15.8, "Đo định kỳ tháng trước: Chiều cao và cân nặng tăng trưởng chuẩn độ tuổi.", _parent_user_id(1)),
        (3, 1, 3, 100.5, 16.2, "Đợt khám sức khỏe mới nhất: Bé khỏe mạnh, vận động tích cực, không sâu răng.", _parent_user_id(1)),
        (4, 2, 60, 95.0, 12.0, "Đầu năm: Thể trạng hơi nhẹ cân, cần bổ sung dinh dưỡng bữa xế.", _parent_user_id(1)),
        (5, 2, 3, 96.5, 13.3, "Khám mới nhất: Bé tăng 1.3kg so với đầu năm, thể trạng đạt chuẩn bình thường.", _parent_user_id(1)),
        (6, 3, 60, 97.0, 18.6, "Đầu năm: Thừa cân nhẹ, tăng cường vận động ngoài trời.", _parent_user_id(1)),
        (7, 3, 3, 98.8, 18.4, "Khám mới nhất: Cân nặng duy trì ổn định, chiều cao tăng 1.8cm so với đầu năm.", _parent_user_id(1)),
        (8, 11, 5, 101.0, 16.0, "Thể lực tốt, tim phổi bình thường, răng miệng sạch.", ADMIN_USER_ID),
        (9, 12, 5, 97.5, 14.5, "Phát triển cân đối, uống sữa hạt đều nên tăng cân ổn định.", ADMIN_USER_ID),
        (10, 13, 5, 100.0, 15.6, "Khỏe mạnh, vận động nhanh nhẹn.", ADMIN_USER_ID),
        (11, 14, 5, 96.0, 12.1, "Hơi nhẹ cân, cần khuyến khích bé ăn đủ suất bữa trưa.", ADMIN_USER_ID),
        (12, 15, 5, 99.0, 15.4, "Phát triển bình thường theo độ tuổi.", ADMIN_USER_ID),
        (13, 16, 5, 98.0, 14.8, "Thị lực tốt, cân nặng đạt chuẩn.", ADMIN_USER_ID),
        (14, 17, 5, 102.0, 19.2, "Thừa cân nhẹ, tăng cường hoạt động ngoài trời.", ADMIN_USER_ID),
        (15, 6, 45, 99.0, 15.3, "Khám đợt 1: Thể trạng bình thường.", ADMIN_USER_ID),
        (16, 6, 5, 100.2, 16.0, "Khám đợt 2: Tăng trưởng tốt cả chiều cao và cân nặng.", ADMIN_USER_ID),
        (17, 7, 45, 97.2, 14.1, "Khám đợt 1: Bình thường, lưu ý tránh phấn hoa.", ADMIN_USER_ID),
        (18, 7, 5, 98.5, 14.8, "Khám đợt 2: Bé khỏe mạnh, da niêm hồng hào.", ADMIN_USER_ID),
        (19, 8, 5, 97.0, 14.2, "Thể trạng bình thường, tiêu hóa ổn định.", ADMIN_USER_ID),
        (20, 9, 5, 99.4, 15.5, "Sức khỏe tốt, mắt bình thường.", ADMIN_USER_ID),
        (21, 10, 5, 96.5, 11.9, "Nhẹ cân nhẹ, tư vấn gia đình bổ sung thêm phô mai/sữa.", ADMIN_USER_ID),
        (22, 18, 5, 100.8, 16.3, "Phát triển thể chất đạt chuẩn WHO.", ADMIN_USER_ID),
        (23, 19, 5, 98.0, 14.6, "Sức khỏe tốt, không phát hiện bất thường.", ADMIN_USER_ID),
        (24, 20, 5, 99.5, 18.9, "Thừa cân nhẹ, điều chỉnh lượng tinh bột buổi tối.", ADMIN_USER_ID),
        (25, 21, 5, 97.8, 14.7, "Khỏe mạnh, vận động linh hoạt.", ADMIN_USER_ID),
        (26, 22, 5, 101.2, 16.1, "Phát triển rất tốt.", ADMIN_USER_ID),
        (27, 23, 5, 98.4, 14.4, "Bình thường, răng hàm đều đẹp.", ADMIN_USER_ID),
        (28, 24, 5, 96.8, 14.9, "Thể trạng bình thường theo lứa tuổi.", ADMIN_USER_ID),
        (29, 25, 45, 105.0, 16.5, "Khám đợt 1: Phát triển cân đối.", ADMIN_USER_ID),
        (30, 25, 4, 106.5, 17.2, "Khám đợt 2: Thể lực tốt, chiều cao vượt chuẩn nhẹ.", ADMIN_USER_ID),
        (31, 26, 4, 107.0, 17.8, "Khỏe mạnh, nhanh nhẹn.", ADMIN_USER_ID),
        (32, 27, 4, 104.5, 16.2, "Phát triển bình thường.", ADMIN_USER_ID),
        (33, 28, 4, 106.0, 17.0, "Sức khỏe ổn định, thị lực 10/10.", ADMIN_USER_ID),
        (34, 29, 4, 103.5, 13.4, "Hơi nhẹ cân, cần chú ý bữa phụ chiều.", ADMIN_USER_ID),
        (35, 30, 4, 105.5, 17.1, "Bình thường, tim phổi trong.", ADMIN_USER_ID),
        (36, 31, 4, 104.0, 16.0, "Phát triển cân đối.", ADMIN_USER_ID),
        (37, 32, 4, 108.0, 18.2, "Thể lực tốt, năng động.", ADMIN_USER_ID),
        (38, 33, 4, 105.2, 16.4, "Khỏe mạnh, không sâu răng.", ADMIN_USER_ID),
        (39, 34, 4, 106.8, 20.4, "Thừa cân nhẹ, khuyến khích chơi thể thao buổi chiều.", ADMIN_USER_ID),
        (40, 35, 4, 103.8, 15.8, "Bình thường theo độ tuổi.", ADMIN_USER_ID),
        (41, 36, 4, 107.5, 17.9, "Sức khỏe tốt.", ADMIN_USER_ID),
        (42, 37, 4, 106.0, 17.4, "Phát triển tốt, tránh thực phẩm chứa đậu phộng.", ADMIN_USER_ID),
        (43, 38, 4, 105.0, 16.5, "Thể trạng bình thường.", ADMIN_USER_ID),
        (44, 39, 4, 106.2, 21.0, "Thừa cân, cần phối hợp dinh dưỡng giữa trường và gia đình.", ADMIN_USER_ID),
        (45, 40, 4, 104.2, 16.1, "Khỏe mạnh, hoạt bát.", ADMIN_USER_ID),
        (46, 41, 4, 105.8, 17.0, "Thể trạng đạt chuẩn.", ADMIN_USER_ID),
        (47, 42, 4, 104.8, 13.6, "Nhẹ cân nhẹ, cần bổ sung thêm sữa và trái cây.", ADMIN_USER_ID),
        (48, 43, 4, 107.2, 17.6, "Phát triển đồng đều.", ADMIN_USER_ID),
        (49, 44, 4, 105.4, 16.3, "Sức khỏe ổn định.", ADMIN_USER_ID),
        (50, 45, 4, 106.5, 17.5, "Khỏe mạnh, vận động tốt.", ADMIN_USER_ID),
        (51, 46, 4, 103.9, 15.9, "Bình thường theo lứa tuổi.", ADMIN_USER_ID),
        (52, 49, 2, 113.0, 19.5, "Phát triển tốt, sẵn sàng thể lực vào lớp 1.", ADMIN_USER_ID),
        (53, 50, 2, 112.0, 19.0, "Thể trạng cân đối, mắt sáng.", ADMIN_USER_ID),
        (54, 51, 2, 114.0, 23.8, "Thừa cân nhẹ, tăng cường vận động chạy nhảy.", ADMIN_USER_ID),
        (55, 52, 2, 111.5, 18.8, "Sức khỏe tốt, răng vĩnh viễn mọc đều.", ADMIN_USER_ID),
        (56, 53, 2, 113.5, 19.8, "Khỏe mạnh, phản xạ nhanh.", ADMIN_USER_ID),
        (57, 54, 2, 110.5, 15.2, "Hơi nhẹ cân, tư vấn bổ sung đạm và sữa.", ADMIN_USER_ID),
        (58, 55, 2, 114.2, 20.1, "Thể lực tốt.", ADMIN_USER_ID),
        (59, 56, 2, 112.4, 19.2, "Phát triển đạt chuẩn WHO.", ADMIN_USER_ID),
        (60, 57, 2, 113.0, 19.4, "Sức khỏe ổn định, đã lưu hồ sơ dị ứng Penicillin.", ADMIN_USER_ID),
        (61, 58, 2, 111.0, 18.6, "Bình thường theo độ tuổi.", ADMIN_USER_ID),
        (62, 59, 2, 115.0, 20.5, "Chiều cao tốt, thể lực khỏe.", ADMIN_USER_ID),
        (63, 49, 45, 111.5, 18.9, "Khám đợt 1: Thể trạng bình thường.", ADMIN_USER_ID),
    ]

    exams: list[HealthExamination] = []
    existing_dates_by_child: dict[uuid.UUID, list[date]] = {}
    manual_anchors_by_child: dict[uuid.UUID, list[tuple[date, float, float]]] = {}
    unexamined_child_ids = {child_by_idx[i].child_id for i in UNEXAMINED_CHILD_INDICES}

    def _add_exam(
        exam_idx: int,
        child: Child,
        exam_date: date,
        height: float,
        weight: float,
        conclusion: str,
        creator_uid: uuid.UUID,
    ) -> None:
        bmi = round(weight / ((height / 100.0) ** 2), 2)
        category: HealthCategory = classify_bmi_who(
            bmi,
            birth_date=child.date_of_birth,
            exam_date=exam_date,
            gender=child.gender,
        )
        days_diff = (today - exam_date).days
        dt = (now - timedelta(days=days_diff)).replace(hour=2, minute=30, second=0, microsecond=0)
        exams.append(
            HealthExamination(
                examination_id=_exam_id(exam_idx),
                child_id=child.child_id,
                examination_date=exam_date,
                height=height,
                weight=weight,
                bmi=bmi,
                health_category=category,
                general_conclusion=conclusion,
                created_by_user_id=creator_uid,
                created_at=dt,
                updated_at=dt,
            )
        )
        existing_dates_by_child.setdefault(child.child_id, []).append(exam_date)

    for exam_idx, c_idx, days_ago, height, weight, conclusion, creator_uid in specs:
        child = child_by_idx[c_idx]
        exam_date = today - timedelta(days=days_ago)
        _add_exam(
            exam_idx=exam_idx,
            child=child,
            exam_date=exam_date,
            height=height,
            weight=weight,
            conclusion=conclusion,
            creator_uid=creator_uid,
        )
        manual_anchors_by_child.setdefault(child.child_id, []).append((exam_date, height, weight))

    for anchors in manual_anchors_by_child.values():
        anchors.sort(key=lambda item: item[0])

    # 3 dot kham dinh ky trong 3 thang: Thang 9, Thang 10, Thang 11
    wave_dates = [
        d
        for d in (
            date(start_date.year, 9, 10),
            date(start_date.year, 10, 15),
            date(start_date.year, 11, 18),
        )
        if start_date <= d <= today
    ]
    base_by_grade = {
        "Mầm": (98.0, 15.1),
        "Chồi": (105.5, 17.0),
        "Lá": (112.5, 19.4),
    }

    exam_idx = len(specs)
    for w_idx, w_date in enumerate(wave_dates, start=1):
        for c_pos, child in enumerate(children):
            if child.child_id in unexamined_child_ids:
                continue
            prev_dates = existing_dates_by_child.get(child.child_id, [])
            if any(abs((w_date - pd).days) <= 7 for pd in prev_dates):
                continue

            anchors = manual_anchors_by_child.get(child.child_id)
            if anchors:
                if w_date < anchors[0][0]:
                    d0, h0, w0 = anchors[0]
                    months_back = (d0 - w_date).days / 30.0
                    height = round(max(75.0, h0 - 0.6 * months_back), 1)
                    weight = round(max(9.0, w0 - 0.2 * months_back), 1)
                elif w_date > anchors[-1][0]:
                    dn, hn, wn = anchors[-1]
                    months_fwd = (w_date - dn).days / 30.0
                    height = round(hn + 0.6 * months_fwd, 1)
                    weight = round(wn + 0.2 * months_fwd, 1)
                else:
                    height, weight = anchors[-1][1], anchors[-1][2]
                    for (d0, h0, w0), (d1, h1, w1) in zip(anchors, anchors[1:]):
                        if d0 <= w_date <= d1:
                            span = max((d1 - d0).days, 1)
                            frac = (w_date - d0).days / span
                            height = round(h0 + (h1 - h0) * frac, 1)
                            weight = round(w0 + (w1 - w0) * frac, 1)
                            break

                bmi_est = round(weight / ((height / 100.0) ** 2), 2)
                cat_est = classify_bmi_who(
                    bmi_est,
                    birth_date=child.date_of_birth,
                    exam_date=w_date,
                    gender=child.gender,
                )
                if cat_est == HealthCategory.UNDERWEIGHT:
                    note_suffix = "Thể trạng hơi nhẹ cân, lưu ý bổ sung thêm sữa và bữa phụ."
                elif cat_est == HealthCategory.OVERWEIGHT:
                    note_suffix = "Thừa cân nhẹ, khuyến khích tăng cường vận động ngoài trời."
                else:
                    note_suffix = "Thể trạng đạt chuẩn phát triển WHO theo độ tuổi."
            else:
                assert child.class_id is not None
                grade = class_grades[child.class_id]
                base_h, base_w = base_by_grade.get(grade, (100.0, 15.5))
                h_var = ((c_pos * 13) % 7 - 3) * 0.6
                height = round(base_h + h_var + (w_idx - 1) * 0.6, 1)

                # ~82% binh thuong, ~9% nhe can, ~9% thua can
                profile_mod = c_pos % 11
                if profile_mod == 0:
                    weight = round(base_w * 0.80 + (w_idx - 1) * 0.2, 1)
                    note_suffix = "Thể trạng hơi nhẹ cân, lưu ý bổ sung thêm sữa và bữa phụ."
                elif profile_mod == 10:
                    weight = round(base_w * 1.24 + (w_idx - 1) * 0.15, 1)
                    note_suffix = "Thừa cân nhẹ, khuyến khích tăng cường vận động ngoài trời."
                else:
                    w_var = ((c_pos * 7) % 5 - 2) * 0.3
                    weight = round(base_w + w_var + (w_idx - 1) * 0.25, 1)
                    note_suffix = "Thể trạng đạt chuẩn phát triển WHO theo độ tuổi."

            exam_idx += 1
            _add_exam(
                exam_idx=exam_idx,
                child=child,
                exam_date=w_date,
                height=height,
                weight=weight,
                conclusion=f"Đợt khám định kỳ tháng {w_date.month}: {note_suffix}",
                creator_uid=ADMIN_USER_ID,
            )

    return exams


def _build_health_incidents(
    start_date: date,
    today: date,
    now: datetime,
    children: list[Child],
    child_by_idx: dict[int, Child],
    class_teacher: dict[uuid.UUID, uuid.UUID],
    school_days: list[date],
) -> list[HealthIncident]:
    """Xay dung 8 su co goc + bo sung su co lich su trai deu 3 thang & 10 lop."""
    specs: list[tuple[int, int, str, timedelta, float | None, str, str]] = [
        (1, 1, HealthIncidentType.HIGH_FEVER.value, timedelta(hours=2), 39.2, "Bé Gia Bảo trán nóng ran, quấy khóc, đo nhiệt kế điện tử 39.2 độ C.", "Cô đã chườm ấm trán, nách, bẹn cho bé, cởi bớt áo khoác và gọi phụ huynh đến đón."),
        (2, 2, HealthIncidentType.ACUTE_ALLERGY.value, timedelta(days=1), None, "Bé Ngọc Ánh xuất hiện mẩn đỏ ở cổ và quanh miệng sau giờ ăn xế.", "Cho bé uống nước lọc, bôi kem làm dịu da dị ứng theo hướng dẫn y tế của trường."),
        (3, 5, HealthIncidentType.HIGH_FEVER.value, timedelta(days=4), 38.6, "Bé Đức Anh sốt 38.6 độ C sau giấc ngủ trưa, kèm sổ mũi.", "Đưa bé xuống phòng y tế nghỉ ngơi, lau ấm và báo phụ huynh."),
        (4, 13, HealthIncidentType.SEVERE_INJURY.value, timedelta(days=7), None, "Bé Gia Hưng bị trượt chân ngã khi chạy ở sân cỏ, trầy xước đầu gối trái.", "Rửa sạch vết xước bằng nước muối sinh lý, sát khuẩn Povidine và dán băng cá nhân."),
        (5, 7, HealthIncidentType.ACUTE_ALLERGY.value, timedelta(days=10), None, "Bé Bảo Ngọc hắt hơi liên tục và ngứa mắt nhẹ sau giờ dạo vườn cổ tích.", "Đưa bé vào phòng máy lạnh rửa mặt sạch sẽ, theo dõi 30 phút đã ổn định."),
        (6, 28, HealthIncidentType.SEVERE_INJURY.value, timedelta(days=14), None, "Bé Minh Triết va nhẹ khuỷu tay vào cạnh bàn khi chơi lắp ráp.", "Chườm lạnh 10 phút giúp giảm sưng, bé hết đau và tiếp tục sinh hoạt bình thường."),
        (7, 41, HealthIncidentType.OTHER.value, timedelta(days=18), 37.1, "Bé Gia Bảo (Chồi B) đau bụng nhẹ và buồn nôn sau giờ ăn sáng.", "Cho bé nằm nghỉ tại phòng y tế, uống nước ấm và báo phụ huynh theo dõi thêm."),
        (8, 57, HealthIncidentType.HIGH_FEVER.value, timedelta(days=22), 38.9, "Bé Hoàng Long sốt 38.9 độ C lúc 10h30, người mệt mỏi.", "Chườm ấm hạ nhiệt, theo dõi sát thân nhiệt và liên hệ gia đình đón sớm."),
    ]

    incidents: list[HealthIncident] = []
    for idx, c_idx, inc_type, delta, temp, desc, action in specs:
        child = child_by_idx[c_idx]
        assert child.class_id is not None
        rep_at = now - delta
        incidents.append(
            HealthIncident(
                incident_id=_incident_id(idx),
                child_id=child.child_id,
                class_id=child.class_id,
                reported_by_id=class_teacher[child.class_id],
                incident_type=inc_type,
                reported_at=rep_at,
                temperature=temp,
                description=desc,
                action_taken=action,
                created_at=rep_at,
                updated_at=now if idx <= 2 else rep_at,
            )
        )

    # Bo sung 32 su co lich su trai deu tu start_date den today - 1
    past_days = [d for d in school_days if start_date <= d < today]
    allergy_children = [c for c in children if c.allergy_status == "present"]
    if past_days:
        step = max(1, len(past_days) // 32)
        inc_idx = len(specs)
        for k in range(32):
            d = past_days[min(k * step, len(past_days) - 1)]
            days_diff = (today - d).days
            rep_at = (now - timedelta(days=days_diff)).replace(hour=3 + (k % 5), minute=15, second=0, microsecond=0)
            mod = k % 4
            if mod == 0:
                child = children[(k * 19) % len(children)]
                inc_type = HealthIncidentType.HIGH_FEVER.value
                temp = round(38.3 + (k % 5) * 0.2, 1)
                desc = f"Bé {child.nickname or child.full_name} sốt {temp} độ C sau giờ ăn trưa."
                action = "Chườm ấm hạ nhiệt, cho uống nước và thông báo phụ huynh."
            elif mod == 1:
                child = children[(k * 23) % len(children)]
                inc_type = HealthIncidentType.SEVERE_INJURY.value
                temp = None
                desc = f"Bé {child.nickname or child.full_name} trầy xước nhẹ đầu gối khi chơi cầu trượt."
                action = "Rửa sạch bằng nước muối sinh lý, sát khuẩn và dán băng cá nhân."
            elif mod == 2 and allergy_children:
                child = allergy_children[k % len(allergy_children)]
                inc_type = HealthIncidentType.ACUTE_ALLERGY.value
                temp = None
                desc = f"Bé {child.nickname or child.full_name} hơi mẩn đỏ vùng má do thời tiết hanh khô."
                action = "Rửa mặt sạch, bôi kem dưỡng dịu da và theo dõi tại lớp."
            else:
                child = children[(k * 29) % len(children)]
                inc_type = HealthIncidentType.OTHER.value
                temp = 37.0
                desc = f"Bé {child.nickname or child.full_name} mệt nhẹ và ăn ít hơn mọi ngày."
                action = "Cho bé nghỉ ngơi ở phòng y tế, uống nước ấm và báo gia đình."

            assert child.class_id is not None
            inc_idx += 1
            incidents.append(
                HealthIncident(
                    incident_id=_incident_id(inc_idx),
                    child_id=child.child_id,
                    class_id=child.class_id,
                    reported_by_id=class_teacher[child.class_id],
                    incident_type=inc_type,
                    reported_at=rep_at,
                    temperature=temp,
                    description=desc,
                    action_taken=action,
                    created_at=rep_at,
                    updated_at=rep_at,
                )
            )

    return incidents


def _build_bugs(now: datetime) -> tuple[list[BugReport], list[BugReportAttachment], list[BugReportHistory]]:
    """Giu nguyen 15 bug report + 5 attachment + 34 history goc va bo sung 10 ticket trong 3 thang."""
    long_desc_block = (
        'Khi em cuộn danh sách trẻ trong lớp xuống khoảng 20 dòng thì giao diện bắt đầu hiển thị '
        'tràn ra ngoài khung màn hình và làm che mất nút "Tạo báo cáo mới" ở phía dưới. Em đã thử '
        "trên nhiều thiết bị khác nhau gồm: Samsung Galaxy A54 (Android 14), Google Pixel 7 (Android 14), "
        "iPhone 14 Pro (iOS 17.4), iPhone SE 2 (iOS 17.2), iPad Air thế hệ 5 (iPadOS 17) — đều gặp "
        "tình trạng tương tự như nhau. Em cũng đã thử xoay ngang màn hình nhưng vẫn bị tràn.\n\n"
        "Các bước tái hiện:\n"
        "1. Đăng nhập bằng tài khoản giáo viên Cô Lan (colan)\n"
        "2. Chọn lớp Mầm B\n"
        '3. Bấm vào "Xem danh sách trẻ" trong menu bên trái\n'
        "4. Cuộn danh sách xuống khoảng 20 dòng\n"
        "5. Quan sát: layout bị tràn, nút bị che\n\n"
        "Mong team kiểm tra vấn đề này sớm để giáo viên và phụ huynh không bị gián đoạn khi sử dụng. "
        "Cảm ơn team rất nhiều!\n\n"
    )

    bugs: list[BugReport] = [
        # 1..9: giu nguyen tu seed.sql
        BugReport(
            bug_report_id=_bug_id(1), user_id=USER_MAI, teacher_id=None,
            title="App crash khi mở báo cáo của bé An",
            description="Bước tái hiện: 1) Mở trang Dashboard 2) Bấm vào bé An 3) App thoát ra ngay. Đã thử 3 lần đều crash. Điện thoại Samsung Galaxy A54, Android 14, app v1.2.3 build 42.",
            category=BugCategory.CRASH, severity=BugSeverity.HIGH, status=BugStatus.OPEN,
            app_version="1.2.3", build_number="42", os_version="Android 14", device_model="Samsung SM-A546B", network_type="wifi",
            resolved_at=None, closed_at=None, created_at=now - timedelta(hours=2), updated_at=now - timedelta(hours=2),
        ),
        BugReport(
            bug_report_id=_bug_id(2), user_id=_parent_user_id(1), teacher_id=TEACHER_MAI,
            title="Không nhận được thông báo khi có báo cáo mới",
            description="Tôi đã bật notification trong cài đặt app nhưng không nhận được thông báo nào khi cô giáo gửi báo cáo. Đã thử cả wifi và 4G. Pixel 7, Android 14.",
            category=BugCategory.NOTIFICATION, severity=BugSeverity.MEDIUM, status=BugStatus.IN_PROGRESS,
            app_version="1.2.3", build_number="42", os_version="Android 14", device_model="Google Pixel 7", network_type="cellular",
            resolved_at=None, closed_at=None, created_at=now - timedelta(days=1), updated_at=now - timedelta(hours=12),
        ),
        BugReport(
            bug_report_id=_bug_id(3), user_id=USER_LAN, teacher_id=TEACHER_MAI,
            title="Giao diện bị lệch trên điện thoại màn hình nhỏ",
            description='Trên điện thoại nhỏ hơn 5.5 inch, button "Tạo báo cáo" bị che bởi navigation bar. Đã test trên iPhone SE 2 và Samsung A13.',
            category=BugCategory.UI, severity=BugSeverity.LOW, status=BugStatus.RESOLVED,
            app_version="1.2.2", build_number="40", os_version="iOS 17.2", device_model="iPhone SE 2", network_type="wifi",
            resolved_at=now - timedelta(hours=2), closed_at=None, created_at=now - timedelta(days=5), updated_at=now - timedelta(hours=2),
        ),
        BugReport(
            bug_report_id=_bug_id(4), user_id=_parent_user_id(2), teacher_id=TEACHER_LAN,
            title="Upload audio bị timeout sau 30 giây",
            description="Mỗi lần upload file audio 3-5 phút, app báo timeout dù wifi rất ổn định. Phải upload lại 3-4 lần mới được. Đã test trên wifi 100Mbps.",
            category=BugCategory.PERFORMANCE, severity=BugSeverity.CRITICAL, status=BugStatus.CLOSED,
            app_version="1.2.0", build_number="38", os_version="Android 13", device_model="Xiaomi Redmi Note 11", network_type="wifi",
            resolved_at=now - timedelta(days=10), closed_at=now - timedelta(days=8), created_at=now - timedelta(days=15), updated_at=now - timedelta(days=8),
        ),
        BugReport(
            bug_report_id=_bug_id(5), user_id=_parent_user_id(3), teacher_id=None,
            title="Đề xuất: Thêm chế độ Dark mode",
            description="App hiện tại chỉ có light mode, mong muốn team thêm dark mode để bảo vệ mắt khi dùng ban đêm. Cảm ơn team!",
            category=BugCategory.OTHER, severity=BugSeverity.LOW, status=BugStatus.WONT_FIX,
            app_version=None, build_number=None, os_version=None, device_model=None, network_type=None,
            resolved_at=None, closed_at=None, created_at=now - timedelta(days=7), updated_at=now - timedelta(days=6),
        ),
        BugReport(
            bug_report_id=_bug_id(6), user_id=USER_LAN, teacher_id=None,
            title="Lỗi giao diện: danh sách trẻ trong lớp bị tràn ra ngoài khung màn hình khi cuộn xuống dưới cùng - đã thử trên nhiều thiết bị Android và iOS khác nhau",
            description="Lỗi mô tả chi tiết:\n\n" + (long_desc_block * 16),
            category=BugCategory.UI, severity=BugSeverity.MEDIUM, status=BugStatus.OPEN,
            app_version="1.2.3", build_number="42", os_version="Android 14", device_model="Samsung SM-A546B", network_type="wifi",
            resolved_at=None, closed_at=None, created_at=now - timedelta(hours=6), updated_at=now - timedelta(hours=6),
        ),
        BugReport(
            bug_report_id=_bug_id(7), user_id=_parent_user_id(4), teacher_id=None,
            title="Không tải được danh sách trẻ khi dùng 3G",
            description='Khi tôi dùng 3G (mạng di động) để mở danh sách trẻ, app báo lỗi "Không thể kết nối máy chủ" dù trước đó vẫn dùng bình thường. Wifi thì vẫn OK. Mong admin xem xét.',
            category=BugCategory.NETWORK, severity=BugSeverity.MEDIUM, status=BugStatus.OPEN,
            app_version="1.1.5", build_number="35", os_version="Android 12", device_model="Samsung Galaxy A13", network_type="cellular",
            resolved_at=None, closed_at=None, created_at=now - timedelta(days=35), updated_at=now - timedelta(days=35),
        ),
        BugReport(
            bug_report_id=_bug_id(8), user_id=_parent_user_id(5), teacher_id=TEACHER_LAN,
            title="Lỗi thanh toán học phí: hệ thống báo sai số tiền",
            description="Tôi thanh toán học phí tháng 10 là 2.500.000đ nhưng hệ thống ghi nhận 5.000.000đ (gấp đôi). Tôi đã gửi kèm hóa đơn chuyển khoản ngân hàng và ảnh chụp màn hình lỗi. Mong team xử lý sớm để khỏi ảnh hưởng tới bé.",
            category=BugCategory.AUTH, severity=BugSeverity.HIGH, status=BugStatus.IN_PROGRESS,
            app_version="1.2.3", build_number="42", os_version="Android 14", device_model="OPPO Reno 8", network_type="wifi",
            resolved_at=None, closed_at=None, created_at=now - timedelta(days=3), updated_at=now - timedelta(hours=6),
        ),
        BugReport(
            bug_report_id=_bug_id(9), user_id=USER_MAI, teacher_id=TEACHER_LAN,
            title="Âm thanh thông báo bị ngắt giữa chừng khi nhận báo cáo mới",
            description="Mỗi lần có thông báo báo cáo mới từ phụ huynh, âm thanh chỉ phát được 1-2 giây rồi bị ngắt, dù file âm thanh dài 5 giây. Đã test trên cả chế độ im lặng và chuông.",
            category=BugCategory.NOTIFICATION, severity=BugSeverity.LOW, status=BugStatus.CLOSED,
            app_version="1.2.1", build_number="39", os_version="Android 13", device_model="Xiaomi Redmi Note 11", network_type="wifi",
            resolved_at=now - timedelta(days=20), closed_at=now - timedelta(days=18), created_at=now - timedelta(days=25), updated_at=now - timedelta(days=18),
        ),
        # 10..15 giu nguyen tu seed_demo v1
        BugReport(
            bug_report_id=_bug_id(10), user_id=USER_HUONG, teacher_id=None,
            title="Lịch học thứ 6 hiển thị chậm khi đổi giữa hai lớp",
            description="Khi chọn xem thời khóa biểu rồi chuyển nhanh từ lớp Chồi A sang Chồi B, danh sách tiết học mất khoảng 3 giây mới cập nhật lại.",
            category=BugCategory.PERFORMANCE, severity=BugSeverity.LOW, status=BugStatus.OPEN,
            app_version="1.2.4", build_number="45", os_version="iOS 17.5", device_model="iPhone 13", network_type="wifi",
            resolved_at=None, closed_at=None, created_at=now - timedelta(days=2), updated_at=now - timedelta(days=2),
        ),
        BugReport(
            bug_report_id=_bug_id(11), user_id=USER_THAO, teacher_id=TEACHER_THAO,
            title="Số lượng trẻ điểm danh trên badge không khớp sau khi duyệt đơn nghỉ",
            description="Sau khi duyệt đơn xin nghỉ phép, màn hình tổng hợp vẫn hiện sĩ số cũ cho tới khi kéo xuống làm mới (pull-to-refresh).",
            category=BugCategory.DATA, severity=BugSeverity.HIGH, status=BugStatus.RESOLVED,
            app_version="1.2.4", build_number="45", os_version="Android 14", device_model="Samsung Galaxy S23", network_type="wifi",
            resolved_at=now - timedelta(days=1), closed_at=None, created_at=now - timedelta(days=4), updated_at=now - timedelta(days=1),
        ),
        BugReport(
            bug_report_id=_bug_id(12), user_id=_parent_user_id(6), teacher_id=TEACHER_NGOC,
            title="Phiên đăng nhập bị thoát sau khi chuyển đổi giữa 2 con",
            description="Khi tôi chuyển từ hồ sơ bé Gia Huy sang bé Khánh An nhiều lần liên tiếp, thỉnh thoảng app yêu cầu đăng nhập lại.",
            category=BugCategory.AUTH, severity=BugSeverity.MEDIUM, status=BugStatus.IN_PROGRESS,
            app_version="1.2.4", build_number="45", os_version="iOS 17.4", device_model="iPhone 14", network_type="cellular",
            resolved_at=None, closed_at=None, created_at=now - timedelta(days=2), updated_at=now - timedelta(hours=10),
        ),
        BugReport(
            bug_report_id=_bug_id(13), user_id=USER_NGOC, teacher_id=None,
            title="Nút gửi khẩn cấp bị che nhẹ bàn phím khi nhập ghi chú dài",
            description="Khi nhập mô tả sự cố sức khỏe quá 4 dòng trên màn hình nhỏ, nút gửi bị sát mép bàn phím.",
            category=BugCategory.UI, severity=BugSeverity.MEDIUM, status=BugStatus.OPEN,
            app_version="1.2.4", build_number="45", os_version="Android 13", device_model="Vivo V27", network_type="wifi",
            resolved_at=None, closed_at=None, created_at=now - timedelta(hours=18), updated_at=now - timedelta(hours=18),
        ),
        BugReport(
            bug_report_id=_bug_id(14), user_id=_parent_user_id(7), teacher_id=TEACHER_LAN,
            title="Biểu đồ cân nặng hiển thị ngày khám theo thứ tự ngược ở bản cũ",
            description="Ở bản 1.2.1 trước đây ngày khám mới nhất bị nằm bên trái, sau khi cập nhật 1.2.4 đã thấy đúng chiều từ trái qua phải.",
            category=BugCategory.DATA, severity=BugSeverity.LOW, status=BugStatus.CLOSED,
            app_version="1.2.1", build_number="39", os_version="Android 13", device_model="Realme 10", network_type="wifi",
            resolved_at=now - timedelta(days=14), closed_at=now - timedelta(days=12), created_at=now - timedelta(days=16), updated_at=now - timedelta(days=12),
        ),
        BugReport(
            bug_report_id=_bug_id(15), user_id=_parent_user_id(11), teacher_id=None,
            title="Ứng dụng tự đóng khi chọn ảnh đại diện dung lượng >15MB",
            description="Tôi chọn ảnh gốc chụp từ máy ảnh để đổi avatar cho bé thì app bị văng ra màn hình chính.",
            category=BugCategory.CRASH, severity=BugSeverity.CRITICAL, status=BugStatus.OPEN,
            app_version="1.2.4", build_number="45", os_version="Android 14", device_model="Xiaomi 13T", network_type="wifi",
            resolved_at=None, closed_at=None, created_at=now - timedelta(hours=8), updated_at=now - timedelta(hours=8),
        ),
    ]

    attachments: list[BugReportAttachment] = [
        BugReportAttachment(
            attachment_id=_attach_id(1), bug_report_id=_bug_id(6),
            file_url="https://minio.kinderlog.local/bug-reports/2026/10/12/screenshot-trang-chi-tiet.jpeg",
            file_name="screenshot-trang-chi-tiet.jpeg", file_size=248531, mime_type="image/jpeg",
            description="Ảnh chụp màn hình trang chi tiết lớp khi bị tràn layout",
            created_at=now - timedelta(hours=6), updated_at=now - timedelta(hours=6),
        ),
        BugReportAttachment(
            attachment_id=_attach_id(2), bug_report_id=_bug_id(6),
            file_url="https://minio.kinderlog.local/bug-reports/2026/10/12/screenshot-ipad-portrait.png",
            file_name="screenshot-ipad-portrait.png", file_size=412876, mime_type="image/png",
            description="Ảnh chụp trên iPad Air xoay dọc - vẫn bị lỗi tương tự",
            created_at=now - timedelta(hours=6), updated_at=now - timedelta(hours=6),
        ),
        BugReportAttachment(
            attachment_id=_attach_id(3), bug_report_id=_bug_id(6),
            file_url="https://minio.kinderlog.local/bug-reports/2026/10/12/screenshot-iphone-se.jpeg",
            file_name="screenshot-iphone-se.jpeg", file_size=187432, mime_type="image/jpeg",
            description="Ảnh chụp trên iPhone SE 2 (màn hình nhỏ nhất trong bộ test)",
            created_at=now - timedelta(hours=5), updated_at=now - timedelta(hours=5),
        ),
        BugReportAttachment(
            attachment_id=_attach_id(4), bug_report_id=_bug_id(8),
            file_url="https://minio.kinderlog.local/bug-reports/2026/10/09/hoa-don-ngan-hang.jpeg",
            file_name="hoa-don-chuyen-khoan-thang-10.jpeg", file_size=356201, mime_type="image/jpeg",
            description="Hóa đơn chuyển khoản ngân hàng - số tiền thực tế 2.500.000đ",
            created_at=now - timedelta(days=3), updated_at=now - timedelta(days=3),
        ),
        BugReportAttachment(
            attachment_id=_attach_id(5), bug_report_id=_bug_id(8),
            file_url="https://minio.kinderlog.local/bug-reports/2026/10/09/screenshot-loi-thanh-toan.png",
            file_name="screenshot-loi-thanh-toan.png", file_size=294102, mime_type="image/png",
            description="Ảnh chụp màn hình hệ thống báo 5.000.000đ thay vì 2.500.000đ",
            created_at=now - timedelta(days=3), updated_at=now - timedelta(days=3),
        ),
    ]

    histories: list[BugReportHistory] = [
        # 1..22 giu nguyen tu seed.sql
        BugReportHistory(history_id=_history_id(1), bug_report_id=_bug_id(1), changed_by_id=USER_MAI, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(hours=2), updated_at=now - timedelta(hours=2)),
        BugReportHistory(history_id=_history_id(2), bug_report_id=_bug_id(2), changed_by_id=_parent_user_id(1), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=1), updated_at=now - timedelta(days=1)),
        BugReportHistory(history_id=_history_id(3), bug_report_id=_bug_id(2), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_MAI, comment="Đã gán cho Cô Mai kiểm tra FCM token trên thiết bị Android.", created_at=now - timedelta(hours=12), updated_at=now - timedelta(hours=12)),
        BugReportHistory(history_id=_history_id(4), bug_report_id=_bug_id(3), changed_by_id=USER_LAN, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(days=5), updated_at=now - timedelta(days=5)),
        BugReportHistory(history_id=_history_id(5), bug_report_id=_bug_id(3), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_MAI, comment="Bắt đầu điều chỉnh responsive padding cho màn hình < 5.5 inch.", created_at=now - timedelta(days=3), updated_at=now - timedelta(days=3)),
        BugReportHistory(history_id=_history_id(6), bug_report_id=_bug_id(3), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.IN_PROGRESS, new_status=BugStatus.RESOLVED, old_teacher_id=TEACHER_MAI, new_teacher_id=TEACHER_MAI, comment="Đã fix padding dưới cùng cho iPhone SE 2 và Samsung A13.", created_at=now - timedelta(hours=2), updated_at=now - timedelta(hours=2)),
        BugReportHistory(history_id=_history_id(7), bug_report_id=_bug_id(4), changed_by_id=_parent_user_id(2), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=15), updated_at=now - timedelta(days=15)),
        BugReportHistory(history_id=_history_id(8), bug_report_id=_bug_id(4), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_LAN, comment="Đã gán cho Cô Lan phối hợp kiểm tra log upload MinIO.", created_at=now - timedelta(days=13), updated_at=now - timedelta(days=13)),
        BugReportHistory(history_id=_history_id(9), bug_report_id=_bug_id(4), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.IN_PROGRESS, new_status=BugStatus.RESOLVED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Đã tăng timeout API upload từ 30s lên 120s và tối ưu chunk upload.", created_at=now - timedelta(days=10), updated_at=now - timedelta(days=10)),
        BugReportHistory(history_id=_history_id(10), bug_report_id=_bug_id(4), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.RESOLVED, new_status=BugStatus.CLOSED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Phụ huynh xác nhận upload mượt mà.", created_at=now - timedelta(days=8), updated_at=now - timedelta(days=8)),
        BugReportHistory(history_id=_history_id(11), bug_report_id=_bug_id(5), changed_by_id=_parent_user_id(3), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=7), updated_at=now - timedelta(days=7)),
        BugReportHistory(history_id=_history_id(12), bug_report_id=_bug_id(5), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.WONT_FIX, old_teacher_id=None, new_teacher_id=None, comment="Ghi nhận đề xuất cho roadmap phiên bản 2.0.", created_at=now - timedelta(days=6), updated_at=now - timedelta(days=6)),
        BugReportHistory(history_id=_history_id(13), bug_report_id=_bug_id(6), changed_by_id=USER_LAN, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher with 3 screenshot attachments", created_at=now - timedelta(hours=6), updated_at=now - timedelta(hours=6)),
        BugReportHistory(history_id=_history_id(14), bug_report_id=_bug_id(7), changed_by_id=_parent_user_id(4), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=35), updated_at=now - timedelta(days=35)),
        BugReportHistory(history_id=_history_id(15), bug_report_id=_bug_id(8), changed_by_id=_parent_user_id(5), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent with 2 payment receipt screenshots", created_at=now - timedelta(days=3), updated_at=now - timedelta(days=3)),
        BugReportHistory(history_id=_history_id(16), bug_report_id=_bug_id(8), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_LAN, comment="Đang kiểm tra giao dịch chuyển khoản và đối chiếu hóa đơn.", created_at=now - timedelta(days=2), updated_at=now - timedelta(days=2)),
        BugReportHistory(history_id=_history_id(17), bug_report_id=_bug_id(8), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.IN_PROGRESS, new_status=BugStatus.IN_PROGRESS, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Đã xác nhận giao dịch 2.500.000đ hợp lệ, đang chuẩn bị điều chỉnh lại hóa đơn.", created_at=now - timedelta(hours=6), updated_at=now - timedelta(hours=6)),
        BugReportHistory(history_id=_history_id(18), bug_report_id=_bug_id(9), changed_by_id=USER_MAI, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(days=25), updated_at=now - timedelta(days=25)),
        BugReportHistory(history_id=_history_id(19), bug_report_id=_bug_id(9), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_LAN, comment="Đang kiểm tra audio codec và cấu hình notification channel trên Android.", created_at=now - timedelta(days=23), updated_at=now - timedelta(days=23)),
        BugReportHistory(history_id=_history_id(20), bug_report_id=_bug_id(9), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.IN_PROGRESS, new_status=BugStatus.RESOLVED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Đã sửa audio channel priority, phát đủ 5 giây không bị ngắt.", created_at=now - timedelta(days=20), updated_at=now - timedelta(days=20)),
        BugReportHistory(history_id=_history_id(21), bug_report_id=_bug_id(9), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.RESOLVED, new_status=BugStatus.CLOSED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Cô Mai xác nhận âm thanh phát đầy đủ sau khi cập nhật app.", created_at=now - timedelta(days=18), updated_at=now - timedelta(days=18)),
        BugReportHistory(history_id=_history_id(22), bug_report_id=_bug_id(9), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.CLOSED, new_status=BugStatus.CLOSED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Đóng ticket sau kiểm tra trên bản 1.2.2.", created_at=now - timedelta(days=18), updated_at=now - timedelta(days=18)),
        # 23..34 cho 6 bug bo sung (10..15)
        BugReportHistory(history_id=_history_id(23), bug_report_id=_bug_id(10), changed_by_id=USER_HUONG, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(days=2), updated_at=now - timedelta(days=2)),
        BugReportHistory(history_id=_history_id(24), bug_report_id=_bug_id(11), changed_by_id=USER_THAO, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(days=4), updated_at=now - timedelta(days=4)),
        BugReportHistory(history_id=_history_id(25), bug_report_id=_bug_id(11), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_THAO, comment="Đã kiểm tra cache state sau duyệt đơn nghỉ.", created_at=now - timedelta(days=3), updated_at=now - timedelta(days=3)),
        BugReportHistory(history_id=_history_id(26), bug_report_id=_bug_id(11), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.IN_PROGRESS, new_status=BugStatus.RESOLVED, old_teacher_id=TEACHER_THAO, new_teacher_id=TEACHER_THAO, comment="Đã trigger refresh sĩ số ngay sau khi duyệt/từ chối đơn.", created_at=now - timedelta(days=1), updated_at=now - timedelta(days=1)),
        BugReportHistory(history_id=_history_id(27), bug_report_id=_bug_id(12), changed_by_id=_parent_user_id(6), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=2), updated_at=now - timedelta(days=2)),
        BugReportHistory(history_id=_history_id(28), bug_report_id=_bug_id(12), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_NGOC, comment="Đang kiểm tra Redis session refresh khi đổi child_id.", created_at=now - timedelta(hours=10), updated_at=now - timedelta(hours=10)),
        BugReportHistory(history_id=_history_id(29), bug_report_id=_bug_id(13), changed_by_id=USER_NGOC, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(hours=18), updated_at=now - timedelta(hours=18)),
        BugReportHistory(history_id=_history_id(30), bug_report_id=_bug_id(14), changed_by_id=_parent_user_id(7), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=16), updated_at=now - timedelta(days=16)),
        BugReportHistory(history_id=_history_id(31), bug_report_id=_bug_id(14), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_LAN, comment="Đang sắp xếp lại danh sách ngày khám theo chiều tăng dần.", created_at=now - timedelta(days=15), updated_at=now - timedelta(days=15)),
        BugReportHistory(history_id=_history_id(32), bug_report_id=_bug_id(14), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.IN_PROGRESS, new_status=BugStatus.RESOLVED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Đã sửa thứ tự sắp xếp và phát hành bản 1.2.4.", created_at=now - timedelta(days=14), updated_at=now - timedelta(days=14)),
        BugReportHistory(history_id=_history_id(33), bug_report_id=_bug_id(14), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.RESOLVED, new_status=BugStatus.CLOSED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Phụ huynh đã xác nhận hiển thị đúng.", created_at=now - timedelta(days=12), updated_at=now - timedelta(days=12)),
        BugReportHistory(history_id=_history_id(34), bug_report_id=_bug_id(15), changed_by_id=_parent_user_id(11), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(hours=8), updated_at=now - timedelta(hours=8)),
    ]

    # Bo sung 10 ticket lich su trai deu trong 3 thang (16..25)
    extra_bug_specs: list[tuple[int, uuid.UUID, uuid.UUID | None, str, str, BugCategory, BugSeverity, BugStatus, int]] = [
        (16, USER_PHUONG, TEACHER_PHUONG, "Đồng bộ điểm danh sáng mất hơn 5 giây", "Khi bấm lưu điểm danh toàn lớp 23 bé, thanh loading quay hơi lâu vào giờ cao điểm.", BugCategory.PERFORMANCE, BugSeverity.LOW, BugStatus.CLOSED, 88),
        (17, USER_TRANG, TEACHER_TRANG, "Không lọc được báo cáo tuần trước trên Admin Web", "Khi chọn bộ lọc ngày cũ ở màn tổng hợp lớp Chồi C, bảng hiển thị chậm.", BugCategory.DATA, BugSeverity.MEDIUM, BugStatus.CLOSED, 80),
        (18, _parent_user_id(56), None, "Ảnh bữa ăn trưa tải chậm trên 4G", "Mở xem lại báo cáo ngày cũ bằng mạng di động hơi chậm hơn wifi.", BugCategory.NETWORK, BugSeverity.LOW, BugStatus.WONT_FIX, 72),
        (19, USER_LINH, TEACHER_LINH, "Cảnh báo trùng phòng chức năng khi xếp TKB", "Khi kéo tiết Mỹ thuật sang thứ 5, thông báo trùng phòng hiện đúng nhưng chữ hơi dài.", BugCategory.UI, BugSeverity.LOW, BugStatus.CLOSED, 65),
        (20, USER_HA, TEACHER_HA, "Xuất file Excel sổ sức khỏe bị lệch cột ghi chú", "Cột kết luận chung bị cắt nhẹ khi mở trên WPS Office.", BugCategory.DATA, BugSeverity.MEDIUM, BugStatus.RESOLVED, 55),
        (21, _parent_user_id(65), None, "Nút gửi phản hồi bấm 2 lần bị gửi đúp", "Khi mạng yếu bấm gửi nhanh 2 lần tạo 2 tin nhắn giống nhau.", BugCategory.UI, BugSeverity.MEDIUM, BugStatus.CLOSED, 48),
        (22, USER_VY, TEACHER_VY, "Âm thanh ghi âm lớp Lá C hơi nhỏ khi phát lại", "Nghe lại file ghi âm trong lớp có tiếng quạt hơi ồn.", BugCategory.OTHER, BugSeverity.LOW, BugStatus.RESOLVED, 42),
        (23, _parent_user_id(80), TEACHER_MAI, "Thông báo đơn xin nghỉ duyệt chậm 2 phút", "Nhận được push thông báo sau khi cô bấm duyệt khoảng 2 phút.", BugCategory.NOTIFICATION, BugSeverity.LOW, BugStatus.CLOSED, 34),
        (24, USER_PHUONG, None, "Màn hình chi tiết bé không tự cuộn lên đầu trang", "Khi chuyển từ bé trước sang bé sau vị trí cuộn vẫn giữ nguyên.", BugCategory.UI, BugSeverity.LOW, BugStatus.IN_PROGRESS, 28),
        (25, _parent_user_id(95), None, "Không xem được lịch sử khám sức khỏe tháng 9", "Trên thiết bị cũ cần kéo xuống để tải thêm dữ liệu.", BugCategory.DATA, BugSeverity.MEDIUM, BugStatus.OPEN, 19),
    ]
    h_idx = 34
    for b_idx, uid, tid, title, desc, cat, sev, st, days_ago in extra_bug_specs:
        c_at = now - timedelta(days=days_ago)
        res_at = (c_at + timedelta(days=2)) if st in (BugStatus.RESOLVED, BugStatus.CLOSED) else None
        cls_at = (c_at + timedelta(days=4)) if st == BugStatus.CLOSED else None
        bugs.append(
            BugReport(
                bug_report_id=_bug_id(b_idx),
                user_id=uid,
                teacher_id=tid,
                title=title,
                description=desc,
                category=cat,
                severity=sev,
                status=st,
                app_version="1.2.3",
                build_number="42",
                os_version="Android 14",
                device_model="Samsung Galaxy A54",
                network_type="wifi",
                resolved_at=res_at,
                closed_at=cls_at,
                created_at=c_at,
                updated_at=cls_at or res_at or c_at,
            )
        )
        h_idx += 1
        histories.append(
            BugReportHistory(
                history_id=_history_id(h_idx),
                bug_report_id=_bug_id(b_idx),
                changed_by_id=uid,
                old_status=None,
                new_status=BugStatus.OPEN,
                old_teacher_id=None,
                new_teacher_id=None,
                comment="Report created",
                created_at=c_at,
                updated_at=c_at,
            )
        )
        if st != BugStatus.OPEN:
            h_idx += 1
            histories.append(
                BugReportHistory(
                    history_id=_history_id(h_idx),
                    bug_report_id=_bug_id(b_idx),
                    changed_by_id=ADMIN_USER_ID,
                    old_status=BugStatus.OPEN,
                    new_status=st,
                    old_teacher_id=None,
                    new_teacher_id=tid,
                    comment="Đã cập nhật trạng thái xử lý",
                    created_at=cls_at or res_at or (c_at + timedelta(days=1)),
                    updated_at=cls_at or res_at or (c_at + timedelta(days=1)),
                )
            )

    return bugs, attachments, histories


def build_dataset(
    start_date: date | None = None,
    today: date | None = None,
    now: datetime | None = None,
) -> SeedDataset:
    """Tao toan bo bo du lieu chuan trong bo nho (100% deterministic, khong random)."""
    ref_today = today or get_default_end_date()
    ref_start = start_date or DEFAULT_START_DATE
    if ref_start > ref_today:
        raise ValueError(f"start_date ({ref_start}) khong duoc lon hon end_date ({ref_today})")
    ref_now = now or _anchor_now_for_date(ref_today)

    schools = [
        School(
            school_id=SCHOOL_ID,
            name="Họa Mi",
            code="KG-HCM-01",
            address="123 Nguyễn Văn Cừ, Quận 5, TP.HCM",
            phone="0901234567",
            email="hoami@kindergarten.edu.vn",
            status=SchoolStatus.ACTIVE,
            created_at=ref_now,
            updated_at=ref_now,
        )
    ]

    classes = [
        Class_(class_id=CLASS_MAM_A, school_id=SCHOOL_ID, name="Mầm A", grade_label="Mầm", room_number="Room 101", capacity=28, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_MAM_B, school_id=SCHOOL_ID, name="Mầm B", grade_label="Mầm", room_number="Room 102", capacity=28, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_CHOI_A, school_id=SCHOOL_ID, name="Chồi A", grade_label="Chồi", room_number="Room 201", capacity=33, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_CHOI_B, school_id=SCHOOL_ID, name="Chồi B", grade_label="Chồi", room_number="Room 202", capacity=33, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_LA_A, school_id=SCHOOL_ID, name="Lá A", grade_label="Lá", room_number="Room 301", capacity=38, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_MAM_C, school_id=SCHOOL_ID, name="Mầm C", grade_label="Mầm", room_number="Room 103", capacity=28, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_CHOI_C, school_id=SCHOOL_ID, name="Chồi C", grade_label="Chồi", room_number="Room 203", capacity=33, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_CHOI_D, school_id=SCHOOL_ID, name="Chồi D", grade_label="Chồi", room_number="Room 204", capacity=33, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_LA_B, school_id=SCHOOL_ID, name="Lá B", grade_label="Lá", room_number="Room 302", capacity=38, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_LA_C, school_id=SCHOOL_ID, name="Lá C", grade_label="Lá", room_number="Room 303", capacity=38, is_active=True, created_at=ref_now, updated_at=ref_now),
    ]
    class_grades: dict[uuid.UUID, str] = {c.class_id: (c.grade_label or "Mầm") for c in classes}

    teachers = [
        # Giao vien chinh (co 1 / lop)
        Teacher(teacher_id=TEACHER_MAI, school_id=SCHOOL_ID, class_id=CLASS_MAM_A, full_name="Nguyễn Thị Mai", email="shimarin395@gmail.com", phone="0987654321", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_LAN, school_id=SCHOOL_ID, class_id=CLASS_MAM_B, full_name="Trần Thị Lan", email="teacher.lan@hoami.edu.vn", phone="0987654322", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_HUONG, school_id=SCHOOL_ID, class_id=CLASS_CHOI_A, full_name="Lê Thị Hương", email="teacher.huong@hoami.edu.vn", phone="0987654323", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_THAO, school_id=SCHOOL_ID, class_id=CLASS_CHOI_B, full_name="Phạm Thị Thảo", email="teacher.thao@hoami.edu.vn", phone="0987654324", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_NGOC, school_id=SCHOOL_ID, class_id=CLASS_LA_A, full_name="Võ Thị Ngọc", email="teacher.ngoc@hoami.edu.vn", phone="0987654325", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_PHUONG, school_id=SCHOOL_ID, class_id=CLASS_MAM_C, full_name="Đặng Thị Phương", email="teacher.phuong@hoami.edu.vn", phone="0987654326", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_TRANG, school_id=SCHOOL_ID, class_id=CLASS_CHOI_C, full_name="Bùi Thị Thu Trang", email="teacher.trang@hoami.edu.vn", phone="0987654327", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_LINH, school_id=SCHOOL_ID, class_id=CLASS_CHOI_D, full_name="Hoàng Thị Mỹ Linh", email="teacher.linh@hoami.edu.vn", phone="0987654328", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_HA, school_id=SCHOOL_ID, class_id=CLASS_LA_B, full_name="Đỗ Thị Thanh Hà", email="teacher.ha@hoami.edu.vn", phone="0987654329", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_VY, school_id=SCHOOL_ID, class_id=CLASS_LA_C, full_name="Phan Thị Tường Vy", email="teacher.vy@hoami.edu.vn", phone="0987654330", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        # Giao vien thu 2 (co 2 / lop -> du 2 co / lop)
        Teacher(teacher_id=TEACHER_AN, school_id=SCHOOL_ID, class_id=CLASS_MAM_A, full_name="Nguyễn Ngọc An", email="teacher.an@hoami.edu.vn", phone="0987654331", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_CHAU, school_id=SCHOOL_ID, class_id=CLASS_MAM_B, full_name="Trần Minh Châu", email="teacher.chau@hoami.edu.vn", phone="0987654332", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_DIEP, school_id=SCHOOL_ID, class_id=CLASS_CHOI_A, full_name="Lê Hồng Diệp", email="teacher.diep@hoami.edu.vn", phone="0987654333", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_GIANG, school_id=SCHOOL_ID, class_id=CLASS_CHOI_B, full_name="Phạm Thu Giang", email="teacher.giang@hoami.edu.vn", phone="0987654334", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_HAN, school_id=SCHOOL_ID, class_id=CLASS_LA_A, full_name="Võ Gia Hân", email="teacher.han@hoami.edu.vn", phone="0987654335", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_NHI, school_id=SCHOOL_ID, class_id=CLASS_MAM_C, full_name="Đặng Yến Nhi", email="teacher.nhi@hoami.edu.vn", phone="0987654336", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_QUYNH, school_id=SCHOOL_ID, class_id=CLASS_CHOI_C, full_name="Bùi Như Quỳnh", email="teacher.quynh@hoami.edu.vn", phone="0987654337", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_THU, school_id=SCHOOL_ID, class_id=CLASS_CHOI_D, full_name="Hoàng Minh Thư", email="teacher.thu@hoami.edu.vn", phone="0987654338", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_TRUC, school_id=SCHOOL_ID, class_id=CLASS_LA_B, full_name="Đỗ Thanh Trúc", email="teacher.truc@hoami.edu.vn", phone="0987654339", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_YEN, school_id=SCHOOL_ID, class_id=CLASS_LA_C, full_name="Phan Hải Yến", email="teacher.yen@hoami.edu.vn", phone="0987654340", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
    ]

    class_teacher: dict[uuid.UUID, uuid.UUID] = {
        t.class_id: t.teacher_id for t in teachers[:10] if t.class_id is not None
    }
    class_teacher_user: dict[uuid.UUID, uuid.UUID] = {
        CLASS_MAM_A: USER_MAI,
        CLASS_MAM_B: USER_LAN,
        CLASS_CHOI_A: USER_HUONG,
        CLASS_CHOI_B: USER_THAO,
        CLASS_LA_A: USER_NGOC,
        CLASS_MAM_C: USER_PHUONG,
        CLASS_CHOI_C: USER_TRANG,
        CLASS_CHOI_D: USER_LINH,
        CLASS_LA_B: USER_HA,
        CLASS_LA_C: USER_VY,
    }

    parents: list[Parent] = []
    users: list[User] = [
        User(
            user_id=ADMIN_USER_ID,
            username="admin",
            password_hash=DEFAULT_PASSWORD_HASH,
            role=UserRole.ADMIN,
            teacher_id=None,
            parent_id=None,
            status=UserStatus.ACTIVE,
            is_verified=True,
            created_at=ref_now,
            updated_at=ref_now,
        ),
        User(user_id=USER_MAI, username="comai", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_MAI, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_LAN, username="colan", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_LAN, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_HUONG, username="cohuong", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_HUONG, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_THAO, username="cothao", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_THAO, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_NGOC, username="congoc", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_NGOC, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_PHUONG, username="cophuong", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_PHUONG, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_TRANG, username="cotrang", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_TRANG, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_LINH, username="colinh", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_LINH, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_HA, username="coha", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_HA, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_VY, username="covy", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_VY, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_AN, username="coan", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_AN, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_CHAU, username="cochau", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_CHAU, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_DIEP, username="codiep", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_DIEP, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_GIANG, username="cogiang", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_GIANG, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_HAN, username="cohan", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_HAN, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_NHI, username="conhi", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_NHI, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_QUYNH, username="coquynh", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_QUYNH, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_THU, username="cothu", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_THU, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_TRUC, username="cotruc", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_TRUC, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        User(user_id=USER_YEN, username="coyen", password_hash=DEFAULT_PASSWORD_HASH, role=UserRole.TEACHER, teacher_id=TEACHER_YEN, parent_id=None, status=UserStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
    ]

    extra_parents, extra_children = _generate_extra_families(class_grades, ref_today)
    reserved_usernames = {u.username for u in users} | {u for p_idx, _, _, _, _, u in PARENT_SPECS if p_idx <= 10}
    all_parent_specs = _assign_parent_accounts(PARENT_SPECS + extra_parents, reserved_usernames)
    all_child_specs = CHILD_SPECS + extra_children

    parent_rel_by_idx: dict[int, str] = {}
    parent_user_by_parent_id: dict[uuid.UUID, uuid.UUID] = {}
    for p_idx, full_name, phone, email, rel, username in all_parent_specs:
        pid = _parent_id(p_idx)
        uid = _parent_user_id(p_idx)
        parent_rel_by_idx[p_idx] = rel
        parent_user_by_parent_id[pid] = uid
        parents.append(
            Parent(
                parent_id=pid,
                full_name=full_name,
                phone=phone,
                email=email,
                relationship_=rel,
                status=ParentStatus.ACTIVE,
                is_verified=True,
                created_at=ref_now,
                updated_at=ref_now,
            )
        )
        users.append(
            User(
                user_id=uid,
                username=username,
                password_hash=DEFAULT_PASSWORD_HASH,
                role=UserRole.PARENT,
                teacher_id=None,
                parent_id=pid,
                status=UserStatus.ACTIVE,
                is_verified=True,
                created_at=ref_now,
                updated_at=ref_now,
            )
        )

    children: list[Child] = []
    parent_children: list[ParentChild] = []
    child_by_idx: dict[int, Child] = {}
    children_by_class: dict[uuid.UUID, list[Child]] = {c.class_id: [] for c in classes}

    grade_birth_years = {
        "Mầm": ref_today.year - 3,
        "Chồi": ref_today.year - 4,
        "Lá": ref_today.year - 5,
    }
    for c_idx, p_idx, class_id, full_name, nickname, dob, gender, allergies, care_notes in all_child_specs:
        cid = _child_id(c_idx)
        pid = _parent_id(p_idx)
        target_year = grade_birth_years.get(class_grades[class_id], ref_today.year - 3)
        try:
            normalized_dob = dob.replace(year=target_year)
        except ValueError:
            normalized_dob = date(target_year, 2, 28)
        allergy_status = "none" if allergies == "Không có" else "present"
        child = Child(
            child_id=cid,
            parent_id=pid,
            class_id=class_id,
            full_name=full_name,
            nickname=nickname,
            date_of_birth=normalized_dob,
            gender=gender,
            medical_allergies=allergies,
            allergy_status=allergy_status,
            care_notes=care_notes,
            status=ChildStatus.ENROLLED,
            created_at=ref_now,
            updated_at=ref_now,
        )
        children.append(child)
        child_by_idx[c_idx] = child
        children_by_class[class_id].append(child)
        parent_children.append(
            ParentChild(
                id=_link_id(c_idx),
                parent_id=pid,
                child_id=cid,
                relationship_=parent_rel_by_idx[p_idx],
                is_primary=True,
                can_pickup=True,
                created_at=ref_now,
                updated_at=ref_now,
            )
        )

    time_slots = [
        TimeSlot(
            slot_id=_slot_id(idx),
            name=name,
            start_time=start_t,
            end_time=end_t,
            order_index=idx,
            created_at=ref_now,
            updated_at=ref_now,
        )
        for idx, name, start_t, end_t in TIME_SLOT_SPECS
    ]

    subjects = [
        Subject(
            subject_id=sid,
            name=name,
            code=code,
            color_code=color,
            description=desc,
            created_at=ref_now,
            updated_at=ref_now,
        )
        for sid, name, code, color, desc in SUBJECT_SPECS
    ]

    rooms = [
        Room(
            room_id=_room_id(idx),
            school_id=SCHOOL_ID,
            class_id=cid,
            name=name,
            room_type=r_type,
            capacity=cap,
            is_shared=is_shared,
            is_active=True,
            created_at=ref_now,
            updated_at=ref_now,
        )
        for idx, cid, name, r_type, cap, is_shared in ROOM_SPECS
    ]

    school_days = _school_days(ref_start, ref_today)
    handcrafted_past_rkeys = _handcrafted_past_report_keys(ref_today, child_by_idx)
    handcrafted_present_att_keys = _handcrafted_present_attendance_keys(ref_today, child_by_idx)
    protected_present_keys = handcrafted_past_rkeys | handcrafted_present_att_keys
    handcrafted_rkeys = _handcrafted_report_keys(ref_today, child_by_idx)

    class_schedules = _build_schedules(ref_now)
    leave_requests, approved_leave_map = _build_leave_requests(
        ref_start, ref_today, ref_now, children, child_by_idx, class_teacher_user, school_days,
        protected_present_keys=protected_present_keys,
    )
    attendance_records, absent_keys = _build_attendance(
        ref_start, ref_today, ref_now, children, child_by_idx, class_teacher, approved_leave_map, school_days,
        protected_present_keys=protected_present_keys,
    )
    voice_sessions, voice_records, broadcasts, exception_bcast_map = _build_voice_and_broadcasts(
        ref_start, ref_today, ref_now, classes, children_by_class, class_teacher, absent_keys, handcrafted_rkeys, school_days
    )
    daily_reports, activity_entries, report_responses = _build_reports_and_responses(
        ref_start,
        ref_today,
        ref_now,
        children,
        child_by_idx,
        class_teacher,
        class_teacher_user,
        parent_user_by_parent_id,
        absent_keys,
        exception_bcast_map,
        school_days,
    )
    health_examinations = _build_health_exams(ref_start, ref_today, ref_now, children, child_by_idx, class_grades)
    health_incidents = _build_health_incidents(
        ref_start, ref_today, ref_now, children, child_by_idx, class_teacher, school_days
    )
    bug_reports, bug_report_attachments, bug_report_histories = _build_bugs(ref_now)

    return SeedDataset(
        schools=schools,
        classes=classes,
        teachers=teachers,
        parents=parents,
        users=users,
        children=children,
        parent_children=parent_children,
        time_slots=time_slots,
        subjects=subjects,
        rooms=rooms,
        class_schedules=class_schedules,
        voice_recording_sessions=voice_sessions,
        voice_records=voice_records,
        class_broadcast_reports=broadcasts,
        daily_reports=daily_reports,
        activity_entries=activity_entries,
        report_responses=report_responses,
        attendance_records=attendance_records,
        leave_requests=leave_requests,
        health_examinations=health_examinations,
        health_incidents=health_incidents,
        bug_reports=bug_reports,
        bug_report_attachments=bug_report_attachments,
        bug_report_histories=bug_report_histories,
    )


def validate_dataset(ds: SeedDataset, today: date | None = None) -> None:
    """Kiem tra toan bo rang buoc khoa ngoai, duy nhat, si so lop, ty le anh em va moc ngay ket thuc."""
    ref_today = today or get_default_end_date()

    def _assert_unique(items: list[Any], key_fn: Any, label: str) -> None:
        seen: set[Any] = set()
        for item in items:
            key = key_fn(item)
            if key in seen:
                raise ValueError(f"Trung lap {label}: {key!r}")
            seen.add(key)

    _assert_unique(ds.schools, lambda x: x.school_id, "school.school_id")
    _assert_unique(ds.schools, lambda x: x.code, "school.code")
    _assert_unique(ds.schools, lambda x: x.name, "school.name")
    _assert_unique(ds.classes, lambda x: x.class_id, "class.class_id")
    _assert_unique(ds.classes, lambda x: (x.school_id, x.name), "class(school_id, name)")
    _assert_unique(ds.teachers, lambda x: x.teacher_id, "teacher.teacher_id")
    _assert_unique(ds.teachers, lambda x: x.email, "teacher.email")
    _assert_unique(ds.parents, lambda x: x.parent_id, "parent.parent_id")
    _assert_unique(ds.parents, lambda x: x.full_name, "parent.full_name")
    _assert_unique(ds.parents, lambda x: x.phone, "parent.phone")
    _assert_unique(ds.parents, lambda x: x.email, "parent.email")
    _assert_unique(ds.users, lambda x: x.user_id, "users.user_id")
    _assert_unique(ds.users, lambda x: x.username, "users.username")
    _assert_unique(ds.children, lambda x: x.child_id, "child.child_id")
    _assert_unique(ds.children, lambda x: x.full_name, "child.full_name")
    _assert_unique(ds.children, lambda x: (x.class_id, x.nickname), "child(class_id, nickname)")
    _assert_unique(ds.parent_children, lambda x: x.id, "parent_child.id")
    _assert_unique(ds.parent_children, lambda x: (x.parent_id, x.child_id), "parent_child(parent_id, child_id)")
    _assert_unique(ds.time_slots, lambda x: x.slot_id, "time_slot.slot_id")
    _assert_unique(ds.subjects, lambda x: x.subject_id, "subject.subject_id")
    _assert_unique(ds.subjects, lambda x: x.name, "subject.name")
    _assert_unique(ds.rooms, lambda x: x.room_id, "room.room_id")
    _assert_unique(ds.class_schedules, lambda x: x.schedule_id, "class_schedule.schedule_id")
    _assert_unique(ds.class_schedules, lambda x: (x.class_id, x.day_of_week, x.slot_id), "class_schedule(class_id, day_of_week, slot_id)")
    _assert_unique(ds.voice_recording_sessions, lambda x: x.session_id, "voice_recording_session.session_id")
    _assert_unique(ds.voice_records, lambda x: x.voice_record_id, "voice_record.voice_record_id")
    _assert_unique(ds.class_broadcast_reports, lambda x: x.broadcast_report_id, "class_broadcast_report.broadcast_report_id")
    _assert_unique(ds.class_broadcast_reports, lambda x: (x.class_id, x.report_date), "class_broadcast_report(class_id, report_date)")
    _assert_unique(ds.daily_reports, lambda x: x.daily_report_id, "daily_report.daily_report_id")
    _assert_unique(ds.daily_reports, lambda x: (x.child_id, x.report_date), "daily_report(child_id, report_date)")
    _assert_unique(ds.activity_entries, lambda x: x.activity_entry_id, "activity_entry.activity_entry_id")
    _assert_unique(ds.report_responses, lambda x: x.response_id, "report_response.response_id")
    _assert_unique(ds.attendance_records, lambda x: x.record_id, "attendance_record.record_id")
    _assert_unique(ds.attendance_records, lambda x: (x.child_id, x.date), "attendance_record(child_id, date)")
    _assert_unique(ds.leave_requests, lambda x: x.leave_id, "leave_request.request_id")
    _assert_unique(ds.health_examinations, lambda x: x.examination_id, "health_examinations.examination_id")
    _assert_unique(ds.health_incidents, lambda x: x.incident_id, "health_incident.incident_id")
    _assert_unique(ds.bug_reports, lambda x: x.bug_report_id, "bug_report.bug_report_id")
    _assert_unique(ds.bug_report_attachments, lambda x: x.attachment_id, "bug_report_attachment.attachment_id")
    _assert_unique(ds.bug_report_histories, lambda x: x.history_id, "bug_report_history.history_id")

    # Kiem tra 10 lop, moi lop dung 2 giao vien, si so theo khoi (Mam 25..28, Choi 30..33, La 35..38)
    if len(ds.classes) != 10:
        raise ValueError(f"Phai co dung 10 lop, hien co {len(ds.classes)}")
    teachers_per_class: dict[uuid.UUID, int] = {}
    for t in ds.teachers:
        assert t.class_id is not None
        teachers_per_class[t.class_id] = teachers_per_class.get(t.class_id, 0) + 1
    if len(teachers_per_class) != len(ds.classes) or any(v != 2 for v in teachers_per_class.values()):
        raise ValueError(f"Moi lop phai co dung 2 giao vien: {teachers_per_class}")

    children_per_class: dict[uuid.UUID, int] = {}
    for c in ds.children:
        assert c.class_id is not None
        children_per_class[c.class_id] = children_per_class.get(c.class_id, 0) + 1
        validate_child_dob(c.date_of_birth, required=True, today=ref_today)
    for cls in ds.classes:
        cnt = children_per_class.get(cls.class_id, 0)
        bounds = GRADE_SIZE_BOUNDS.get(cls.grade_label or "")
        if bounds is None:
            raise ValueError(f"Lop {cls.name} thieu grade_label hop le: {cls.grade_label!r}")
        min_sz, max_sz = bounds
        if not (min_sz <= cnt <= max_sz):
            raise ValueError(f"Lop {cls.name} ({cls.grade_label}) phai co {min_sz}..{max_sz} be, hien co {cnt}")
        if cls.capacity is None or cnt > cls.capacity:
            raise ValueError(f"Lop {cls.name} co {cnt} be vuot capacity={cls.capacity}")

    # Kiem tra ty le be chung phu huynh (~3-4%)
    children_per_parent: dict[uuid.UUID, int] = {}
    for link in ds.parent_children:
        children_per_parent[link.parent_id] = children_per_parent.get(link.parent_id, 0) + 1
    shared_children = sum(cnt for cnt in children_per_parent.values() if cnt >= 2)
    if shared_children == 0:
        raise ValueError("Phai co cac be chung phu huynh")

    # Kiem tra khong trung phong chuc nang / phong hoc rieng trong cung khung gio
    room_by_name = {r.name: r for r in ds.rooms}
    occupied_non_shared: set[tuple[str, int, uuid.UUID | None]] = set()
    for s in ds.class_schedules:
        assert s.room_name is not None
        room = room_by_name.get(s.room_name)
        if room is None:
            raise ValueError(f"TKB tro toi phong khong ton tai: {s.room_name!r}")
        if not room.is_shared:
            key = (s.room_name, s.day_of_week, s.slot_id)
            if key in occupied_non_shared:
                raise ValueError(f"Trung phong khong dung chung: {key}")
            occupied_non_shared.add(key)

    # Kiem tra khoa ngoai co ban
    class_ids = {c.class_id for c in ds.classes}
    teacher_ids = {t.teacher_id for t in ds.teachers}
    parent_ids = {p.parent_id for p in ds.parents}
    user_ids = {u.user_id for u in ds.users}
    child_ids = {c.child_id for c in ds.children}
    report_ids = {r.daily_report_id for r in ds.daily_reports}
    bug_ids = {b.bug_report_id for b in ds.bug_reports}

    for lr in ds.leave_requests:
        if lr.child_id not in child_ids or lr.parent_id not in parent_ids or lr.class_id not in class_ids:
            raise ValueError(f"LeaveRequest FK khong hop le: {lr.leave_id}")
        if lr.approved_by is not None and lr.approved_by not in user_ids:
            raise ValueError(f"LeaveRequest.approved_by khong thuoc users: {lr.approved_by}")

    for hi in ds.health_incidents:
        if hi.child_id not in child_ids or hi.class_id not in class_ids:
            raise ValueError(f"HealthIncident FK khong hop le: {hi.incident_id}")
        if hi.reported_by_id is not None and hi.reported_by_id not in teacher_ids:
            raise ValueError(f"HealthIncident.reported_by_id khong thuoc teacher: {hi.reported_by_id}")

    for rr in ds.report_responses:
        if rr.daily_report_id not in report_ids:
            raise ValueError(f"ReportResponse.daily_report_id khong hop le: {rr.daily_report_id}")

    for att in ds.bug_report_attachments:
        if att.bug_report_id not in bug_ids:
            raise ValueError(f"BugReportAttachment.bug_report_id khong hop le: {att.bug_report_id}")

    for hist in ds.bug_report_histories:
        if hist.bug_report_id not in bug_ids:
            raise ValueError(f"BugReportHistory.bug_report_id khong hop le: {hist.bug_report_id}")

    # Kiem tra nghiem ngat moc ngay ket thuc: khong co ban ghi nao vuot qua ref_today (ke ca theo gio VN UTC+7)
    def _vn_date(dt: datetime) -> date:
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc).astimezone(VN_TZ).date()
        return dt.astimezone(VN_TZ).date()

    for a in ds.attendance_records:
        if a.date > ref_today or _vn_date(a.created_at) > ref_today:
            raise ValueError(f"AttendanceRecord vuot qua end_date {ref_today}: {a.record_id} ({a.date})")
    for r in ds.daily_reports:
        if r.report_date > ref_today or _vn_date(r.created_at) > ref_today:
            raise ValueError(f"DailyReport vuot qua end_date {ref_today}: {r.daily_report_id} ({r.report_date})")
        if r.sent_at is not None and _vn_date(r.sent_at) > ref_today:
            raise ValueError(f"DailyReport.sent_at vuot qua end_date {ref_today}: {r.daily_report_id}")
        if r.read_at is not None and _vn_date(r.read_at) > ref_today:
            raise ValueError(f"DailyReport.read_at vuot qua end_date {ref_today}: {r.daily_report_id}")
    for b in ds.class_broadcast_reports:
        if b.report_date > ref_today or _vn_date(b.created_at) > ref_today:
            raise ValueError(f"ClassBroadcastReport vuot qua end_date {ref_today}: {b.broadcast_report_id}")
    for vs in ds.voice_recording_sessions:
        if vs.recorded_at > ref_today or _vn_date(vs.created_at) > ref_today:
            raise ValueError(f"VoiceRecordingSession vuot qua end_date {ref_today}: {vs.session_id}")
    for vr in ds.voice_records:
        if vr.recorded_at > ref_today or _vn_date(vr.created_at) > ref_today:
            raise ValueError(f"VoiceRecord vuot qua end_date {ref_today}: {vr.voice_record_id}")
    for lr in ds.leave_requests:
        if lr.from_date > ref_today or lr.to_date > ref_today or _vn_date(lr.created_at) > ref_today:
            raise ValueError(f"LeaveRequest vuot qua end_date {ref_today}: {lr.leave_id} ({lr.from_date}..{lr.to_date})")
    for ex in ds.health_examinations:
        if ex.examination_date > ref_today or _vn_date(ex.created_at) > ref_today:
            raise ValueError(f"HealthExamination vuot qua end_date {ref_today}: {ex.examination_id}")
    for hi in ds.health_incidents:
        if _vn_date(hi.reported_at) > ref_today or _vn_date(hi.updated_at) > ref_today:
            raise ValueError(f"HealthIncident vuot qua end_date {ref_today}: {hi.incident_id}")
    for bg in ds.bug_reports:
        if _vn_date(bg.created_at) > ref_today or _vn_date(bg.updated_at) > ref_today:
            raise ValueError(f"BugReport vuot qua end_date {ref_today}: {bg.bug_report_id}")
    for rr in ds.report_responses:
        if _vn_date(rr.created_at) > ref_today:
            raise ValueError(f"ReportResponse vuot qua end_date {ref_today}: {rr.response_id}")

    # Kiem tra chieu cao kham suc khoe cua moi be khong bao gio giam theo thoi gian
    exams_by_child: dict[uuid.UUID, list[HealthExamination]] = {}
    for ex in ds.health_examinations:
        exams_by_child.setdefault(ex.child_id, []).append(ex)
    for cid_k, ex_list in exams_by_child.items():
        ex_list.sort(key=lambda item: item.examination_date)
        for prev_ex, cur_ex in zip(ex_list, ex_list[1:]):
            if prev_ex.height is not None and cur_ex.height is not None and cur_ex.height < prev_ex.height:
                raise ValueError(
                    f"Chieu cao bi giam cho child_id={cid_k}: "
                    f"{prev_ex.examination_date} ({prev_ex.height} cm) -> "
                    f"{cur_ex.examination_date} ({cur_ex.height} cm)"
                )

    # Kiem tra nhat quan Diem danh <-> Bao cao hang ngay:
    # 1) Khong co bat ky bao cao nao cho be vang mat trong ngay
    att_by_child_date = {(a.child_id, a.date): a for a in ds.attendance_records}
    absent_keys = {
        k for k, a in att_by_child_date.items()
        if a.status in (AttendanceStatus.ABSENT, AttendanceStatus.EXCUSED_ABSENT)
    }
    for r in ds.daily_reports:
        if (r.child_id, r.report_date) in absent_keys:
            raise ValueError(f"Khong duoc tao DailyReport cho be vang mat: child_id={r.child_id}, date={r.report_date}")

    # 2) Moi ngay di hoc trong khoang <= ref_today, so bao cao moi lop bang dung (si so - so vang)
    child_class_map = {c.child_id: c.class_id for c in ds.children}
    past_school_days = sorted({
        a.date for a in ds.attendance_records
        if a.date <= ref_today and a.date.weekday() < 5
    })
    reports_per_class_day: dict[tuple[uuid.UUID | None, date], int] = {}
    for r in ds.daily_reports:
        cid = child_class_map.get(r.child_id) if r.child_id else None
        reports_per_class_day[(cid, r.report_date)] = reports_per_class_day.get((cid, r.report_date), 0) + 1
    absent_per_class_day: dict[tuple[uuid.UUID | None, date], int] = {}
    for child_id_k, d_k in absent_keys:
        cid = child_class_map.get(child_id_k)
        absent_per_class_day[(cid, d_k)] = absent_per_class_day.get((cid, d_k), 0) + 1

    day_totals: list[int] = []
    for d in past_school_days:
        day_sum = 0
        for cls in ds.classes:
            enrolled = children_per_class.get(cls.class_id, 0)
            absent_cnt = absent_per_class_day.get((cls.class_id, d), 0)
            rep_cnt = reports_per_class_day.get((cls.class_id, d), 0)
            expected = enrolled - absent_cnt
            if rep_cnt != expected:
                raise ValueError(
                    f"Lech so bao cao lop {cls.name} ngay {d}: "
                    f"co {rep_cnt} bao cao nhung si so {enrolled} - vang {absent_cnt} = {expected}"
                )
            day_sum += rep_cnt
        day_totals.append(day_sum)

    if len(past_school_days) >= 15 and (max(day_totals) - min(day_totals) < 20):
        raise ValueError(
            f"So bao cao giua cac ngay it bien dong: min={min(day_totals)}, max={max(day_totals)}"
        )


# ---------------------------------------------------------------------------
# Database Persistence (Reset + Additive Upsert + Batched Bulk Insert)
# ---------------------------------------------------------------------------


def _table_exists(db: Session, table_name: str) -> bool:
    conn = db.connection()
    return bool(inspect(conn).has_table(table_name))


def reset_database(db: Session) -> list[str]:
    """Xoa toan bo du lieu nghiep vu theo thu tu khoa ngoai (giu nguyen admin_user & alembic_version)."""
    if _table_exists(db, "voice_recording_session"):
        db.execute(text("UPDATE voice_recording_session SET representative_voice_record_id = NULL"))

    cleared: list[str] = []
    for table_name in RESET_DELETE_ORDER:
        if _table_exists(db, table_name):
            db.execute(text(f'DELETE FROM "{table_name}"'))
            cleared.append(table_name)
    db.expire_all()
    return cleared


def _model_to_dicts(model: type[Any], items: list[Any], *, omit_attrs: set[str] | None = None) -> list[dict[str, Any]]:
    mapper = inspect(model)
    col_attrs: list[tuple[str, bool]] = []
    for prop in mapper.column_attrs:
        attr_key = prop.key
        if omit_attrs and attr_key in omit_attrs:
            continue
        col = prop.columns[0]
        has_default = col.default is not None or col.server_default is not None or not col.nullable
        col_attrs.append((attr_key, has_default))
    rows: list[dict[str, Any]] = []
    for item in items:
        row: dict[str, Any] = {}
        for attr_key, has_default in col_attrs:
            val = getattr(item, attr_key)
            if val is not None or not has_default:
                row[attr_key] = val
        rows.append(row)
    return rows


def _insert_batches(
    db: Session,
    model: type[Any],
    items: list[Any],
    *,
    batch_size: int = 2000,
    omit_attrs: set[str] | None = None,
) -> int:
    if not items:
        return 0
    rows = _model_to_dicts(model, items, omit_attrs=omit_attrs)
    for idx in range(0, len(rows), batch_size):
        db.execute(sa.insert(model), rows[idx : idx + batch_size])
    return len(rows)


def _filter_missing_rows(
    db: Session,
    model: type[Any],
    items: list[Any],
    pk_attr: str,
    unique_extractors: list[tuple[tuple[str, ...], Any]] | None = None,
) -> list[Any]:
    """Loc ra nhung item chua ton tai trong DB theo PK va cac khoa duy nhat tu nhien."""
    if not items:
        return []

    pk_col = getattr(model, pk_attr)
    existing_pks = set(db.scalars(select(pk_col)).all())

    existing_uniques: list[set[Any]] = []
    if unique_extractors:
        for col_names, _ in unique_extractors:
            cols = [getattr(model, cname) for cname in col_names]
            rows = db.execute(select(*cols)).all()
            if len(col_names) == 1:
                existing_uniques.append({r[0] for r in rows if r[0] is not None})
            else:
                existing_uniques.append({tuple(r) for r in rows})

    to_insert: list[Any] = []
    for item in items:
        if getattr(item, pk_attr) in existing_pks:
            continue
        conflict = False
        if unique_extractors:
            for (_, key_fn), existing_set in zip(unique_extractors, existing_uniques):
                k = key_fn(item)
                if k is not None and k in existing_set:
                    conflict = True
                    break
        if conflict:
            continue
        to_insert.append(item)
    return to_insert


def _bump_class_capacity_if_needed(db: Session, ds: SeedDataset) -> None:
    """Trong che do upsert: giu nguyen lop cu, chi nang capacity len theo khoi neu nho hon muc tieu."""
    target_by_id = {
        c.class_id: max(c.capacity or 0, CLASS_TARGET_SIZES.get(c.class_id, 28))
        for c in ds.classes
    }
    existing_classes = db.scalars(select(Class_)).all()
    for cls in existing_classes:
        target = target_by_id.get(cls.class_id, 28)
        if cls.capacity is not None and cls.capacity < target:
            db.execute(
                update(Class_)
                .where(Class_.class_id == cls.class_id)
                .values(capacity=target)
            )


def apply_seed(db: Session, ds: SeedDataset, *, reset: bool = False) -> list[str]:
    """Nap bo du lieu chuan vao DB trong 1 transaction (bulk insert sieu toc)."""
    cleared: list[str] = []
    if reset:
        cleared = reset_database(db)
        db.flush()

    if reset:
        _insert_batches(db, School, ds.schools)
        _insert_batches(db, Class_, ds.classes)
        _insert_batches(db, Teacher, ds.teachers)
        _insert_batches(db, Parent, ds.parents)
        _insert_batches(db, User, ds.users)
        _insert_batches(db, Child, ds.children)
        _insert_batches(db, ParentChild, ds.parent_children)
        _insert_batches(db, TimeSlot, ds.time_slots)
        _insert_batches(db, Subject, ds.subjects)
        _insert_batches(db, Room, ds.rooms)
        _insert_batches(db, ClassSchedule, ds.class_schedules)
        _insert_batches(
            db,
            VoiceRecordingSession,
            ds.voice_recording_sessions,
            omit_attrs={"representative_voice_record_id"},
        )
        _insert_batches(db, VoiceRecord, ds.voice_records)
        if ds.voice_recording_sessions:
            for idx in range(0, len(ds.voice_recording_sessions), 2000):
                chunk = ds.voice_recording_sessions[idx : idx + 2000]
                for s in chunk:
                    if s.representative_voice_record_id is not None:
                        db.execute(
                            update(VoiceRecordingSession)
                            .where(VoiceRecordingSession.session_id == s.session_id)
                            .values(representative_voice_record_id=s.representative_voice_record_id)
                        )
        _insert_batches(db, ClassBroadcastReport, ds.class_broadcast_reports)
        _insert_batches(db, LeaveRequest, ds.leave_requests)
        _insert_batches(db, AttendanceRecord, ds.attendance_records)
        _insert_batches(db, DailyReport, ds.daily_reports)
        _insert_batches(db, ActivityEntry, ds.activity_entries)
        _insert_batches(db, ReportResponse, ds.report_responses)
        _insert_batches(db, HealthExamination, ds.health_examinations)
        _insert_batches(db, HealthIncident, ds.health_incidents)
        _insert_batches(db, BugReport, ds.bug_reports)
        _insert_batches(db, BugReportAttachment, ds.bug_report_attachments)
        _insert_batches(db, BugReportHistory, ds.bug_report_histories)
    else:
        # Upsert an toan: giu nguyen ban ghi cu trong DB, chi them ban ghi con thieu
        _insert_batches(
            db, School,
            _filter_missing_rows(db, School, ds.schools, "school_id", [(("code",), lambda x: x.code), (("name",), lambda x: x.name)]),
        )
        _bump_class_capacity_if_needed(db, ds)
        _insert_batches(
            db, Class_,
            _filter_missing_rows(db, Class_, ds.classes, "class_id", [(("school_id", "name"), lambda x: (x.school_id, x.name))]),
        )
        existing_class_ids = set(db.scalars(select(Class_.class_id)).all())

        _insert_batches(
            db, Teacher,
            _filter_missing_rows(
                db, Teacher,
                [t for t in ds.teachers if t.class_id in existing_class_ids],
                "teacher_id", [(("email",), lambda x: x.email)],
            ),
        )
        existing_teacher_ids = set(db.scalars(select(Teacher.teacher_id)).all())

        _insert_batches(
            db, Parent,
            _filter_missing_rows(
                db, Parent, ds.parents, "parent_id",
                [(("phone",), lambda x: x.phone), (("email",), lambda x: x.email)],
            ),
        )
        existing_parent_ids = set(db.scalars(select(Parent.parent_id)).all())

        valid_users = [
            u for u in ds.users
            if (u.teacher_id is None or u.teacher_id in existing_teacher_ids)
            and (u.parent_id is None or u.parent_id in existing_parent_ids)
        ]
        _insert_batches(
            db, User,
            _filter_missing_rows(db, User, valid_users, "user_id", [(("username",), lambda x: x.username)]),
        )
        existing_user_ids = set(db.scalars(select(User.user_id)).all())

        valid_children = [
            c for c in ds.children
            if (c.class_id is None or c.class_id in existing_class_ids)
            and (c.parent_id is None or c.parent_id in existing_parent_ids)
        ]
        _insert_batches(
            db, Child,
            _filter_missing_rows(db, Child, valid_children, "child_id"),
        )
        existing_child_ids = set(db.scalars(select(Child.child_id)).all())

        valid_links = [
            link for link in ds.parent_children
            if link.parent_id in existing_parent_ids and link.child_id in existing_child_ids
        ]
        _insert_batches(
            db, ParentChild,
            _filter_missing_rows(
                db, ParentChild, valid_links, "id",
                [(("parent_id", "child_id"), lambda x: (x.parent_id, x.child_id))],
            ),
        )

        _insert_batches(db, TimeSlot, _filter_missing_rows(db, TimeSlot, ds.time_slots, "slot_id"))
        existing_slot_ids = set(db.scalars(select(TimeSlot.slot_id)).all())

        _insert_batches(
            db, Subject,
            _filter_missing_rows(db, Subject, ds.subjects, "subject_id", [(("name",), lambda x: x.name)]),
        )
        existing_subject_ids = set(db.scalars(select(Subject.subject_id)).all())

        _insert_batches(
            db, Room,
            _filter_missing_rows(
                db, Room,
                [r for r in ds.rooms if r.class_id is None or r.class_id in existing_class_ids],
                "room_id",
            ),
        )

        valid_schedules = [
            s for s in ds.class_schedules
            if s.class_id in existing_class_ids
            and s.subject_id in existing_subject_ids
            and (s.slot_id is None or s.slot_id in existing_slot_ids)
            and (s.teacher_id is None or s.teacher_id in existing_teacher_ids)
        ]
        _insert_batches(
            db, ClassSchedule,
            _filter_missing_rows(
                db, ClassSchedule, valid_schedules, "schedule_id",
                [(("class_id", "day_of_week", "slot_id"), lambda x: (x.class_id, x.day_of_week, x.slot_id))],
            ),
        )

        valid_sessions = [
            s for s in ds.voice_recording_sessions
            if (s.teacher_id is None or s.teacher_id in existing_teacher_ids)
            and (s.class_id is None or s.class_id in existing_class_ids)
            and (s.child_id is None or s.child_id in existing_child_ids)
        ]
        missing_sessions = _filter_missing_rows(db, VoiceRecordingSession, valid_sessions, "session_id")
        _insert_batches(
            db, VoiceRecordingSession, missing_sessions,
            omit_attrs={"representative_voice_record_id"},
        )
        existing_session_ids = set(db.scalars(select(VoiceRecordingSession.session_id)).all())

        valid_voices = [
            v for v in ds.voice_records
            if (v.teacher_id is None or v.teacher_id in existing_teacher_ids)
            and (v.class_id is None or v.class_id in existing_class_ids)
            and (v.child_id is None or v.child_id in existing_child_ids)
            and (v.session_id is None or v.session_id in existing_session_ids)
        ]
        _insert_batches(db, VoiceRecord, _filter_missing_rows(db, VoiceRecord, valid_voices, "voice_record_id"))
        existing_voice_ids = set(db.scalars(select(VoiceRecord.voice_record_id)).all())

        for s in missing_sessions:
            if s.representative_voice_record_id in existing_voice_ids:
                db.execute(
                    update(VoiceRecordingSession)
                    .where(VoiceRecordingSession.session_id == s.session_id)
                    .values(representative_voice_record_id=s.representative_voice_record_id)
                )

        valid_broadcasts = [
            b for b in ds.class_broadcast_reports
            if (b.class_id is None or b.class_id in existing_class_ids)
            and (b.teacher_id is None or b.teacher_id in existing_teacher_ids)
            and (b.voice_record_id is None or b.voice_record_id in existing_voice_ids)
        ]
        _insert_batches(
            db, ClassBroadcastReport,
            _filter_missing_rows(
                db, ClassBroadcastReport, valid_broadcasts, "broadcast_report_id",
                [(("class_id", "report_date"), lambda x: (x.class_id, x.report_date))],
            ),
        )
        existing_broadcast_ids = set(db.scalars(select(ClassBroadcastReport.broadcast_report_id)).all())

        valid_leaves = [
            lr for lr in ds.leave_requests
            if lr.child_id in existing_child_ids
            and lr.parent_id in existing_parent_ids
            and lr.class_id in existing_class_ids
            and (lr.approved_by is None or lr.approved_by in existing_user_ids)
        ]
        _insert_batches(db, LeaveRequest, _filter_missing_rows(db, LeaveRequest, valid_leaves, "leave_id"))
        existing_leave_ids = set(db.scalars(select(LeaveRequest.leave_id)).all())

        valid_att = [
            a for a in ds.attendance_records
            if a.child_id in existing_child_ids
            and a.class_id in existing_class_ids
            and (a.teacher_id is None or a.teacher_id in existing_teacher_ids)
            and (a.source_leave_id is None or a.source_leave_id in existing_leave_ids)
        ]
        _insert_batches(
            db, AttendanceRecord,
            _filter_missing_rows(
                db, AttendanceRecord, valid_att, "record_id",
                [(("child_id", "date"), lambda x: (x.child_id, x.date))],
            ),
        )

        valid_reports = [
            r for r in ds.daily_reports
            if (r.child_id is None or r.child_id in existing_child_ids)
            and (r.teacher_id is None or r.teacher_id in existing_teacher_ids)
            and (r.source_broadcast_id is None or r.source_broadcast_id in existing_broadcast_ids)
        ]
        _insert_batches(
            db, DailyReport,
            _filter_missing_rows(
                db, DailyReport, valid_reports, "daily_report_id",
                [(("child_id", "report_date"), lambda x: (x.child_id, x.report_date))],
            ),
        )
        existing_report_ids = set(db.scalars(select(DailyReport.daily_report_id)).all())

        valid_activities = [a for a in ds.activity_entries if a.daily_report_id in existing_report_ids]
        _insert_batches(db, ActivityEntry, _filter_missing_rows(db, ActivityEntry, valid_activities, "activity_entry_id"))

        valid_responses = [
            rr for rr in ds.report_responses
            if rr.daily_report_id in existing_report_ids
            and (rr.child_id is None or rr.child_id in existing_child_ids)
            and (rr.author_user_id is None or rr.author_user_id in existing_user_ids)
            and (rr.resolved_by_user_id is None or rr.resolved_by_user_id in existing_user_ids)
        ]
        _insert_batches(db, ReportResponse, _filter_missing_rows(db, ReportResponse, valid_responses, "response_id"))

        valid_exams = [
            e for e in ds.health_examinations
            if e.child_id in existing_child_ids
            and (e.created_by_user_id is None or e.created_by_user_id in existing_user_ids)
        ]
        _insert_batches(
            db, HealthExamination,
            _filter_missing_rows(db, HealthExamination, valid_exams, "examination_id"),
        )

        valid_incidents = [
            hi for hi in ds.health_incidents
            if hi.child_id in existing_child_ids
            and hi.class_id in existing_class_ids
            and (hi.reported_by_id is None or hi.reported_by_id in existing_teacher_ids)
        ]
        _insert_batches(db, HealthIncident, _filter_missing_rows(db, HealthIncident, valid_incidents, "incident_id"))

        valid_bugs = [
            b for b in ds.bug_reports
            if (b.user_id is None or b.user_id in existing_user_ids)
            and (b.teacher_id is None or b.teacher_id in existing_teacher_ids)
        ]
        _insert_batches(db, BugReport, _filter_missing_rows(db, BugReport, valid_bugs, "bug_report_id"))
        existing_bug_ids = set(db.scalars(select(BugReport.bug_report_id)).all())

        valid_atts = [att for att in ds.bug_report_attachments if att.bug_report_id in existing_bug_ids]
        _insert_batches(db, BugReportAttachment, _filter_missing_rows(db, BugReportAttachment, valid_atts, "attachment_id"))

        valid_hists = [
            h for h in ds.bug_report_histories
            if h.bug_report_id in existing_bug_ids
            and (h.changed_by_id is None or h.changed_by_id in existing_user_ids)
            and (h.old_teacher_id is None or h.old_teacher_id in existing_teacher_ids)
            and (h.new_teacher_id is None or h.new_teacher_id in existing_teacher_ids)
        ]
        _insert_batches(db, BugReportHistory, _filter_missing_rows(db, BugReportHistory, valid_hists, "history_id"))

    # Dong bo bang M2M teacher_class vi app/core/access.py truy van truc tiep bang nay
    if _table_exists(db, "teacher_class"):
        existing_tc = {
            (r[0], r[1])
            for r in db.execute(text("SELECT teacher_id, class_id FROM teacher_class")).all()
        }
        teacher_rows = db.execute(
            text("SELECT teacher_id, class_id FROM teacher WHERE class_id IS NOT NULL")
        ).all()
        for tid, cid in teacher_rows:
            if (tid, cid) not in existing_tc:
                db.execute(
                    text("INSERT INTO teacher_class (teacher_id, class_id) VALUES (:tid, :cid)"),
                    {"tid": tid, "cid": cid},
                )

    return cleared


def format_summary(ds: SeedDataset, *, start_date: date | None = None, today: date | None = None) -> str:
    children_per_parent: dict[uuid.UUID, int] = {}
    for link in ds.parent_children:
        children_per_parent[link.parent_id] = children_per_parent.get(link.parent_id, 0) + 1
    shared_children = sum(cnt for cnt in children_per_parent.values() if cnt >= 2)
    shared_pct = (shared_children / len(ds.children) * 100) if ds.children else 0.0

    rows = [
        ("school", len(ds.schools)),
        ("class", len(ds.classes)),
        ("teacher", len(ds.teachers)),
        ("parent", len(ds.parents)),
        ("users", len(ds.users)),
        ("child", len(ds.children)),
        ("parent_child", len(ds.parent_children)),
        ("time_slot", len(ds.time_slots)),
        ("subject", len(ds.subjects)),
        ("room", len(ds.rooms)),
        ("class_schedule", len(ds.class_schedules)),
        ("voice_recording_session", len(ds.voice_recording_sessions)),
        ("voice_record", len(ds.voice_records)),
        ("class_broadcast_report", len(ds.class_broadcast_reports)),
        ("daily_report", len(ds.daily_reports)),
        ("activity_entry", len(ds.activity_entries)),
        ("report_response", len(ds.report_responses)),
        ("attendance_record", len(ds.attendance_records)),
        ("leave_request", len(ds.leave_requests)),
        ("health_examinations", len(ds.health_examinations)),
        ("health_incident", len(ds.health_incidents)),
        ("bug_report", len(ds.bug_reports)),
        ("bug_report_attachment", len(ds.bug_report_attachments)),
        ("bug_report_history", len(ds.bug_report_histories)),
    ]
    lines = ["=== KinderLog Demo Seed Summary ==="]
    if start_date and today:
        lines.append(f"  Range               : {start_date.isoformat()} -> {today.isoformat()}")
        past_rep_counts: dict[date, int] = {}
        for r in ds.daily_reports:
            if start_date <= r.report_date <= today and r.report_date.weekday() < 5:
                past_rep_counts[r.report_date] = past_rep_counts.get(r.report_date, 0) + 1
        if past_rep_counts:
            lines.append(
                f"  Daily reports/day   : min={min(past_rep_counts.values())} .. max={max(past_rep_counts.values())}"
            )
    lines.append(f"  Shared-parent kids  : {shared_children}/{len(ds.children)} ({shared_pct:.2f}%)")
    for name, count in rows:
        lines.append(f"  - {name:<25}: {count}")
    return "\n".join(lines)


def _parse_iso_date(raw: str) -> date:
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Ngay khong hop le (can YYYY-MM-DD): {raw!r}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Nap / Reset bo du lieu demo chuan (10 lop, 20 co, 312 be, tu 01/09 den ngay hom kia) cho KinderLog",
    )
    parser.add_argument(
        "--start-date",
        type=_parse_iso_date,
        default=DEFAULT_START_DATE,
        help="Ngay bat dau do du lieu lich su (YYYY-MM-DD, mac dinh: 2026-09-01)",
    )
    parser.add_argument(
        "--end-date",
        type=_parse_iso_date,
        default=None,
        help="Ngay ket thuc (YYYY-MM-DD, mac dinh: ngay hom kia = hom nay - 2 ngay theo gio VN)",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Xoa sach du lieu nghiep vu cu (giu admin_user va alembic_version) roi nap lai tu dau",
    )
    parser.add_argument(
        "--yes", "-y",
        action="store_true",
        help="Bo qua buoc hoi xac nhan khi chay --reset (dung cho CI/VPS)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chi tao & kiem tra du lieu trong bo nho, khong ket noi database",
    )
    args = parser.parse_args(argv)

    end_date = args.end_date or get_default_end_date()
    now = _anchor_now_for_date(end_date)
    ds = build_dataset(start_date=args.start_date, today=end_date, now=now)
    validate_dataset(ds, today=end_date)
    print(format_summary(ds, start_date=args.start_date, today=end_date))

    if args.dry_run:
        print("\n[dry-run] Du lieu hop le 100%, khong ghi vao database.")
        return 0

    if args.reset and not args.yes:
        confirm = input(
            "\n[CANH BAO] --reset se XOA TOAN BO du lieu nghiep vu hien tai "
            "(giu lai admin_user & alembic_version). Tiep tuc? [y/N]: "
        ).strip().lower()
        if confirm not in ("y", "yes"):
            print("Da huy thao tac.")
            return 1

    db = SessionLocal()
    try:
        cleared = apply_seed(db, ds, reset=args.reset)
        db.commit()
        if args.reset:
            print(f"\n[OK] Da reset {len(cleared)} bang va nap lai toan bo du lieu chuan.")
        else:
            print("\n[OK] Da nap/bo sung du lieu chuan thanh cong (upsert).")
        return 0
    except Exception as exc:
        db.rollback()
        print(f"\n[LOI] Rollback transaction: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())

