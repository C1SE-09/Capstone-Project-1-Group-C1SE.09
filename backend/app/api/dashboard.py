"""
app/api/dashboard.py
API endpoints tổng hợp dữ liệu cho các màn Tổng quan (Teacher + Parent),
Chi tiết lớp và Báo cáo lớp của Flutter client.

Các endpoint này trả JSON với key snake_case, khớp đúng contract mà
`HttpDashboardRepository` (frontend) parse bằng `*.fromJson`.

MVP Note:
    Auth bị bỏ qua — id (teacher_id / parent_id) được nhận trực tiếp từ path.
    TODO (sprint 2): Thay bằng Firebase JWT middleware.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.engine import Row
from sqlalchemy.orm import Session

from app.config import get_today
from app.core.access import (
    format_class_teacher_names,
    get_class_teachers,
    resolve_child_for_actor,
    role_of,
    teacher_owns_class,
)
from app.core.database import get_db
from app.core.security import require_any_role
from app.models.child import Child, ChildStatus, Parent
from app.models.report import DailyReport, DailyReportStatus, VoiceRecord
from app.models.user import Class_, Teacher, User

router = APIRouter(tags=["dashboard"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _class_info_dict(class_: Class_) -> dict[str, Any]:
    """Chuyển 1 Class_ → dict khớp entity ClassInfo (frontend)."""
    return {
        "class_id": str(class_.class_id),
        "school_id": str(class_.school_id),
        "name": class_.name,
        "grade_label": class_.grade_label,
        "room_number": class_.room_number,
        "capacity": class_.capacity,
        "is_active": class_.is_active,
    }


def _teacher_dict(teacher: Teacher) -> dict[str, Any]:
    """Chuyển 1 Teacher → dict khớp entity Teacher (frontend)."""
    return {
        "teacher_id": str(teacher.teacher_id),
        "school_id": str(teacher.school_id),
        "class_id": str(teacher.class_id) if teacher.class_id else None,
        "full_name": teacher.full_name,
        "email": teacher.email,
        "phone": teacher.phone,
        "avatar_url": teacher.avatar_url,
        "is_verified": teacher.is_verified,
    }


def _class_teacher_payload(teachers: list[Teacher]) -> list[dict[str, Any]]:
    """Payload danh sách giáo viên phụ trách lớp (đầy đủ thông tin liên hệ)."""
    return [
        {
            "teacher_id": str(t.teacher_id),
            "full_name": t.full_name,
            "phone": t.phone,
            "email": t.email,
            "avatar_url": t.avatar_url,
        }
        for t in teachers
    ]


def _child_dict(child: Child) -> dict[str, Any]:
    """Chuyển 1 Child → dict khớp entity Child (frontend)."""
    return {
        "child_id": str(child.child_id),
        "parent_id": str(child.parent_id) if child.parent_id else None,
        "class_id": str(child.class_id) if child.class_id else None,
        "full_name": child.full_name,
        "nickname": child.nickname,
        "date_of_birth": (
            child.date_of_birth.isoformat() if child.date_of_birth else None
        ),
        "gender": child.gender,
        "avatar_url": child.avatar_url,
        "medical_allergies": child.medical_allergies,
        "allergy_status": child.allergy_status or "unknown",
        "care_notes": child.care_notes,
        "health_updated_at": (
            child.health_updated_at.isoformat() if child.health_updated_at else None
        ),
        "health_updated_by_user_id": (
            str(child.health_updated_by_user_id)
            if child.health_updated_by_user_id
            else None
        ),
        "health_update_source": child.health_update_source,
        "health_version": child.health_version or 1,
    }


def _report_dict(report: DailyReport, for_role: str | None = None) -> dict[str, Any]:
    """Chuyển 1 DailyReport → dict khớp entity DailyReport (frontend)."""
    category_map: dict[str, str] = {}
    if report.activities:
        for e in report.activities:
            cat = e.category.value if hasattr(e.category, "value") else str(e.category)
            if e.description:
                category_map[cat.lower()] = e.description

    # Phản hồi của phụ huynh (phẳng, cũ → mới) — đính kèm luôn để client
    # không phải gọi thêm 1 request khi mở báo cáo.
    all_responses = getattr(report, "responses", []) or []
    responses_payload = [
        _response_dict(r) for r in sorted(
            all_responses,
            key=lambda r: (r.created_at or datetime.min.replace(tzinfo=UTC), r.response_id),
        )
    ]
    if for_role == "parent":
        unread_count = sum(1 for r in all_responses if r.author_role != "parent" and not r.is_read)
    elif for_role == "teacher":
        unread_count = sum(1 for r in all_responses if r.author_role == "parent" and not r.is_read)
    else:
        unread_count = sum(1 for r in all_responses if not r.is_read)

    return {
        "daily_report_id": str(report.daily_report_id),
        "teacher_id": str(report.teacher_id) if report.teacher_id else None,
        "child_id": str(report.child_id) if report.child_id else None,
        "voice_record_id": (
            str(report.voice_record_id) if report.voice_record_id else None
        ),
        "report_date": report.report_date.isoformat(),
        "summary_text": report.summary_text or category_map.get("other"),
        "status": report.status.value,
        "published_at": (
            report.sent_at.isoformat()
            if getattr(report, "sent_at", None)
            else (
                report.created_at.isoformat()
                if getattr(report, "created_at", None)
                else (report.published_at.isoformat() if report.published_at else None)
            )
        ),
        "sent_at": (
            report.sent_at.isoformat() if getattr(report, "sent_at", None) else None
        ),
        "created_at": (
            report.created_at.isoformat()
            if getattr(report, "created_at", None)
            else None
        ),
        "activities": [
            {
                "activity_entry_id": str(e.activity_entry_id),
                "category": e.category.value
                if hasattr(e.category, "value")
                else str(e.category),
                "title": e.title,
                "description": e.description,
                "entry_order": e.entry_order,
            }
            for e in sorted(report.activities, key=lambda x: x.entry_order)
        ]
        if report.activities
        else [],
        "eating": category_map.get("meal"),
        "sleeping": category_map.get("nap"),
        "health": category_map.get("health"),
        "activities_text": category_map.get("play") or category_map.get("learning"),
        "mood": category_map.get("behavior"),
        # --- Phản hồi của phụ huynh (phẳng) ---
        "responses": responses_payload,
        "response_count": len(responses_payload),
        "unread_response_count": unread_count,
    }


def _response_dict(response: Any) -> dict[str, Any]:
    """Chuyển 1 ReportResponse → dict cho client (dùng chung shape với schema)."""
    author = getattr(response, "author", None)
    author_name = "Người dùng đã xoá"
    author_avatar = None
    if author is not None:
        if author.teacher is not None and author.teacher.full_name:
            author_name = author.teacher.full_name
        elif author.parent is not None and author.parent.full_name:
            author_name = author.parent.full_name
        else:
            author_name = author.username
        if author.teacher is not None:
            author_avatar = author.teacher.avatar_url
        elif author.parent is not None:
            author_avatar = author.parent.avatar_url

    return {
        "response_id": str(response.response_id),
        "daily_report_id": str(response.daily_report_id),
        "child_id": str(response.child_id) if response.child_id else None,
        "author_user_id": (
            str(response.author_user_id) if response.author_user_id else None
        ),
        "author_role": response.author_role,
        "author_name": author_name,
        "author_avatar_url": author_avatar,
        "content": response.content,
        "has_image": bool(response.image_url),
        "is_read": response.is_read,
        "is_resolved": response.is_resolved,
        "resolved_at": (
            response.resolved_at.isoformat() if response.resolved_at else None
        ),
        "created_at": response.created_at.isoformat() if response.created_at else None,
        "updated_at": response.updated_at.isoformat() if response.updated_at else None,
    }


# ---------------------------------------------------------------------------
# Teacher
# ---------------------------------------------------------------------------


@router.get("/api/teacher/{teacher_id}", summary="Thông tin giáo viên")
def get_teacher(
    teacher_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("teacher", "admin")),
):
    """Trả về thông tin 1 giáo viên (cho màn Tổng quan)."""
    if role_of(current_user) == "teacher" and current_user.teacher_id != teacher_id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")
    teacher = db.query(Teacher).filter(Teacher.teacher_id == teacher_id).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="Teacher not found")
    return _teacher_dict(teacher)


@router.get(
    "/api/teacher/{teacher_id}/classes",
    summary="Danh sách lớp giáo viên phụ trách + summary báo cáo",
)
def get_teacher_classes(
    teacher_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("teacher", "admin")),
):
    """
    Trả về danh sách lớp của giáo viên kèm summary báo cáo hôm nay,
    khớp entity ClassReportOverview ở frontend.
    """
    if role_of(current_user) == "teacher" and current_user.teacher_id != teacher_id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")
    teacher = db.query(Teacher).filter(Teacher.teacher_id == teacher_id).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="Teacher not found")

    # Lớp phụ trách (teacher.class_id + bảng M2M teacher_class).
    class_ids: list[Any] = []
    if teacher.class_id is not None:
        class_ids.append(teacher.class_id)
    try:
        rows = db.execute(
            text("SELECT class_id FROM teacher_class WHERE teacher_id = :tid"),
            {"tid": teacher.teacher_id},
        ).fetchall()
        for row in rows or []:
            if isinstance(row, (tuple, Row)) and row[0] is not None and row[0] not in class_ids:
                class_ids.append(row[0])
    except Exception:
        pass

    result: list[dict[str, Any]] = []
    for cid in class_ids:
        class_ = db.query(Class_).filter(Class_.class_id == cid).first()
        if class_ is None:
            continue

        children = (
            db.query(Child)
            .filter(
                Child.class_id == cid,
                Child.status == ChildStatus.ENROLLED,
            )
            .all()
        )
        total = len(children)
        child_ids = [c.child_id for c in children]

        # Thống kê báo cáo hôm nay
        today = get_today()
        reports = (
            db.query(DailyReport)
            .filter(
                DailyReport.child_id.in_(child_ids),
                DailyReport.report_date == today,
            )
            .all()
        )
        by_child: dict[Any, DailyReport] = {
            r.child_id: r for r in reports if r.child_id is not None
        }

        completed = sum(
            1
            for c in child_ids
            if c in by_child
            and by_child[c].status
            in (
                DailyReportStatus.PUBLISHED,
                DailyReportStatus.SENT,
                DailyReportStatus.READ,
            )
        )
        draft = sum(
            1
            for c in child_ids
            if c in by_child and by_child[c].status == DailyReportStatus.DRAFT
        )
        missing = total - completed - draft

        cls_teachers = get_class_teachers(db, cid) or [teacher]
        teacher_names, joined_teachers = format_class_teacher_names(cls_teachers)

        result.append(
            {
                "class_info": _class_info_dict(class_),
                "teacher_name": joined_teachers or teacher.full_name,
                "teacher_names": teacher_names,
                "teachers": _class_teacher_payload(cls_teachers),
                "total_children": total,
                "completed_count": completed,
                "draft_count": draft,
                "missing_count": missing,
            }
        )

    return {"classes": result}


# ---------------------------------------------------------------------------
# Class dashboard & activities
# ---------------------------------------------------------------------------


@router.get(
    "/api/class/{class_id}/dashboard",
    summary="Tổng hợp báo cáo lớp trong 1 ngày",
)
def get_class_dashboard(
    class_id: uuid.UUID,
    date_param: date | None = Query(default=None, alias="date"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("teacher", "admin")),
):
    """
    Trả về summary của lớp khớp ClassDashboardSummary (frontend):
    tổng trẻ, completed/draft/missing, danh sách trẻ cần xử lý.
    """
    if role_of(current_user) == "teacher" and not teacher_owns_class(
        current_user, class_id, db
    ):
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")

    class_ = db.query(Class_).filter(Class_.class_id == class_id).first()
    if class_ is None:
        raise HTTPException(status_code=404, detail="Class not found")

    target_date = date_param or get_today()

    children = (
        db.query(Child)
        .filter(Child.class_id == class_id, Child.status == ChildStatus.ENROLLED)
        .order_by(Child.full_name)
        .all()
    )
    total = len(children)
    child_ids = [c.child_id for c in children]

    reports = (
        db.query(DailyReport)
        .filter(
            DailyReport.child_id.in_(child_ids),
            DailyReport.report_date == target_date,
        )
        .all()
    )
    by_child: dict[Any, DailyReport] = {
        r.child_id: r for r in reports if r.child_id is not None
    }

    completed = 0
    draft = 0

    pending: list[dict[str, Any]] = []
    for child in children:
        report = by_child.get(child.child_id)
        if report is None:
            # chưa có báo cáo → "Chưa có"
            pending.append(
                {"child": _child_dict(child), "status": None, "updated_at": None}
            )
        elif report.status in (
            DailyReportStatus.PUBLISHED,
            DailyReportStatus.SENT,
            DailyReportStatus.READ,
        ):
            completed += 1
            pending.append(
                {
                    "child": _child_dict(child),
                    "status": "read"
                    if report.status == DailyReportStatus.READ
                    else "published",
                    "updated_at": None,
                }
            )
        elif report.status == DailyReportStatus.DRAFT:
            draft += 1
            pending.append(
                {
                    "child": _child_dict(child),
                    "status": "draft",
                    "updated_at": None,
                }
            )

    missing = total - completed - draft

    # Danh sách giáo viên phụ trách lớp (đầy đủ cả 2 cô nếu có)
    cls_teachers = get_class_teachers(db, class_id)
    teacher_names, teacher_name = format_class_teacher_names(cls_teachers)

    return {
        "class_info": _class_info_dict(class_),
        "teacher_name": teacher_name,
        "teacher_names": teacher_names,
        "teachers": _class_teacher_payload(cls_teachers),
        "total_children": total,
        "completed_count": completed,
        "draft_count": draft,
        "missing_count": missing,
        "pending_children": pending,
    }


@router.get(
    "/api/class/{class_id}/activities",
    summary="Hoạt động gần đây của lớp (timeline)",
)
def get_class_activities(
    class_id: uuid.UUID,
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("teacher", "admin")),
):
    """
    Trả về timeline hoạt động gần đây, khớp ActivityItem (frontend).
    Nguồn: DailyReport (đã gửi/review) + VoiceRecord (đã ghi âm).
    """
    if role_of(current_user) == "teacher" and not teacher_owns_class(
        current_user, class_id, db
    ):
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")
    class_ = db.query(Class_).filter(Class_.class_id == class_id).first()
    if class_ is None:
        raise HTTPException(status_code=404, detail="Class not found")

    child_ids = [
        c.child_id
        for c in db.query(Child)
        .filter(Child.class_id == class_id, Child.status == ChildStatus.ENROLLED)
        .all()
    ]

    activities: list[dict[str, Any]] = []

    # 1) Báo cáo đã PUBLISHED / SENT / READ
    published = (
        db.query(DailyReport)
        .filter(
            DailyReport.child_id.in_(child_ids),
            DailyReport.status.in_(
                [
                    DailyReportStatus.PUBLISHED,
                    DailyReportStatus.SENT,
                    DailyReportStatus.READ,
                ]
            ),
        )
        .order_by(DailyReport.created_at.desc())
        .limit(limit)
        .all()
    )
    for r in published:
        child_name = r.child.full_name if r.child else "trẻ"
        activities.append(
            {
                "type": "reportSent",
                "message": f"Báo cáo của {child_name} đã được gửi",
                "occurred_at": (
                    r.created_at.isoformat()
                    if r.created_at
                    else r.report_date.isoformat()
                ),
            }
        )

    # 2) Báo cáo DRAFT (đang chờ xem lại)
    drafts = (
        db.query(DailyReport)
        .filter(
            DailyReport.child_id.in_(child_ids),
            DailyReport.status == DailyReportStatus.DRAFT,
        )
        .order_by(DailyReport.created_at.desc())
        .limit(limit)
        .all()
    )
    for r in drafts:
        child_name = r.child.full_name if r.child else "trẻ"
        activities.append(
            {
                "type": "reportReviewing",
                "message": f"Báo cáo của {child_name} đang chờ xem lại",
                "occurred_at": (
                    r.created_at.isoformat()
                    if r.created_at
                    else r.report_date.isoformat()
                ),
            }
        )

    # 3) Ghi âm gần đây
    records = (
        db.query(VoiceRecord)
        .filter(VoiceRecord.child_id.in_(child_ids))
        .order_by(VoiceRecord.created_at.desc())
        .limit(limit)
        .all()
    )
    for v in records:
        child_name = v.child.full_name if v.child else "trẻ"
        activities.append(
            {
                "type": "audioRecorded",
                "message": f"Đã ghi âm cho {child_name}",
                "occurred_at": (v.created_at.isoformat() if v.created_at else None),
            }
        )

    # Sắp xếp theo thời gian giảm dần, giới hạn `limit`
    def _sort_key(a: dict[str, Any]) -> str:
        return a.get("occurred_at") or ""

    activities.sort(key=_sort_key, reverse=True)
    return {"activities": activities[:limit]}


# ---------------------------------------------------------------------------
# Parent
# ---------------------------------------------------------------------------


@router.get("/api/parent/{parent_id}", summary="Thông tin phụ huynh")
def get_parent(
    parent_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
):
    """Trả về thông tin 1 phụ huynh, khớp entity Parent (frontend)."""
    parent = db.query(Parent).filter(Parent.parent_id == parent_id).first()
    if not parent:
        raise HTTPException(status_code=404, detail="Parent not found")
    if role_of(current_user) == "parent" and current_user.parent_id != parent_id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")
    return {
        "parent_id": str(parent.parent_id),
        "full_name": parent.full_name,
        "phone": parent.phone,
        "email": parent.email,
        "avatar_url": parent.avatar_url,
        "relationship": parent.relationship_,
        "is_verified": parent.is_verified,
        "created_at": parent.created_at.isoformat() if parent.created_at else None,
    }


def _build_child_overview(db: Session, child: Child) -> dict:
    class_name = ""
    teacher_name = ""
    teacher_names: list[str] = []
    teachers_payload: list[dict[str, Any]] = []
    teacher_id = None
    teacher_phone = None
    room_number = None
    if child.class_id:
        class_ = db.query(Class_).filter(Class_.class_id == child.class_id).first()
        if class_:
            class_name = class_.name
            room_number = class_.room_number
            cls_teachers = get_class_teachers(db, class_.class_id)
            if cls_teachers:
                teacher_names, teacher_name = format_class_teacher_names(cls_teachers)
                teachers_payload = _class_teacher_payload(cls_teachers)
                teacher_id = str(cls_teachers[0].teacher_id)
                teacher_phone = next((t.phone for t in cls_teachers if t.phone), None)

    return {
        "child": _child_dict(child),
        "class_name": class_name,
        "teacher_name": teacher_name,
        "teacher_names": teacher_names,
        "teachers": teachers_payload,
        "teacher_id": teacher_id,
        "teacher_phone": teacher_phone,
        "room_number": room_number,
    }


@router.get(
    "/api/parent/{parent_id}/child",
    summary="Con mặc định hoặc bé được chọn + lớp + giáo viên",
)
def get_parent_primary_child(
    parent_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
    child_id: uuid.UUID | None = None,
):
    """
    Không có child_id thì giữ cách chọn bé mặc định; có child_id thì chỉ trả
    bé liên kết với phụ huynh qua N-N hoặc khóa ngoại trực tiếp.
    Đồng thời trả về danh sách toàn bộ các bé thuộc quyền phụ huynh trong 'children'.
    """
    parent = db.query(Parent).filter(Parent.parent_id == parent_id).first()
    if not parent:
        raise HTTPException(status_code=404, detail="Parent not found")
    if role_of(current_user) == "parent" and current_user.parent_id != parent_id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")

    children: list[Child] = []
    if hasattr(parent, "children") and parent.children:
        children = [
            c for c in parent.children if getattr(c, "status", None) == ChildStatus.ENROLLED
        ]
    direct_children = (
        db.query(Child)
        .filter(
            Child.parent_id == parent_id,
            Child.status == ChildStatus.ENROLLED,
        )
        .order_by(Child.full_name)
        .all()
    )
    children.extend(child for child in direct_children if child not in children)

    all_enrolled_children = list(children)

    if child_id is not None:
        children = [child for child in children if child.child_id == child_id]

    if not children:
        raise HTTPException(status_code=404, detail="Child not found")

    child = children[0]
    overview = _build_child_overview(db, child)

    # Cache thông tin lớp và giáo viên để tránh N+1 query và không làm cạn mock trong test
    class_cache = {}
    if child.class_id:
        class_cache[child.class_id] = {
            "class_name": overview["class_name"],
            "teacher_name": overview["teacher_name"],
            "teacher_names": list(overview["teacher_names"]),
            "teachers": list(overview["teachers"]),
            "teacher_id": overview["teacher_id"],
            "teacher_phone": overview["teacher_phone"],
            "room_number": overview["room_number"],
        }

    children_list = []
    for c in all_enrolled_children:
        if c.child_id == child.child_id:
            children_list.append(dict(overview))
        else:
            if c.class_id and c.class_id in class_cache:
                cached = class_cache[c.class_id]
                children_list.append({
                    "child": _child_dict(c),
                    "class_name": cached["class_name"],
                    "teacher_name": cached["teacher_name"],
                    "teacher_names": list(cached["teacher_names"]),
                    "teachers": list(cached["teachers"]),
                    "teacher_id": cached["teacher_id"],
                    "teacher_phone": cached["teacher_phone"],
                    "room_number": cached["room_number"],
                })
            else:
                c_overview = _build_child_overview(db, c)
                if c.class_id:
                    class_cache[c.class_id] = {
                        "class_name": c_overview["class_name"],
                        "teacher_name": c_overview["teacher_name"],
                        "teacher_names": list(c_overview["teacher_names"]),
                        "teachers": list(c_overview["teachers"]),
                        "teacher_id": c_overview["teacher_id"],
                        "teacher_phone": c_overview["teacher_phone"],
                        "room_number": c_overview["room_number"],
                    }
                children_list.append(c_overview)

    overview["children"] = children_list
    return overview


@router.get(
    "/api/parent/{parent_id}/children",
    summary="Danh sách tất cả các bé của phụ huynh",
)
def get_parent_all_children(
    parent_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
):
    """Trả về danh sách toàn bộ các bé của phụ huynh kèm lớp và giáo viên."""
    parent = db.query(Parent).filter(Parent.parent_id == parent_id).first()
    if not parent:
        raise HTTPException(status_code=404, detail="Parent not found")
    if role_of(current_user) == "parent" and current_user.parent_id != parent_id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")

    children: list[Child] = []
    if hasattr(parent, "children") and parent.children:
        children = [
            c for c in parent.children if getattr(c, "status", None) == ChildStatus.ENROLLED
        ]
    direct_children = (
        db.query(Child)
        .filter(
            Child.parent_id == parent_id,
            Child.status == ChildStatus.ENROLLED,
        )
        .order_by(Child.full_name)
        .all()
    )
    children.extend(child for child in direct_children if child not in children)

    return [_build_child_overview(db, c) for c in children]


# ---------------------------------------------------------------------------
# Child reports
# ---------------------------------------------------------------------------


@router.get(
    "/api/child/{child_id}/reports",
    summary="Báo cáo của trẻ: hôm nay + gần đây",
)
def get_child_reports(
    child_id: uuid.UUID,
    date_param: date | None = Query(default=None, alias="date"),
    limit: int = Query(default=7, ge=1, le=50),
    include_draft: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "teacher", "admin")),
):
    """
    Trả về báo cáo hôm nay (riêng) + danh sách gần đây (mới nhất trước),
    khớp nhu cầu của ParentHomeController và Teacher History.
    """
    resolve_child_for_actor(db, child_id, current_user)
    if role_of(current_user) == "parent":
        include_draft = False

    target_date = date_param or get_today()

    today_query = db.query(DailyReport).filter(
        DailyReport.child_id == child_id,
        DailyReport.report_date == target_date,
    )
    if not include_draft:
        today_query = today_query.filter(
            DailyReport.status.in_(
                [
                    DailyReportStatus.PUBLISHED,
                    DailyReportStatus.SENT,
                    DailyReportStatus.READ,
                ]
            )
        )
    today_report = today_query.order_by(DailyReport.created_at.desc()).first()

    statuses = [
        DailyReportStatus.PUBLISHED,
        DailyReportStatus.SENT,
        DailyReportStatus.READ,
    ]
    if include_draft:
        statuses.append(DailyReportStatus.DRAFT)

    recent = (
        db.query(DailyReport)
        .filter(
            DailyReport.child_id == child_id,
            DailyReport.status.in_(statuses),
        )
        .order_by(DailyReport.report_date.desc(), DailyReport.created_at.desc())
        .limit(limit)
        .all()
    )

    return {
        "today_report": _report_dict(today_report, for_role="parent") if today_report else None,
        "recent_reports": [_report_dict(r, for_role="parent") for r in recent],
    }


@router.get(
    "/api/parent/reports/{report_id}",
    summary="Mở đúng báo cáo đã gửi từ thông báo phụ huynh",
)
def get_parent_report(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
):
    """Đọc báo cáo đã gửi của gia đình hiện tại, không tự đánh dấu đã đọc."""
    report = db.query(DailyReport).filter(DailyReport.daily_report_id == report_id).first()
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    resolve_child_for_actor(db, report.child_id, current_user)
    if report.status not in (
        DailyReportStatus.PUBLISHED, DailyReportStatus.SENT, DailyReportStatus.READ,
    ):
        raise HTTPException(status_code=404, detail="Report not found")
    return _report_dict(report, for_role="parent")


@router.post(
    "/api/reports/{report_id}/read",
    summary="Đánh dấu báo cáo đã đọc",
)
def mark_report_as_read(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
):
    """
    Đánh dấu một báo cáo ngày đã được phụ huynh mở đọc:
    - Chuyển status -> READ (nếu status đang là SENT hoặc PUBLISHED hoặc READ).
    - Cập nhật read_at -> thời gian hiện tại (nếu chưa có).
    """
    report = (
        db.query(DailyReport).filter(DailyReport.daily_report_id == report_id).first()
    )
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    resolve_child_for_actor(db, report.child_id, current_user)

    if report.status in (
        DailyReportStatus.SENT,
        DailyReportStatus.PUBLISHED,
        DailyReportStatus.READ,
    ):
        report.status = DailyReportStatus.READ
        if not report.read_at:
            report.read_at = get_today()
        db.commit()
        db.refresh(report)

    return _report_dict(report, for_role="parent")


@router.post(
    "/api/parent/reports/{report_id}/read",
    summary="Đánh dấu báo cáo đã đọc (alias)",
)
def mark_parent_report_as_read(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
):
    return mark_report_as_read(report_id=report_id, db=db, current_user=current_user)
"""
app/api/dashboard.py
API endpoints tổng hợp dữ liệu cho các màn Tổng quan (Teacher + Parent),
Chi tiết lớp và Báo cáo lớp của Flutter client.

