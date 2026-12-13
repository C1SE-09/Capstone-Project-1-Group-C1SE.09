import json
import logging
import re
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Annotated

from app.core.access import get_class_teachers, get_teachers_by_class_map
from app.core.child_validation import validate_child_dob
from app.core.database import get_db
from app.core.security import get_redis_client, hash_password, require_role
from app.models.child import Child, ChildStatus, Parent, ParentChild, ParentStatus
from app.models.schedule import ClassSchedule, Room, Subject, TimeSlot
from app.models.user import Class_, School, Teacher, TeacherStatus, User, UserRole, UserStatus
from app.services.health_profile_service import (
    classify_legacy_allergy,
    ensure_within_limits,
    normalize_health_values,
)
from app.services.schedule_service import (
    get_schedule_effective_times,
    resolve_schedule_time_selection,
    schedule_sort_key,
)
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, joinedload, selectinload

logger = logging.getLogger(__name__)

_ADMIN_CACHE_TTL = 30
_CACHE_KEY_CLASSES = "admin:classes:list"
_CACHE_KEY_TIME_SLOTS = "admin:time_slots:list"
_CACHE_KEY_ROOMS = "admin:rooms:list"
_CACHE_KEY_TEACHERS = "admin:teachers:list"
_CACHE_KEY_PARENTS = "admin:parents:list"
_CACHE_KEY_CHILDREN = "admin:children:list"
_CACHE_KEY_SCHEDULES = "admin:schedules:list"
_CACHE_LOCKS_GUARD = threading.Lock()
_CACHE_LOCKS: dict[str, threading.Lock] = {}


def _get_cache_lock(key: str) -> threading.Lock:
    with _CACHE_LOCKS_GUARD:
        lock = _CACHE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _CACHE_LOCKS[key] = lock
        return lock


def _get_or_set_raw_cache(
    db: Session, key: str, builder: Callable[[], list]
) -> Response | list:
    """Single-flight cache lookup để tránh Cache Stampede khi nhiều request miss cùng lúc."""
    if not _is_postgres_session(db):
        return builder()
    cached_resp = _cache_get_raw_response(db, key)
    if cached_resp is not None:
        return cached_resp
    with _get_cache_lock(key):
        cached_resp = _cache_get_raw_response(db, key)
        if cached_resp is not None:
            return cached_resp
        results = builder()
        _cache_set_json(db, key, results)
        return results


def _is_postgres_session(db: Session) -> bool:
    bind = getattr(db, "bind", None)
    return isinstance(bind, Engine) and bind.dialect.name == "postgresql"


def _cache_get_json(db: Session, key: str) -> list | None:
    if not _is_postgres_session(db):
        return None
    try:
        raw = get_redis_client().get(key)
        if raw:
            return json.loads(raw)
    except Exception as exc:
        logger.debug("Redis cache get skipped for %s: %s", key, exc)
    return None


def _cache_get_raw_response(db: Session, key: str) -> Response | None:
    """Trả thẳng JSON string từ Redis để tránh json.loads + re-serialize trên payload lớn."""
    if not _is_postgres_session(db):
        return None
    try:
        raw = get_redis_client().get(key)
        if raw:
            return Response(content=raw, media_type="application/json")
    except Exception as exc:
        logger.debug("Redis raw cache get skipped for %s: %s", key, exc)
    return None


def _cache_set_json(db: Session, key: str, value: list, ttl: int = _ADMIN_CACHE_TTL) -> None:
    if not _is_postgres_session(db):
        return
    try:
        get_redis_client().setex(key, ttl, json.dumps(value, ensure_ascii=False))
    except Exception as exc:
        logger.debug("Redis cache set skipped for %s: %s", key, exc)


def _cache_invalidate(db: Session, *keys: str) -> None:
    if not keys or not _is_postgres_session(db):
        return
    try:
        get_redis_client().delete(*keys)
    except Exception as exc:
        logger.debug("Redis cache invalidate skipped for %s: %s", keys, exc)

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_role("admin"))],
)


class BatchDeleteRequest(BaseModel):
    ids: list[str]


def _validate_phone_10_digits(phone: str | None) -> None:
    if phone and phone.strip():
        clean = phone.strip()
        if not re.match(r"^0\d{9}$", clean):
            raise HTTPException(
                status_code=400,
                detail="Số điện thoại phải gồm đúng 10 chữ số (bắt đầu bằng số 0).",
            )


def _validate_gmail_format(email: str | None) -> None:
    if email and email.strip():
        clean = email.strip()
        if not re.match(r"^[a-zA-Z0-9._%+-]+@gmail\.com$", clean, re.IGNORECASE):
            raise HTTPException(
                status_code=400,
                detail="Email phải đúng định dạng Gmail (@gmail.com).",
            )


# ─────────────────────────────────────────────────────────────────────────────
# Schemas
# ─────────────────────────────────────────────────────────────────────────────


class TeacherCreate(BaseModel):
    full_name: str
    email: str
    phone: str
    class_id: str | None = None
    class_ids: list[str] | None = None
    status: str = "active"
    username: str | None = None
    password: str | None = None


class TeacherUpdate(BaseModel):
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    class_id: str | None = None
    class_ids: list[str] | None = None
    status: str | None = None
    username: str | None = None
    password: str | None = None


class ParentCreate(BaseModel):
    full_name: str
    phone: str
    email: str | None = None
    relationship: str | None = None
    child_id: str | None = None
    child_ids: list[str] | None = None
    status: str = "active"
    username: str | None = None
    password: str | None = None


class ParentUpdate(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    email: str | None = None
    relationship: str | None = None
    child_id: str | None = None
    child_ids: list[str] | None = None
    status: str | None = None
    username: str | None = None
    password: str | None = None


class ChildParentItem(BaseModel):
    parent_id: str
    relationship: str | None = None
    is_primary: bool = False
    can_pickup: bool = True


class ChildCreate(BaseModel):
    full_name: str
    nickname: str | None = None
    class_id: str | None = None
    parent_id: str | None = None
    parent_ids: list[str] | None = None
    parent_items: list[ChildParentItem] | None = None
    medical_allergies: str | None = None
    allergy_status: str | None = None
    care_notes: str | None = None
    date_of_birth: str | None = None
    gender: str | None = "male"
    status: str = "enrolled"


class ChildUpdate(BaseModel):
    full_name: str | None = None
    nickname: str | None = None
    class_id: str | None = None
    parent_id: str | None = None
    parent_ids: list[str] | None = None
    parent_items: list[ChildParentItem] | None = None
    medical_allergies: str | None = None
    allergy_status: str | None = None
    care_notes: str | None = None
    date_of_birth: str | None = None
    gender: str | None = None
    status: str | None = None


class ScheduleCreate(BaseModel):
    activity_name: str
    content: str | None = None
    room_name: str | None = None
    time_range: str | None = None
    slot_id: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    class_id: str | None = None
    teacher_id: str | None = None
    day_of_week: int = Field(2, ge=2, le=6, description="Ngày trong tuần (2=Thứ 2 đến 6=Thứ 6)")


class ScheduleUpdate(BaseModel):
    activity_name: str | None = None
    content: str | None = None
    room_name: str | None = None
    time_range: str | None = None
    slot_id: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    day_of_week: int | None = Field(None, ge=2, le=6, description="Ngày trong tuần (2=Thứ 2 đến 6=Thứ 6)")


class RoomCreate(BaseModel):
    name: str
    room_type: str = "CLASSROOM"
    class_id: str | None = None
    capacity: int | None = 30
    is_shared: bool = False


class ClassCreate(BaseModel):
    name: str
    grade_label: str | None = None
    room_number: str | None = None
    capacity: int | None = None


class ClassUpdate(BaseModel):
    name: str | None = None
    grade_label: str | None = None
    room_number: str | None = None
    capacity: int | None = None


GRADE_CAPACITY_RULES: dict[str, tuple[int, int]] = {
    "mầm": (25, 28),
    "chồi": (30, 33),
    "lá": (35, 38),
}
MAX_TEACHERS_PER_CLASS = 2


def _get_grade_capacity_bounds(grade_label: str | None) -> tuple[int, int] | None:
    if not grade_label:
        return None
    return GRADE_CAPACITY_RULES.get(grade_label.strip().lower())


def _resolve_and_validate_class_capacity(
    grade_label: str | None,
    capacity: int | None,
) -> int | None:
    """Validate và tự gán sĩ số tối đa theo định mức khối (min + chênh lệch 0–3 bé)."""
    if capacity is not None and capacity <= 0:
        raise HTTPException(status_code=400, detail="Sĩ số tối đa phải là số dương.")

    bounds = _get_grade_capacity_bounds(grade_label)
    if bounds is not None:
        min_cap, max_cap = bounds
        if capacity is None:
            return max_cap
        if capacity < min_cap or capacity > max_cap:
            display_grade = (grade_label or "").strip()
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Sĩ số tối đa của khối {display_grade} phải từ {min_cap} đến {max_cap} "
                    f"học sinh (tối thiểu {min_cap}, chênh lệch 0–3 bé)."
                ),
            )
    return capacity


def _count_class_teachers(
    db: Session,
    class_id: uuid.UUID,
    *,
    excluding_teacher_id: uuid.UUID | None = None,
) -> int:
    """Đếm số giáo viên đang hoạt động phụ trách một lớp (hợp teacher.class_id và teacher_class)."""
    direct_teachers = (
        db.query(Teacher)
        .filter(
            Teacher.class_id == class_id,
            Teacher.status != TeacherStatus.INACTIVE,
        )
        .all()
    )
    teacher_ids: set[uuid.UUID] = {
        t.teacher_id
        for t in direct_teachers
        if getattr(t, "teacher_id", None) is not None
    }

    try:
        tc_rows = db.execute(
            text("SELECT teacher_id FROM teacher_class WHERE class_id = :cid"),
            {"cid": class_id},
        ).fetchall()
        tc_ids = [
            row[0]
            for row in tc_rows
            if row and row[0] is not None and row[0] not in teacher_ids
        ]
        if tc_ids:
            extra_active = (
                db.query(Teacher)
                .filter(
                    Teacher.teacher_id.in_(tc_ids),
                    Teacher.status != TeacherStatus.INACTIVE,
                )
                .all()
            )
            for t in extra_active:
                if getattr(t, "teacher_id", None) is not None:
                    teacher_ids.add(t.teacher_id)
    except Exception:
        pass

    if excluding_teacher_id is not None:
        teacher_ids.discard(excluding_teacher_id)

    return len(teacher_ids)


