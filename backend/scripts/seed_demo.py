"""
scripts/seed_demo.py
====================
Script nap du lieu chuan (deterministic, khong random) cho moi truong Demo / Bao ve.
Giu nguyen toan bo ban ghi & UUID goc tu ``backend/seed.sql`` va mo rong thanh:
  - 1 truong (Hoa Mi)
  - 5 lop (Mam A, Mam B, Choi A, Choi B, La A)
  - 5 giao vien (1 co / lop)
  - 55 phu huynh (co 5 phu huynh co 2 con hoc khac lop)
  - 60 hoc sinh (12 be / lop)
  - Day du du lieu nghiep vu (>50 ban ghi o cac bang chinh):
    Room (15), TimeSlot (12), Subject (9), ClassSchedule (300),
    DailyReport (~103), ActivityEntry (>300), ReportResponse (12),
    AttendanceRecord (96), LeaveRequest (16), HealthExamination (63),
    HealthIncident (8), BugReport (15), BugReportAttachment (5), BugReportHistory (36).

Usage:
    cd backend
    python -m scripts.seed_demo --dry-run
    python -m scripts.seed_demo
    python -m scripts.seed_demo --reset --yes
"""

from __future__ import annotations

import argparse
import sys
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_today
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
    DailyReport,
    DailyReportStatus,
    DailyReportType,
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

SCHOOL_ID = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001")
ADMIN_USER_ID = uuid.UUID("99999999-0000-0000-0000-000000000001")

CLASS_MAM_A = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000001")
CLASS_MAM_B = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000002")
CLASS_CHOI_A = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000003")
CLASS_CHOI_B = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000004")
CLASS_LA_A = uuid.UUID("aaaaaaaa-0000-0000-0000-000000000005")

TEACHER_MAI = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000001")
TEACHER_LAN = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000002")
TEACHER_HUONG = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000003")
TEACHER_THAO = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000004")
TEACHER_NGOC = uuid.UUID("bbbbbbbb-0000-0000-0000-000000000005")

USER_MAI = uuid.UUID("11111111-0000-0000-0000-000000000001")
USER_LAN = uuid.UUID("11111111-0000-0000-0000-000000000002")
USER_HUONG = uuid.UUID("11111111-0000-0000-0000-000000000003")
USER_THAO = uuid.UUID("11111111-0000-0000-0000-000000000004")
USER_NGOC = uuid.UUID("11111111-0000-0000-0000-000000000005")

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


# ---------------------------------------------------------------------------
# Du lieu tuong minh: Phu huynh (55) + Hoc sinh (60)
# ---------------------------------------------------------------------------

# (idx, full_name, phone, email, relationship, username)
# 1..10 giu nguyen hoan toan tu backend/seed.sql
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
# 1..10 giu nguyen hoan toan tu backend/seed.sql
# 5 phu huynh co 2 con khac lop: tuan(1->1,25), nam(2->2,37), hung(3->3,49), thao(4->4,26), dung(6->6,50)
CHILD_SPECS: list[tuple[int, int, uuid.UUID, str, str, date, str, str, str | None]] = [
    # --- Lop Mam A (12 be) ---
    (1, 1, CLASS_MAM_A, "Trần Gia Bảo", "Bảo Bảo", date(2021, 3, 15), "male", "Không có", "Bé thích đọc truyện tranh trước giờ ngủ trưa"),
    (2, 2, CLASS_MAM_A, "Lê Ngọc Ánh", "Bống", date(2021, 5, 20), "female", "Dị ứng đậu phộng", "Tránh tuyệt đối các món có lạc, bơ đậu phộng"),
    (3, 3, CLASS_MAM_A, "Phạm Minh Khang", "Khang Khang", date(2021, 7, 10), "male", "Dị ứng tôm cua, hải sản", "Thay khẩu phần tôm cua bằng thịt nạc/cá đồng"),
    (4, 4, CLASS_MAM_A, "Vũ Thùy Chi", "Bé Thỏ", date(2021, 9, 12), "female", "Không có", None),
    (5, 5, CLASS_MAM_A, "Đỗ Đức Anh", "Mít", date(2021, 11, 5), "male", "Viêm mũi dị ứng thời tiết", "Nhắc bé đeo khẩu trang khi trời trở gió"),
    (11, 11, CLASS_MAM_A, "Võ Thiên Ân", "Sóc Nâu", date(2021, 2, 11), "male", "Không có", None),
    (12, 12, CLASS_MAM_A, "Trương Bảo Trâm", "Bắp", date(2021, 4, 3), "female", "Dị ứng sữa bò tươi", "Dùng sữa hạt do gia đình gửi kèm"),
    (13, 13, CLASS_MAM_A, "Huỳnh Gia Hưng", "Ken", date(2021, 6, 18), "male", "Không có", None),
    (14, 14, CLASS_MAM_A, "Phan Tuệ Nhi", "Mây", date(2021, 8, 22), "female", "Không có", "Bé ăn chậm, cần động viên nhẹ nhàng"),
    (15, 15, CLASS_MAM_A, "Lý Minh Quân", "Bin", date(2021, 10, 9), "male", "Dị ứng trứng gà", "Không ăn trứng trong bữa sáng và bữa xế"),
    (16, 16, CLASS_MAM_A, "Đinh Hà Vy", "Cherry", date(2021, 12, 1), "female", "Không có", None),
    (17, 17, CLASS_MAM_A, "Mai Đăng Khôi", "Coca", date(2021, 1, 27), "male", "Không có", None),
    # --- Lop Mam B (12 be) ---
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
    # --- Lop Choi A (12 be) ---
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
    # --- Lop Choi B (12 be) ---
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
    # --- Lop La A (12 be) ---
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


# ---------------------------------------------------------------------------
# Thoi khoa bieu & Phong hoc (300 tiet = 5 lop x 5 ngay x 12 tiet)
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
    (1, CLASS_MAM_A, "Phòng học Mầm A", "CLASSROOM", 25, False),
    (2, CLASS_MAM_B, "Phòng học Mầm B", "CLASSROOM", 25, False),
    (3, None, "Phòng Mỹ thuật & Tạo hình", "FUNCTIONAL", 30, False),
    (4, None, "Phòng Âm nhạc & Vận động", "FUNCTIONAL", 30, False),
    (5, None, "Phòng Thể chất & Đa năng", "FUNCTIONAL", 35, False),
    (6, None, "Phòng Tin học / Đa phương tiện", "FUNCTIONAL", 25, False),
    (7, None, "Sân cỏ", "OUTDOOR", 60, True),
    (8, None, "Sân trường", "OUTDOOR", 100, True),
    (9, None, "Khu vui chơi cát nước", "OUTDOOR", 40, True),
    (10, None, "Vườn cổ tích & Khám phá", "OUTDOOR", 40, True),
    (11, None, "Nhà ăn & Bếp bán trú", "COMMON", 80, True),
    (12, None, "Phòng y tế", "COMMON", 10, True),
    # 3 phong rieng cho 3 lop moi
    (13, CLASS_CHOI_A, "Phòng học Chồi A", "CLASSROOM", 25, False),
    (14, CLASS_CHOI_B, "Phòng học Chồi B", "CLASSROOM", 25, False),
    (15, CLASS_LA_A, "Phòng học Lá A", "CLASSROOM", 25, False),
]

# Slot 3 (8h10 - 8h40) cua 5 lop tu Thu 2..Thu 6 — dam bao khong trung phong chuc nang!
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
}


# ---------------------------------------------------------------------------
# Data container & Builder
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