Các endpoint này trả JSON với key snake_case, khớp đúng contract mà
`HttpDashboardRepository` (frontend) parse bằng `*.fromJson`.

MVP Note:
    Auth bị bỏ qua — id (teacher_id / parent_id) được nhận trực tiếp từ path.
    TODO (sprint 2): Thay bằng Firebase JWT middleware.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, selectinload

from app.config import get_today
from app.core.access import resolve_child_for_actor, role_of, teacher_owns_class
from app.core.database import get_db
from app.core.security import require_any_role
from app.models.child import Child, ChildStatus, Parent
from app.models.report import DailyReport, DailyReportStatus, VoiceRecord
from app.models.report_response import ReportResponse
from app.models.user import Class_, Teacher, User

router = APIRouter(tags=["dashboard"])


def _report_eager_options() -> tuple[Any, ...]:
    """Eager-load activities và responses/author để tránh N+1 query khi serialize báo cáo."""
    return (
        selectinload(DailyReport.activities),
        selectinload(DailyReport.responses)
        .joinedload(ReportResponse.author)
        .joinedload(User.teacher),
        selectinload(DailyReport.responses)
        .joinedload(ReportResponse.author)
        .joinedload(User.parent),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _class_info_dict(class_: Class_) -> dict[str, Any]:
    """Chuyển 1 Class_ → dict khớp entity ClassInfo (frontend)."""
    return {
        "class_id": str(class_.class_id),
        "school_id": str(class_.school_id),
        "name": class_.name,
        "grade_label": class_.grade_label,
        "room_number": class_.room_number,
        "capacity": class_.capacity,
        "is_active": class_.is_active,
    }


def _teacher_dict(teacher: Teacher) -> dict[str, Any]:
    """Chuyển 1 Teacher → dict khớp entity Teacher (frontend)."""
    return {
        "teacher_id": str(teacher.teacher_id),
        "school_id": str(teacher.school_id),
        "class_id": str(teacher.class_id) if teacher.class_id else None,
        "full_name": teacher.full_name,
        "email": teacher.email,
        "phone": teacher.phone,
        "avatar_url": teacher.avatar_url,
        "is_verified": teacher.is_verified,
    }


def _child_dict(child: Child) -> dict[str, Any]:
    """Chuyển 1 Child → dict khớp entity Child (frontend)."""
    return {
        "child_id": str(child.child_id),
        "parent_id": str(child.parent_id) if child.parent_id else None,
        "class_id": str(child.class_id) if child.class_id else None,
        "full_name": child.full_name,
        "nickname": child.nickname,
        "date_of_birth": (
            child.date_of_birth.isoformat() if child.date_of_birth else None
        ),
        "gender": child.gender,
        "avatar_url": child.avatar_url,
        "medical_allergies": child.medical_allergies,
        "allergy_status": child.allergy_status or "unknown",
        "care_notes": child.care_notes,
        "health_updated_at": (
            child.health_updated_at.isoformat() if child.health_updated_at else None
        ),
        "health_updated_by_user_id": (
            str(child.health_updated_by_user_id)
            if child.health_updated_by_user_id
            else None
        ),
        "health_update_source": child.health_update_source,
        "health_version": child.health_version or 1,
    }


def _report_dict(report: DailyReport, for_role: str | None = None) -> dict[str, Any]:
    """Chuyển 1 DailyReport → dict khớp entity DailyReport (frontend)."""
    category_map: dict[str, str] = {}
    if report.activities:
        for e in report.activities:
            cat = e.category.value if hasattr(e.category, "value") else str(e.category)
            if e.description:
                category_map[cat.lower()] = e.description

    # Phản hồi của phụ huynh (phẳng, cũ → mới) — đính kèm luôn để client
    # không phải gọi thêm 1 request khi mở báo cáo.
    all_responses = getattr(report, "responses", []) or []
    responses_payload = [
        _response_dict(r) for r in sorted(
            all_responses,
            key=lambda r: (r.created_at or datetime.min.replace(tzinfo=UTC), r.response_id),
        )
    ]
    if for_role == "parent":
        unread_count = sum(1 for r in all_responses if r.author_role != "parent" and not r.is_read)
    elif for_role == "teacher":
        unread_count = sum(1 for r in all_responses if r.author_role == "parent" and not r.is_read)
    else:
        unread_count = sum(1 for r in all_responses if not r.is_read)

    return {
        "daily_report_id": str(report.daily_report_id),
        "teacher_id": str(report.teacher_id) if report.teacher_id else None,
        "child_id": str(report.child_id) if report.child_id else None,
        "voice_record_id": (
            str(report.voice_record_id) if report.voice_record_id else None
        ),
        "report_date": report.report_date.isoformat(),
        "summary_text": report.summary_text or category_map.get("other"),
        "status": report.status.value,
        "published_at": (
            report.sent_at.isoformat()
            if getattr(report, "sent_at", None)
            else (
                report.created_at.isoformat()
                if getattr(report, "created_at", None)
                else (report.published_at.isoformat() if report.published_at else None)
            )
        ),
        "sent_at": (
            report.sent_at.isoformat() if getattr(report, "sent_at", None) else None
        ),
        "created_at": (
            report.created_at.isoformat()
            if getattr(report, "created_at", None)
            else None
        ),
        "activities": [
            {
                "activity_entry_id": str(e.activity_entry_id),
                "category": e.category.value
                if hasattr(e.category, "value")
                else str(e.category),
                "title": e.title,
                "description": e.description,
                "entry_order": e.entry_order,
            }
            for e in sorted(report.activities, key=lambda x: x.entry_order)
        ]
        if report.activities
        else [],
        "eating": category_map.get("meal"),
        "sleeping": category_map.get("nap"),
        "health": category_map.get("health"),
        "activities_text": category_map.get("play") or category_map.get("learning"),
        "mood": category_map.get("behavior"),
        # --- Phản hồi của phụ huynh (phẳng) ---
        "responses": responses_payload,
        "response_count": len(responses_payload),
        "unread_response_count": unread_count,
    }


def _response_dict(response: Any) -> dict[str, Any]:
    """Chuyển 1 ReportResponse → dict cho client (dùng chung shape với schema)."""
    author = getattr(response, "author", None)
    author_name = "Người dùng đã xoá"
    author_avatar = None
    if author is not None:
        if author.teacher is not None and author.teacher.full_name:
            author_name = author.teacher.full_name
        elif author.parent is not None and author.parent.full_name:
            author_name = author.parent.full_name
        else:
            author_name = author.username
        if author.teacher is not None:
            author_avatar = author.teacher.avatar_url
        elif author.parent is not None:
            author_avatar = author.parent.avatar_url

    return {
        "response_id": str(response.response_id),
        "daily_report_id": str(response.daily_report_id),
        "child_id": str(response.child_id) if response.child_id else None,
        "author_user_id": (
            str(response.author_user_id) if response.author_user_id else None
        ),
        "author_role": response.author_role,
        "author_name": author_name,
        "author_avatar_url": author_avatar,
        "content": response.content,
        "has_image": bool(response.image_url),
        "is_read": response.is_read,
        "is_resolved": response.is_resolved,
        "resolved_at": (
            response.resolved_at.isoformat() if response.resolved_at else None
        ),
        "created_at": response.created_at.isoformat() if response.created_at else None,
        "updated_at": response.updated_at.isoformat() if response.updated_at else None,
    }


# ---------------------------------------------------------------------------
# Teacher
# ---------------------------------------------------------------------------


@router.get("/api/teacher/{teacher_id}", summary="Thông tin giáo viên")
def get_teacher(
    teacher_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("teacher", "admin")),
):
    """Trả về thông tin 1 giáo viên (cho màn Tổng quan)."""
    if role_of(current_user) == "teacher" and current_user.teacher_id != teacher_id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")
    teacher = db.query(Teacher).filter(Teacher.teacher_id == teacher_id).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="Teacher not found")
    return _teacher_dict(teacher)