def _assert_classes_accept_teacher(
    db: Session,
    class_ids: list[uuid.UUID],
    *,
    excluding_teacher_id: uuid.UUID | None = None,
    teacher_status: TeacherStatus | str = TeacherStatus.ACTIVE,
) -> None:
    """Chặn gán giáo viên thứ 3 vào cùng một lớp (mỗi lớp tối đa 2 cô)."""
    status_val = (
        teacher_status.value
        if isinstance(teacher_status, TeacherStatus)
        else str(teacher_status).lower()
    )
    if status_val == TeacherStatus.INACTIVE.value:
        return

    unique_ids: list[uuid.UUID] = []
    for cid in class_ids:
        if cid not in unique_ids:
            unique_ids.append(cid)

    for cid in unique_ids:
        classroom = (
            db.query(Class_)
            .filter(Class_.class_id == cid, Class_.is_active.is_(True))
            .first()
        )
        if not classroom:
            raise HTTPException(status_code=404, detail="Không tìm thấy lớp học.")
        current_count = _count_class_teachers(
            db, cid, excluding_teacher_id=excluding_teacher_id
        )
        if current_count >= MAX_TEACHERS_PER_CLASS:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Lớp '{classroom.name}' đã đủ {MAX_TEACHERS_PER_CLASS} giáo viên "
                    f"({current_count}/{MAX_TEACHERS_PER_CLASS}). Vui lòng chọn lớp khác "
                    f"hoặc gỡ bớt giáo viên khỏi lớp trước."
                ),
            )


def _get_teacher_assigned_class_ids(db: Session, teacher: Teacher) -> list[uuid.UUID]:
    ids: list[uuid.UUID] = []
    if teacher.class_id is not None:
        ids.append(teacher.class_id)
    try:
        rows = db.execute(
            text("SELECT class_id FROM teacher_class WHERE teacher_id = :tid"),
            {"tid": teacher.teacher_id},
        ).fetchall()
        for row in rows:
            if row and row[0] is not None and row[0] not in ids:
                ids.append(row[0])
    except Exception:
        pass
    return ids


def _get_school_id(db: Session):
    school = db.query(School).first()
    return school.school_id if school else uuid.uuid4()


def _serialize_class(
    db: Session,
    c: Class_,
    *,
    class_teachers: list[Teacher] | None = None,
):
    student_count = db.query(Child).filter(Child.class_id == c.class_id).count()
    teachers = (
        class_teachers
        if class_teachers is not None
        else get_class_teachers(db, c.class_id)
    )
    teacher_count = len(teachers)
    bounds = _get_grade_capacity_bounds(c.grade_label)
    return {
        "id": str(c.class_id),
        "name": c.name,
        "grade_label": c.grade_label or "",
        "room_number": c.room_number or "",
        "capacity": c.capacity,
        "student_count": student_count,
        "teacher_count": teacher_count,
        "max_teachers": MAX_TEACHERS_PER_CLASS,
        "teacher_names": [t.full_name for t in teachers],
        "teachers": [
            {
                "id": str(t.teacher_id),
                "full_name": t.full_name,
                "phone": t.phone or "",
                "email": t.email or "",
            }
            for t in teachers
        ],
        "min_capacity": bounds[0] if bounds else None,
        "max_capacity": bounds[1] if bounds else None,
    }


def _parse_class_id(raw: str | None) -> uuid.UUID | None:
    """Parse class_id từ payload, trả None nếu để trống. Raise 400 nếu sai định dạng."""
    if raw is None or not raw.strip():
        return None
    try:
        return uuid.UUID(raw.strip())
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="ID lớp không hợp lệ.")


def _assert_class_accepts_student(
    db: Session,
    class_id: uuid.UUID,
    *,
    excluding_child_id: uuid.UUID | None = None,
) -> Class_:
    """Chặn cứng khi xếp bé vào lớp không tồn tại hoặc lớp đã đầy sĩ số."""
    classroom = (
        db.query(Class_)
        .filter(Class_.class_id == class_id, Class_.is_active.is_(True))
        .first()
    )
    if not classroom:
        raise HTTPException(status_code=404, detail="Không tìm thấy lớp học.")

    bounds = _get_grade_capacity_bounds(classroom.grade_label)
    effective_capacity = classroom.capacity
    if bounds is not None:
        _, grade_max = bounds
        effective_capacity = (
            min(classroom.capacity, grade_max)
            if classroom.capacity is not None
            else grade_max
        )

    if effective_capacity is None:
        return classroom  # Không giới hạn sĩ số.

    conditions = [Child.class_id == class_id]
    if excluding_child_id is not None:
        # Bé đang ở lớp đó thì không tính vào sĩ số mới.
        conditions.append(Child.child_id != excluding_child_id)
    current_count = db.query(Child).filter(*conditions).count()

    if current_count >= effective_capacity:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Lớp '{classroom.name}' đã đầy sĩ số "
                f"({current_count}/{effective_capacity}). Vui lòng chuyển bé sang lớp khác "
                f"hoặc tăng sĩ số tối đa của lớp."
            ),
        )
    return classroom


VALID_GENDERS = {"male", "female", "other"}
VALID_CHILD_STATUSES = {"enrolled", "withdrawn", "graduated"}


def _validate_child_status(status: str | None) -> None:
    """Validate trạng thái học sinh theo enum ChildStatus."""
    if status is None:
        return
    if status not in VALID_CHILD_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=(
                "Trạng thái học sinh không hợp lệ. "
                "Chỉ nhận: enrolled, withdrawn, graduated."
            ),
        )


def _parse_uuid_list(raw_ids: list[str] | None, label: str) -> list[uuid.UUID]:
    """Parse danh sách UUID, bỏ qua rỗng; raise 400 nếu có giá trị sai định dạng."""
    parsed: list[uuid.UUID] = []
    for raw in raw_ids or []:
        if not raw or not raw.strip():
            continue
        try:
            parsed.append(uuid.UUID(raw.strip()))
        except (ValueError, AttributeError):
            raise HTTPException(status_code=400, detail=f"ID {label} không hợp lệ.")
    return parsed


def _validate_child_identity(
    *,
    full_name: str | None = None,
    nickname: str | None = None,
    gender: str | None = None,
) -> None:
    """Validate họ tên / biệt danh / giới tính của học sinh (giống hàm của parent)."""
    if full_name is not None:
        name = full_name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Họ tên học sinh không được để trống.")
        if len(name) > 150:
            raise HTTPException(
                status_code=400, detail="Họ tên học sinh tối đa 150 ký tự."
            )
    if nickname is not None:
        nick = nickname.strip()
        if len(nick) > 50:
            raise HTTPException(
                status_code=400, detail="Biệt danh học sinh tối đa 50 ký tự."
            )
    if gender is not None:
        g = gender.strip().lower()
        if g and g not in VALID_GENDERS:
            raise HTTPException(
                status_code=400,
                detail="Giới tính không hợp lệ. Chỉ nhận: male, female, other.",
            )



# ─────────────────────────────────────────────────────────────────────────────
# 1. Teachers Endpoints
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/teachers")
def list_teachers(db: Session = Depends(get_db)):
    return _get_or_set_raw_cache(db, _CACHE_KEY_TEACHERS, lambda: _build_teachers_list(db))


def _build_teachers_list(db: Session) -> list:
    teachers = db.query(Teacher).order_by(Teacher.created_at.desc()).all()
    if not teachers:
        return []

    teacher_ids = [t.teacher_id for t in teachers]

    # Batch load 1: toàn bộ quan hệ teacher_class + class (thay vì N queries)
    tc_rows = db.execute(
        text(
            "SELECT tc.teacher_id, c.class_id, c.name "
            "FROM teacher_class tc "
            "JOIN class c ON tc.class_id = c.class_id "
            "ORDER BY c.name"
        )
    ).fetchall()
    classes_by_teacher: dict[uuid.UUID, list[dict[str, str]]] = {}
    for row in tc_rows:
        classes_by_teacher.setdefault(row[0], []).append(
            {"id": str(row[1]), "name": row[2]}
        )

    # Batch load 2: toàn bộ User gắn với các giáo viên (thay vì N queries)
    users = db.query(User).filter(User.teacher_id.in_(teacher_ids)).all()
    username_by_teacher: dict[uuid.UUID, str] = {
        u.teacher_id: u.username for u in users if u.teacher_id is not None
    }

    results = []
    for t in teachers:
        assigned = list(classes_by_teacher.get(t.teacher_id, []))
        if not assigned and t.class_:
            assigned = [{"id": str(t.class_.class_id), "name": t.class_.name}]

        class_ids = [c["id"] for c in assigned]
        class_name = ", ".join([c["name"] for c in assigned]) if assigned else "Chưa phân lớp"

        results.append(
            {
                "id": str(t.teacher_id),
                "full_name": t.full_name,
                "email": t.email,
                "phone": t.phone,
                "username": username_by_teacher.get(t.teacher_id),
                "class_id": class_ids[0] if class_ids else None,
                "class_ids": class_ids,
                "class_name": class_name,
                "classes": assigned,
                "status": t.status.value if hasattr(t.status, "value") else str(t.status),
            }
        )
    return results


