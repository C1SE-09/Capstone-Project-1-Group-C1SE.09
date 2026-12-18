from __future__ import annotations

import logging
import os
import socket
import time
import uuid
from datetime import UTC, date, datetime, timedelta

import redis
from app.config import get_today, settings
from app.core.access import format_class_teacher_names, get_teachers_by_class_map
from app.models.child import Child, ChildStatus, Parent
from app.models.report import (
    DailyReport,
    DailyReportStatus,
    VoiceRecord,
    VoiceRecordStatus,
)
from app.models.user import Class_, School, Teacher, TeacherStatus
from app.schemas.admin_dashboard import (
    AdminDailyReportItem,
    AdminDailyReportListResponse,
    AdminOverviewStats,
    ClassProgressStat,
    DailyReportActivityItem,
    ReportTrendItem,
    ServiceHealthItem,
    SystemHealthStats,
    VoiceRecordStats,
)
from sqlalchemy import Date, cast, func, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, noload, selectinload

logger = logging.getLogger(__name__)

SENT_STATUSES = {
    DailyReportStatus.SENT,
    DailyReportStatus.READ,
    DailyReportStatus.PUBLISHED,
}


def get_overview_stats(db: Session, target_date: date | None = None) -> AdminOverviewStats:
    """Tính toán các chỉ số thống kê tổng quan toàn hệ thống."""
    today = target_date or get_today()

    total_schools = db.query(func.count(School.school_id)).scalar() or 0
    total_classes = db.query(func.count(Class_.class_id)).scalar() or 0
    total_children = (
        db.query(func.count(Child.child_id))
        .filter(Child.status == ChildStatus.ENROLLED)
        .scalar()
        or 0
    )
    total_teachers = db.query(func.count(Teacher.teacher_id)).scalar() or 0
    total_parents = db.query(func.count(Parent.parent_id)).scalar() or 0

    # Báo cáo trong ngày
    today_reports = (
        db.query(DailyReport)
        .filter(
            DailyReport.report_date == today,
            DailyReport.status != DailyReportStatus.ARCHIVED,
        )
        .all()
    )
    today_reports_count = len(today_reports)
    today_sent_reports_count = sum(1 for r in today_reports if r.status in SENT_STATUSES)
    today_draft_reports_count = sum(1 for r in today_reports if r.status == DailyReportStatus.DRAFT)

    today_completion_rate = (
        round((today_sent_reports_count / total_children) * 100, 2)
        if total_children > 0
        else 0.0
    )

    total_voice_records = db.query(func.count(VoiceRecord.voice_record_id)).scalar() or 0
    today_voice_records = (
        db.query(func.count(VoiceRecord.voice_record_id))
        .filter(cast(VoiceRecord.recorded_at, Date) == today)
        .scalar()
        or 0
    )

    return AdminOverviewStats(
        total_schools=total_schools,
        total_classes=total_classes,
        total_children=total_children,
        total_teachers=total_teachers,
        total_parents=total_parents,
        today_reports_count=today_reports_count,
        today_sent_reports_count=today_sent_reports_count,
        today_draft_reports_count=today_draft_reports_count,
        today_completion_rate=today_completion_rate,
        total_voice_records=total_voice_records,
        today_voice_records=today_voice_records,
    )