@router.get(
    "/api/teacher/{teacher_id}/classes",
    summary="Danh sách lớp giáo viên phụ trách + summary báo cáo",
)
def get_teacher_classes(
    teacher_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("teacher", "admin")),
):
    """
    Trả về danh sách lớp của giáo viên kèm summary báo cáo hôm nay,
    khớp entity ClassReportOverview ở frontend.
    """
    if role_of(current_user) == "teacher" and current_user.teacher_id != teacher_id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")
    teacher = db.query(Teacher).filter(Teacher.teacher_id == teacher_id).first()
    if not teacher:
        raise HTTPException(status_code=404, detail="Teacher not found")

    # Lớp chủ nhiệm (class_id) — MVP 1 giáo viên 1 lớp.
    # Nếu class_id NULL thì trả rỗng.
    class_ids: list[Any] = []
    if teacher.class_id is not None:
        class_ids.append(teacher.class_id)

    result: list[dict[str, Any]] = []
    for cid in class_ids:
        class_ = db.query(Class_).filter(Class_.class_id == cid).first()
        if class_ is None:
            continue

        children = (
            db.query(Child)
            .filter(
                Child.class_id == cid,
                Child.status == ChildStatus.ENROLLED,
            )
            .all()
        )
        total = len(children)
        child_ids = [c.child_id for c in children]

        # Thống kê báo cáo hôm nay
        today = get_today()
        reports = (
            db.query(DailyReport)
            .filter(
                DailyReport.child_id.in_(child_ids),
                DailyReport.report_date == today,
            )
            .all()
            if child_ids
            else []
        )
        by_child: dict[Any, DailyReport] = {
            r.child_id: r for r in reports if r.child_id is not None
        }

        completed = sum(
            1
            for c in child_ids
            if c in by_child
            and by_child[c].status
            in (
                DailyReportStatus.PUBLISHED,
                DailyReportStatus.SENT,
                DailyReportStatus.READ,
            )
        )
        draft = sum(
            1
            for c in child_ids
            if c in by_child and by_child[c].status == DailyReportStatus.DRAFT
        )
        missing = total - completed - draft

        result.append(
            {
                "class_info": _class_info_dict(class_),
                "teacher_name": teacher.full_name,
                "total_children": total,
                "completed_count": completed,
                "draft_count": draft,
                "missing_count": missing,
            }
        )

    return {"classes": result}