@router.post("/teachers", status_code=status.HTTP_201_CREATED)
def create_teacher(data: TeacherCreate, db: Session = Depends(get_db)):
    _validate_phone_10_digits(data.phone)
    _validate_gmail_format(data.email)

    resolved_username = (
        data.username.strip()
        if data.username and data.username.strip()
        else (data.phone.strip() if data.phone and data.phone.strip() else (data.email.strip() if data.email else None))
    )

    if resolved_username:
        existing_user = db.query(User).filter(User.username == resolved_username).first()
        if existing_user:
            raise HTTPException(
                status_code=400,
                detail=f"Tên đăng nhập / Số điện thoại '{resolved_username}' đã tồn tại trên hệ thống. Vui lòng chọn tên khác."
            )

    if data.email and data.email.strip():
        existing_email = db.query(Teacher).filter(Teacher.email == data.email.strip()).first()
        if existing_email:
            raise HTTPException(status_code=400, detail="Email này đã được sử dụng bởi giáo viên khác.")

    if data.phone and data.phone.strip():
        existing_phone = db.query(Teacher).filter(Teacher.phone == data.phone.strip()).first()
        if existing_phone:
            raise HTTPException(status_code=400, detail="Số điện thoại này đã được đăng ký cho giáo viên khác.")

    school = db.query(School).first()
    school_id = school.school_id if school else uuid.uuid4()

    c_ids = data.class_ids or ([data.class_id] if data.class_id else [])
    c_uuids = _parse_uuid_list(c_ids, "lớp")
    teacher_status = (
        TeacherStatus(data.status)
        if data.status in ["active", "inactive", "on_leave"]
        else TeacherStatus.ACTIVE
    )
    _assert_classes_accept_teacher(db, c_uuids, teacher_status=teacher_status)
    primary_class_id = c_uuids[0] if c_uuids else None

    teacher = Teacher(
        teacher_id=uuid.uuid4(),
        school_id=school_id,
        class_id=primary_class_id,
        full_name=data.full_name.strip(),
        email=data.email.strip(),
        phone=data.phone.strip(),
        status=teacher_status,
        is_verified=True,
    )
    db.add(teacher)
    db.flush()

    for cid in c_uuids:
        db.execute(
            text("INSERT INTO teacher_class (teacher_id, class_id) VALUES (:tid, :cid) ON CONFLICT DO NOTHING"),
            {"tid": teacher.teacher_id, "cid": cid}
        )

    if resolved_username:
        pwd = data.password.strip() if data.password and data.password.strip() else "123456"
        user = User(
            user_id=uuid.uuid4(),
            username=resolved_username,
            password_hash=hash_password(pwd),
            role=UserRole.TEACHER,
            teacher_id=teacher.teacher_id,
            status=UserStatus.ACTIVE,
            is_verified=True,
        )
        db.add(user)

    db.commit()
    db.refresh(teacher)
    _cache_invalidate(db, _CACHE_KEY_TEACHERS, _CACHE_KEY_CLASSES)
    return {"message": "Tạo giáo viên thành công", "id": str(teacher.teacher_id)}


@router.put("/teachers/{teacher_id}")
def update_teacher(teacher_id: str, data: TeacherUpdate, db: Session = Depends(get_db)):
    t = db.query(Teacher).filter(Teacher.teacher_id == uuid.UUID(teacher_id)).first()
    if not t:
        raise HTTPException(status_code=404, detail="Không tìm thấy giáo viên")

    _validate_phone_10_digits(data.phone)
    _validate_gmail_format(data.email)

    if "full_name" in data.model_fields_set:
        if data.full_name is None:
            raise HTTPException(
                status_code=400, detail="Họ tên giáo viên không được để trống."
            )
        t.full_name = data.full_name.strip()
    if "email" in data.model_fields_set:
        if data.email is not None and data.email.strip():
            existing_email = db.query(Teacher).filter(Teacher.email == data.email.strip(), Teacher.teacher_id != t.teacher_id).first()
            if existing_email:
                raise HTTPException(status_code=400, detail="Email này đã được sử dụng bởi giáo viên khác.")
            t.email = data.email.strip()
        else:
            t.email = None
    if data.phone is not None and data.phone.strip():
        existing_phone = db.query(Teacher).filter(Teacher.phone == data.phone.strip(), Teacher.teacher_id != t.teacher_id).first()
        if existing_phone:
            raise HTTPException(status_code=400, detail="Số điện thoại này đã được đăng ký cho giáo viên khác.")
        t.phone = data.phone.strip()
    new_status = (
        TeacherStatus(data.status)
        if data.status in ["active", "inactive", "on_leave"]
        else t.status
    )

    if data.class_ids is not None:
        target_class_ids = _parse_uuid_list(data.class_ids, "lớp")
    elif data.class_id is not None:
        parsed_single = _parse_class_id(data.class_id)
        target_class_ids = [parsed_single] if parsed_single is not None else []
    else:
        target_class_ids = _get_teacher_assigned_class_ids(db, t)

    if target_class_ids and (
        data.class_ids is not None
        or data.class_id is not None
        or (t.status == TeacherStatus.INACTIVE and new_status != TeacherStatus.INACTIVE)
    ):
        _assert_classes_accept_teacher(
            db,
            target_class_ids,
            excluding_teacher_id=t.teacher_id,
            teacher_status=new_status,
        )

    t.status = new_status

    if data.class_ids is not None:
        c_uuids = target_class_ids
        t.class_id = c_uuids[0] if c_uuids else None
        db.execute(text("DELETE FROM teacher_class WHERE teacher_id = :tid"), {"tid": t.teacher_id})
        for cid in c_uuids:
            db.execute(
                text("INSERT INTO teacher_class (teacher_id, class_id) VALUES (:tid, :cid) ON CONFLICT DO NOTHING"),
                {"tid": t.teacher_id, "cid": cid}
            )
    elif data.class_id is not None:
        cid = target_class_ids[0] if target_class_ids else None
        t.class_id = cid
        db.execute(text("DELETE FROM teacher_class WHERE teacher_id = :tid"), {"tid": t.teacher_id})
        if cid:
            db.execute(
                text("INSERT INTO teacher_class (teacher_id, class_id) VALUES (:tid, :cid) ON CONFLICT DO NOTHING"),
                {"tid": t.teacher_id, "cid": cid}
            )

    # Cập nhật thông tin tài khoản đăng nhập & mật khẩu nếu có
    if data.username is not None or data.password is not None:
        user = db.query(User).filter(User.teacher_id == t.teacher_id).first()
        if user:
            if data.username and data.username.strip() and data.username.strip() != user.username:
                existing = db.query(User).filter(User.username == data.username.strip(), User.user_id != user.user_id).first()
                if existing:
                    raise HTTPException(status_code=400, detail="Tên đăng nhập này đã tồn tại trên hệ thống. Vui lòng chọn tên khác.")
                user.username = data.username.strip()
            if data.password and data.password.strip():
                user.password_hash = hash_password(data.password.strip())
        elif data.username and data.username.strip():
            existing = db.query(User).filter(User.username == data.username.strip()).first()
            if existing:
                raise HTTPException(status_code=400, detail="Tên đăng nhập này đã tồn tại trên hệ thống. Vui lòng chọn tên khác.")
            pwd = data.password.strip() if data.password and data.password.strip() else "123456"
            new_user = User(
                user_id=uuid.uuid4(),
                username=data.username.strip(),
                password_hash=hash_password(pwd),
                role=UserRole.TEACHER,
                teacher_id=t.teacher_id,
                status=UserStatus.ACTIVE,
                is_verified=True,
            )
            db.add(new_user)

    db.commit()
    _cache_invalidate(db, _CACHE_KEY_TEACHERS, _CACHE_KEY_CLASSES)
    return {"message": "Cập nhật giáo viên thành công"}


@router.post("/teachers/batch-delete")
@router.delete("/teachers/batch-delete")
def batch_delete_teachers(payload: BatchDeleteRequest, db: Session = Depends(get_db)):
    deleted_count = 0
    for teacher_id in payload.ids:
        try:
            t_uid = uuid.UUID(teacher_id.strip())
        except Exception:
            continue
        t = db.query(Teacher).filter(Teacher.teacher_id == t_uid).first()
        if not t:
            continue
        db.delete(t)
        deleted_count += 1
    db.commit()
    _cache_invalidate(db, _CACHE_KEY_TEACHERS, _CACHE_KEY_CLASSES)
    return {"message": f"Đã xóa thành công {deleted_count} giáo viên", "deleted_count": deleted_count}


@router.delete("/teachers/{teacher_id}")
def delete_teacher(teacher_id: str, db: Session = Depends(get_db)):
    t = db.query(Teacher).filter(Teacher.teacher_id == uuid.UUID(teacher_id)).first()
    if not t:
        raise HTTPException(status_code=404, detail="Không tìm thấy giáo viên")

    db.delete(t)
    db.commit()
    _cache_invalidate(db, _CACHE_KEY_TEACHERS, _CACHE_KEY_CLASSES)
    return {"message": "Đã xóa giáo viên thành công"}


# ─────────────────────────────────────────────────────────────────────────────
# 0. Classes Endpoints
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/classes")
def list_classes(db: Session = Depends(get_db)):
    cached = _cache_get_json(db, _CACHE_KEY_CLASSES)
    if cached is not None:
        return cached

    classes = db.query(Class_).filter(Class_.is_active.is_(True)).order_by(Class_.name.asc()).all()
    teachers_map = get_teachers_by_class_map(db, [c.class_id for c in classes])
    return [
        _serialize_class(db, c, class_teachers=teachers_map.get(c.class_id, []))
        for c in classes
    ]
    if not isinstance(getattr(db, "bind", None), Engine):
        return [_serialize_class(db, c) for c in classes]

    counts_rows = (
        db.query(Child.class_id, func.count(Child.child_id))
        .filter(Child.class_id.isnot(None))
        .group_by(Child.class_id)
        .all()
    )
    student_counts = {cid: cnt for cid, cnt in counts_rows}
    results = [
        {
            "id": str(c.class_id),
            "name": c.name,
            "grade_label": c.grade_label or "",
            "room_number": c.room_number or "",
            "capacity": c.capacity,
            "student_count": student_counts.get(c.class_id, 0),
        }
        for c in classes
    ]
    _cache_set_json(db, _CACHE_KEY_CLASSES, results)
    return results


def _assert_room_available(
    db: Session, school_id, room_number: str | None, exclude_class_id=None
) -> None:
    """Chặn nhập trùng số phòng đã có ở lớp khác trong cùng trường."""
    if not room_number:
        return
    dup = (
        db.query(Class_)
        .filter(
            Class_.school_id == school_id,
            func.lower(Class_.room_number) == func.lower(room_number),
            Class_.is_active.is_(True),
        )
        .first()
    )
    if dup is not None and (exclude_class_id is None or dup.class_id != exclude_class_id):
        raise HTTPException(
            status_code=400,
            # Wording phải khớp với toast ở admin-web (classes.tsx) để test
            # và UI hiển thị giống nhau.
            detail=(
                f"Phòng '{room_number}' đã được sử dụng cho lớp '{dup.name}'. "
                "Vui lòng chọn phòng khác."
            ),
        )