def get_classes_progress(db: Session, target_date: date | None = None) -> list[ClassProgressStat]:
    """Lấy danh sách tiến độ nộp báo cáo theo từng lớp trong ngày."""
    today = target_date or get_today()
    classes = db.query(Class_).order_by(Class_.name).all()
    teachers_map = get_teachers_by_class_map(db, [c.class_id for c in classes])

    results: list[ClassProgressStat] = []

    for c in classes:
        children = (
            db.query(Child.child_id)
            .filter(
                Child.class_id == c.class_id,
                Child.status == ChildStatus.ENROLLED,
            )
            .all()
        )
        child_ids = [ch[0] for ch in children]
        total_children = len(child_ids)

        reported_count = 0
        if child_ids:
            reports = (
                db.query(DailyReport)
                .filter(DailyReport.report_date == today, DailyReport.child_id.in_(child_ids))
                .all()
            )
            reported_count = sum(1 for r in reports if r.status in SENT_STATUSES)

        pending_count = max(0, total_children - reported_count)
        rate = (
            round((reported_count / total_children) * 100, 2)
            if total_children > 0
            else 0.0
        )

        cls_teachers = teachers_map.get(c.class_id) or [
            t
            for t in (c.teachers or [])
            if getattr(t, "status", None) != TeacherStatus.INACTIVE
        ]
        teacher_names, joined_teachers = format_class_teacher_names(cls_teachers)

        results.append(
            ClassProgressStat(
                class_id=c.class_id,
                class_name=c.name,
                grade_label=c.grade_label,
                teacher_name=joined_teachers or None,
                teacher_names=teacher_names,
                total_children=total_children,
                reported_children=reported_count,
                pending_children=pending_count,
                completion_rate=rate,
            )
        )

    return results


def get_report_trends(db: Session, days: int = 7) -> list[ReportTrendItem]:
    """Lấy xu hướng tạo và duyệt báo cáo theo N ngày gần nhất (hoặc 12 tháng khi days > 90)."""
    days = max(1, min(days, 365))
    today = get_today()

    if days > 90:
        # Gom theo 12 tháng gần nhất kết thúc ở tháng hiện tại
        start_ym = today.year * 12 + (today.month - 1) - 11
        start_year, start_month = divmod(start_ym, 12)
        start_date = today.replace(year=start_year, month=start_month + 1, day=1)

        reports = (
            db.query(DailyReport)
            .filter(DailyReport.report_date >= start_date, DailyReport.report_date <= today)
            .all()
        )

        month_map: dict[str, dict[str, int]] = {}
        for offset in range(12):
            y, m0 = divmod(start_ym + offset, 12)
            month_map[f"{y:04d}-{m0 + 1:02d}"] = {"total": 0, "sent": 0, "draft": 0}

        for r in reports:
            m_str = r.report_date.strftime("%Y-%m")
            if m_str in month_map:
                month_map[m_str]["total"] += 1
                if r.status in SENT_STATUSES:
                    month_map[m_str]["sent"] += 1
                elif r.status == DailyReportStatus.DRAFT:
                    month_map[m_str]["draft"] += 1

        return [
            ReportTrendItem(
                report_date=m_str,
                total_reports=data["total"],
                sent_reports=data["sent"],
                draft_reports=data["draft"],
            )
            for m_str, data in sorted(month_map.items())
        ]

    start_date = today - timedelta(days=days - 1)

    reports = (
        db.query(DailyReport)
        .filter(DailyReport.report_date >= start_date, DailyReport.report_date <= today)
        .all()
    )

    day_map: dict[str, dict[str, int]] = {}
    for i in range(days):
        d_str = (start_date + timedelta(days=i)).isoformat()
        day_map[d_str] = {"total": 0, "sent": 0, "draft": 0}

    for r in reports:
        d_str = r.report_date.isoformat()
        if d_str in day_map:
            day_map[d_str]["total"] += 1
            if r.status in SENT_STATUSES:
                day_map[d_str]["sent"] += 1
            elif r.status == DailyReportStatus.DRAFT:
                day_map[d_str]["draft"] += 1

    return [
        ReportTrendItem(
            report_date=d_str,
            total_reports=data["total"],
            sent_reports=data["sent"],
            draft_reports=data["draft"],
        )
        for d_str, data in sorted(day_map.items())
    ]