# ---------------------------------------------------------------------------
# Class dashboard & activities
# ---------------------------------------------------------------------------


@router.get(
    "/api/class/{class_id}/dashboard",
    summary="Tổng hợp báo cáo lớp trong 1 ngày",
)
def get_class_dashboard(
    class_id: uuid.UUID,
    date_param: date | None = Query(default=None, alias="date"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("teacher", "admin")),
):
    """
    Trả về summary của lớp khớp ClassDashboardSummary (frontend):
    tổng trẻ, completed/draft/missing, danh sách trẻ cần xử lý.
    """
    if role_of(current_user) == "teacher" and not teacher_owns_class(
        current_user, class_id, db
    ):
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")

    class_ = db.query(Class_).filter(Class_.class_id == class_id).first()
    if class_ is None:
        raise HTTPException(status_code=404, detail="Class not found")

    target_date = date_param or get_today()

    children = (
        db.query(Child)
        .filter(Child.class_id == class_id, Child.status == ChildStatus.ENROLLED)
        .order_by(Child.full_name)
        .all()
    )
    total = len(children)
    child_ids = [c.child_id for c in children]

    reports = (
        db.query(DailyReport)
        .filter(
            DailyReport.child_id.in_(child_ids),
            DailyReport.report_date == target_date,
        )
        .all()
        if child_ids
        else []
    )
    by_child: dict[Any, DailyReport] = {
        r.child_id: r for r in reports if r.child_id is not None
    }

    completed = 0
    draft = 0

    pending: list[dict[str, Any]] = []
    for child in children:
        report = by_child.get(child.child_id)
        if report is None:
            # chưa có báo cáo → "Chưa có"
            pending.append(
                {"child": _child_dict(child), "status": None, "updated_at": None}
            )
        elif report.status in (
            DailyReportStatus.PUBLISHED,
            DailyReportStatus.SENT,
            DailyReportStatus.READ,
        ):
            completed += 1
            pending.append(
                {
                    "child": _child_dict(child),
                    "status": "read"
                    if report.status == DailyReportStatus.READ
                    else "published",
                    "updated_at": None,
                }
            )
        elif report.status == DailyReportStatus.DRAFT:
            draft += 1
            pending.append(
                {
                    "child": _child_dict(child),
                    "status": "draft",
                    "updated_at": None,
                }
            )

    missing = total - completed - draft

    # Tên giáo viên chủ nhiệm (nếu có)
    teacher = db.query(Teacher).filter(Teacher.class_id == class_id).first()
    teacher_name = teacher.full_name if teacher else ""

    return {
        "class_info": _class_info_dict(class_),
        "teacher_name": teacher_name,
        "total_children": total,
        "completed_count": completed,
        "draft_count": draft,
        "missing_count": missing,
        "pending_children": pending,
    }