@router.post("/classes", status_code=status.HTTP_201_CREATED)
def create_class(data: ClassCreate, db: Session = Depends(get_db)):
    name = (data.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Tên lớp không được để trống.")
    if len(name) > 100:
        raise HTTPException(status_code=400, detail="Tên lớp tối đa 100 ký tự.")

    school_id = _get_school_id(db)

    room_number = (data.room_number or "").strip() or None
    if room_number and len(room_number) > 20:
        raise HTTPException(status_code=400, detail="Số phòng tối đa 20 ký tự.")
    grade_label = (data.grade_label or "").strip() or None
    resolved_capacity = _resolve_and_validate_class_capacity(grade_label, data.capacity)

    existing = (
        db.query(Class_)
        .filter(Class_.school_id == school_id, Class_.name == name, Class_.is_active.is_(True))
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail=f"Lớp '{name}' đã tồn tại trong trường.")

    _assert_room_available(db, school_id, room_number)

    new_class = Class_(
        class_id=uuid.uuid4(),
        school_id=school_id,
        name=name,
        grade_label=grade_label,
        room_number=room_number,
        capacity=resolved_capacity,
        is_active=True,
    )
    db.add(new_class)
    db.commit()
    db.refresh(new_class)
    _cache_invalidate(db, _CACHE_KEY_CLASSES, _CACHE_KEY_TEACHERS, _CACHE_KEY_CHILDREN, _CACHE_KEY_SCHEDULES)
    return {"message": "Tạo lớp thành công", "id": str(new_class.class_id)}


@router.put("/classes/{class_id}")
def update_class(class_id: str, data: ClassUpdate, db: Session = Depends(get_db)):
    try:
        c_uid = uuid.UUID(class_id.strip())
    except Exception:
        raise HTTPException(status_code=400, detail="ID lớp không hợp lệ")
    c = db.query(Class_).filter(Class_.class_id == c_uid, Class_.is_active.is_(True)).first()
    if not c:
        raise HTTPException(status_code=404, detail="Không tìm thấy lớp")

    if data.name is not None:
        name = data.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Tên lớp không được để trống.")
        if len(name) > 100:
            raise HTTPException(status_code=400, detail="Tên lớp tối đa 100 ký tự.")
        dup = (
            db.query(Class_)
            .filter(
                Class_.school_id == c.school_id,
                Class_.name == name,
                Class_.is_active.is_(True),
                Class_.class_id != c.class_id,
            )
            .first()
        )
        if dup:
            raise HTTPException(status_code=400, detail=f"Lớp '{name}' đã tồn tại trong trường.")
        c.name = name
    # Dùng model_fields_set để phân biệt "không gửi field" với "gửi null" (xóa giá trị).
    if "grade_label" in data.model_fields_set:
        c.grade_label = (data.grade_label or "").strip() or None
    if "room_number" in data.model_fields_set:
        room_number = (data.room_number or "").strip() or None
        if room_number and len(room_number) > 20:
            raise HTTPException(status_code=400, detail="Số phòng tối đa 20 ký tự.")
        _assert_room_available(db, c.school_id, room_number, exclude_class_id=c.class_id)
        c.room_number = room_number
    if "capacity" in data.model_fields_set or "grade_label" in data.model_fields_set:
        raw_capacity = data.capacity if "capacity" in data.model_fields_set else c.capacity
        bounds = _get_grade_capacity_bounds(c.grade_label)
        # Nếu chỉ đổi khối mà sĩ số cũ nằm ngoài định mức khối mới, tự điều chỉnh về trần của khối mới.
        if (
            "capacity" not in data.model_fields_set
            and bounds is not None
            and (raw_capacity is None or raw_capacity < bounds[0] or raw_capacity > bounds[1])
        ):
            raw_capacity = bounds[1]
        resolved_capacity = _resolve_and_validate_class_capacity(c.grade_label, raw_capacity)
        if resolved_capacity is not None:
            student_count = db.query(Child).filter(Child.class_id == c.class_id).count()
            if resolved_capacity < student_count:
                raise HTTPException(
                    status_code=400,
                    detail=f"Sĩ số tối đa ({resolved_capacity}) không thể nhỏ hơn số học sinh hiện tại ({student_count}).",
                )
        c.capacity = resolved_capacity

    db.commit()
    _cache_invalidate(db, _CACHE_KEY_CLASSES, _CACHE_KEY_TEACHERS, _CACHE_KEY_CHILDREN, _CACHE_KEY_SCHEDULES)
    return {"message": "Cập nhật lớp thành công"}


def _assert_class_empty(db: Session, c: Class_):
    student_count = db.query(Child).filter(Child.class_id == c.class_id).count()
    if student_count > 0:
        raise HTTPException(
            status_code=400,
            detail=f"Không thể xóa lớp '{c.name}' vì còn {student_count} học sinh. Vui lòng chuyển các bé sang lớp khác hoặc xóa hồ sơ trước.",
        )


@router.delete("/classes/{class_id}")
def delete_class(class_id: str, db: Session = Depends(get_db)):
    try:
        c_uid = uuid.UUID(class_id.strip())
    except Exception:
        raise HTTPException(status_code=400, detail="ID lớp không hợp lệ")
    c = db.query(Class_).filter(Class_.class_id == c_uid, Class_.is_active.is_(True)).first()
    if not c:
        raise HTTPException(status_code=404, detail="Không tìm thấy lớp")

    # Quy tắc: chỉ cho xóa khi lớp đã hết học sinh.
    _assert_class_empty(db, c)

    # Gỡ liên kết giáo viên chủ nhiệm + phân công phụ trách, gỡ phòng chuyên biệt,
    # rồi xóa mềm lớp để giữ lịch sử (điểm danh, sức khỏe...) không bị mất.
    db.query(Teacher).filter(Teacher.class_id == c.class_id).update(
        {Teacher.class_id: None}, synchronize_session=False
    )
    try:
        db.execute(text("DELETE FROM teacher_class WHERE class_id = :cid"), {"cid": c.class_id})
    except Exception:
        pass
    db.query(Room).filter(Room.class_id == c.class_id).update(
        {Room.class_id: None}, synchronize_session=False
    )
    c.is_active = False
    db.commit()
    _cache_invalidate(db, _CACHE_KEY_CLASSES, _CACHE_KEY_ROOMS, _CACHE_KEY_TEACHERS, _CACHE_KEY_CHILDREN, _CACHE_KEY_SCHEDULES)
    return {"message": f"Đã xóa lớp '{c.name}' thành công"}


@router.post("/classes/batch-delete")
@router.delete("/classes/batch-delete")
def batch_delete_classes(payload: BatchDeleteRequest, db: Session = Depends(get_db)):
    deleted_count = 0
    blocked: list[str] = []
    for class_id in payload.ids:
        try:
            c_uid = uuid.UUID(class_id.strip())
        except Exception:
            continue
        c = db.query(Class_).filter(Class_.class_id == c_uid, Class_.is_active.is_(True)).first()
        if not c:
            continue
        student_count = db.query(Child).filter(Child.class_id == c.class_id).count()
        if student_count > 0:
            blocked.append(f"{c.name} (còn {student_count} bé)")
            continue
        db.query(Teacher).filter(Teacher.class_id == c.class_id).update(
            {Teacher.class_id: None}, synchronize_session=False
        )
        try:
            db.execute(text("DELETE FROM teacher_class WHERE class_id = :cid"), {"cid": c.class_id})
        except Exception:
            pass
        db.query(Room).filter(Room.class_id == c.class_id).update(
            {Room.class_id: None}, synchronize_session=False
        )
        c.is_active = False
        deleted_count += 1
    db.commit()
    _cache_invalidate(db, _CACHE_KEY_CLASSES, _CACHE_KEY_ROOMS, _CACHE_KEY_TEACHERS, _CACHE_KEY_CHILDREN, _CACHE_KEY_SCHEDULES)
    msg = f"Đã xóa thành công {deleted_count} lớp"
    if blocked:
        msg += f". Không xóa được {len(blocked)} lớp còn học sinh: {', '.join(blocked)}"
    return {"message": msg, "deleted_count": deleted_count, "blocked": blocked}


# ─────────────────────────────────────────────────────────────────────────────
# 2. Parents Endpoints
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/parents")
def list_parents(
    db: Session = Depends(get_db),
    limit: Annotated[int | None, Query(ge=1, le=500)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    use_cache = limit is None and offset == 0
    if use_cache:
        return _get_or_set_raw_cache(
            db, _CACHE_KEY_PARENTS, lambda: _build_parents_list(db, limit, offset)
        )
    return _build_parents_list(db, limit, offset)


def _build_parents_list(
    db: Session,
    limit: int | None = None,
    offset: int = 0,
) -> list:
    query = db.query(Parent).order_by(Parent.created_at.desc())
    if offset > 0:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)
    parents = query.all()
    if not parents:
        return []

    parent_ids = [p.parent_id for p in parents]

    # Batch load 1: toàn bộ User gắn với các phụ huynh (thay vì N queries)
    users = db.query(User).filter(User.parent_id.in_(parent_ids)).all()
    username_by_parent: dict[uuid.UUID, str] = {
        u.parent_id: u.username for u in users if u.parent_id is not None
    }

    # Batch load 2: toàn bộ quan hệ parent_child + child + class (thay vì N*M lazy queries)
    pc_rows = (
        db.query(ParentChild.parent_id, Child, Class_.name)
        .join(Child, ParentChild.child_id == Child.child_id)
        .outerjoin(Class_, Child.class_id == Class_.class_id)
        .filter(ParentChild.parent_id.in_(parent_ids))
        .all()
    )

    children_by_parent: dict[uuid.UUID, list[tuple[Child, str]]] = {}
    seen_by_parent: dict[uuid.UUID, set[uuid.UUID]] = {}
    for pid, child, class_name in pc_rows:
        seen = seen_by_parent.setdefault(pid, set())
        if child.child_id not in seen:
            seen.add(child.child_id)
            children_by_parent.setdefault(pid, []).append((child, class_name or ""))

    # Batch load 3: Fallback lấy học sinh liên kết qua Child.parent_id (dữ liệu seed / legacy)
    legacy_rows = (
        db.query(Child, Class_.name)
        .outerjoin(Class_, Child.class_id == Class_.class_id)
        .filter(Child.parent_id.in_(parent_ids))
        .all()
    )
    for child, class_name in legacy_rows:
        pid = child.parent_id
        if pid is None:
            continue
        seen = seen_by_parent.setdefault(pid, set())
        if child.child_id not in seen:
            seen.add(child.child_id)
            children_by_parent.setdefault(pid, []).append((child, class_name or ""))

    results = []
    for p in parents:
        children_info = []
        child_ids = []
        children_list = []

        for c, c_class in children_by_parent.get(p.parent_id, []):
            children_info.append(f"{c.full_name} ({c_class})" if c_class else c.full_name)
            child_ids.append(str(c.child_id))
            children_list.append({
                "id": str(c.child_id),
                "name": c.full_name,
                "class_name": c_class,
                "class_id": str(c.class_id) if c.class_id else None,
            })

        children_summary = (
            f"Bé: {', '.join(children_info)}"
            if children_info
            else "Chưa liên kết học sinh"
        )

        results.append(
            {
                "id": str(p.parent_id),
                "full_name": p.full_name,
                "phone": p.phone,
                "email": p.email or "",
                "relationship": p.relationship_ or "",
                "username": username_by_parent.get(p.parent_id),
                "status": p.status.value if hasattr(p.status, "value") else str(p.status),
                "children_summary": children_summary,
                "child_id": child_ids[0] if child_ids else None,
                "child_ids": child_ids,
                "children": children_list,
            }
        )
    return results


@router.post("/parents", status_code=status.HTTP_201_CREATED)
def create_parent(data: ParentCreate, db: Session = Depends(get_db)):
    _validate_phone_10_digits(data.phone)
    _validate_gmail_format(data.email)

    resolved_username = (
        data.username.strip()
        if data.username and data.username.strip()
        else (data.phone.strip() if data.phone and data.phone.strip() else (data.email.strip() if data.email else None))
    )

    if resolved_username:
        existing_user = db.query(User).filter(User.username == resolved_username).first()
        if existing_user:
            raise HTTPException(
                status_code=400,
                detail=f"Tên đăng nhập / Số điện thoại '{resolved_username}' đã tồn tại trên hệ thống. Vui lòng chọn tên khác."
            )

    if data.email and data.email.strip():
        existing_email = db.query(Parent).filter(Parent.email == data.email.strip()).first()
        if existing_email:
            raise HTTPException(status_code=400, detail="Email này đã được sử dụng bởi phụ huynh khác.")

    if data.phone and data.phone.strip():
        existing_phone = db.query(Parent).filter(Parent.phone == data.phone.strip()).first()
        if existing_phone:
            raise HTTPException(status_code=400, detail="Số điện thoại này đã được đăng ký bởi phụ huynh khác.")

    parent = Parent(
        parent_id=uuid.uuid4(),
        full_name=data.full_name.strip(),
        phone=data.phone.strip(),
        email=data.email.strip() if data.email else None,
        relationship_=data.relationship.strip() if data.relationship and data.relationship.strip() else None,
        status=ParentStatus.ACTIVE,
        is_verified=True,
    )
    db.add(parent)
    db.flush()

    c_ids = data.child_ids or ([data.child_id] if data.child_id else [])
    for idx, cid in enumerate(c_ids):
        if cid and cid.strip():
            child = db.query(Child).filter(Child.child_id == uuid.UUID(cid.strip())).first()
            if child:
                # Tạo bản ghi liên kết N-N trong parent_child
                link = ParentChild(
                    id=uuid.uuid4(),
                    parent_id=parent.parent_id,
                    child_id=child.child_id,
                    relationship_=parent.relationship_ or "Phụ huynh",
                    is_primary=(idx == 0 and child.parent_id is None),
                    can_pickup=True,
                )
                db.add(link)
                if child.parent_id is None:
                    child.parent_id = parent.parent_id

    if resolved_username:
        pwd = data.password.strip() if data.password and data.password.strip() else "123456"
        user = User(
            user_id=uuid.uuid4(),
            username=resolved_username,
            password_hash=hash_password(pwd),
            role=UserRole.PARENT,
            parent_id=parent.parent_id,
            status=UserStatus.ACTIVE,
            is_verified=True,
        )
        db.add(user)

    db.commit()
    db.refresh(parent)
    _cache_invalidate(db, _CACHE_KEY_PARENTS, _CACHE_KEY_CHILDREN)
    return {"message": "Tạo phụ huynh thành công", "id": str(parent.parent_id)}


class BatchDeleteParentsRequest(BaseModel):
    ids: list[str]


@router.post("/parents/batch-delete")
@router.delete("/parents/batch-delete")
def batch_delete_parents(payload: BatchDeleteParentsRequest, db: Session = Depends(get_db)):
    deleted_count = 0
    for parent_id in payload.ids:
        try:
            p_uid = uuid.UUID(parent_id.strip())
        except Exception:
            continue
        p = db.query(Parent).filter(Parent.parent_id == p_uid).first()
        if not p:
            continue

        links = db.query(ParentChild).filter(ParentChild.parent_id == p.parent_id).all()
        for link in links:
            ch = db.query(Child).filter(Child.child_id == link.child_id).first()
            if ch and ch.parent_id == p.parent_id:
                other = db.query(ParentChild).filter(
                    ParentChild.child_id == ch.child_id,
                    ParentChild.parent_id != p.parent_id,
                ).first()
                ch.parent_id = other.parent_id if other else None

        db.delete(p)
        deleted_count += 1

    db.commit()
    _cache_invalidate(db, _CACHE_KEY_PARENTS, _CACHE_KEY_CHILDREN)
    return {"message": f"Đã xóa thành công {deleted_count} phụ huynh", "deleted_count": deleted_count}


@router.put("/parents/{parent_id}")
def update_parent(parent_id: str, data: ParentUpdate, db: Session = Depends(get_db)):
    p = db.query(Parent).filter(Parent.parent_id == uuid.UUID(parent_id)).first()
    if not p:
        raise HTTPException(status_code=404, detail="Không tìm thấy phụ huynh")

    _validate_phone_10_digits(data.phone)
    _validate_gmail_format(data.email)

    if "full_name" in data.model_fields_set:
        if data.full_name is None:
            raise HTTPException(
                status_code=400, detail="Họ tên phụ huynh không được để trống."
            )
        p.full_name = data.full_name.strip()
    if "relationship" in data.model_fields_set:
        p.relationship_ = (data.relationship or "").strip() or None
    if "email" in data.model_fields_set:
        if data.email is not None and data.email.strip():
            existing_email = db.query(Parent).filter(Parent.email == data.email.strip(), Parent.parent_id != p.parent_id).first()
            if existing_email:
                raise HTTPException(status_code=400, detail="Email này đã được sử dụng bởi phụ huynh khác.")
            p.email = data.email.strip()
        else:
            p.email = None

    if data.phone is not None and data.phone.strip():
        existing_phone = db.query(Parent).filter(Parent.phone == data.phone.strip(), Parent.parent_id != p.parent_id).first()
        if existing_phone:
            raise HTTPException(status_code=400, detail="Số điện thoại này đã được đăng ký bởi phụ huynh khác.")
        p.phone = data.phone.strip()

    c_ids_input = data.child_ids if data.child_ids is not None else ([data.child_id] if data.child_id is not None else None)
    if c_ids_input is not None:
        new_uuids = [uuid.UUID(cid.strip()) for cid in c_ids_input if cid and cid.strip()]
        # Đồng bộ bảng trung gian parent_child
        old_links = db.query(ParentChild).filter(ParentChild.parent_id == p.parent_id).all()
        for link in old_links:
            if link.child_id not in new_uuids:
                ch = db.query(Child).filter(Child.child_id == link.child_id).first()
                if ch and ch.parent_id == p.parent_id:
                    other_link = db.query(ParentChild).filter(
                        ParentChild.child_id == ch.child_id,
                        ParentChild.parent_id != p.parent_id,
                    ).first()
                    ch.parent_id = other_link.parent_id if other_link else None
                db.delete(link)

        existing_cids = {link.child_id for link in old_links if link.child_id in new_uuids}
        for uid in new_uuids:
            if uid not in existing_cids:
                child = db.query(Child).filter(Child.child_id == uid).first()
                if child:
                    new_link = ParentChild(
                        id=uuid.uuid4(),
                        parent_id=p.parent_id,
                        child_id=child.child_id,
                        relationship_=p.relationship_ or "Phụ huynh",
                        is_primary=(child.parent_id is None),
                        can_pickup=True,
                    )
                    db.add(new_link)
                    if child.parent_id is None:
                        child.parent_id = p.parent_id

    # Cập nhật thông tin tài khoản đăng nhập & mật khẩu nếu có
    if data.username is not None or data.password is not None:
        user = db.query(User).filter(User.parent_id == p.parent_id).first()
        if user:
            if data.username and data.username.strip() and data.username.strip() != user.username:
                existing = db.query(User).filter(User.username == data.username.strip(), User.user_id != user.user_id).first()
                if existing:
                    raise HTTPException(status_code=400, detail="Tên đăng nhập này đã tồn tại trên hệ thống. Vui lòng chọn tên khác.")
                user.username = data.username.strip()
            if data.password and data.password.strip():
                user.password_hash = hash_password(data.password.strip())
        elif data.username and data.username.strip():
            existing = db.query(User).filter(User.username == data.username.strip()).first()
            if existing:
                raise HTTPException(status_code=400, detail="Tên đăng nhập này đã tồn tại trên hệ thống. Vui lòng chọn tên khác.")
            pwd = data.password.strip() if data.password and data.password.strip() else "123456"
            new_user = User(
                user_id=uuid.uuid4(),
                username=data.username.strip(),
                password_hash=hash_password(pwd),
                role=UserRole.PARENT,
                parent_id=p.parent_id,
                status=UserStatus.ACTIVE,
                is_verified=True,
            )
            db.add(new_user)

    db.commit()
    _cache_invalidate(db, _CACHE_KEY_PARENTS, _CACHE_KEY_CHILDREN)
    return {"message": "Cập nhật phụ huynh thành công"}


@router.delete("/parents/{parent_id}")
def delete_parent(parent_id: str, db: Session = Depends(get_db)):
    try:
        p_uid = uuid.UUID(parent_id.strip())
    except Exception:
        raise HTTPException(status_code=400, detail="ID phụ huynh không hợp lệ")

    p = db.query(Parent).filter(Parent.parent_id == p_uid).first()
    if not p:
        raise HTTPException(status_code=404, detail="Không tìm thấy phụ huynh")

    # Xử lý cập nhật child.parent_id cho các con nếu đang trỏ tới p
    links = db.query(ParentChild).filter(ParentChild.parent_id == p.parent_id).all()
    for link in links:
        ch = db.query(Child).filter(Child.child_id == link.child_id).first()
        if ch and ch.parent_id == p.parent_id:
            other = db.query(ParentChild).filter(
                ParentChild.child_id == ch.child_id,
                ParentChild.parent_id != p.parent_id,
            ).first()
            ch.parent_id = other.parent_id if other else None

    db.delete(p)
    db.commit()
    _cache_invalidate(db, _CACHE_KEY_PARENTS, _CACHE_KEY_CHILDREN)
    return {"message": "Đã xóa phụ huynh thành công"}


@router.get("/check-availability")
def check_availability(
    type: str,
    username: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    exclude_id: str | None = None,
    db: Session = Depends(get_db),
):
    """Kiểm tra tên đăng nhập, email hoặc số điện thoại đã tồn tại trên hệ thống hay chưa."""
    username_exists = False
    email_exists = False
    phone_exists = False

    ex_uuid = None
    if exclude_id and exclude_id.strip():
        try:
            ex_uuid = uuid.UUID(exclude_id.strip())
        except Exception:
            ex_uuid = None

    if username and username.strip():
        q_user = db.query(User).filter(User.username == username.strip())
        if ex_uuid:
            if type == "teacher":
                q_user = q_user.filter(User.teacher_id != ex_uuid)
            elif type == "parent":
                q_user = q_user.filter(User.parent_id != ex_uuid)
        username_exists = q_user.first() is not None

    if email and email.strip():
        t_email = email.strip()
        if type == "teacher":
            q_t = db.query(Teacher).filter(Teacher.email == t_email)
            if ex_uuid:
                q_t = q_t.filter(Teacher.teacher_id != ex_uuid)
            email_exists = q_t.first() is not None
        elif type == "parent":
            q_p = db.query(Parent).filter(Parent.email == t_email)
            if ex_uuid:
                q_p = q_p.filter(Parent.parent_id != ex_uuid)
            email_exists = q_p.first() is not None

    if phone and phone.strip():
        t_phone = phone.strip()
        if type == "parent":
            q_p = db.query(Parent).filter(Parent.phone == t_phone)
            if ex_uuid:
                q_p = q_p.filter(Parent.parent_id != ex_uuid)
            phone_exists = q_p.first() is not None
        elif type == "teacher":
            q_t = db.query(Teacher).filter(Teacher.phone == t_phone)
            if ex_uuid:
                q_t = q_t.filter(Teacher.teacher_id != ex_uuid)
            phone_exists = q_t.first() is not None

    return {
        "username_exists": username_exists,
        "email_exists": email_exists,
        "phone_exists": phone_exists,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 3. Children (Students) Endpoints
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/children")
def list_children(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("admin")),
    limit: Annotated[int | None, Query(ge=1, le=500)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    use_cache = limit is None and offset == 0
    if use_cache:
        return _get_or_set_raw_cache(
            db, _CACHE_KEY_CHILDREN, lambda: _build_children_list(db, limit, offset)
        )
    return _build_children_list(db, limit, offset)


def _build_children_list(
    db: Session,
    limit: int | None = None,
    offset: int = 0,
) -> list:
    query = db.query(Child)
    try:
        ordered = query.order_by(Child.created_at.desc())
        if isinstance(getattr(db, "bind", None), Engine):
            ordered = ordered.options(
                joinedload(Child.class_),
                selectinload(Child.parent_links).joinedload(ParentChild.parent),
                joinedload(Child.parent),
            )
        if offset > 0:
            ordered = ordered.offset(offset)
        if limit is not None:
            ordered = ordered.limit(limit)
        children = ordered.all()
        if not list(children) and hasattr(query, "all") and offset == 0 and limit is None:
            fallback = query.all()
            if list(fallback):
                children = fallback
    except Exception:
        children = query.all()
    results = []
    for c in children:
        class_name = c.class_.name if c.class_ else "Chưa xếp lớp"
        note_str = c.medical_allergies or ""
        if note_str.strip().lower() in ["không có", "không", "none"]:
            note_str = ""

        # N-N parents list
        parents_data = []
        for link in c.parent_links:
            if link.parent:
                parents_data.append(
                    {
                        "id": str(link.parent_id),
                        "name": link.parent.full_name,
                        "phone": link.parent.phone,
                        "email": link.parent.email or "",
                        "relationship": link.relationship_ or link.parent.relationship_ or "Phụ huynh",
                        "is_primary": link.is_primary,
                        "can_pickup": link.can_pickup,
                    }
                )

        if not parents_data and c.parent:
            parents_data.append(
                {
                    "id": str(c.parent.parent_id),
                    "name": c.parent.full_name,
                    "phone": c.parent.phone,
                    "email": c.parent.email or "",
                    "relationship": c.parent.relationship_ or "Phụ huynh",
                    "is_primary": True,
                    "can_pickup": True,
                }
            )

        primary_p = next(
            (p for p in parents_data if p["is_primary"]),
            (parents_data[0] if parents_data else None),
        )
        parent_id_val = primary_p["id"] if primary_p else (str(c.parent_id) if c.parent_id else None)
        parent_name_val = primary_p["name"] if primary_p else (c.parent.full_name if c.parent else None)
        parent_phone_val = primary_p["phone"] if primary_p else (c.parent.phone if c.parent else None)

        parents_summary = (
            ", ".join([f"{p['name']} ({p['relationship']})" for p in parents_data if p["name"]])
            if parents_data
            else "Chưa liên kết phụ huynh"
        )

        results.append(
            {
                "id": str(c.child_id),
                "full_name": c.full_name,
                "nickname": c.nickname or "",
                "class_name": class_name,
                "class_id": str(c.class_id) if c.class_id else None,
                "parent_name": parent_name_val,
                "parent_id": parent_id_val,
                "parent_phone": parent_phone_val,
                "parents": parents_data,
                "parent_ids": [p["id"] for p in parents_data],
                "parents_summary": parents_summary,
                "date_of_birth": str(c.date_of_birth) if c.date_of_birth else None,
                "gender": c.gender or "male",
                "note": note_str.strip(),
                "allergy_status": c.allergy_status or "unknown",
                "care_notes": c.care_notes or "",
                "health_version": c.health_version or 1,
                "status": c.status.value if hasattr(c.status, "value") else str(c.status),
            }
        )
    return results


@router.post("/children", status_code=status.HTTP_201_CREATED)
def create_child(
    data: ChildCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("admin")),
):
    class_uuid = _parse_class_id(data.class_id)
    if class_uuid is not None:
        _assert_class_accepts_student(db, class_uuid)

    _validate_child_identity(
        full_name=data.full_name,
        nickname=data.nickname,
        gender=data.gender,
    )

    health: dict = {}
    health_fields = {"allergy_status", "medical_allergies", "care_notes"} & data.model_fields_set
    if health_fields:
        ensure_within_limits(
            medical_allergies=data.medical_allergies
            if "medical_allergies" in health_fields
            else None,
            care_notes=data.care_notes if "care_notes" in health_fields else None,
        )
        values = normalize_health_values(
            allergy_status=data.allergy_status
            or classify_legacy_allergy(data.medical_allergies),
            medical_allergies=data.medical_allergies,
            care_notes=data.care_notes,
        )
        note_val = values["medical_allergies"]
        health = {
            "allergy_status": values["allergy_status"],
            "care_notes": values["care_notes"],
            "health_updated_at": datetime.now(UTC),
            "health_updated_by_user_id": current_user.user_id,
            "health_update_source": "admin",
        }
    else:
        note_val = None

    # Xác định danh sách phụ huynh và phụ huynh chính
    parent_uuid = None
    p_ids: list[str] = []
    if data.parent_items:
        p_ids = [item.parent_id for item in data.parent_items if item.parent_id.strip()]
    elif data.parent_ids:
        p_ids = [pid for pid in data.parent_ids if pid and pid.strip()]
    elif data.parent_id and data.parent_id.strip():
        p_ids = [data.parent_id.strip()]

    try:
        if data.parent_id and data.parent_id.strip():
            parent_uuid = uuid.UUID(data.parent_id.strip())
        elif p_ids:
            parent_uuid = uuid.UUID(p_ids[0])
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="ID phụ huynh không hợp lệ.")

    parsed_dob = None
    if data.date_of_birth and data.date_of_birth.strip():
        try:
            parsed_dob = date.fromisoformat(data.date_of_birth.strip())
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Định dạng ngày sinh không hợp lệ (YYYY-MM-DD).",
            )
    parsed_dob = validate_child_dob(parsed_dob, required=True)

    child = Child(
        child_id=uuid.uuid4(),
        full_name=data.full_name.strip(),
        nickname=data.nickname.strip() if data.nickname else None,
        class_id=class_uuid,
        parent_id=parent_uuid,
        medical_allergies=note_val,
        date_of_birth=parsed_dob,
        gender=(data.gender.strip().lower() if data.gender and data.gender.strip() else "male"),
        status=ChildStatus.ENROLLED,
        **health,
    )
    db.add(child)
    db.flush()

    # Lưu liên kết N-N vào parent_child
    if data.parent_items:
        for item in data.parent_items:
            p_uid = _parse_uuid_list([item.parent_id], "phụ huynh")[0]
            p_obj = db.query(Parent).filter(Parent.parent_id == p_uid).first()
            link = ParentChild(
                id=uuid.uuid4(),
                parent_id=p_uid,
                child_id=child.child_id,
                relationship_=item.relationship or (p_obj.relationship_ if p_obj else "Phụ huynh"),
                is_primary=item.is_primary,
                can_pickup=item.can_pickup,
            )
            db.add(link)
    elif p_ids:
        for idx, p_uid in enumerate(_parse_uuid_list(p_ids, "phụ huynh")):
            p_obj = db.query(Parent).filter(Parent.parent_id == p_uid).first()
            link = ParentChild(
                id=uuid.uuid4(),
                parent_id=p_uid,
                child_id=child.child_id,
                relationship_=p_obj.relationship_ if p_obj else "Phụ huynh",
                is_primary=(idx == 0),
                can_pickup=True,
            )
            db.add(link)

    db.commit()
    db.refresh(child)
    invalidate_keys = [_CACHE_KEY_CHILDREN, _CACHE_KEY_CLASSES]
    if parent_uuid is not None or data.parent_items or p_ids:
        invalidate_keys.append(_CACHE_KEY_PARENTS)
    _cache_invalidate(db, *invalidate_keys)
    return {"message": "Tạo học sinh thành công", "id": str(child.child_id)}


@router.put("/children/{child_id}")
def update_child(
    child_id: str,
    data: ChildUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("admin")),
):
    try:
        c_uid = uuid.UUID(child_id.strip())
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="ID học sinh không hợp lệ")
    c = db.query(Child).filter(Child.child_id == c_uid).first()
    if not c:
        raise HTTPException(status_code=404, detail="Không tìm thấy học sinh")

    _validate_child_identity(
        full_name=data.full_name,
        nickname=data.nickname,
        gender=data.gender,
    )
    _validate_child_status(data.status)

    # Dùng model_fields_set để phân biệt "không gửi field" với "gửi null" (xoá giá trị).
    if "full_name" in data.model_fields_set:
        if data.full_name is None:
            raise HTTPException(
                status_code=400, detail="Họ tên học sinh không được để trống."
            )
        c.full_name = data.full_name.strip()
    if "nickname" in data.model_fields_set:
        c.nickname = data.nickname.strip() if data.nickname else None
    if "gender" in data.model_fields_set:
        c.gender = (data.gender or "").strip().lower() or None
    if "status" in data.model_fields_set:
        if data.status is None:
            raise HTTPException(
                status_code=400, detail="Trạng thái học sinh không được để trống."
            )
        c.status = ChildStatus(data.status)
    if "class_id" in data.model_fields_set:
        new_class_uuid = _parse_class_id(data.class_id)
        if new_class_uuid is not None:
            # Chuyển sang lớp khác → chặn nếu lớp đích đã đầy sĩ số.
            # Giữ nguyên lớp cũ thì không cần check (bé không làm tăng sĩ số).
            if new_class_uuid != c.class_id:
                _assert_class_accepts_student(
                    db, new_class_uuid, excluding_child_id=c.child_id
                )
        c.class_id = new_class_uuid

    # Admin ghi kiểu last-write-wins; chỉ chạm sức khỏe khi payload thực sự có field.
    health_fields = {"allergy_status", "medical_allergies", "care_notes"} & data.model_fields_set
    if health_fields:
        status_val = (
            data.allergy_status
            if "allergy_status" in health_fields
            else (c.allergy_status or classify_legacy_allergy(c.medical_allergies))
        )
        text = (
            data.medical_allergies
            if "medical_allergies" in health_fields
            else c.medical_allergies
        )
        notes = data.care_notes if "care_notes" in health_fields else c.care_notes
        if (
            "allergy_status" not in health_fields
            and (text or "").strip()
            and status_val != "present"
        ):
            status_val = "present"
        values = normalize_health_values(
            allergy_status=status_val, medical_allergies=text, care_notes=notes
        )
        current = (
            c.allergy_status or "unknown",
            c.medical_allergies,
            c.care_notes,
        )
        if (
            values["allergy_status"],
            values["medical_allergies"],
            values["care_notes"],
        ) != current:
            # Dữ liệu cũ dài hơn 1000 chỉ bị chặn khi thực sự thay đổi.
            ensure_within_limits(
                medical_allergies=(
                    values["medical_allergies"]
                    if values["medical_allergies"] != c.medical_allergies
                    else None
                ),
                care_notes=(
                    values["care_notes"]
                    if values["care_notes"] != c.care_notes
                    else None
                ),
            )
            c.allergy_status = values["allergy_status"]
            c.medical_allergies = values["medical_allergies"]
            c.care_notes = values["care_notes"]
            c.health_updated_at = datetime.now(UTC)
            c.health_updated_by_user_id = current_user.user_id
            c.health_update_source = "admin"
            c.health_version = (c.health_version or 1) + 1

    if "date_of_birth" in data.model_fields_set:
        if data.date_of_birth and data.date_of_birth.strip():
            try:
                dob_val = date.fromisoformat(data.date_of_birth.strip())
            except ValueError:
                raise HTTPException(
                    status_code=400,
                    detail="Định dạng ngày sinh không hợp lệ (YYYY-MM-DD).",
                )
            c.date_of_birth = validate_child_dob(dob_val, required=True)
        else:
            validate_child_dob(None, required=True)

    # Đồng bộ liên kết N-N trong parent_child
    if data.parent_items is not None:
        db.query(ParentChild).filter(ParentChild.child_id == c.child_id).delete(synchronize_session=False)
        primary_id = None
        for item in data.parent_items:
            p_uid = _parse_uuid_list([item.parent_id], "phụ huynh")[0]
            if item.is_primary or primary_id is None:
                primary_id = p_uid
            p_obj = db.query(Parent).filter(Parent.parent_id == p_uid).first()
            link = ParentChild(
                id=uuid.uuid4(),
                parent_id=p_uid,
                child_id=c.child_id,
                relationship_=item.relationship or (p_obj.relationship_ if p_obj else "Phụ huynh"),
                is_primary=item.is_primary,
                can_pickup=item.can_pickup,
            )
            db.add(link)
        c.parent_id = primary_id
    elif data.parent_ids is not None:
        new_uuids = _parse_uuid_list(data.parent_ids, "phụ huynh")
        db.query(ParentChild).filter(
            ParentChild.child_id == c.child_id,
            ~ParentChild.parent_id.in_(new_uuids),
        ).delete(synchronize_session=False)

        existing_links = db.query(ParentChild).filter(ParentChild.child_id == c.child_id).all()
        existing_pids = {link.parent_id for link in existing_links}
        for idx, p_uid in enumerate(new_uuids):
            if p_uid not in existing_pids:
                p_obj = db.query(Parent).filter(Parent.parent_id == p_uid).first()
                link = ParentChild(
                    id=uuid.uuid4(),
                    parent_id=p_uid,
                    child_id=c.child_id,
                    relationship_=p_obj.relationship_ if p_obj else "Phụ huynh",
                    is_primary=(idx == 0 and not existing_pids),
                    can_pickup=True,
                )
                db.add(link)
        c.parent_id = new_uuids[0] if new_uuids else None
    elif data.parent_id is not None:
        p_uid = _parse_uuid_list([data.parent_id], "phụ huynh")[0] if data.parent_id.strip() else None
        c.parent_id = p_uid
        if p_uid:
            existing = db.query(ParentChild).filter(
                ParentChild.child_id == c.child_id,
                ParentChild.parent_id == p_uid,
            ).first()
            if not existing:
                p_obj = db.query(Parent).filter(Parent.parent_id == p_uid).first()
                link = ParentChild(
                    id=uuid.uuid4(),
                    parent_id=p_uid,
                    child_id=c.child_id,
                    relationship_=p_obj.relationship_ if p_obj else "Phụ huynh",
                    is_primary=True,
                    can_pickup=True,
                )
                db.add(link)

    db.commit()
    invalidate_keys = [_CACHE_KEY_CHILDREN, _CACHE_KEY_CLASSES]
    if (
        data.parent_items is not None
        or data.parent_ids is not None
        or data.parent_id is not None
        or c.parent_id is not None
    ):
        invalidate_keys.append(_CACHE_KEY_PARENTS)
    _cache_invalidate(db, *invalidate_keys)
    return {"message": "Cập nhật học sinh thành công"}