def get_daily_reports_by_date(
    db: Session,
    report_date: date | None = None,
    class_id: uuid.UUID | None = None,
    status: str | None = None,
    search: str | None = None,
) -> AdminDailyReportListResponse:
    """Lấy danh sách báo cáo hằng ngày của toàn bộ học sinh đang theo học."""
    target_date = report_date or get_today()

    child_query = (
        db.query(Child, Class_.name)
        .outerjoin(Class_, Child.class_id == Class_.class_id)
        .filter(Child.status == ChildStatus.ENROLLED)
    )
    if class_id is not None:
        child_query = child_query.filter(Child.class_id == class_id)

    rows = child_query.order_by(Class_.name.asc(), Child.full_name.asc()).all()

    keyword = search.strip().lower() if search and search.strip() else None
    if keyword:
        rows = [
            (child, cls_name)
            for child, cls_name in rows
            if keyword in (child.full_name or "").lower()
            or keyword in (child.nickname or "").lower()
        ]

    child_ids = [child.child_id for child, _ in rows]

    reports_by_child: dict[uuid.UUID, DailyReport] = {}
    if child_ids:
        reports = (
            db.query(DailyReport)
            .options(
                selectinload(DailyReport.activities),
                noload(DailyReport.child),
                noload(DailyReport.voice_record),
            )
            .filter(
                DailyReport.report_date == target_date,
                DailyReport.child_id.in_(child_ids),
                DailyReport.status != DailyReportStatus.ARCHIVED,
            )
            .all()
        )
        for rep in reports:
            if rep.child_id is not None:
                reports_by_child[rep.child_id] = rep

    # Map toàn bộ giáo viên phụ trách theo lớp để hiển thị đủ kể cả khi bé chưa có báo cáo
    teachers_map = get_teachers_by_class_map(db)

    all_items: list[AdminDailyReportItem] = []
    sent_count = 0
    draft_count = 0
    missing_count = 0

    for child, cls_name in rows:
        rep = reports_by_child.get(child.child_id)
        if rep is not None and rep.status == DailyReportStatus.ARCHIVED:
            rep = None
        if rep is None:
            norm_status = "missing"
            missing_count += 1
        elif rep.status == DailyReportStatus.READ:
            norm_status = "read"
            sent_count += 1
        elif rep.status in SENT_STATUSES:
            norm_status = "sent"
            sent_count += 1
        else:
            norm_status = "draft"
            draft_count += 1

        rep_teacher = rep.teacher.full_name if rep and rep.teacher else None
        cls_teachers = teachers_map.get(child.class_id, []) if child.class_id else []
        class_teacher_names, joined_class_teachers = format_class_teacher_names(cls_teachers)

        activities = []
        if rep is not None:
            activities = [
                DailyReportActivityItem(
                    category=act.category.value if hasattr(act.category, "value") else str(act.category),
                    title=act.title,
                    description=act.description,
                )
                for act in sorted(rep.activities, key=lambda a: a.entry_order)
            ]

        all_items.append(
            AdminDailyReportItem(
                child_id=str(child.child_id),
                child_name=child.full_name,
                nickname=child.nickname,
                class_id=str(child.class_id) if child.class_id else None,
                class_name=cls_name or "",
                teacher_name=rep_teacher or (joined_class_teachers or None),
                class_teacher_names=class_teacher_names,
                report_id=str(rep.daily_report_id) if rep else None,
                report_date=target_date.isoformat(),
                status=norm_status,
                summary_text=rep.summary_text if rep else None,
                sent_at=rep.sent_at.isoformat() if rep and rep.sent_at else None,
                read_at=rep.read_at.isoformat() if rep and rep.read_at else None,
                activities=activities,
            )
        )

    status_priority = {"read": 0, "sent": 1, "draft": 2, "missing": 3}
    all_items.sort(key=lambda it: (status_priority.get(it.status, 9), it.class_name, it.child_name))

    latest_filters = [
        Child.status == ChildStatus.ENROLLED,
        DailyReport.status != DailyReportStatus.ARCHIVED,
    ]
    if class_id is not None:
        latest_filters.append(Child.class_id == class_id)
    latest_date = (
        db.query(func.max(DailyReport.report_date))
        .join(Child, DailyReport.child_id == Child.child_id)
        .filter(*latest_filters)
        .scalar()
    )

    if status == "sent":
        filtered_items = [item for item in all_items if item.status in ("sent", "read")]
    elif status in ("draft", "missing", "read"):
        filtered_items = [item for item in all_items if item.status == status]
    else:
        filtered_items = all_items

    return AdminDailyReportListResponse(
        report_date=target_date.isoformat(),
        latest_report_date=latest_date.isoformat() if latest_date else None,
        total_children=len(all_items),
        sent_count=sent_count,
        draft_count=draft_count,
        missing_count=missing_count,
        items=filtered_items,
    )