@router.get(
    "/api/class/{class_id}/activities",
    summary="Hoạt động gần đây của lớp (timeline)",
)
def get_class_activities(
    class_id: uuid.UUID,
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("teacher", "admin")),
):
    """
    Trả về timeline hoạt động gần đây, khớp ActivityItem (frontend).
    Nguồn: DailyReport (đã gửi/review) + VoiceRecord (đã ghi âm).
    """
    if role_of(current_user) == "teacher" and not teacher_owns_class(
        current_user, class_id, db
    ):
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")
    class_ = db.query(Class_).filter(Class_.class_id == class_id).first()
    if class_ is None:
        raise HTTPException(status_code=404, detail="Class not found")

    enrolled_children = (
        db.query(Child)
        .filter(Child.class_id == class_id, Child.status == ChildStatus.ENROLLED)
        .all()
    )
    child_name_map = {c.child_id: c.full_name for c in enrolled_children}
    child_ids = list(child_name_map.keys())
    if not child_ids:
        return {"activities": []}

    activities: list[dict[str, Any]] = []

    # 1) Báo cáo đã PUBLISHED / SENT / READ
    published = (
        db.query(DailyReport)
        .filter(
            DailyReport.child_id.in_(child_ids),
            DailyReport.status.in_(
                [
                    DailyReportStatus.PUBLISHED,
                    DailyReportStatus.SENT,
                    DailyReportStatus.READ,
                ]
            ),
        )
        .order_by(DailyReport.created_at.desc())
        .limit(limit)
        .all()
    )
    for r in published:
        child_name = child_name_map.get(r.child_id) or (
            r.child.full_name if r.child else "trẻ"
        )
        activities.append(
            {
                "type": "reportSent",
                "message": f"Báo cáo của {child_name} đã được gửi",
                "occurred_at": (
                    r.created_at.isoformat()
                    if r.created_at
                    else r.report_date.isoformat()
                ),
            }
        )

    # 2) Báo cáo DRAFT (đang chờ xem lại)
    drafts = (
        db.query(DailyReport)
        .filter(
            DailyReport.child_id.in_(child_ids),
            DailyReport.status == DailyReportStatus.DRAFT,
        )
        .order_by(DailyReport.created_at.desc())
        .limit(limit)
        .all()
    )
    for r in drafts:
        child_name = child_name_map.get(r.child_id) or (
            r.child.full_name if r.child else "trẻ"
        )
        activities.append(
            {
                "type": "reportReviewing",
                "message": f"Báo cáo của {child_name} đang chờ xem lại",
                "occurred_at": (
                    r.created_at.isoformat()
                    if r.created_at
                    else r.report_date.isoformat()
                ),
            }
        )

    # 3) Ghi âm gần đây
    records = (
        db.query(VoiceRecord)
        .filter(VoiceRecord.child_id.in_(child_ids))
        .order_by(VoiceRecord.created_at.desc())
        .limit(limit)
        .all()
    )
    for v in records:
        child_name = child_name_map.get(v.child_id) or (
            v.child.full_name if v.child else "trẻ"
        )
        activities.append(
            {
                "type": "audioRecorded",
                "message": f"Đã ghi âm cho {child_name}",
                "occurred_at": (v.created_at.isoformat() if v.created_at else None),
            }
        )

    # Sắp xếp theo thời gian giảm dần, giới hạn `limit`
    def _sort_key(a: dict[str, Any]) -> str:
        return a.get("occurred_at") or ""

    activities.sort(key=_sort_key, reverse=True)
    return {"activities": activities[:limit]}