def _build_schedules(now: datetime) -> list[ClassSchedule]:
    """Xay dung 300 tiet TKB tuong minh cho 5 lop (Thu 2..Thu 6, 12 tiet/ngay)."""
    class_meta = [
        (CLASS_MAM_A, "fa000000", TEACHER_MAI, "Phòng học Mầm A"),
        (CLASS_MAM_B, "fb000000", TEACHER_LAN, "Phòng học Mầm B"),
        (CLASS_CHOI_A, "fc000000", TEACHER_HUONG, "Phòng học Chồi A"),
        (CLASS_CHOI_B, "fd000000", TEACHER_THAO, "Phòng học Chồi B"),
        (CLASS_LA_A, "fe000000", TEACHER_NGOC, "Phòng học Lá A"),
    ]
    schedules: list[ClassSchedule] = []
    for class_id, uuid_prefix, teacher_id, home_room in class_meta:
        for day in range(2, 7):
            s3_subj, s3_act, s3_content, s3_room = SLOT3_CURRICULUM[(class_id, day)]
            day_rows: list[tuple[int, uuid.UUID, str, str, str]] = [
                (1, SUBJ_REC, "Đón trẻ", "Cô quản trẻ chơi tự do. Cô trao đổi với phụ huynh những thông tin cần thiết", home_room),
                (2, SUBJ_PHY, "Tập thể dục - Ăn sáng", "7h30 Thể dục buổi sáng. 7h40 Ăn sáng", "Sân trường"),
                (3, s3_subj, s3_act, s3_content, s3_room),
                (4, SUBJ_MEAL, "Ăn giữa giờ - Vệ sinh", "Trẻ uống nước trái cây hoặc ăn nhẹ giữa giờ. Trẻ đi vệ sinh", home_room),
                (5, SUBJ_PLAY, "Hoạt động vui chơi", "Giáo viên tổ chức cho trẻ hoạt động vui chơi theo kế hoạch", home_room),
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


def _build_reports_and_responses(
    today: date,
    now: datetime,
    child_by_idx: dict[int, Child],
    class_teacher: dict[uuid.UUID, uuid.UUID],
) -> tuple[list[DailyReport], list[ActivityEntry], list[ReportResponse]]:
    """Xay dung 103 DailyReport (phu du 7 ngay T-6..T), >320 ActivityEntry va 12 ReportResponse."""
    # (child_idx, days_ago, status, summary, meal_desc, nap_desc, learn_desc, extra_entry)
    # 60 bao cao qua khu (T-6..T-1: moi ngay 10 be tu 5 lop) + 43 bao cao hom nay (T-0: Mam B, Choi A, Choi B, La A; Mam A = 0%)
    report_specs: list[tuple[int, int, DailyReportStatus, str, str, str, str, tuple[ActivityCategory, str, str, str] | None]] = [
        # --- T-6 (10 bao cao) ---
        (1, 6, DailyReportStatus.READ, "Bé Bảo Bảo hôm nay ngoan, ăn hết suất và vui vẻ cùng bạn.", "Ăn hết suất cơm trưa và 1 hộp sữa chua bữa xế.", "Ngủ sâu từ 11h45 đến 13h50.", "Tham gia ghép chữ cái và trả lời đúng câu hỏi của cô.", (ActivityCategory.BEHAVIOR, "Thái độ học", "Tập trung, biết chia sẻ đồ chơi với bạn.", "smile")),
        (2, 6, DailyReportStatus.READ, "Bé Bống vui chơi hào hứng, thực đơn đã đổi sang suất không đậu phộng.", "Ăn hết 2/3 bát cơm, dùng suất riêng an toàn dị ứng.", "Ngủ ngoan 120 phút.", "Tô màu bức tranh hoa hướng dương rất khéo.", None),
        (3, 6, DailyReportStatus.READ, "Bé Khang Khang ăn ngon miệng, chạy nhảy ngoài sân rất khỏe.", "Ăn hết suất thịt bằm bí đỏ, uống đủ nước.", "Ngủ trưa đúng giờ.", "Chơi cầu trượt và đá bóng cùng nhóm bạn.", (ActivityCategory.PLAY, "Ngoài trời", "Chơi đá bóng phối hợp tốt với các bạn.", "play")),
        (6, 6, DailyReportStatus.READ, "Bé Bơ tích cực phát biểu trong giờ kể chuyện buổi sáng.", "Ăn hết suất cơm và canh rau ngót.", "Ngủ trưa ngon giấc.", "Nhớ tên các nhân vật trong truyện Chú Gà Trống.", None),
        (7, 6, DailyReportStatus.READ, "Bé Bông ngoan, hạn chế chơi gần bồn hoa nên không bị hắt hơi.", "Ăn tốt bữa sáng và bữa trưa.", "Ngủ đủ giấc.", "Hát theo nhịp bài Cháu Yêu Bà rất tự tin.", None),
        (25, 6, DailyReportStatus.READ, "Bé Gia Hân chăm chỉ, biết giúp cô thu dọn bút màu sau giờ học.", "Ăn sạch khẩu phần cơm trưa và canh chua.", "Ngủ trưa 2 tiếng.", "Cắt dán hình ngôi nhà nhiều màu sắc.", (ActivityCategory.BEHAVIOR, "Kỹ năng tự phục vụ", "Tự cất khay cơm và gấp khăn gọn gàng.", "star")),
        (26, 6, DailyReportStatus.READ, "Bé Gấu vận động khỏe, ăn xế hết ly sinh tố bơ.", "Ăn hết suất trưa và xế.", "Ngủ ngoan.", "Hoàn thành bài tập đi thăng bằng.", None),
        (37, 6, DailyReportStatus.READ, "Bé Cà Rốt ăn ngon với suất riêng không lạc, vui vẻ cả ngày.", "Ăn hết suất ăn trưa.", "Ngủ trưa sâu giấc.", "Tập hát bài Cả Nhà Thương Nhau.", None),
        (49, 6, DailyReportStatus.READ, "Bé Cốm tích cực luyện chữ cái và kể lại truyện rất mạch lạc.", "Ăn hết khẩu phần dinh dưỡng.", "Ngủ đúng giờ quy định.", "Viết đúng nét cong tròn và chữ O.", None),
        (50, 6, DailyReportStatus.READ, "Bé An An hòa đồng, thích chơi góc xây dựng cùng các bạn.", "Ăn tốt, uống hết sữa buổi xế.", "Ngủ ngoan 120 phút.", "Xây mô hình công viên xanh cùng tổ.", None),
        # --- T-5 (10 bao cao) ---
        (1, 5, DailyReportStatus.READ, "Bé Bảo Bảo tích cực tham gia trò chơi dân gian ngoài sân cỏ.", "Ăn hết 1 bát cơm đầy và trái cây tráng miệng.", "Ngủ từ 11h40 đến 13h50.", "Nhận biết 5 hình khối cơ bản.", None),
        (4, 5, DailyReportStatus.READ, "Bé Thỏ hôm nay vẽ tranh rất đẹp và biết nhường bạn bút sáp.", "Ăn ngoan, không bỏ thừa thức ăn.", "Ngủ trưa ngoan.", "Vẽ đàn cá nhiều màu sắc.", (ActivityCategory.PLAY, "Vui chơi góc", "Chơi bác sĩ rất nhập vai cùng bạn Bống.", "play")),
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
        (2, 4, DailyReportStatus.READ, "Bé Bống vui vẻ, tự xúc hết phần súp buổi sáng.", "Ăn hết súp gà và cơm trưa không đậu phộng.", "Ngủ sâu giấc.", "Làm quen bài hát Chú Voi Con Ở Bản Đôn.", None),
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
        (3, 3, DailyReportStatus.READ, "Bé Khang Khang ngoan, tự xếp dép ngay ngắn lên kệ.", "Ăn suất thay thế thịt heo bằm hết sạch.", "Ngủ trưa 120 phút.", "Xếp hàng trật tự khi di chuyển ra sân.", None),
        (4, 3, DailyReportStatus.READ, "Bé Thỏ vui tươi, biết giúp bạn cài nút áo sau giờ ngủ.", "Ăn hết cơm và bánh flan xế.", "Ngủ ngon giấc.", "Thực hành kỹ năng tự mặc áo khoác.", None),
        (13, 3, DailyReportStatus.READ, "Bé Ken hào hứng với trò chơi vận động ném bóng.", "Ăn hết suất cơm trưa.", "Ngủ sâu.", "Ném bóng trúng đích 4/5 lần.", None),
        (18, 3, DailyReportStatus.READ, "Bé Sữa hôm nay ăn rất nhanh và sạch sẽ.", "Ăn hết 1 bát cơm và uống hết hộp sữa.", "Ngủ ngoan.", "Chơi góc bán hàng cùng bạn Bơ.", None),
        (30, 3, DailyReportStatus.READ, "Bé Khoai tập trung khi nghe cô hướng dẫn lắp ráp lego.", "Ăn hết suất trưa và xế.", "Ngủ đủ giấc.", "Lắp ghép mô hình xe cứu hỏa.", None),
        (41, 3, DailyReportStatus.READ, "Bé Tiger dùng thực đơn thay thế cá thu an toàn, chơi vui.", "Ăn hết suất thịt bò xào rau củ.", "Ngủ ngon.", "Nhận biết màu sắc qua trò chơi phân loại.", None),
        (42, 3, DailyReportStatus.READ, "Bé Bơ Sáp hát rất hay, mạnh dạn biểu diễn trước lớp.", "Ăn ngon miệng.", "Ngủ trưa ngoan.", "Biểu diễn văn nghệ cùng nhóm bạn.", None),
        (55, 3, DailyReportStatus.READ, "Bé Quang Tèo nhanh nhẹn, hoàn thành tốt bài tập đếm số.", "Ăn hết khẩu phần.", "Ngủ sâu.", "Đếm đúng từ 1 đến 20 và nhận mặt số.", None),
        (56, 3, DailyReportStatus.READ, "Bé Bánh Mì chăm chỉ luyện viết và biết chia sẻ đồ dùng.", "Ăn hết suất cơm và trái cây.", "Ngủ đúng giờ.", "Tập viết các chữ cái nhóm tròn.", None),
        # --- T-2 (10 bao cao) ---
        (2, 2, DailyReportStatus.READ, "Bé Bống vui vẻ suốt buổi, biết tự uống nước đầy đủ.", "Ăn hết suất cơm trưa an toàn không đậu phộng.", "Ngủ ngon 125 phút.", "Nghe đọc truyện cổ tích Tấm Cám.", None),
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
        (2, 1, DailyReportStatus.SENT, "Bé Bống vui khỏe, cuối giờ hơi mệt nhẹ do chạy nhảy nhiều.", "Ăn hết suất cơm trưa, ăn xế hết bánh flan.", "Ngủ được 90 phút.", "Kể chuyện theo tranh cùng cô Mai.", (ActivityCategory.HEALTH, "Theo dõi cuối ngày", "Bé hơi mệt nhẹ lúc 16h, đã cho nghỉ ngơi và uống nước.", "heart")),
        (3, 1, DailyReportStatus.READ, "Bé Khang Khang ngoan, thích nhất hoạt động ngoài trời.", "Ăn suất thay thế thịt heo kho tàu hết sạch.", "Ngủ sâu giấc.", "Tham gia trò chơi kéo co cùng các bạn Mầm A.", None),
        (4, 1, DailyReportStatus.SENT, "Bé Thỏ tự tin đứng lên hát tặng cả lớp bài Cháu Lên Ba.", "Ăn hết cơm trưa và uống hết sữa.", "Ngủ ngoan 120 phút.", "Tập hát và múa minh họa.", None),
        (5, 1, DailyReportStatus.SENT, "Bé Mít mũi đã hết chảy, ăn ngủ rất tốt.", "Ăn ngon miệng, hết khẩu phần.", "Ngủ sâu giấc.", "Tập xếp khối gỗ thành tháp cao.", None),
        (6, 1, DailyReportStatus.READ, "Bé Bơ hào hứng tham gia hoạt động ngoài trời ở sân cỏ.", "Ăn hết cơm và canh mồng tơi.", "Ngủ trưa ngon.", "Chơi trò chơi Rồng rắn lên mây.", None),
        (25, 1, DailyReportStatus.SENT, "Bé Gia Hân hoàn thành xuất sắc bức tranh xé dán.", "Ăn hết khẩu phần dinh dưỡng.", "Ngủ đủ giấc.", "Xé dán bức tranh hoa hướng dương.", None),
        (37, 1, DailyReportStatus.SENT, "Bé Cà Rốt vui vẻ, ăn suất không đậu phộng an toàn.", "Ăn hết cơm và trái cây xế.", "Ngủ ngoan.", "Học kỹ năng chào hỏi lễ phép.", None),
        (49, 1, DailyReportStatus.SENT, "Bé Cốm tích cực luyện tập đọc chữ cái chuẩn bị vào lớp 1.", "Ăn hết phần ăn trưa và xế.", "Ngủ đúng giờ.", "Ghép chữ cái và tô màu chữ A.", None),
        (59, 1, DailyReportStatus.SENT, "Bé Việt Cồ nhanh nhẹn, giúp bạn sắp xếp đồ chơi.", "Ăn hết 1 bát cơm đầy.", "Ngủ sâu.", "Chơi lắp ráp mô hình robot.", None),
    ]

    # --- T-0 (Hom nay): Mam A = 0%; Mam B = 12/12 SENT; Choi A = 8 READ + 4 SENT; Choi B = 8 SENT + 2 DRAFT; La A = 6 SENT + 3 DRAFT ---
    today_specs: list[tuple[int, DailyReportStatus, str]] = [
        # Mam B (12/12 SENT -> 100%)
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
        # Choi A (12/12: 8 READ + 4 SENT -> 100%)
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
        # Choi B (8 SENT + 2 DRAFT -> 66.7% hoan thanh, 2 be 47,48 chua tao)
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
        # La A (6 SENT + 3 DRAFT -> 50% hoan thanh, 3 be 58,59,60 chua tao)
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
    report_idx = 0
    activity_idx = 0

    # Map luu report_id cua cac bao cao Mam A de gan ReportResponse
    mam_a_report_by_key: dict[tuple[int, int], uuid.UUID] = {}

    def _add_report(
        child_idx: int,
        days_ago: int,
        status: DailyReportStatus,
        summary: str,
        meal_desc: str,
        nap_desc: str,
        learn_desc: str,
        extra_entry: tuple[ActivityCategory, str, str, str] | None,
    ) -> None:
        nonlocal report_idx, activity_idx
        report_idx += 1
        child = child_by_idx[child_idx]
        assert child.class_id is not None
        teacher_id = class_teacher[child.class_id]
        r_date = today - timedelta(days=days_ago)
        rid = _report_id(report_idx)
        base_dt = now - timedelta(days=days_ago)
        is_sent_or_read = status in (DailyReportStatus.SENT, DailyReportStatus.READ)
        sent_dt = base_dt.replace(hour=16, minute=30, second=0, microsecond=0) if is_sent_or_read else None
        read_dt = base_dt.replace(hour=18, minute=15, second=0, microsecond=0) if status == DailyReportStatus.READ else None

        reports.append(
            DailyReport(
                daily_report_id=rid,
                teacher_id=teacher_id,
                child_id=child.child_id,
                report_type=DailyReportType.INDIVIDUAL,
                report_date=r_date,
                summary_text=summary,
                status=status,
                published_at=r_date if is_sent_or_read else None,
                sent_at=sent_dt,
                read_at=read_dt,
                created_at=base_dt,
                updated_at=read_dt or sent_dt or base_dt,
            )
        )
        if child.class_id == CLASS_MAM_A:
            mam_a_report_by_key[(child_idx, days_ago)] = rid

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

    for item in report_specs:
        _add_report(*item)

    for child_idx, status, summary in today_specs:
        _add_report(
            child_idx=child_idx,
            days_ago=0,
            status=status,
            summary=summary,
            meal_desc="Ăn hết suất ăn trưa và bữa xế theo thực đơn trường.",
            nap_desc="Ngủ trưa ngoan từ 11h45 đến 13h50.",
            learn_desc="Tham gia đầy đủ giờ học chủ đích và hoạt động vui chơi cùng lớp.",
            extra_entry=None,
        )

    # 12 ReportResponse tuong minh cho cac bao cao cua lop Mam A
    # (resp_idx, child_idx, days_ago, author_user_id, role, content, is_read, is_resolved, hours_offset)
    response_specs: list[tuple[int, int, int, uuid.UUID, str, str, bool, bool, int]] = [
        (1, 1, 6, _parent_user_id(1), ResponseAuthorRole.PARENT.value, "Cảm ơn cô Mai, ở nhà Bảo cũng nhắc chuyện kể trên lớp suốt ạ.", True, True, 18),
        (2, 1, 6, USER_MAI, ResponseAuthorRole.TEACHER.value, "Dạ Bảo ngoan và tiếp thu nhanh lắm ạ, ba yên tâm nhé!", True, True, 19),
        (3, 2, 6, _parent_user_id(2), ResponseAuthorRole.PARENT.value, "Cảm ơn cô đã đổi phần ăn không đậu phộng giúp bé Bống.", True, True, 19),
        (4, 2, 6, USER_MAI, ResponseAuthorRole.TEACHER.value, "Dạ nhà trường luôn ghi chú kỹ dị ứng của bé ạ.", True, True, 20),
        (5, 3, 6, _parent_user_id(3), ResponseAuthorRole.PARENT.value, "Cuối tuần này bé có lịch tiêm nhắc lại, đầu tuần em báo cô sau ạ.", True, True, 20),
        (6, 5, 5, _parent_user_id(5), ResponseAuthorRole.PARENT.value, "Mừng quá mũi bé Mít đã đỡ hẳn, cảm ơn cô Mai chăm bé.", True, True, 19),
        (7, 5, 5, USER_MAI, ResponseAuthorRole.TEACHER.value, "Dạ bé hợp tác xịt mũi nước muối sinh lý rất ngoan ạ.", True, True, 20),
        (8, 1, 3, _parent_user_id(1), ResponseAuthorRole.PARENT.value, "Về nhà bé tự rửa tay 6 bước hướng dẫn cho cả nhà xem luôn cô ơi.", True, True, 18),
        (9, 4, 3, _parent_user_id(4), ResponseAuthorRole.PARENT.value, "Cảm ơn cô Mai đã rèn nếp tự lập cho bé Thỏ ạ.", True, True, 19),
        (10, 14, 2, _parent_user_id(14), ResponseAuthorRole.PARENT.value, "Mẹ mừng quá vì hôm nay bé Mây tự xúc hết cơm rồi!", True, True, 18),
        # 2 phan hoi chua doc (is_read=False) de hien badge cho co Mai
        (11, 1, 1, _parent_user_id(1), ResponseAuthorRole.PARENT.value, "Cô ơi ngày mai cho em dặn mang thêm áo khoác mỏng trong cặp cho Bảo nhé.", False, False, 19),
        (12, 2, 1, _parent_user_id(2), ResponseAuthorRole.PARENT.value, "Cô Mai ơi tối nay bé Bống ngủ ngon, mai bé xin nghỉ một hôm đi khám tổng quát ạ.", False, False, 20),
    ]

    responses: list[ReportResponse] = []
    for resp_idx, c_idx, days_ago, author_uid, role_str, content, is_read, is_resolved, hour in response_specs:
        child = child_by_idx[c_idx]
        rep_id = mam_a_report_by_key[(c_idx, days_ago)]
        created = (now - timedelta(days=days_ago)).replace(hour=hour, minute=10, second=0, microsecond=0)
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

    return reports, activities, responses


def _build_attendance(
    today: date,
    now: datetime,
    child_by_idx: dict[int, Child],
    class_teacher: dict[uuid.UUID, uuid.UUID],
) -> list[AttendanceRecord]:
    """Xay dung 96 ban ghi diem danh:
    - Mam A: T-3, T-2, T-1 (36 dong) -> hom nay (T-0) de trong 0 dong de co Mai diem danh live.
    - Mam B: T-1 (12 dong) + T-0 (12 dong).
    - Choi A, Choi B, La A: T-0 (36 dong).
    """
    records: list[AttendanceRecord] = []
    att_idx = 0

    def _add(
        child_idx: int,
        days_ago: int,
        status: AttendanceStatus,
        check_in: time | None = None,
        eta: time | None = None,
        note: str | None = None,
    ) -> None:
        nonlocal att_idx
        att_idx += 1
        child = child_by_idx[child_idx]
        assert child.class_id is not None
        rec_date = today - timedelta(days=days_ago)
        base_dt = now - timedelta(days=days_ago)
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
                created_at=base_dt,
                updated_at=base_dt,
            )
        )

    # Mam A: T-3, T-2, T-1 (12 be x 3 ngay = 36 dong)
    mam_a_indices = [1, 2, 3, 4, 5, 11, 12, 13, 14, 15, 16, 17]
    for days_ago in (3, 2, 1):
        for c_idx in mam_a_indices:
            if days_ago == 3 and c_idx == 14:
                _add(c_idx, days_ago, AttendanceStatus.EXCUSED_ABSENT, note="Phụ huynh xin nghỉ đi khám răng")
            elif days_ago == 2 and c_idx == 15:
                _add(c_idx, days_ago, AttendanceStatus.LATE, check_in=time(8, 25), eta=time(8, 30), note="Kẹt xe buổi sáng")
            elif days_ago == 1 and c_idx == 17:
                _add(c_idx, days_ago, AttendanceStatus.ABSENT, note="Nghỉ chưa rõ lý do, cô đã gọi điện hỏi thăm")
            else:
                _add(c_idx, days_ago, AttendanceStatus.PRESENT, check_in=time(7, 35))

    # Mam B: T-1 (12 dong) + T-0 (12 dong)
    mam_b_indices = [6, 7, 8, 9, 10, 18, 19, 20, 21, 22, 23, 24]
    for c_idx in mam_b_indices:
        if c_idx == 20:
            _add(c_idx, 1, AttendanceStatus.EXCUSED_ABSENT, note="Nghỉ về quê cùng gia đình")
        else:
            _add(c_idx, 1, AttendanceStatus.PRESENT, check_in=time(7, 40))

    for c_idx in mam_b_indices:
        if c_idx == 9:
            _add(c_idx, 0, AttendanceStatus.LATE, check_in=time(8, 15), eta=time(8, 15), note="Ba đưa đi khám mắt buổi sáng")
        elif c_idx == 24:
            _add(c_idx, 0, AttendanceStatus.EXCUSED_ABSENT, note="Xin nghỉ phép 1 ngày")
        else:
            _add(c_idx, 0, AttendanceStatus.PRESENT, check_in=time(7, 30))

    # Choi A: T-0 (12 dong)
    for c_idx in range(25, 37):
        if c_idx == 33:
            _add(c_idx, 0, AttendanceStatus.EXCUSED_ABSENT, note="Xin nghỉ đi đám cưới người thân")
        elif c_idx == 36:
            _add(c_idx, 0, AttendanceStatus.LATE, check_in=time(8, 20), eta=time(8, 20), note="Đến muộn có báo trước")
        else:
            _add(c_idx, 0, AttendanceStatus.PRESENT, check_in=time(7, 35))

    # Choi B: T-0 (12 dong)
    for c_idx in range(37, 49):
        if c_idx == 47:
            _add(c_idx, 0, AttendanceStatus.ABSENT, note="Chưa thấy phụ huynh đưa trẻ đến lớp")
        elif c_idx == 48:
            _add(c_idx, 0, AttendanceStatus.EXCUSED_ABSENT, note="Xin nghỉ ho nhẹ")
        else:
            _add(c_idx, 0, AttendanceStatus.PRESENT, check_in=time(7, 40))

    # La A: T-0 (12 dong)
    for c_idx in range(49, 61):
        if c_idx == 58:
            _add(c_idx, 0, AttendanceStatus.LATE, check_in=time(8, 10), eta=time(8, 10), note="Đến muộn 10 phút")
        elif c_idx == 60:
            _add(c_idx, 0, AttendanceStatus.EXCUSED_ABSENT, note="Nghỉ phép 2 ngày")
        else:
            _add(c_idx, 0, AttendanceStatus.PRESENT, check_in=time(7, 30))

    return records


