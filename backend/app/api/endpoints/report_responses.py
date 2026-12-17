"""
app/api/endpoints/report_responses.py
======================================
REST API cho "Phản hồi báo cáo" — phụ huynh viết phản hồi ngay dưới báo
cáo hằng ngày đã gửi (kiểu bình luận phẳng, không cây reply lồng nhau).

Endpoints
---------
    POST   /api/report-responses/reports/{report_id}          Tạo phản hồi (parent)
    GET    /api/report-responses/reports/{report_id}          Danh sách phản hồi
    POST   /api/report-responses/{response_id}/resolve        Đánh dấu đã xử lý
    POST   /api/report-responses/attachments                  Upload ảnh (parent)
    GET    /api/report-responses/attachments/{child_id}/{attachment_id}  Đọc ảnh

Phân quyền
----------
- **Parent**: chỉ phản hồi được báo cáo của bé mình (quan hệ N-N
  ``parent_child`` + FK trực tiếp) → dùng ``resolve_child_for_actor``.
- **Teacher**: chỉ thấy/trả lời báo cáo của lớp mình phụ trách.
- **Admin**: thấy tất cả.

Ảnh đính kèm dùng kho MinIO **private**; đường dẫn lưu trong DB chỉ là đường
dẫn nội bộ, bytes được đọc qua endpoint ``/attachments/...`` có kiểm tra
quyền — không bao giờ trả URL công khai cho client.
"""

from __future__ import annotations

import logging
import threading
import uuid
from types import SimpleNamespace

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import or_, text
from sqlalchemy.orm import Session