def get_voice_record_stats(db: Session) -> VoiceRecordStats:
    """Thống kê chi tiết tình trạng xử lý các tệp âm thanh STT."""
    total_records = db.query(func.count(VoiceRecord.voice_record_id)).scalar() or 0
    completed_records = (
        db.query(func.count(VoiceRecord.voice_record_id))
        .filter(VoiceRecord.status == VoiceRecordStatus.COMPLETED)
        .scalar()
        or 0
    )
    pending_records = (
        db.query(func.count(VoiceRecord.voice_record_id))
        .filter(
            VoiceRecord.status.in_(
                [VoiceRecordStatus.PENDING, VoiceRecordStatus.PROCESSING]
            )
        )
        .scalar()
        or 0
    )
    failed_records = (
        db.query(func.count(VoiceRecord.voice_record_id))
        .filter(VoiceRecord.status == VoiceRecordStatus.FAILED)
        .scalar()
        or 0
    )
    total_duration = (
        db.query(func.sum(VoiceRecord.audio_duration)).scalar() or 0.0
    )

    return VoiceRecordStats(
        total_records=total_records,
        completed_records=completed_records,
        pending_records=pending_records,
        failed_records=failed_records,
        total_duration_seconds=float(total_duration),
    )


def _check_tcp_endpoint(host: str, port: int, timeout: float = 1.5) -> tuple[bool, float]:
    """Kiểm tra kết nối TCP tới host:port và trả về (is_ok, latency_ms)."""
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            latency = round((time.perf_counter() - start) * 1000, 1)
            return True, latency
    except OSError:
        latency = round((time.perf_counter() - start) * 1000, 1)
        return False, latency