# ---------------------------------------------------------------------------
# Parent
# ---------------------------------------------------------------------------


@router.get("/api/parent/{parent_id}", summary="Thông tin phụ huynh")
def get_parent(
    parent_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
):
    """Trả về thông tin 1 phụ huynh, khớp entity Parent (frontend)."""
    parent = db.query(Parent).filter(Parent.parent_id == parent_id).first()
    if not parent:
        raise HTTPException(status_code=404, detail="Parent not found")
    if role_of(current_user) == "parent" and current_user.parent_id != parent_id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")
    return {
        "parent_id": str(parent.parent_id),
        "full_name": parent.full_name,
        "phone": parent.phone,
        "email": parent.email,
        "avatar_url": parent.avatar_url,
        "relationship": parent.relationship_,
        "is_verified": parent.is_verified,
        "created_at": parent.created_at.isoformat() if parent.created_at else None,
    }


def _build_child_overview(db: Session, child: Child) -> dict:
    class_name = ""
    teacher_name = ""
    teacher_id = None
    teacher_phone = None
    room_number = None
    if child.class_id:
        class_ = db.query(Class_).filter(Class_.class_id == child.class_id).first()
        if class_:
            class_name = class_.name
            room_number = class_.room_number
            teacher = (
                db.query(Teacher).filter(Teacher.class_id == class_.class_id).first()
            )
            if teacher:
                teacher_name = teacher.full_name
                teacher_id = str(teacher.teacher_id)
                teacher_phone = teacher.phone

    return {
        "child": _child_dict(child),
        "class_name": class_name,
        "teacher_name": teacher_name,
        "teacher_id": teacher_id,
        "teacher_phone": teacher_phone,
        "room_number": room_number,
    }


