"""
app/core/access.py
==================
Quy tắc truy cập hồ sơ bé, dùng chung cho route sức khỏe và route lớp.
"""

import uuid

from fastapi import HTTPException
from sqlalchemy import or_, text
from sqlalchemy.engine import Row
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.child import Child, ParentChild
from app.models.user import Teacher, TeacherStatus, User


def role_of(user: User) -> str:
    return user.role.value if hasattr(user.role, "value") else str(user.role)


def teacher_id_owns_class(
    db: Session, teacher_id: uuid.UUID, class_id: uuid.UUID
) -> bool:
    """Kiểm tra teacher_id có phụ trách class_id qua bảng M2M `teacher_class` không."""
    try:
        row = db.execute(
            text(
                "SELECT 1 FROM teacher_class "
                "WHERE teacher_id = :tid AND class_id = :cid LIMIT 1"
            ),
            {"tid": teacher_id, "cid": class_id},
        ).fetchone()
        return isinstance(row, (tuple, Row))
    except SQLAlchemyError:
        return False


def teacher_owns_class(
    user: User,
    class_id: uuid.UUID,
    db: Session | None = None,
) -> bool:
    teacher = getattr(user, "teacher", None)
    if teacher and teacher.class_id == class_id:
        return True
    teacher_id = getattr(teacher, "teacher_id", None) or getattr(
        user, "teacher_id", None
    )
    if db is not None and teacher_id is not None:
        return teacher_id_owns_class(db, teacher_id, class_id)
    return False


def _is_valid_teacher(teacher: object, *, include_inactive: bool = False) -> bool:
    if teacher is None:
        return False
    if getattr(teacher, "teacher_id", None) is None:
        return False
    if not isinstance(getattr(teacher, "full_name", None), str):
        return False
    if not include_inactive and getattr(teacher, "status", None) == TeacherStatus.INACTIVE:
        return False
    return True


def _teacher_sort_key(teacher: Teacher) -> tuple[str, str]:
    return ((teacher.full_name or "").strip().lower(), str(teacher.teacher_id))


def get_class_teachers(
    db: Session,
    class_id: uuid.UUID,
    *,
    include_inactive: bool = False,
) -> list[Teacher]:
    """Lấy toàn bộ giáo viên phụ trách lớp (hợp Teacher.class_id và bảng M2M teacher_class)."""
    conditions = [Teacher.class_id == class_id]
    if not include_inactive:
        conditions.append(Teacher.status != TeacherStatus.INACTIVE)
    direct_teachers = db.query(Teacher).filter(*conditions).all() or []

    by_id: dict[uuid.UUID, Teacher] = {}
    for t in direct_teachers:
        if _is_valid_teacher(t, include_inactive=include_inactive):
            by_id[t.teacher_id] = t

    try:
        rows = db.execute(
            text("SELECT teacher_id FROM teacher_class WHERE class_id = :cid"),
            {"cid": class_id},
        ).fetchall()
        extra_ids = [
            row[0]
            for row in (rows or [])
            if isinstance(row, (tuple, Row)) and row[0] is not None and row[0] not in by_id
        ]
        if extra_ids:
            extra_conditions = [Teacher.teacher_id.in_(extra_ids)]
            if not include_inactive:
                extra_conditions.append(Teacher.status != TeacherStatus.INACTIVE)
            for t in db.query(Teacher).filter(*extra_conditions).all() or []:
                if _is_valid_teacher(t, include_inactive=include_inactive):
                    by_id[t.teacher_id] = t
    except Exception:
        pass

    return sorted(by_id.values(), key=_teacher_sort_key)