from app.core.access import resolve_child_for_actor, role_of
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.child import Child, Parent, ParentChild
from app.models.report import DailyReport
from app.models.report_response import ReportResponse, ResponseAuthorRole
from app.models.user import Teacher, User
from app.schemas.report_response import (
    ReportResponseCreateRequest,
    ReportResponseCreateResponse,
    ReportResponseListResponse,
    ReportResponseOut,
    ReportResponseResolveRequest,
    ReportResponseResolveResponse,
    ReportResponseUnsendResponse,
    UnreadChatItemOut,
    UnreadChatSummaryResponse,
)
from app.services import report_response_attachments as attachments
from app.services.report_response_service import (
    count_unread_from_parent,
    create_response,
    ensure_report_responsed,
    format_chat_preview,
    list_responses,
    mark_all_read,
    set_resolved,
    to_dict,
    unsend_response,
)
from app.tasks.report_response_notifications import (
    notify_parent_report_response_reply,
    notify_teacher_report_response,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/report-responses", tags=["report-responses"])


# ===========================================================================
# Helpers
# ===========================================================================


def _safe_dispatch(dispatch_fn, *args, **kwargs) -> None:
    """Dispatch Celery task mà KHÔNG BAO GIỜ block request.

    Chạy trong thread daemon (fire-and-forget): request trả về ngay, lỗi
    Redis/broker chỉ được log — không ảnh hưởng thao tác của người dùng.
    """
    task_name = (
        getattr(getattr(dispatch_fn, "__self__", None), "name", None)
        or getattr(dispatch_fn, "name", None)
        or getattr(dispatch_fn, "__name__", "unknown")
    )

    def _run():
        try:
            dispatch_fn(*args, **kwargs)
        except Exception:
            logger.exception(
                "[report-responses-api] Failed to dispatch Celery task %s", task_name
            )

    threading.Thread(target=_run, daemon=True, name=f"celery-{task_name}").start()


def _teacher_class_ids(db: Session, teacher: Teacher | None) -> set[uuid.UUID]:
    """Tập hợp class_id mà giáo viên đang phụ trách (teacher.class_id + teacher_class)."""
    if teacher is None:
        return set()
    class_ids: set[uuid.UUID] = set()
    if teacher.class_id is not None:
        class_ids.add(teacher.class_id)
    try:
        rows = db.execute(
            text("SELECT class_id FROM teacher_class WHERE teacher_id = :tid"),
            {"tid": teacher.teacher_id},
        ).fetchall()
        for row in rows:
            if row and row[0] is not None:
                class_ids.add(row[0])
    except Exception:
        pass
    return class_ids


def _teacher_owns_report(db: Session, report: DailyReport, user: User) -> bool:
    """Giáo viên có phụ trách báo cáo này không (dùng class_id của bé)."""
    if role_of(user) == "admin":
        return True
    teacher = getattr(user, "teacher", None)
    if teacher is None:
        return False
    if report.teacher_id and report.teacher_id == teacher.teacher_id:
        return True
    if report.child_id is None:
        return False
    child = db.query(Child).filter(Child.child_id == report.child_id).first()
    if child is None or child.class_id is None:
        return False
    return child.class_id in _teacher_class_ids(db, teacher)


@router.get(
    "/unread-summary",
    response_model=UnreadChatSummaryResponse,
    summary="Tổng hợp tin nhắn chat chưa đọc (cho badge và banner thông báo)",
)
def get_unread_chat_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Trả về số lượng và danh sách tin nhắn chưa đọc mới nhất từ đối phương."""
    role = role_of(current_user)
    base_query = (
        db.query(
            ReportResponse.response_id,
            ReportResponse.daily_report_id,
            ReportResponse.content,
            ReportResponse.image_url,
            ReportResponse.audio_url,
            ReportResponse.audio_duration,
            ReportResponse.author_user_id,
            ReportResponse.created_at,
            Child.child_id,
            Child.class_id,
            Child.full_name,
            Child.nickname,
        )
        .join(DailyReport, ReportResponse.daily_report_id == DailyReport.daily_report_id)
        .join(Child, DailyReport.child_id == Child.child_id)
        .filter(
            ReportResponse.is_read.is_(False),
            ReportResponse.is_unsent.is_(False),
        )
    )

    if role == "parent":
        parent_id = current_user.parent_id
        if parent_id is None:
            return UnreadChatSummaryResponse(total_unread=0, latest=[])
        child_ids = {
            cid
            for (cid,) in db.query(ParentChild.child_id)
            .filter(ParentChild.parent_id == parent_id)
            .all()
        }
        for (cid,) in db.query(Child.child_id).filter(Child.parent_id == parent_id).all():
            child_ids.add(cid)
        if not child_ids:
            return UnreadChatSummaryResponse(total_unread=0, latest=[])
        filtered = base_query.filter(
            DailyReport.child_id.in_(child_ids),
            ReportResponse.author_role != ResponseAuthorRole.PARENT.value,
        )
    elif role == "teacher":
        teacher = getattr(current_user, "teacher", None)
        if teacher is None:
            return UnreadChatSummaryResponse(total_unread=0, latest=[])
        class_ids = _teacher_class_ids(db, teacher)
        if class_ids:
            filtered = base_query.filter(
                ReportResponse.author_role == ResponseAuthorRole.PARENT.value,
                or_(
                    Child.class_id.in_(class_ids),
                    DailyReport.teacher_id == teacher.teacher_id,
                ),
            )
        else:
            filtered = base_query.filter(
                ReportResponse.author_role == ResponseAuthorRole.PARENT.value,
                DailyReport.teacher_id == teacher.teacher_id,
            )
    elif role == "admin":
        filtered = base_query.filter(
            ReportResponse.author_role == ResponseAuthorRole.PARENT.value,
        )
    else:
        return UnreadChatSummaryResponse(total_unread=0, latest=[])

    total_unread = filtered.count()
    rows = filtered.order_by(ReportResponse.created_at.desc()).limit(10).all()

    author_ids = {row.author_user_id for row in rows if row.author_user_id is not None}
    sender_names: dict[uuid.UUID, str] = {}
    if author_ids:
        user_rows = (
            db.query(User.user_id, User.username, User.teacher_id, User.parent_id)
            .filter(User.user_id.in_(author_ids))
            .all()
        )
        t_ids = [u.teacher_id for u in user_rows if u.teacher_id is not None]
        p_ids = [u.parent_id for u in user_rows if u.parent_id is not None]
        t_names = (
            dict(
                db.query(Teacher.teacher_id, Teacher.full_name)
                .filter(Teacher.teacher_id.in_(t_ids))
                .all()
            )
            if t_ids
            else {}
        )
        p_names = (
            dict(
                db.query(Parent.parent_id, Parent.full_name)
                .filter(Parent.parent_id.in_(p_ids))
                .all()
            )
            if p_ids
            else {}
        )
        for u in user_rows:
            name = (
                (t_names.get(u.teacher_id) if u.teacher_id else None)
                or (p_names.get(u.parent_id) if u.parent_id else None)
                or u.username
                or "Người dùng"
            )
            sender_names[u.user_id] = name

    latest: list[UnreadChatItemOut] = []
    for row in rows:
        msg_type, preview = format_chat_preview(
            SimpleNamespace(
                content=row.content,
                image_url=row.image_url,
                audio_url=row.audio_url,
                audio_duration=row.audio_duration,
            )
        )
        child_name = (row.full_name or "").strip() or (row.nickname or "Bé")
        sender_name = (
            sender_names.get(row.author_user_id, "Người dùng đã xoá")
            if row.author_user_id is not None
            else "Người dùng đã xoá"
        )
        latest.append(
            UnreadChatItemOut(
                response_id=row.response_id,
                report_id=row.daily_report_id,
                child_id=row.child_id,
                class_id=row.class_id,
                child_name=child_name,
                sender_name=sender_name,
                preview=preview,
                message_type=msg_type,
                created_at=row.created_at,
            )
        )
    return UnreadChatSummaryResponse(total_unread=total_unread, latest=latest)


def _ensure_can_read_report(db: Session, report: DailyReport, user: User) -> None:
    """Đảm bảo user có quyền xem phản hồi của báo cáo này."""
    role = role_of(user)
    if role == "admin":
        return
    if role == "parent":
        if report.child_id is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo")
        # resolve_child_for_actor ném 403 nếu phụ huynh không phải của bé.
        resolve_child_for_actor(db, report.child_id, user)
        return
    if role == "teacher":
        if not _teacher_owns_report(db, report, user):
            raise HTTPException(
                status_code=403,
                detail="Bạn không có quyền truy cập phản hồi của báo cáo này",
            )
        return
    raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")


def _ensure_parent_can_post(db: Session, report: DailyReport, user: User) -> None:
    """Chỉ phụ huynh mới được gửi phản hồi mới (không phải giáo viên)."""
    if role_of(user) != "parent":
        raise HTTPException(
            status_code=403,
            detail="Chỉ phụ huynh mới có thể gửi phản hồi về báo cáo",
        )
    if report.child_id is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo")
    resolve_child_for_actor(db, report.child_id, user)


def _parent_ids_for_child(db: Session, child_id: uuid.UUID) -> list[uuid.UUID]:
    """Danh sách parent_id liên kết với bé (N-N + FK trực tiếp)."""
    parent_ids = [
        pid
        for (pid,) in db.query(ParentChild.parent_id)
        .filter(ParentChild.child_id == child_id)
        .all()
    ]
    direct = db.query(Child.parent_id).filter(Child.child_id == child_id).scalar()
    if direct and direct not in parent_ids:
        parent_ids.append(direct)
    return parent_ids


# ===========================================================================
# 1) POST /api/report-responses/reports/{report_id}  — tạo phản hồi
# ===========================================================================


@router.post(
    "/reports/{report_id}",
    response_model=ReportResponseCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Phụ huynh gửi phản hồi về báo cáo",
    description=(
        "Tạo 1 tin nhắn phản hồi dưới báo cáo đã gửi cho phụ huynh. "
        "Danh sách phản hồi là phẳng (không reply lồng nhau). "
        "Sau khi commit, một push notification được gửi tới giáo viên."
    ),
)
def create_report_response(
    report_id: uuid.UUID,
    payload: ReportResponseCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    report = ensure_report_responsed(db, report_id)
    _ensure_parent_can_post(db, report, current_user)

    response = create_response(
        db,
        report=report,
        author=current_user,
        content=payload.content,
        author_role=ResponseAuthorRole.PARENT.value,
    )

    # Thông báo SAU commit — lỗi provider không được làm hỏng thao tác.
    _safe_dispatch(notify_teacher_report_response.delay, str(response.response_id))

    return ReportResponseCreateResponse(
        response=ReportResponseOut(**to_dict(response)),
        total=len(list_responses(db, report_id)),
        unread_count=count_unread_from_parent(db, report_id),
    )


# ===========================================================================
# 2) POST /api/report-responses/reports/{report_id} (multipart) — kèm ảnh
# ===========================================================================


@router.post(
    "/reports/{report_id}/with-image",
    response_model=ReportResponseCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Gửi phản hồi kèm ảnh đính kèm (phụ huynh hoặc giáo viên)",
    description=(
        "Nhận multipart/form-data để kèm tối đa 1 ảnh (JPEG/PNG/WebP, tối đa 5 MiB). "
        "Ảnh lưu trong kho private; client đọc qua endpoint /attachments/... có kiểm tra quyền."
    ),
)
def create_report_response_with_image(
    report_id: uuid.UUID,
    content: str = Form(..., description="Nội dung phản hồi"),
    file: UploadFile | None = File(None, description="Ảnh đính kèm (tuỳ chọn)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    report = ensure_report_responsed(db, report_id)
    role = role_of(current_user)
    if role == "parent":
        _ensure_parent_can_post(db, report, current_user)
        author_role = ResponseAuthorRole.PARENT.value
    elif role in {"teacher", "admin"}:
        _ensure_can_read_report(db, report, current_user)
        author_role = (
            ResponseAuthorRole.TEACHER.value
            if role == "teacher"
            else ResponseAuthorRole.ADMIN.value
        )
    else:
        raise HTTPException(status_code=403, detail="Bạn không có quyền gửi phản hồi")

    if report.child_id is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo")

    image_url: str | None = None
    if file is not None and file.filename:
        image_url = attachments.save_attachment(
            child_id=report.child_id,
            user_id=current_user.user_id,
            data=file.file.read(attachments.MAX_IMAGE_BYTES + 1),
            content_type=file.content_type,
        )

    response = create_response(
        db,
        report=report,
        author=current_user,
        content=content,
        image_url=image_url,
        author_role=author_role,
    )

    if author_role == ResponseAuthorRole.PARENT.value:
        _safe_dispatch(notify_teacher_report_response.delay, str(response.response_id))
    else:
        _safe_dispatch(
            notify_parent_report_response_reply.delay, str(response.response_id)
        )

    return ReportResponseCreateResponse(
        response=ReportResponseOut(**to_dict(response)),
        total=len(list_responses(db, report_id)),
        unread_count=count_unread_from_parent(db, report_id),
    )


# ===========================================================================
# 2b) POST .../reply — giáo viên trả lời phản hồi của phụ huynh
# ===========================================================================


@router.post(
    "/reports/{report_id}/reply",
    response_model=ReportResponseCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Giáo viên trả lời phản hồi của phụ huynh",
    description=(
        "Giáo viên (hoặc admin) gửi 1 tin nhắn trả lời trong cùng danh sách "
        "phản hồi của báo cáo. Vì danh sách phẳng, tin nhắn của giáo viên và "
        "phụ huynh nằm chung, phân biệt bằng trường author_role."
    ),
)
def reply_report_response(
    report_id: uuid.UUID,
    payload: ReportResponseCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    report = (
        db.query(DailyReport)
        .filter(DailyReport.daily_report_id == report_id)
        .first()
    )
    if report is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo")

    role = role_of(current_user)
    if role not in {"teacher", "admin"}:
        raise HTTPException(
            status_code=403, detail="Chỉ giáo viên mới có thể trả lời phản hồi"
        )
    _ensure_can_read_report(db, report, current_user)

    response = create_response(
        db,
        report=report,
        author=current_user,
        content=payload.content,
        author_role=(
            ResponseAuthorRole.TEACHER.value
            if role == "teacher"
            else ResponseAuthorRole.ADMIN.value
        ),
    )

    _safe_dispatch(
        notify_parent_report_response_reply.delay, str(response.response_id)
    )

    return ReportResponseCreateResponse(
        response=ReportResponseOut(**to_dict(response)),
        total=len(list_responses(db, report_id)),
        unread_count=count_unread_from_parent(db, report_id),
    )


@router.post(
    "/reports/{report_id}/reply-with-image",
    response_model=ReportResponseCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Giáo viên trả lời phản hồi kèm ảnh đính kèm",
    description=(
        "Giáo viên (hoặc admin) gửi 1 tin nhắn trả lời kèm ảnh đính kèm "
        "(multipart/form-data, tối đa 5 MiB). Ảnh lưu trong kho private."
    ),
)
def reply_report_response_with_image(
    report_id: uuid.UUID,
    content: str = Form(..., description="Nội dung phản hồi"),
    file: UploadFile | None = File(None, description="Ảnh đính kèm (tuỳ chọn)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return create_report_response_with_image(
        report_id=report_id,
        content=content,
        file=file,
        db=db,
        current_user=current_user,
    )


# ===========================================================================
# 2c) POST .../with-audio — gửi tin nhắn thoại (phụ huynh hoặc giáo viên)
# ===========================================================================


@router.post(
    "/reports/{report_id}/with-audio",
    response_model=ReportResponseCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Gửi tin nhắn thoại trong trao đổi báo cáo (phụ huynh hoặc giáo viên)",
    description=(
        "Nhận multipart/form-data kèm 1 file âm thanh (m4a/aac/mp3/wav/ogg, tối đa 15 MiB). "
        "File lưu trong kho private; client nghe qua endpoint /audio/... có kiểm tra quyền."
    ),
)
def create_report_response_with_audio(
    report_id: uuid.UUID,
    content: str = Form("Tin nhắn thoại", description="Nội dung tóm tắt phản hồi"),
    duration: int = Form(0, description="Thời lượng âm thanh tính bằng giây"),
    file: UploadFile = File(..., description="File âm thanh ghi âm"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    report = ensure_report_responsed(db, report_id)
    role = role_of(current_user)
    if role == "parent":
        _ensure_parent_can_post(db, report, current_user)
        author_role = ResponseAuthorRole.PARENT.value
    elif role in {"teacher", "admin"}:
        _ensure_can_read_report(db, report, current_user)
        author_role = (
            ResponseAuthorRole.TEACHER.value
            if role == "teacher"
            else ResponseAuthorRole.ADMIN.value
        )
    else:
        raise HTTPException(status_code=403, detail="Bạn không có quyền gửi phản hồi")

    if report.child_id is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo")

    audio_bytes = file.file.read(attachments.MAX_AUDIO_BYTES + 1)
    audio_url = attachments.save_audio_attachment(
        child_id=report.child_id,
        user_id=current_user.user_id,
        data=audio_bytes,
        content_type=file.content_type,
    )

    response = create_response(
        db,
        report=report,
        author=current_user,
        content=content or "Tin nhắn thoại",
        audio_url=audio_url,
        audio_duration=max(0, duration) if duration else None,
        author_role=author_role,
    )

    if author_role == ResponseAuthorRole.PARENT.value:
        _safe_dispatch(notify_teacher_report_response.delay, str(response.response_id))
    else:
        _safe_dispatch(
            notify_parent_report_response_reply.delay, str(response.response_id)
        )

    return ReportResponseCreateResponse(
        response=ReportResponseOut(**to_dict(response)),
        total=len(list_responses(db, report_id)),
        unread_count=count_unread_from_parent(db, report_id),
    )


# ===========================================================================
# 3) GET /api/report-responses/reports/{report_id} — danh sách phản hồi
# ===========================================================================

@router.get(
    "/reports/{report_id}",
    response_model=ReportResponseListResponse,
    summary="Danh sách phản hồi của báo cáo",
    description=(
        "Trả về toàn bộ phản hồi của báo cáo (phẳng, cũ → mới) kèm số phản hồi "
        "chưa đọc. Khi giáo viên/admin mở danh sách → các phản hồi của phụ huynh "
        "được đánh dấu đã đọc (trừ khi pass_mark_read=false)."
    ),
)
def get_report_responses(
    report_id: uuid.UUID,
    mark_read: bool = True,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    report = (
        db.query(DailyReport)
        .filter(DailyReport.daily_report_id == report_id)
        .first()
    )
    if report is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo")

    _ensure_can_read_report(db, report, current_user)

    # Đánh dấu đã đọc các phản hồi từ đối phương khi mở xem
    if mark_read:
        try:
            mark_all_read(
                db,
                report_id,
                reader_user_id=current_user.user_id,
                reader_role=role_of(current_user),
            )
        except Exception:
            db.rollback()
            logger.exception(
                "[report-responses-api] Không đánh dấu đọc được (report_id=%s)", report_id
            )

    responses = list_responses(db, report_id)
    user_role = role_of(current_user)
    if user_role == "parent":
        unread = sum(
            1
            for r in responses
            if r.author_role != ResponseAuthorRole.PARENT.value
            and not r.is_read
            and not r.is_unsent
        )
    else:
        unread = sum(
            1
            for r in responses
            if r.author_role == ResponseAuthorRole.PARENT.value
            and not r.is_read
            and not r.is_unsent
        )

    return ReportResponseListResponse(
        daily_report_id=report_id,
        total=len(responses),
        unread_count=unread,
        responses=[ReportResponseOut(**to_dict(r)) for r in responses],
    )


# ===========================================================================
# 4) POST /api/report-responses/{response_id}/resolve — đánh dấu đã xử lý
# ===========================================================================


@router.post(
    "/{response_id}/resolve",
    response_model=ReportResponseResolveResponse,
    summary="Đánh dấu phản hồi đã xử lý",
    description="Giáo viên (hoặc admin) đánh dấu 1 phản hồi đã được xử lý.",
)
def resolve_report_response(
    response_id: uuid.UUID,
    payload: ReportResponseResolveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    response = (
        db.query(ReportResponse)
        .filter(ReportResponse.response_id == response_id)
        .first()
    )
    if response is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản hồi")

    report = response.daily_report
    if report is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo")

    role = role_of(current_user)
    if role not in {"teacher", "admin"}:
        raise HTTPException(
            status_code=403, detail="Chỉ giáo viên mới được đánh dấu đã xử lý"
        )
    _ensure_can_read_report(db, report, current_user)

    updated = set_resolved(
        db, response=response, actor=current_user, resolved=payload.resolved
    )
    return ReportResponseResolveResponse(
        response=ReportResponseOut(**to_dict(updated)),
        message=(
            "Đã đánh dấu phản hồi là xử lý xong"
            if payload.resolved
            else "Đã huỷ đánh dấu xử lý"
        ),
    )


# ===========================================================================
# 4b) POST /api/report-responses/{response_id}/unsend — gỡ tin nhắn
# ===========================================================================


@router.post(
    "/{response_id}/unsend",
    response_model=ReportResponseUnsendResponse,
    summary="Gỡ tin nhắn đối với mọi người",
    description=(
        "Người gửi tự gỡ tin nhắn đã gửi (văn bản, ảnh hoặc tin nhắn thoại) "
        "với mọi người trong cuộc trò chuyện. Xóa sạch nội dung và tệp đính kèm."
    ),
)
def unsend_report_response(
    response_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    response = (
        db.query(ReportResponse)
        .filter(ReportResponse.response_id == response_id)
        .first()
    )
    if response is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phản hồi")

    report = response.daily_report
    if report is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy báo cáo")

    _ensure_can_read_report(db, report, current_user)

    updated = unsend_response(db, response=response, actor=current_user)
    return ReportResponseUnsendResponse(
        response=ReportResponseOut(**to_dict(updated)),
        message="Đã gỡ tin nhắn",
    )


# ===========================================================================
# 5) Ảnh đính kèm
# ===========================================================================


@router.post(
    "/attachments",
    summary="Upload ảnh cho phản hồi (trả về đường dẫn nội bộ)",
    status_code=status.HTTP_201_CREATED,
)
def upload_report_response_attachment(
    child_id: uuid.UUID = Form(..., description="UUID của bé"),
    file: UploadFile = File(..., description="Ảnh (JPEG/PNG/WebP, tối đa 5 MiB)"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upload ảnh trước khi tạo phản hồi (luồng 2 bước).

    Trả về đường dẫn NỘI BỘ dạng ``/api/report-responses/attachments/{child_id}/{id}`` —
    client dùng đường dẫn này để đọc ảnh (backend kiểm tra quyền khi đọc).
    """
    _ensure_parent_can_post_for_child(db, child_id, current_user)
    path = attachments.save_attachment(
        child_id=child_id,
        user_id=current_user.user_id,
        data=file.file.read(attachments.MAX_IMAGE_BYTES + 1),
        content_type=file.content_type,
    )
    return {"image_url": path}


def _ensure_parent_can_post_for_child(
    db: Session, child_id: uuid.UUID, user: User
) -> None:
    """Phụ huynh được upload ảnh cho bé mình; giáo viên của lớp cũng được."""
    role = role_of(user)
    if role == "parent":
        resolve_child_for_actor(db, child_id, user)
        return
    if role == "teacher":
        teacher = getattr(user, "teacher", None)
        child = db.query(Child).filter(Child.child_id == child_id).first()
        if child is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé")
        if not (teacher and child.class_id and child.class_id in _teacher_class_ids(db, teacher)):
            raise HTTPException(
                status_code=403, detail="Bạn không có quyền với hồ sơ bé này"
            )
        return
    if role == "admin":
        return
    raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")


@router.get(
    "/attachments/{child_id}/{attachment_id}",
    summary="Đọc ảnh đính kèm của phản hồi",
)
def get_report_response_attachment(
    child_id: uuid.UUID,
    attachment_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Trả về bytes ảnh. Quyền đọc = quyền xem hồ sơ bé (parent/teacher/admin)."""
    role = role_of(current_user)
    if role == "parent":
        resolve_child_for_actor(db, child_id, current_user)
    elif role == "teacher":
        teacher = getattr(current_user, "teacher", None)
        child = db.query(Child).filter(Child.child_id == child_id).first()
        if child is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé")
        teacher_allowed = (
            teacher is not None
            and (
                (child.class_id and child.class_id in _teacher_class_ids(db, teacher))
                or db.query(DailyReport)
                .filter(
                    DailyReport.child_id == child_id,
                    DailyReport.teacher_id == teacher.teacher_id,
                )
                .first()
                is not None
            )
        )
        if not teacher_allowed:
            raise HTTPException(
                status_code=403, detail="Bạn không có quyền với hồ sơ bé này"
            )
    elif role != "admin":
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")

    data, content_type = attachments.read_attachment(
        child_id=child_id, attachment_id=attachment_id
    )
    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/audio/{child_id}/{attachment_id}",
    summary="Đọc file âm thanh của tin nhắn thoại",
)
def get_report_response_audio(
    child_id: uuid.UUID,
    attachment_id: uuid.UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Trả về bytes file âm thanh. Quyền đọc = quyền xem hồ sơ bé (parent/teacher/admin)."""
    role = role_of(current_user)
    if role == "parent":
        resolve_child_for_actor(db, child_id, current_user)
    elif role == "teacher":
        teacher = getattr(current_user, "teacher", None)
        child = db.query(Child).filter(Child.child_id == child_id).first()
        if child is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ bé")
        teacher_allowed = (
            teacher is not None
            and (
                (child.class_id and child.class_id in _teacher_class_ids(db, teacher))
                or db.query(DailyReport)
                .filter(
                    DailyReport.child_id == child_id,
                    DailyReport.teacher_id == teacher.teacher_id,
                )
                .first()
                is not None
            )
        )
        if not teacher_allowed:
            raise HTTPException(
                status_code=403, detail="Bạn không có quyền với hồ sơ bé này"
            )
    elif role != "admin":
        raise HTTPException(status_code=403, detail="Bạn không có quyền truy cập")

    data, content_type = attachments.read_audio_attachment(
        child_id=child_id, attachment_id=attachment_id
    )
    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Cache-Control": "private, no-store",
            "Accept-Ranges": "bytes",
            "X-Content-Type-Options": "nosniff",
        },
    )