@router.get(
    "/api/parent/{parent_id}/child",
    summary="Con mặc định hoặc bé được chọn + lớp + giáo viên",
)
def get_parent_primary_child(
    parent_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
    child_id: uuid.UUID | None = None,
):
    """
    Không có child_id thì giữ cách chọn bé mặc định; có child_id thì chỉ trả
    bé liên kết với phụ huynh qua N-N hoặc khóa ngoại trực tiếp.
    Đồng thời trả về danh sách toàn bộ các bé thuộc quyền phụ huynh trong 'children'.
    """
    parent = db.query(Parent).filter(Parent.parent_id == parent_id).first()
    if not parent:
        raise HTTPException(status_code=404, detail="Parent not found")
    if role_of(current_user) == "parent" and current_user.parent_id != parent_id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")

    children: list[Child] = []
    if hasattr(parent, "children") and parent.children:
        children = [
            c for c in parent.children if getattr(c, "status", None) == ChildStatus.ENROLLED
        ]
    direct_children = (
        db.query(Child)
        .filter(
            Child.parent_id == parent_id,
            Child.status == ChildStatus.ENROLLED,
        )
        .order_by(Child.full_name)
        .all()
    )
    children.extend(child for child in direct_children if child not in children)

    all_enrolled_children = list(children)

    if child_id is not None:
        children = [child for child in children if child.child_id == child_id]

    if not children:
        raise HTTPException(status_code=404, detail="Child not found")

    child = children[0]
    overview = _build_child_overview(db, child)

    # Cache thông tin lớp và giáo viên để tránh N+1 query và không làm cạn mock trong test
    class_cache = {}
    if child.class_id:
        class_cache[child.class_id] = {
            "class_name": overview["class_name"],
            "teacher_name": overview["teacher_name"],
            "teacher_id": overview["teacher_id"],
            "teacher_phone": overview["teacher_phone"],
            "room_number": overview["room_number"],
        }

    children_list = []
    for c in all_enrolled_children:
        if c.child_id == child.child_id:
            children_list.append(dict(overview))
        else:
            if c.class_id and c.class_id in class_cache:
                cached = class_cache[c.class_id]
                children_list.append({
                    "child": _child_dict(c),
                    "class_name": cached["class_name"],
                    "teacher_name": cached["teacher_name"],
                    "teacher_id": cached["teacher_id"],
                    "teacher_phone": cached["teacher_phone"],
                    "room_number": cached["room_number"],
                })
            else:
                c_overview = _build_child_overview(db, c)
                if c.class_id:
                    class_cache[c.class_id] = {
                        "class_name": c_overview["class_name"],
                        "teacher_name": c_overview["teacher_name"],
                        "teacher_id": c_overview["teacher_id"],
                        "teacher_phone": c_overview["teacher_phone"],
                        "room_number": c_overview["room_number"],
                    }
                children_list.append(c_overview)

    overview["children"] = children_list
    return overview