def get_teachers_by_class_map(
    db: Session,
    class_ids: list[uuid.UUID] | None = None,
    *,
    include_inactive: bool = False,
) -> dict[uuid.UUID, list[Teacher]]:
    """Batch load giáo viên theo từng lớp (hợp Teacher.class_id và teacher_class)."""
    if class_ids is not None and len(class_ids) == 0:
        return {}

    target_set = set(class_ids) if class_ids is not None else None

    conditions = [
        Teacher.class_id.in_(list(target_set))
        if target_set is not None
        else Teacher.class_id.isnot(None)
    ]
    if not include_inactive:
        conditions.append(Teacher.status != TeacherStatus.INACTIVE)

    teacher_by_id: dict[uuid.UUID, Teacher] = {}
    grouped: dict[uuid.UUID, dict[uuid.UUID, Teacher]] = {}

    for t in db.query(Teacher).filter(*conditions).all() or []:
        if not _is_valid_teacher(t, include_inactive=include_inactive):
            continue
        teacher_by_id[t.teacher_id] = t
        cid = getattr(t, "class_id", None)
        if cid is not None and (target_set is None or cid in target_set):
            grouped.setdefault(cid, {})[t.teacher_id] = t

    try:
        tc_rows = db.execute(
            text("SELECT teacher_id, class_id FROM teacher_class")
        ).fetchall()
        pairs: list[tuple[uuid.UUID, uuid.UUID]] = []
        missing_ids: list[uuid.UUID] = []
        for row in tc_rows or []:
            if not isinstance(row, (tuple, Row)) or len(row) < 2:
                continue
            tid, cid = row[0], row[1]
            if tid is None or cid is None:
                continue
            if target_set is not None and cid not in target_set:
                continue
            pairs.append((tid, cid))
            if tid not in teacher_by_id and tid not in missing_ids:
                missing_ids.append(tid)

        if missing_ids:
            extra_conditions = [Teacher.teacher_id.in_(missing_ids)]
            if not include_inactive:
                extra_conditions.append(Teacher.status != TeacherStatus.INACTIVE)
            for t in db.query(Teacher).filter(*extra_conditions).all() or []:
                if _is_valid_teacher(t, include_inactive=include_inactive):
                    teacher_by_id[t.teacher_id] = t

        for tid, cid in pairs:
            t = teacher_by_id.get(tid)
            if t is not None and _is_valid_teacher(t, include_inactive=include_inactive):
                grouped.setdefault(cid, {})[tid] = t
    except Exception:
        pass

    return {
        cid: sorted(t_map.values(), key=_teacher_sort_key)
        for cid, t_map in grouped.items()
    }


def format_class_teacher_names(teachers: list[Teacher]) -> tuple[list[str], str]:
    """Trả về (danh sách tên, chuỗi ghép ', ') cho các giáo viên của lớp."""
    names = [
        t.full_name.strip()
        for t in teachers
        if isinstance(getattr(t, "full_name", None), str) and t.full_name.strip()
    ]
    return names, ", ".join(names)


def parent_has_child_in_class(
    db: Session, user: User, class_id: uuid.UUID
) -> bool:
    """Kiểm tra phụ huynh có ít nhất một bé đang học trong lớp `class_id` không."""
    parent_id = getattr(user, "parent_id", None)
    if parent_id is None:
        return False
    linked_child_ids = (
        db.query(ParentChild.child_id)
        .filter(ParentChild.parent_id == parent_id)
        .subquery()
    )
    child = (
        db.query(Child.child_id)
        .filter(
            Child.class_id == class_id,
            or_(
                Child.parent_id == parent_id,
                Child.child_id.in_(linked_child_ids),
            ),
        )
        .first()
    )
    return child is not None


def resolve_child_for_actor(db: Session, child_id: uuid.UUID, user: User) -> Child:
    """Trả về bé nếu actor có quyền đọc hồ sơ, ngược lại 404/403."""
    child = db.query(Child).filter(Child.child_id == child_id).first()
    if child is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé")
    role = role_of(user)
    if role == "admin":
        return child
    if role == "parent":
        linked = {link.parent_id for link in child.parent_links}
        if user.parent_id and (
            child.parent_id == user.parent_id or user.parent_id in linked
        ):
            return child
    if (
        role == "teacher"
        and child.class_id
        and teacher_owns_class(user, child.class_id, db)
    ):
        return child
    raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập hồ sơ này")