@router.post("/children/batch-delete")
@router.delete("/children/batch-delete")
def batch_delete_children(
    payload: BatchDeleteRequest,
    db: Session = Depends(get_db),
):
    deleted_count = 0
    touched_parents = False
    for child_id in payload.ids:
        try:
            c_uid = uuid.UUID(child_id.strip())
        except Exception:
            continue
        c = db.query(Child).filter(Child.child_id == c_uid).first()
        if not c:
            continue
        if c.parent_id is not None or c.parent_links:
            touched_parents = True
        db.delete(c)
        deleted_count += 1
    db.commit()
    invalidate_keys = [_CACHE_KEY_CHILDREN, _CACHE_KEY_CLASSES]
    if touched_parents:
        invalidate_keys.append(_CACHE_KEY_PARENTS)
    _cache_invalidate(db, *invalidate_keys)
    return {"message": f"Đã xóa thành công {deleted_count} học sinh", "deleted_count": deleted_count}


@router.delete("/children/{child_id}")
def delete_child(
    child_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role("admin")),
):
    try:
        c_uid = uuid.UUID(child_id.strip())
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="ID học sinh không hợp lệ")
    c = db.query(Child).filter(Child.child_id == c_uid).first()
    if not c:
        raise HTTPException(status_code=404, detail="Không tìm thấy học sinh")

    touched_parents = c.parent_id is not None or bool(c.parent_links)
    db.delete(c)
    db.commit()
    invalidate_keys = [_CACHE_KEY_CHILDREN, _CACHE_KEY_CLASSES]
    if touched_parents:
        invalidate_keys.append(_CACHE_KEY_PARENTS)
    _cache_invalidate(db, *invalidate_keys)
    return {"message": "Đã xóa học sinh thành công"}