def get_system_health(db: Session) -> SystemHealthStats:
    """Kiểm tra toàn diện sức khỏe hạ tầng VPS, RunPod GPU, AI và dịch vụ ngoài."""
    components: list[ServiceHealthItem] = []

    # 1. VPS Core: FastAPI Backend
    components.append(
        ServiceHealthItem(
            key="vps_api",
            name="FastAPI Backend (VPS)",
            group="vps",
            status="healthy",
            latency_ms=0.0,
            detail="Máy chủ API đang hoạt động bình thường",
            meta={"environment": settings.environment},
        )
    )

    # 2. VPS Core: PostgreSQL
    db_status = "healthy"
    db_detail = "Kết nối PostgreSQL ổn định"
    t0 = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        db_latency = round((time.perf_counter() - t0) * 1000, 1)
    except SQLAlchemyError as e:
        logger.error("Lỗi kiểm tra Database health: %s", e)
        db_status = "error"
        db_detail = "Không thể kết nối tới cơ sở dữ liệu PostgreSQL"
        db_latency = round((time.perf_counter() - t0) * 1000, 1)

    components.append(
        ServiceHealthItem(
            key="postgres",
            name="PostgreSQL Database",
            group="vps",
            status=db_status,
            latency_ms=db_latency,
            detail=db_detail,
        )
    )

    # 3. VPS Core: Redis Cache & Broker
    redis_status = "healthy"
    redis_detail = "Redis Cache & Celery Broker hoạt động tốt"
    audio_queue_len = 0
    notif_queue_len = 0
    t0 = time.perf_counter()
    try:
        r = redis.from_url(settings.redis_url, socket_timeout=2, socket_connect_timeout=2)
        r.ping()
        redis_latency = round((time.perf_counter() - t0) * 1000, 1)
        audio_queue_len = int(r.llen("audio") or 0)
        notif_queue_len = int(r.llen("notifications") or 0)
    except redis.RedisError as e:
        logger.error("Lỗi kiểm tra Redis health: %s", e)
        redis_status = "error"
        redis_detail = "Không thể kết nối tới máy chủ Redis"
        redis_latency = round((time.perf_counter() - t0) * 1000, 1)

    components.append(
        ServiceHealthItem(
            key="redis",
            name="Redis Cache & Broker",
            group="vps",
            status=redis_status,
            latency_ms=redis_latency,
            detail=redis_detail,
            meta={"audio_queue": audio_queue_len, "notifications_queue": notif_queue_len},
        )
    )

    # 4. VPS Core: MinIO Object Storage
    minio_ep = (settings.minio_endpoint or "localhost:9000").replace("http://", "").replace("https://", "")
    minio_host, _, minio_port_str = minio_ep.partition(":")
    minio_port = int(minio_port_str) if minio_port_str.isdigit() else (443 if settings.minio_secure else 9000)
    minio_ok, minio_latency = _check_tcp_endpoint(minio_host, minio_port, timeout=1.5)
    components.append(
        ServiceHealthItem(
            key="minio",
            name="MinIO Object Storage",
            group="vps",
            status="healthy" if minio_ok else "error",
            latency_ms=minio_latency,
            detail=(
                f"Lưu trữ media sẵn sàng (bucket: {settings.minio_bucket})"
                if minio_ok
                else "Không thể kết nối tới MinIO Storage trên VPS"
            ),
            meta={"endpoint": settings.minio_endpoint, "bucket": settings.minio_bucket},
        )
    )

    # 5 & 6. AI & Workers: Inspect Celery workers (RunPod GPU queue 'audio' & VPS Worker queue 'notifications')
    audio_workers: list[str] = []
    vps_workers: list[str] = []
    inspect_ok = False
    inspect_latency: float | None = None
    if redis_status == "healthy":
        t0 = time.perf_counter()
        try:
            from app.tasks.celery_app import celery_app

            active_queues = celery_app.control.inspect(timeout=1.5).active_queues() or {}
            inspect_latency = round((time.perf_counter() - t0) * 1000, 1)
            inspect_ok = True
            for worker_name, queues in active_queues.items():
                q_names = {q.get("name", "") for q in (queues or [])}
                if "audio" in q_names:
                    audio_workers.append(worker_name)
                if "notifications" in q_names or "default" in q_names or "celery" in q_names:
                    vps_workers.append(worker_name)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Không thể inspect Celery workers: %s", exc)
            inspect_latency = round((time.perf_counter() - t0) * 1000, 1)

    pending_audio_db = 0
    if db_status == "healthy":
        try:
            pending_audio_db = (
                db.query(func.count(VoiceRecord.voice_record_id))
                .filter(
                    VoiceRecord.status.in_(
                        [VoiceRecordStatus.PENDING, VoiceRecordStatus.PROCESSING]
                    )
                )
                .scalar()
                or 0
            )
        except SQLAlchemyError:
            pending_audio_db = 0

    if audio_workers:
        runpod_status = "healthy"
        runpod_detail = f"RunPod GPU online ({len(audio_workers)} worker nhận queue audio)"
    elif not inspect_ok:
        runpod_status = "error"
        runpod_detail = "Không thể kiểm tra trạng thái RunPod (Broker gián đoạn)"
    elif audio_queue_len > 0 or pending_audio_db > 0:
        runpod_status = "error"
        runpod_detail = (
            f"RunPod GPU đang offline — còn {max(audio_queue_len, pending_audio_db)} bản ghi đang chờ xử lý"
        )
    else:
        runpod_status = "degraded"
        runpod_detail = "RunPod GPU đang tắt / chế độ chờ (không có bản ghi tồn đọng)"

    components.append(
        ServiceHealthItem(
            key="runpod_stt",
            name="RunPod GPU Worker (PhoWhisper STT)",
            group="ai_workers",
            status=runpod_status,
            latency_ms=inspect_latency,
            detail=runpod_detail,
            meta={
                "workers": len(audio_workers),
                "queue_depth": audio_queue_len,
                "pending_records": pending_audio_db,
            },
        )
    )

    if vps_workers:
        vps_w_status = "healthy"
        vps_w_detail = f"Đang chạy ({len(vps_workers)} worker xử lý thông báo & tác vụ nền)"
    elif not inspect_ok:
        vps_w_status = "error"
        vps_w_detail = "Không thể kiểm tra VPS Worker"
    else:
        vps_w_status = "degraded"
        vps_w_detail = "Không phát hiện Celery Worker hoạt động trên VPS"

    components.append(
        ServiceHealthItem(
            key="vps_worker",
            name="VPS Celery Worker (Notifications)",
            group="ai_workers",
            status=vps_w_status,
            latency_ms=inspect_latency,
            detail=vps_w_detail,
            meta={"workers": len(vps_workers), "queue_depth": notif_queue_len},
        )
    )

    # 7. AI: Local AI Extraction (PyTorch LSTM + Rule-based Conflict Resolution)
    extraction_ready = False
    extraction_detail = "Chưa tải được mô hình trích xuất PyTorch LSTM cục bộ"
    try:
        from app.services import extraction_service

        extraction_ready = hasattr(extraction_service, "LSTMClassifier")
        if extraction_ready:
            extraction_detail = "Mô hình trích xuất nội bộ (PyTorch LSTM + Rule-based) sẵn sàng"
    except Exception as exc:  # noqa: BLE001
        logger.warning("Không thể kiểm tra Local AI Extraction: %s", exc)

    components.append(
        ServiceHealthItem(
            key="local_ai_extraction",
            name="Local AI Extraction (PyTorch LSTM)",
            group="ai_workers",
            status="healthy" if extraction_ready else "degraded",
            latency_ms=None,
            detail=extraction_detail,
            meta={"engine": "PyTorch LSTM + Rule-based", "ready": extraction_ready},
        )
    )

    # 8. External: Firebase Cloud Messaging (FCM)
    fcm_path = (settings.firebase_credentials_path or "").strip()
    fcm_ok = bool(fcm_path) and os.path.exists(fcm_path)
    components.append(
        ServiceHealthItem(
            key="firebase_fcm",
            name="Firebase Cloud Messaging (FCM)",
            group="external",
            status="healthy" if fcm_ok else "degraded",
            latency_ms=None,
            detail=(
                "Sẵn sàng gửi thông báo đẩy tới ứng dụng di động"
                if fcm_ok
                else "Chưa cấu hình hoặc thiếu tệp credentials Firebase"
            ),
            meta={"configured": fcm_ok},
        )
    )

    # 9. External: Gmail SMTP
    smtp_configured = bool((settings.smtp_username or "").strip() and (settings.smtp_password or "").strip())
    components.append(
        ServiceHealthItem(
            key="gmail_smtp",
            name="Gmail SMTP (Email OTP)",
            group="external",
            status="healthy" if smtp_configured else "degraded",
            latency_ms=None,
            detail=(
                f"Đã cấu hình gửi email OTP qua {settings.smtp_host}:{settings.smtp_port}"
                if smtp_configured
                else "Chưa cấu hình tài khoản Gmail SMTP"
            ),
            meta={"host": settings.smtp_host, "port": settings.smtp_port, "configured": smtp_configured},
        )
    )

    # Compute overall status
    statuses = {c.status for c in components}
    if "error" in statuses:
        overall = "error"
    elif "degraded" in statuses:
        overall = "degraded"
    else:
        overall = "healthy"

    return SystemHealthStats(
        overall_status=overall,
        database_status=db_status,
        redis_status=redis_status,
        api_status="healthy",
        server_time=datetime.now(UTC),
        components=components,
    )
