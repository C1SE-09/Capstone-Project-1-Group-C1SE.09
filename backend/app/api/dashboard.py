"""
app/api/dashboard.py
====================
API endpoints tổng hợp dữ liệu cho các màn Tổng quan (Teacher + Parent),
Chi tiết lớp và Báo cáo lớp của Flutter client.

Các endpoint này trả JSON với key snake_case, khớp đúng contract mà
`HttpDashboardRepository` (frontend) parse bằng `*.fromJson`.

MVP Note:
    Auth bị bỏ qua — id (teacher_id / parent_id) được nhận trực tiếp từ path.
    TODO (sprint 2): Thay bằng Firebase JWT middleware.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, text
from sqlalchemy.engine import Engine, Row
from sqlalchemy.orm import Session, joinedload, selectinload

from app.config import get_today
from app.core.access import (
    format_class_teacher_names,
    get_class_teachers,
    resolve_child_for_actor,
    role_of,
    teacher_owns_class,
)
from app.core.database import get_db
from app.core.security import get_redis_client, require_any_role
from app.models.child import Child, ChildStatus, Parent, ParentChild
from app.models.report import DailyReport, DailyReportStatus, VoiceRecord
from app.models.report_response import ReportResponse
from app.models.user import Class_, Teacher, User

logger = logging.getLogger(__name__)
router = APIRouter(tags=["dashboard"])

_DASHBOARD_CACHE_TTL = 10


def _is_postgres_session(db: Session) -> bool:
    bind = getattr(db, "bind", None)
    return isinstance(bind, Engine) and bind.dialect.name == "postgresql"


def _cache_get_raw_response(db: Session, key: str) -> Response | None:
    if not _is_postgres_session(db):
        return None
    try:
        raw = get_redis_client().get(key)
        if raw:
            return Response(content=raw, media_type="application/json")
    except Exception as exc:  # noqa: BLE001
        logger.debug("Dashboard Redis cache get skipped for %s: %s", key, exc)
    return None


def _cache_set_json(
    db: Session, key: str, payload: dict[str, Any], ttl: int = _DASHBOARD_CACHE_TTL
) -> None:
    if not _is_postgres_session(db):
        return
    try:
        get_redis_client().setex(key, ttl, json.dumps(payload, ensure_ascii=False))
    except Exception as exc:  # noqa: BLE001
        logger.debug("Dashboard Redis cache set skipped for %s: %s", key, exc)


def _cache_invalidate_prefix(db: Session, prefix: str) -> None:
    if not _is_postgres_session(db):
        return
    try:
        client = get_redis_client()
        keys = list(client.scan_iter(match=f"{prefix}*", count=50))
        if keys:
            client.delete(*keys)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Dashboard Redis cache invalidate skipped for %s: %s", prefix, exc)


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


def _child_parents_payload(child: Child) -> list[dict[str, Any]]:
    """Danh sách phụ huynh liên kết với bé (ưu tiên primary, không trùng lặp)."""
    results: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    raw_links = getattr(child, "parent_links", None) or []
    sorted_links = sorted(
        raw_links,
        key=lambda link: (
            not bool(getattr(link, "is_primary", False)),
            (getattr(getattr(link, "parent", None), "full_name", "") or "").lower(),
        ),
    )
    for link in sorted_links:
        parent = getattr(link, "parent", None)
        if parent is None:
            continue
        pid = str(parent.parent_id)
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        rel = (
            getattr(link, "relationship", None)
            or getattr(parent, "relationship", None)
        )
        results.append(
            {
                "parent_id": pid,
                "full_name": parent.full_name,
                "relationship": rel,
                "phone": parent.phone,
                "is_primary": bool(getattr(link, "is_primary", False)),
            }
        )

    direct_parent = getattr(child, "parent", None)
    if direct_parent is not None:
        pid = str(direct_parent.parent_id)
        if pid not in seen_ids:
            seen_ids.add(pid)
            results.append(
                {
                    "parent_id": pid,
                    "full_name": direct_parent.full_name,
                    "relationship": getattr(direct_parent, "relationship", None),
                    "phone": direct_parent.phone,
                    "is_primary": len(results) == 0,
                }
            )

    return results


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
        "parents": _child_parents_payload(child),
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
        unread_count = sum(
            1
            for r in all_responses
            if r.author_role != "parent"
            and not r.is_read
            and not getattr(r, "is_unsent", False)
        )
    elif for_role == "teacher":
        unread_count = sum(
            1
            for r in all_responses
            if r.author_role == "parent"
            and not r.is_read
            and not getattr(r, "is_unsent", False)
        )
    else:
        unread_count = sum(
            1
            for r in all_responses
            if not r.is_read and not getattr(r, "is_unsent", False)
        )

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

        raw_total = (
            db.query(func.count(Child.child_id))
            .filter(
                Child.class_id == cid,
                Child.status == ChildStatus.ENROLLED,
            )
            .scalar()
        )
        total = raw_total if isinstance(raw_total, int) and not isinstance(raw_total, bool) else 0

        # Thống kê báo cáo hôm nay (chỉ lấy cột cần thiết thay vì load full ORM)
        completed = 0
        draft = 0
        if total > 0:
            today = get_today()
            report_rows = (
                db.query(DailyReport.child_id, DailyReport.status)
                .join(Child, DailyReport.child_id == Child.child_id)
                .filter(
                    Child.class_id == cid,
                    Child.status == ChildStatus.ENROLLED,
                    DailyReport.report_date == today,
                )
                .all()
            )
            by_child: dict[Any, DailyReportStatus] = {
                r_child_id: r_status
                for r_child_id, r_status in report_rows
                if r_child_id is not None
            }
            completed = sum(
                1
                for st in by_child.values()
                if st
                in (
                    DailyReportStatus.PUBLISHED,
                    DailyReportStatus.SENT,
                    DailyReportStatus.READ,
                )
            )
            draft = sum(1 for st in by_child.values() if st == DailyReportStatus.DRAFT)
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

    children_query = db.query(Child).filter(
        Child.class_id == class_id, Child.status == ChildStatus.ENROLLED
    )
    if isinstance(getattr(db, "bind", None), Engine):
        children_query = children_query.options(
            selectinload(Child.parent_links).joinedload(ParentChild.parent),
            joinedload(Child.parent),
        )
    children = children_query.order_by(Child.full_name).all()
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

    cache_key = f"dash:class_activities:{class_id}:{limit}"
    cached_resp = _cache_get_raw_response(db, cache_key)
    if cached_resp is not None:
        return cached_resp

    if _is_postgres_session(db):
        class_exists = (
            db.query(Class_.class_id).filter(Class_.class_id == class_id).first()
        )
        if class_exists is None:
            raise HTTPException(status_code=404, detail="Class not found")

        child_rows = (
            db.query(Child.child_id, Child.full_name)
            .filter(Child.class_id == class_id, Child.status == ChildStatus.ENROLLED)
            .all()
        )
        child_name_map = {cid: name for cid, name in child_rows}
        child_ids = list(child_name_map.keys())
        if not child_ids:
            payload: dict[str, Any] = {"activities": []}
            _cache_set_json(db, cache_key, payload)
            return payload

        activities: list[dict[str, Any]] = []
        sent_statuses = {
            DailyReportStatus.PUBLISHED,
            DailyReportStatus.SENT,
            DailyReportStatus.READ,
        }
        report_rows = (
            db.query(
                DailyReport.child_id,
                DailyReport.status,
                DailyReport.created_at,
                DailyReport.report_date,
            )
            .filter(
                DailyReport.child_id.in_(child_ids),
                DailyReport.status.in_(
                    [
                        DailyReportStatus.PUBLISHED,
                        DailyReportStatus.SENT,
                        DailyReportStatus.READ,
                        DailyReportStatus.DRAFT,
                    ]
                ),
            )
            .order_by(DailyReport.created_at.desc())
            .limit(limit * 2)
            .all()
        )
        for cid, r_status, created_at, report_date in report_rows:
            child_name = child_name_map.get(cid) or "trẻ"
            is_sent = r_status in sent_statuses
            activities.append(
                {
                    "type": "reportSent" if is_sent else "reportReviewing",
                    "message": (
                        f"Báo cáo của {child_name} đã được gửi"
                        if is_sent
                        else f"Báo cáo của {child_name} đang chờ xem lại"
                    ),
                    "occurred_at": (
                        created_at.isoformat()
                        if created_at
                        else report_date.isoformat()
                    ),
                }
            )

        record_rows = (
            db.query(VoiceRecord.child_id, VoiceRecord.created_at)
            .filter(VoiceRecord.child_id.in_(child_ids))
            .order_by(VoiceRecord.created_at.desc())
            .limit(limit)
            .all()
        )
        for cid, created_at in record_rows:
            child_name = child_name_map.get(cid) or "trẻ"
            activities.append(
                {
                    "type": "audioRecorded",
                    "message": f"Đã ghi âm cho {child_name}",
                    "occurred_at": created_at.isoformat() if created_at else None,
                }
            )

        activities.sort(key=lambda a: a.get("occurred_at") or "", reverse=True)
        payload = {"activities": activities[:limit]}
        _cache_set_json(db, cache_key, payload)
        return payload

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


def _build_children_overview_batch(db: Session, children: list[Child]) -> list[dict]:
    """Batch load Class_ and Teacher for a list of children to avoid N+1 queries."""
    class_ids = {c.class_id for c in children if c.class_id is not None}
    classes_by_id: dict[Any, Class_] = {}
    teachers_by_class_id: dict[Any, Teacher] = {}
    if class_ids:
        classes = db.query(Class_).filter(Class_.class_id.in_(class_ids)).all()
        classes_by_id = {cls.class_id: cls for cls in classes}
        teachers = db.query(Teacher).filter(Teacher.class_id.in_(class_ids)).all()
        for t in teachers:
            if t.class_id is not None and t.class_id not in teachers_by_class_id:
                teachers_by_class_id[t.class_id] = t

    overviews: list[dict] = []
    for child in children:
        class_name = ""
        teacher_name = ""
        teacher_id = None
        teacher_phone = None
        room_number = None
        if child.class_id and child.class_id in classes_by_id:
            class_ = classes_by_id[child.class_id]
            class_name = class_.name
            room_number = class_.room_number
            teacher = teachers_by_class_id.get(class_.class_id)
            if teacher:
                teacher_name = teacher.full_name
                teacher_id = str(teacher.teacher_id)
                teacher_phone = teacher.phone

        overviews.append(
            {
                "child": _child_dict(child),
                "class_name": class_name,
                "teacher_name": teacher_name,
                "teacher_id": teacher_id,
                "teacher_phone": teacher_phone,
                "room_number": room_number,
            }
        )
    return overviews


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
    parent = (
        db.query(Parent)
        .options(selectinload(Parent.children))
        .filter(Parent.parent_id == parent_id)
        .first()
    )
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

    return _build_children_overview_batch(db, children)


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
    viewer_role = "parent" if role_of(current_user) == "parent" else "teacher"
    if viewer_role == "parent":
        include_draft = False

    target_date = date_param or get_today()
    cache_key = (
        f"dash:child_reports:{child_id}:{viewer_role}:{target_date.isoformat()}:{limit}:{int(include_draft)}"
    )
    cached_resp = _cache_get_raw_response(db, cache_key)
    if cached_resp is not None:
        return cached_resp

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

    today_report = (
        next((r for r in recent if r.report_date == target_date), None)
        if date_param is None
        else None
    )
    if today_report is None and (date_param is not None or len(recent) == limit):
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

    payload = {
        "today_report": (
            _report_dict(today_report, for_role=viewer_role) if today_report else None
        ),
        "recent_reports": [_report_dict(r, for_role=viewer_role) for r in recent],
    }
    _cache_set_json(db, cache_key, payload)
    return payload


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
        if report.child_id:
            _cache_invalidate_prefix(db, f"dash:child_reports:{report.child_id}:")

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