# ─────────────────────────────────────────────────────────────────────────────
# 4. Schedules & TimeSlots Endpoints
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/time-slots")
def list_time_slots(db: Session = Depends(get_db)):
    cached = _cache_get_json(db, _CACHE_KEY_TIME_SLOTS)
    if cached is not None:
        return cached

    slots = db.query(TimeSlot).order_by(TimeSlot.order_index.asc()).all()
    results = [
        {
            "id": str(s.slot_id),
            "name": s.name,
            "start_time": s.start_time,
            "end_time": s.end_time,
            "order_index": s.order_index,
        }
        for s in slots
    ]
    _cache_set_json(db, _CACHE_KEY_TIME_SLOTS, results)
    return results


@router.get("/schedules")
def list_schedules(
    class_id: str | None = None,
    day_of_week: int | None = None,
    db: Session = Depends(get_db),
    limit: Annotated[int | None, Query(ge=1, le=1000)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    use_cache = (
        not (class_id and class_id.strip())
        and day_of_week is None
        and limit is None
        and offset == 0
    )
    if use_cache:
        return _get_or_set_raw_cache(
            db,
            _CACHE_KEY_SCHEDULES,
            lambda: _build_schedules_list(db, class_id, day_of_week, limit, offset),
        )
    return _build_schedules_list(db, class_id, day_of_week, limit, offset)


def _build_schedules_list(
    db: Session,
    class_id: str | None = None,
    day_of_week: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list:
    query = db.query(ClassSchedule).join(TimeSlot, ClassSchedule.slot_id == TimeSlot.slot_id, isouter=True)
    if isinstance(getattr(db, "bind", None), Engine):
        query = query.options(joinedload(ClassSchedule.time_slot), joinedload(ClassSchedule.class_))
    if class_id and class_id.strip():
        try:
            cid = uuid.UUID(class_id.strip())
            query = query.filter(ClassSchedule.class_id == cid)
        except (ValueError, AttributeError):
            pass
    if day_of_week is not None:
        query = query.filter(ClassSchedule.day_of_week == day_of_week)

    schedules = sorted(query.all(), key=lambda s: schedule_sort_key(s, include_day=False))
    if offset > 0 or limit is not None:
        end = offset + limit if limit is not None else None
        schedules = schedules[offset:end]

    results = []
    for s in schedules:
        start_time, end_time = get_schedule_effective_times(s)
        has_custom_times = bool(
            getattr(s, "custom_start_time", None) and getattr(s, "custom_end_time", None)
        )
        slot_name = (
            s.time_slot.name
            if s.time_slot and not has_custom_times
            else f"{start_time} - {end_time}"
        )
        results.append(
            {
                "id": str(s.schedule_id),
                "class_id": str(s.class_id),
                "activity_name": s.activity_name,
                "content": s.content or "",
                "room_name": s.room_name or (s.class_.name if s.class_ else "Phòng học"),
                "time_range": slot_name,
                "slot_id": str(s.slot_id) if s.slot_id else None,
                "start_time": start_time,
                "end_time": end_time,
                "day_of_week": s.day_of_week,
                "is_active": s.is_active,
            }
        )
    return results


def _resolve_schedule_times_or_400(
    db: Session,
    slot_id: str | None,
    start_time: str | None,
    end_time: str | None,
    *,
    fallback_to_first_slot: bool = False,
) -> tuple[TimeSlot | None, str | None, str | None]:
    """Resolve slot/custom timing and convert ValueError into HTTP 400."""
    try:
        return resolve_schedule_time_selection(
            db,
            slot_id=slot_id,
            start_time=start_time,
            end_time=end_time,
            enforce_working_hours=True,
            fallback_to_first_slot=fallback_to_first_slot,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.post("/schedules", status_code=status.HTTP_201_CREATED)
def create_schedule(data: ScheduleCreate, db: Session = Depends(get_db)):
    if data.day_of_week < 2 or data.day_of_week > 6:
        raise HTTPException(
            status_code=400,
            detail="Thời khóa biểu chỉ áp dụng từ Thứ 2 đến Thứ 6 (không chấp nhận Thứ 7 và Chủ Nhật).",
        )

    first_class = db.query(Class_).first()
    first_teacher = db.query(Teacher).first()
    first_subject = db.query(Subject).first()

    target_class_id = uuid.UUID(data.class_id) if data.class_id else (first_class.class_id if first_class else uuid.uuid4())

    target_slot, custom_start, custom_end = _resolve_schedule_times_or_400(
        db,
        slot_id=data.slot_id,
        start_time=data.start_time,
        end_time=data.end_time,
        fallback_to_first_slot=True,
    )

    schedule = ClassSchedule(
        schedule_id=uuid.uuid4(),
        class_id=target_class_id,
        subject_id=first_subject.subject_id if first_subject else uuid.uuid4(),
        slot_id=target_slot.slot_id if target_slot else None,
        custom_start_time=custom_start,
        custom_end_time=custom_end,
        teacher_id=uuid.UUID(data.teacher_id) if data.teacher_id else (first_teacher.teacher_id if first_teacher else None),
        day_of_week=data.day_of_week,
        activity_name=data.activity_name.strip(),
        content=data.content.strip() if data.content else None,
        room_name=(
            data.room_name.strip()
            if data.room_name and data.room_name.strip()
            else (
                f"Phòng học {db.query(Class_).filter(Class_.class_id == target_class_id).first().name}"
                if db.query(Class_).filter(Class_.class_id == target_class_id).first()
                else "Phòng học"
            )
        ),
        is_active=True,
    )
    db.add(schedule)
    db.commit()
    db.refresh(schedule)
    _cache_invalidate(db, _CACHE_KEY_SCHEDULES)
    return {"message": "Tạo lịch sinh hoạt thành công", "id": str(schedule.schedule_id)}


@router.put("/schedules/{schedule_id}")
def update_schedule(schedule_id: str, data: ScheduleUpdate, db: Session = Depends(get_db)):
    s = db.query(ClassSchedule).filter(ClassSchedule.schedule_id == uuid.UUID(schedule_id)).first()
    if not s:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch sinh hoạt")

    if "activity_name" in data.model_fields_set:
        if data.activity_name is None:
            raise HTTPException(
                status_code=400, detail="Tên hoạt động không được để trống."
            )
        s.activity_name = data.activity_name.strip()
    if "content" in data.model_fields_set:
        s.content = data.content.strip() if data.content else None
    if "room_name" in data.model_fields_set:
        s.room_name = data.room_name.strip() if data.room_name else None
    if data.day_of_week is not None:
        if data.day_of_week < 2 or data.day_of_week > 6:
            raise HTTPException(
                status_code=400,
                detail="Thời khóa biểu chỉ áp dụng từ Thứ 2 đến Thứ 6 (không chấp nhận Thứ 7 và Chủ Nhật).",
            )
        s.day_of_week = data.day_of_week

    has_slot_id = bool(data.slot_id and data.slot_id.strip())
    if has_slot_id or data.start_time is not None or data.end_time is not None:
        target_slot, custom_start, custom_end = _resolve_schedule_times_or_400(
            db,
            slot_id=data.slot_id,
            start_time=data.start_time,
            end_time=data.end_time,
        )
        s.slot_id = target_slot.slot_id if target_slot else None
        s.custom_start_time = custom_start
        s.custom_end_time = custom_end

    db.commit()
    _cache_invalidate(db, _CACHE_KEY_SCHEDULES)
    return {"message": "Cập nhật lịch sinh hoạt thành công"}


@router.post("/schedules/batch-delete")
@router.delete("/schedules/batch-delete")
def batch_delete_schedules(payload: BatchDeleteRequest, db: Session = Depends(get_db)):
    deleted_count = 0
    for schedule_id in payload.ids:
        try:
            s_uid = uuid.UUID(schedule_id.strip())
        except Exception:
            continue
        s = db.query(ClassSchedule).filter(ClassSchedule.schedule_id == s_uid).first()
        if not s:
            continue
        db.delete(s)
        deleted_count += 1
    db.commit()
    _cache_invalidate(db, _CACHE_KEY_SCHEDULES)
    return {"message": f"Đã xóa thành công {deleted_count} lịch sinh hoạt", "deleted_count": deleted_count}


@router.delete("/schedules/{schedule_id}")
def delete_schedule(schedule_id: str, db: Session = Depends(get_db)):
    s = db.query(ClassSchedule).filter(ClassSchedule.schedule_id == uuid.UUID(schedule_id)).first()
    if not s:
        raise HTTPException(status_code=404, detail="Không tìm thấy lịch sinh hoạt")

    db.delete(s)
    db.commit()
    _cache_invalidate(db, _CACHE_KEY_SCHEDULES)
    return {"message": "Đã xóa lịch sinh hoạt thành công"}


# ─────────────────────────────────────────────────────────────────────────────
# 5. Rooms & Facilities Endpoints
# ─────────────────────────────────────────────────────────────────────────────


@router.get("/rooms")
def list_rooms(
    class_id: str | None = None,
    db: Session = Depends(get_db),
):
    raw_rooms = _cache_get_json(db, _CACHE_KEY_ROOMS)
    if raw_rooms is None:
        rooms = db.query(Room).filter(Room.is_active).all()
        raw_rooms = [
            {
                "id": str(r.room_id),
                "name": r.name,
                "room_type": r.room_type,
                "class_id": str(r.class_id) if r.class_id else None,
                "capacity": r.capacity,
                "is_shared": r.is_shared,
            }
            for r in rooms
        ]
        _cache_set_json(db, _CACHE_KEY_ROOMS, raw_rooms)

    def sort_key(r: dict):
        is_current_class = 0 if (class_id and r["class_id"] == class_id) else 1
        type_priority = {
            "CLASSROOM": 1,
            "FUNCTIONAL": 2,
            "OUTDOOR": 3,
            "COMMON": 4,
        }.get(r["room_type"], 5)
        return (is_current_class, type_priority, r["name"])

    return sorted(raw_rooms, key=sort_key)


@router.post("/rooms", status_code=status.HTTP_201_CREATED)
def create_room(data: RoomCreate, db: Session = Depends(get_db)):
    first_school = db.query(School).first()
    if not first_school:
        raise HTTPException(status_code=400, detail="Chưa có trường học trong hệ thống.")

    room = Room(
        room_id=uuid.uuid4(),
        school_id=first_school.school_id,
        class_id=uuid.UUID(data.class_id) if data.class_id else None,
        name=data.name.strip(),
        room_type=data.room_type.strip(),
        capacity=data.capacity or 30,
        is_shared=data.is_shared,
        is_active=True,
    )
    db.add(room)
    db.commit()
    db.refresh(room)
    _cache_invalidate(db, _CACHE_KEY_ROOMS)
    return {"message": "Tạo phòng / địa điểm thành công", "id": str(room.room_id)}