@router.get(
    "/api/parent/{parent_id}/children",
    summary="Danh sách tất cả các bé của phụ huynh",
)
def get_parent_all_children(
    parent_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
):
    """Trả về danh sách toàn bộ các bé của phụ huynh kèm lớp và giáo viên."""
    parent = db.query(Parent).filter(Parent.parent_id == parent_id).first()
    if not parent:
        raise HTTPException(status_code=404, detail="Parent not found")
    if role_of(current_user) == "parent" and current_user.parent_id != parent_id:
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")

    children: list[Child] = []
    if hasattr(parent, "children") and parent.children:
        children = [
            c for c in parent.children if getattr(c, "status", None) == ChildStatus.ENROLLED
        ]
    direct_children = (
        db.query(Child)
        .filter(
            Child.parent_id == parent_id,
            Child.status == ChildStatus.ENROLLED,
        )
        .order_by(Child.full_name)
        .all()
    )
    children.extend(child for child in direct_children if child not in children)

    return [_build_child_overview(db, c) for c in children]


# ---------------------------------------------------------------------------
# Child reports
# ---------------------------------------------------------------------------


@router.get(
    "/api/child/{child_id}/reports",
    summary="Báo cáo của trẻ: hôm nay + gần đây",
)
def get_child_reports(
    child_id: uuid.UUID,
    date_param: date | None = Query(default=None, alias="date"),
    limit: int = Query(default=7, ge=1, le=50),
    include_draft: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "teacher", "admin")),
):
    """
    Trả về báo cáo hôm nay (riêng) + danh sách gần đây (mới nhất trước),
    khớp nhu cầu của ParentHomeController và Teacher History.
    """
    resolve_child_for_actor(db, child_id, current_user)
    if role_of(current_user) == "parent":
        include_draft = False

    target_date = date_param or get_today()

    today_query = db.query(DailyReport).filter(
        DailyReport.child_id == child_id,
        DailyReport.report_date == target_date,
    )
    if isinstance(getattr(db, "bind", None), Engine):
        today_query = today_query.options(*_report_eager_options())
    if not include_draft:
        today_query = today_query.filter(
            DailyReport.status.in_(
                [
                    DailyReportStatus.PUBLISHED,
                    DailyReportStatus.SENT,
                    DailyReportStatus.READ,
                ]
            )
        )
    today_report = today_query.order_by(DailyReport.created_at.desc()).first()

    statuses = [
        DailyReportStatus.PUBLISHED,
        DailyReportStatus.SENT,
        DailyReportStatus.READ,
    ]
    if include_draft:
        statuses.append(DailyReportStatus.DRAFT)

    recent_query = db.query(DailyReport).filter(
        DailyReport.child_id == child_id,
        DailyReport.status.in_(statuses),
    )
    if isinstance(getattr(db, "bind", None), Engine):
        recent_query = recent_query.options(*_report_eager_options())
    recent = (
        recent_query
        .order_by(DailyReport.report_date.desc(), DailyReport.created_at.desc())
        .limit(limit)
        .all()
    )

    return {
        "today_report": _report_dict(today_report, for_role="parent") if today_report else None,
        "recent_reports": [_report_dict(r, for_role="parent") for r in recent],
    }


@router.get(
    "/api/parent/reports/{report_id}",
    summary="Mở đúng báo cáo đã gửi từ thông báo phụ huynh",
)
def get_parent_report(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
):
    """Đọc báo cáo đã gửi của gia đình hiện tại, không tự đánh dấu đã đọc."""
    report_query = db.query(DailyReport).filter(DailyReport.daily_report_id == report_id)
    if isinstance(getattr(db, "bind", None), Engine):
        report_query = report_query.options(*_report_eager_options())
    report = report_query.first()
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    resolve_child_for_actor(db, report.child_id, current_user)
    if report.status not in (
        DailyReportStatus.PUBLISHED, DailyReportStatus.SENT, DailyReportStatus.READ,
    ):
        raise HTTPException(status_code=404, detail="Report not found")
    return _report_dict(report, for_role="parent")


@router.post(
    "/api/reports/{report_id}/read",
    summary="Đánh dấu báo cáo đã đọc",
)
def mark_report_as_read(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
):
    """
    Đánh dấu một báo cáo ngày đã được phụ huynh mở đọc:
    - Chuyển status -> READ (nếu status đang là SENT hoặc PUBLISHED hoặc READ).
    - Cập nhật read_at -> thời gian hiện tại (nếu chưa có).
    """
    report = (
        db.query(DailyReport).filter(DailyReport.daily_report_id == report_id).first()
    )
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    resolve_child_for_actor(db, report.child_id, current_user)

    if report.status in (
        DailyReportStatus.SENT,
        DailyReportStatus.PUBLISHED,
        DailyReportStatus.READ,
    ):
        report.status = DailyReportStatus.READ
        if not report.read_at:
            report.read_at = get_today()
        db.commit()
        db.refresh(report)

    return _report_dict(report, for_role="parent")


@router.post(
    "/api/parent/reports/{report_id}/read",
    summary="Đánh dấu báo cáo đã đọc (alias)",
)
def mark_parent_report_as_read(
    report_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_role("parent", "admin")),
):
    return mark_report_as_read(report_id=report_id, db=db, current_user=current_user)