def _build_leave_requests(
    today: date,
    now: datetime,
    child_by_idx: dict[int, Child],
    class_teacher_user: dict[uuid.UUID, uuid.UUID],
) -> list[LeaveRequest]:
    """Xay dung 16 don xin nghi / di tre (co 2 don PENDING hom nay cho lop Mam A)."""
    # (idx, child_idx, ltype, from_off, to_off, eta, status, reason, after_cutoff, reviewer_uid, reject_reason)
    specs: list[tuple[int, int, LeaveType, int, int, time | None, LeaveStatus, str, bool, uuid.UUID | None, str | None]] = [
        # --- 2 DON PENDING HOM NAY CHO LOP MAM A (MOI CHO KICH BAN LIVE) ---
        (1, 2, LeaveType.SINGLE_DAY, 0, 0, None, LeaveStatus.PENDING, "Bé Bống sáng nay hơi mệt, gia đình xin cho bé nghỉ 1 ngày đi khám tổng quát.", False, None, None),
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
        (15, 60, LeaveType.MULTI_DAY, 0, 1, None, LeaveStatus.APPROVED, "Bé Mít Mật nghỉ phép 2 ngày đi du lịch cùng gia đình.", False, USER_NGOC, None),
        (16, 11, LeaveType.SINGLE_DAY, 1, 1, None, LeaveStatus.PENDING, "Xin phép cho bé Sóc Nâu nghỉ ngày mai để tiêm vắc-xin cúm.", False, None, None),
    ]

    requests: list[LeaveRequest] = []
    for idx, c_idx, ltype, from_off, to_off, eta, status, reason, after_cutoff, reviewer_uid, rej_reason in specs:
        child = child_by_idx[c_idx]
        assert child.parent_id is not None and child.class_id is not None
        f_date = today + timedelta(days=from_off)
        t_date = today + timedelta(days=to_off)
        base_dt = now + timedelta(days=min(0, from_off))
        action_dt = base_dt + timedelta(minutes=25) if reviewer_uid is not None else None
        requests.append(
            LeaveRequest(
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
        )
    return requests


def _build_health_exams(
    today: date,
    now: datetime,
    child_by_idx: dict[int, Child],
) -> list[HealthExamination]:
    """Xay dung 63 ban ghi kham suc khoe (7 ban ghi goc seed.sql + 56 ban ghi bo sung).
    Co y chua 5 be chua kham (4, 5, 47, 48, 60) de demo Bulk Edit / Nhap Excel tren Admin Web.
    """
    # (exam_idx, child_idx, days_ago, height_cm, weight_kg, conclusion, creator_uid)
    # 1..7 giu nguyen tu backend/seed.sql
    specs: list[tuple[int, int, int, float, float, str, uuid.UUID]] = [
        (1, 1, 60, 98.5, 15.2, "Khám đầu năm: Bé phát triển thể lực tốt, linh hoạt, thị lực 10/10.", _parent_user_id(1)),
        (2, 1, 30, 99.5, 15.8, "Đo định kỳ tháng trước: Chiều cao và cân nặng tăng trưởng chuẩn độ tuổi.", _parent_user_id(1)),
        (3, 1, 3, 100.5, 16.2, "Đợt khám sức khỏe mới nhất: Bé khỏe mạnh, vận động tích cực, không sâu răng.", _parent_user_id(1)),
        (4, 2, 60, 95.0, 12.0, "Đầu năm: Thể trạng hơi nhẹ cân, cần bổ sung dinh dưỡng bữa xế.", _parent_user_id(1)),
        (5, 2, 3, 96.5, 13.3, "Khám mới nhất: Bé tăng 1.3kg, thể trạng đạt chuẩn bình thường.", _parent_user_id(1)),
        (6, 3, 60, 97.0, 18.6, "Đầu năm: Thừa cân nhẹ, tăng cường vận động ngoài trời.", _parent_user_id(1)),
        (7, 3, 3, 98.8, 18.4, "Khám mới nhất: Cân nặng duy trì ổn định, chiều cao tăng 1.8cm.", _parent_user_id(1)),
        # Mam A (con lai: 11..17; chua be 4 & 5 chua co de demo)
        (8, 11, 5, 101.0, 16.0, "Thể lực tốt, tim phổi bình thường, răng miệng sạch.", ADMIN_USER_ID),
        (9, 12, 5, 97.5, 14.5, "Phát triển cân đối, uống sữa hạt đều nên tăng cân ổn định.", ADMIN_USER_ID),
        (10, 13, 5, 100.0, 15.6, "Khỏe mạnh, vận động nhanh nhẹn.", ADMIN_USER_ID),
        (11, 14, 5, 96.0, 12.1, "Hơi nhẹ cân, cần khuyến khích bé ăn đủ suất bữa trưa.", ADMIN_USER_ID),
        (12, 15, 5, 99.0, 15.4, "Phát triển bình thường theo độ tuổi.", ADMIN_USER_ID),
        (13, 16, 5, 98.0, 14.8, "Thị lực tốt, cân nặng đạt chuẩn.", ADMIN_USER_ID),
        (14, 17, 5, 102.0, 19.2, "Thừa cân nhẹ, tăng cường hoạt động ngoài trời.", ADMIN_USER_ID),
        # Mam B (6..10, 18..24 — co them lich su cho be 6 & 7)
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
        # Choi A (25..36 — co lich su cho be 25)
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
        # Choi B (37..46 — chua 47, 48 chua kham de demo)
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
        # La A (49..59 — chua 60 chua kham de demo)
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
        # Them 1 dot cu cho be 49
        (63, 49, 45, 111.5, 18.9, "Khám đợt 1: Thể trạng bình thường.", ADMIN_USER_ID),
    ]

    exams: list[HealthExamination] = []
    for exam_idx, c_idx, days_ago, height, weight, conclusion, creator_uid in specs:
        child = child_by_idx[c_idx]
        exam_date = today - timedelta(days=days_ago)
        bmi = round(weight / ((height / 100.0) ** 2), 2)
        category: HealthCategory = classify_bmi_who(
            bmi,
            birth_date=child.date_of_birth,
            exam_date=exam_date,
            gender=child.gender,
        )
        dt = now - timedelta(days=days_ago)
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
    return exams


def _build_health_incidents(
    now: datetime,
    child_by_idx: dict[int, Child],
    class_teacher: dict[uuid.UUID, uuid.UUID],
) -> list[HealthIncident]:
    """Xay dung 8 su co suc khoe (2 ca goc tu seed.sql + 6 ca lich su cac lop)."""
    # (idx, child_idx, incident_type, offset_delta, temp, description, action_taken)
    specs: list[tuple[int, int, str, timedelta, float | None, str, str]] = [
        # 1 & 2 giu nguyen noi dung tu backend/seed.sql
        (1, 1, HealthIncidentType.HIGH_FEVER.value, timedelta(hours=2), 39.2, "Bé Gia Bảo trán nóng ran, quấy khóc, đo nhiệt kế điện tử 39.2 độ C.", "Cô đã chườm ấm trán, nách, bẹn cho bé, cởi bớt áo khoác và gọi phụ huynh đến đón."),
        (2, 2, HealthIncidentType.ACUTE_ALLERGY.value, timedelta(days=1), None, "Bé Ngọc Ánh xuất hiện mẩn đỏ ở cổ và quanh miệng sau giờ ăn xế.", "Cho bé uống nước lọc, bôi kem làm dịu da dị ứng theo hướng dẫn y tế của trường."),
        # 6 ca bo sung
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
    return incidents


def _build_bugs(now: datetime) -> tuple[list[BugReport], list[BugReportAttachment], list[BugReportHistory]]:
    """Giu nguyen 9 bug report + 5 attachment + 22 history goc tu seed.sql va bo sung 6 ticket moi."""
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
        # 6 ticket bo sung (10..15) de Admin Web co du 15 ticket & phan trang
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
            file_name="screenshot-app-bao-sai-so-tien.png", file_size=198437, mime_type="image/png",
            description="Screenshot app báo số tiền sai (5.000.000đ thay vì 2.500.000đ)",
            created_at=now - timedelta(days=3), updated_at=now - timedelta(days=3),
        ),
    ]

    histories: list[BugReportHistory] = [
        # 1..22: giu nguyen tu seed.sql
        BugReportHistory(history_id=_history_id(1), bug_report_id=_bug_id(1), changed_by_id=USER_MAI, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(hours=2), updated_at=now - timedelta(hours=2)),
        BugReportHistory(history_id=_history_id(2), bug_report_id=_bug_id(2), changed_by_id=_parent_user_id(1), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=1), updated_at=now - timedelta(days=1)),
        BugReportHistory(history_id=_history_id(3), bug_report_id=_bug_id(2), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_MAI, comment="Đã assign cho Cô Mai xử lý FCM token. Đang kiểm tra log.", created_at=now - timedelta(hours=12), updated_at=now - timedelta(hours=12)),
        BugReportHistory(history_id=_history_id(4), bug_report_id=_bug_id(3), changed_by_id=USER_LAN, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(days=5), updated_at=now - timedelta(days=5)),
        BugReportHistory(history_id=_history_id(5), bug_report_id=_bug_id(3), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_MAI, comment="Đang fix responsive layout cho mobile nhỏ.", created_at=now - timedelta(days=3), updated_at=now - timedelta(days=3)),
        BugReportHistory(history_id=_history_id(6), bug_report_id=_bug_id(3), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.IN_PROGRESS, new_status=BugStatus.RESOLVED, old_teacher_id=TEACHER_MAI, new_teacher_id=TEACHER_MAI, comment="Đã fix bằng cách thêm SafeArea + MediaQuery padding. Build mới 1.2.3 đã deploy lên TestFlight.", created_at=now - timedelta(hours=2), updated_at=now - timedelta(hours=2)),
        BugReportHistory(history_id=_history_id(7), bug_report_id=_bug_id(4), changed_by_id=_parent_user_id(2), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=15), updated_at=now - timedelta(days=15)),
        BugReportHistory(history_id=_history_id(8), bug_report_id=_bug_id(4), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_LAN, comment="Cô Lan đang investigate timeout issue.", created_at=now - timedelta(days=12), updated_at=now - timedelta(days=12)),
        BugReportHistory(history_id=_history_id(9), bug_report_id=_bug_id(4), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.IN_PROGRESS, new_status=BugStatus.RESOLVED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Root cause: MinIO chunk size quá nhỏ (5MB). Đã bump lên 15MB. PR #141 merged.", created_at=now - timedelta(days=10), updated_at=now - timedelta(days=10)),
        BugReportHistory(history_id=_history_id(10), bug_report_id=_bug_id(4), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.RESOLVED, new_status=BugStatus.CLOSED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Phụ huynh Nam đã xác nhận app upload OK. Đóng ticket.", created_at=now - timedelta(days=8), updated_at=now - timedelta(days=8)),
        BugReportHistory(history_id=_history_id(11), bug_report_id=_bug_id(5), changed_by_id=_parent_user_id(3), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=7), updated_at=now - timedelta(days=7)),
        BugReportHistory(history_id=_history_id(12), bug_report_id=_bug_id(5), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.WONT_FIX, old_teacher_id=None, new_teacher_id=None, comment="Dark mode là feature mới, không phải bug. Sẽ đưa vào backlog Q1/2027.", created_at=now - timedelta(days=6), updated_at=now - timedelta(days=6)),
        BugReportHistory(history_id=_history_id(13), bug_report_id=_bug_id(6), changed_by_id=USER_LAN, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(hours=6), updated_at=now - timedelta(hours=6)),
        BugReportHistory(history_id=_history_id(14), bug_report_id=_bug_id(7), changed_by_id=_parent_user_id(4), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=35), updated_at=now - timedelta(days=35)),
        BugReportHistory(history_id=_history_id(15), bug_report_id=_bug_id(8), changed_by_id=_parent_user_id(5), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=3), updated_at=now - timedelta(days=3)),
        BugReportHistory(history_id=_history_id(16), bug_report_id=_bug_id(8), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_MAI, comment="Đã giao cho Cô Mai liên hệ phụ huynh xác minh hóa đơn.", created_at=now - timedelta(days=2), updated_at=now - timedelta(days=2)),
        BugReportHistory(history_id=_history_id(17), bug_report_id=_bug_id(8), changed_by_id=ADMIN_USER_ID, old_status=None, new_status=None, old_teacher_id=TEACHER_MAI, new_teacher_id=TEACHER_LAN, comment="Cô Mai bận họp phụ huynh, chuyển qua Cô Lan (có kinh nghiệm xử lý payment issues).", created_at=now - timedelta(days=1), updated_at=now - timedelta(days=1)),
        BugReportHistory(history_id=_history_id(18), bug_report_id=_bug_id(8), changed_by_id=USER_LAN, old_status=None, new_status=None, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Đã xác minh: payment gateway trả về amount*2 do bug ở webhook handler. Đang liên hệ backend team rollback.", created_at=now - timedelta(hours=6), updated_at=now - timedelta(hours=6)),
        BugReportHistory(history_id=_history_id(19), bug_report_id=_bug_id(9), changed_by_id=USER_MAI, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(days=25), updated_at=now - timedelta(days=25)),
        BugReportHistory(history_id=_history_id(20), bug_report_id=_bug_id(9), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_LAN, comment="Cô Lan đang kiểm tra AudioService config.", created_at=now - timedelta(days=23), updated_at=now - timedelta(days=23)),
        BugReportHistory(history_id=_history_id(21), bug_report_id=_bug_id(9), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.IN_PROGRESS, new_status=BugStatus.RESOLVED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Root cause: notification channel dùng IMPORTANCE_LOW bị hệ thống cắt ngắn. Đã bump lên IMPORTANCE_DEFAULT. Build 1.2.2 deploy lên Play Store.", created_at=now - timedelta(days=20), updated_at=now - timedelta(days=20)),
        BugReportHistory(history_id=_history_id(22), bug_report_id=_bug_id(9), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.RESOLVED, new_status=BugStatus.CLOSED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Cô Mai xác nhận âm thanh phát đủ sau khi cập nhật app. Đóng ticket.", created_at=now - timedelta(days=18), updated_at=now - timedelta(days=18)),
        # 23..36: lich su cho 6 ticket moi (10..15)
        BugReportHistory(history_id=_history_id(23), bug_report_id=_bug_id(10), changed_by_id=USER_HUONG, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(days=2), updated_at=now - timedelta(days=2)),
        BugReportHistory(history_id=_history_id(24), bug_report_id=_bug_id(11), changed_by_id=USER_THAO, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(days=4), updated_at=now - timedelta(days=4)),
        BugReportHistory(history_id=_history_id(25), bug_report_id=_bug_id(11), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_THAO, comment="Đã kiểm tra state provider sau thao tác duyệt đơn.", created_at=now - timedelta(days=3), updated_at=now - timedelta(days=3)),
        BugReportHistory(history_id=_history_id(26), bug_report_id=_bug_id(11), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.IN_PROGRESS, new_status=BugStatus.RESOLVED, old_teacher_id=TEACHER_THAO, new_teacher_id=TEACHER_THAO, comment="Đã invalidate cache danh sách điểm danh ngay sau khi duyệt đơn.", created_at=now - timedelta(days=1), updated_at=now - timedelta(days=1)),
        BugReportHistory(history_id=_history_id(27), bug_report_id=_bug_id(12), changed_by_id=_parent_user_id(6), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=2), updated_at=now - timedelta(days=2)),
        BugReportHistory(history_id=_history_id(28), bug_report_id=_bug_id(12), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_NGOC, comment="Đang kiểm tra race condition khi refresh token trong lúc đổi bé.", created_at=now - timedelta(hours=10), updated_at=now - timedelta(hours=10)),
        BugReportHistory(history_id=_history_id(29), bug_report_id=_bug_id(13), changed_by_id=USER_NGOC, old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by teacher", created_at=now - timedelta(hours=18), updated_at=now - timedelta(hours=18)),
        BugReportHistory(history_id=_history_id(30), bug_report_id=_bug_id(14), changed_by_id=_parent_user_id(7), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(days=16), updated_at=now - timedelta(days=16)),
        BugReportHistory(history_id=_history_id(31), bug_report_id=_bug_id(14), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.OPEN, new_status=BugStatus.IN_PROGRESS, old_teacher_id=None, new_teacher_id=TEACHER_LAN, comment="Đang sắp xếp lại danh sách ngày khám theo chiều tăng dần.", created_at=now - timedelta(days=15), updated_at=now - timedelta(days=15)),
        BugReportHistory(history_id=_history_id(32), bug_report_id=_bug_id(14), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.IN_PROGRESS, new_status=BugStatus.RESOLVED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Đã sửa thứ tự sắp xếp và phát hành bản 1.2.4.", created_at=now - timedelta(days=14), updated_at=now - timedelta(days=14)),
        BugReportHistory(history_id=_history_id(33), bug_report_id=_bug_id(14), changed_by_id=ADMIN_USER_ID, old_status=BugStatus.RESOLVED, new_status=BugStatus.CLOSED, old_teacher_id=TEACHER_LAN, new_teacher_id=TEACHER_LAN, comment="Phụ huynh đã xác nhận hiển thị đúng.", created_at=now - timedelta(days=12), updated_at=now - timedelta(days=12)),
        BugReportHistory(history_id=_history_id(34), bug_report_id=_bug_id(15), changed_by_id=_parent_user_id(11), old_status=None, new_status=BugStatus.OPEN, old_teacher_id=None, new_teacher_id=None, comment="Report created by parent", created_at=now - timedelta(hours=8), updated_at=now - timedelta(hours=8)),
    ]

    return bugs, attachments, histories


def build_dataset(today: date | None = None, now: datetime | None = None) -> SeedDataset:
    """Tao toan bo bo du lieu chuan trong bo nho (100% deterministic, khong random)."""
    ref_today = today or get_today()
    ref_now = now or datetime.now(timezone.utc)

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
        Class_(class_id=CLASS_MAM_A, school_id=SCHOOL_ID, name="Mầm A", grade_label="Mầm", room_number="Room 101", capacity=25, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_MAM_B, school_id=SCHOOL_ID, name="Mầm B", grade_label="Mầm", room_number="Room 102", capacity=25, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_CHOI_A, school_id=SCHOOL_ID, name="Chồi A", grade_label="Chồi", room_number="Room 201", capacity=25, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_CHOI_B, school_id=SCHOOL_ID, name="Chồi B", grade_label="Chồi", room_number="Room 202", capacity=25, is_active=True, created_at=ref_now, updated_at=ref_now),
        Class_(class_id=CLASS_LA_A, school_id=SCHOOL_ID, name="Lá A", grade_label="Lá", room_number="Room 301", capacity=25, is_active=True, created_at=ref_now, updated_at=ref_now),
    ]

    teachers = [
        Teacher(teacher_id=TEACHER_MAI, school_id=SCHOOL_ID, class_id=CLASS_MAM_A, full_name="Nguyễn Thị Mai", email="shimarin395@gmail.com", phone="0987654321", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_LAN, school_id=SCHOOL_ID, class_id=CLASS_MAM_B, full_name="Trần Thị Lan", email="teacher.lan@hoami.edu.vn", phone="0987654322", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_HUONG, school_id=SCHOOL_ID, class_id=CLASS_CHOI_A, full_name="Lê Thị Hương", email="teacher.huong@hoami.edu.vn", phone="0987654323", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_THAO, school_id=SCHOOL_ID, class_id=CLASS_CHOI_B, full_name="Phạm Thị Thảo", email="teacher.thao@hoami.edu.vn", phone="0987654324", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
        Teacher(teacher_id=TEACHER_NGOC, school_id=SCHOOL_ID, class_id=CLASS_LA_A, full_name="Võ Thị Ngọc", email="teacher.ngoc@hoami.edu.vn", phone="0987654325", status=TeacherStatus.ACTIVE, is_verified=True, created_at=ref_now, updated_at=ref_now),
    ]

    class_teacher = {
        CLASS_MAM_A: TEACHER_MAI,
        CLASS_MAM_B: TEACHER_LAN,
        CLASS_CHOI_A: TEACHER_HUONG,
        CLASS_CHOI_B: TEACHER_THAO,
        CLASS_LA_A: TEACHER_NGOC,
    }
    class_teacher_user = {
        CLASS_MAM_A: USER_MAI,
        CLASS_MAM_B: USER_LAN,
        CLASS_CHOI_A: USER_HUONG,
        CLASS_CHOI_B: USER_THAO,
        CLASS_LA_A: USER_NGOC,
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
    ]

    parent_rel_by_idx: dict[int, str] = {}
    for p_idx, full_name, phone, email, rel, username in PARENT_SPECS:
        pid = _parent_id(p_idx)
        parent_rel_by_idx[p_idx] = rel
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
                user_id=_parent_user_id(p_idx),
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
    for c_idx, p_idx, class_id, full_name, nickname, dob, gender, allergies, care_notes in CHILD_SPECS:
        cid = _child_id(c_idx)
        pid = _parent_id(p_idx)
        allergy_status = "none" if allergies == "Không có" else "present"
        child = Child(
            child_id=cid,
            parent_id=pid,
            class_id=class_id,
            full_name=full_name,
            nickname=nickname,
            date_of_birth=dob,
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

    class_schedules = _build_schedules(ref_now)
    daily_reports, activity_entries, report_responses = _build_reports_and_responses(
        ref_today, ref_now, child_by_idx, class_teacher
    )
    attendance_records = _build_attendance(ref_today, ref_now, child_by_idx, class_teacher)
    leave_requests = _build_leave_requests(ref_today, ref_now, child_by_idx, class_teacher_user)
    health_examinations = _build_health_exams(ref_today, ref_now, child_by_idx)
    health_incidents = _build_health_incidents(ref_now, child_by_idx, class_teacher)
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
    """Kiem tra toan bo rang buoc khoa ngoai, duy nhat va lich phong hoc truoc khi nap DB."""
    ref_today = today or get_today()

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
    _assert_unique(ds.parents, lambda x: x.phone, "parent.phone")
    _assert_unique(ds.parents, lambda x: x.email, "parent.email")
    _assert_unique(ds.users, lambda x: x.user_id, "users.user_id")
    _assert_unique(ds.users, lambda x: x.username, "users.username")
    _assert_unique(ds.children, lambda x: x.child_id, "child.child_id")
    _assert_unique(ds.parent_children, lambda x: x.id, "parent_child.id")
    _assert_unique(ds.parent_children, lambda x: (x.parent_id, x.child_id), "parent_child(parent_id, child_id)")
    _assert_unique(ds.time_slots, lambda x: x.slot_id, "time_slot.slot_id")
    _assert_unique(ds.subjects, lambda x: x.subject_id, "subject.subject_id")
    _assert_unique(ds.subjects, lambda x: x.name, "subject.name")
    _assert_unique(ds.rooms, lambda x: x.room_id, "room.room_id")
    _assert_unique(ds.class_schedules, lambda x: x.schedule_id, "class_schedule.schedule_id")
    _assert_unique(ds.class_schedules, lambda x: (x.class_id, x.day_of_week, x.slot_id), "class_schedule(class_id, day_of_week, slot_id)")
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

    # Kiem tra moi lop dung 1 giao vien
    teachers_per_class: dict[uuid.UUID, int] = {}
    for t in ds.teachers:
        assert t.class_id is not None
        teachers_per_class[t.class_id] = teachers_per_class.get(t.class_id, 0) + 1
    if len(teachers_per_class) != len(ds.classes) or any(v != 1 for v in teachers_per_class.values()):
        raise ValueError(f"Moi lop phai co dung 1 giao vien: {teachers_per_class}")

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

    # Kiem tra dieu kien live demo cho lop Mam A hom nay
    mam_a_child_ids = {c.child_id for c in ds.children if c.class_id == CLASS_MAM_A}
    mam_a_today_reports = [r for r in ds.daily_reports if r.child_id in mam_a_child_ids and r.report_date == ref_today]
    mam_a_today_att = [a for a in ds.attendance_records if a.class_id == CLASS_MAM_A and a.date == ref_today]
    mam_a_today_pending_leaves = [
        lr for lr in ds.leave_requests
        if lr.class_id == CLASS_MAM_A and lr.from_date == ref_today and lr.status == LeaveStatus.PENDING
    ]
    if mam_a_today_reports:
        raise ValueError("Lop Mam A hom nay phai co 0 DailyReport de demo live AI Voice")
    if mam_a_today_att:
        raise ValueError("Lop Mam A hom nay phai co 0 AttendanceRecord de demo live diem danh")
    if len(mam_a_today_pending_leaves) != 2:
        raise ValueError(f"Lop Mam A hom nay phai co dung 2 don PENDING, hien co {len(mam_a_today_pending_leaves)}")


def _table_exists(db: Session, table_name: str) -> bool:
    exists = db.execute(
        text("SELECT to_regclass(:tname) IS NOT NULL"),
        {"tname": f"public.{table_name}"},
    ).scalar()
    return bool(exists)


def reset_database(db: Session) -> list[str]:
    """Xoa toan bo du lieu nghiep vu theo thu tu khoa ngoai (giu nguyen admin_user & alembic_version)."""
    cleared: list[str] = []
    for table_name in RESET_DELETE_ORDER:
        if _table_exists(db, table_name):
            db.execute(text(f'DELETE FROM "{table_name}"'))
            cleared.append(table_name)
    return cleared


def _merge_collection(db: Session, items: list[Any]) -> None:
    for item in items:
        db.merge(item)


def apply_seed(db: Session, ds: SeedDataset, *, reset: bool = False) -> list[str]:
    """Nap bo du lieu chuan vao PostgreSQL trong 1 transaction."""
    cleared: list[str] = []
    if reset:
        cleared = reset_database(db)
        db.flush()

    ordered_groups: list[list[Any]] = [
        ds.schools,
        ds.classes,
        ds.teachers,
        ds.parents,
        ds.users,
        ds.children,
        ds.parent_children,
        ds.time_slots,
        ds.subjects,
        ds.rooms,
        ds.class_schedules,
        ds.daily_reports,
        ds.activity_entries,
        ds.report_responses,
        ds.attendance_records,
        ds.leave_requests,
        ds.health_examinations,
        ds.health_incidents,
        ds.bug_reports,
        ds.bug_report_attachments,
        ds.bug_report_histories,
    ]
    for group in ordered_groups:
        _merge_collection(db, group)
        db.flush()

    # Dong bo bang M2M teacher_class vi app/core/access.py truy van truc tiep bang nay
    if _table_exists(db, "teacher_class"):
        db.execute(
            text(
                """
                INSERT INTO teacher_class (teacher_id, class_id)
                SELECT teacher_id, class_id FROM teacher
                WHERE class_id IS NOT NULL
                ON CONFLICT DO NOTHING
                """
            )
        )

    return cleared


def format_summary(ds: SeedDataset) -> str:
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
    for name, count in rows:
        lines.append(f"  - {name:<24}: {count}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Nap / Reset bo du lieu demo chuan (1 truong, 5 lop, 5 co, 60 be) cho KinderLog",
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

    today = get_today()
    now = datetime.now(timezone.utc)
    ds = build_dataset(today=today, now=now)
    validate_dataset(ds, today=today)
    print(format_summary(ds))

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
            print("\n[OK] Da nap/cap nhat du lieu chuan thanh cong (upsert).")
        return 0
    except Exception as exc:
        db.rollback()
        print(f"\n[LOI] Rollback transaction: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
