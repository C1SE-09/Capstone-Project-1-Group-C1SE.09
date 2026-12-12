import logging
import secrets
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import redis
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import settings
from app.core.database import get_db
from app.models.user import User, UserStatus

logger = logging.getLogger(__name__)

# Cấu hình Token & Phiên
SECRET_KEY = getattr(settings, "jwt_secret_key", "kinderlog-secret")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_SECONDS = 2 * 24 * 60 * 60  # 2 ngày (172.800 giây)
REFRESH_TOKEN_EXPIRE_SECONDS = 30 * 24 * 60 * 60  # 30 ngày (Sliding Window, 2.592.000 giây)
MAX_CONCURRENT_DEVICES = 4

KEY_SESSION_PREFIX = "session:"
KEY_USER_SESSIONS_PREFIX = "user_sessions:"

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

_redis_client: redis.Redis | None = None
_SESSION_TOUCH_INTERVAL_SECONDS = 60.0
_session_touch_timestamps: dict[str, float] = {}


def get_redis_client() -> redis.Redis:
    """Trả về Redis client singleton dùng chung ConnectionPool."""
    global _redis_client
    if _redis_client is None:
        _redis_client = redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_timeout=3.0,
            socket_connect_timeout=3.0,
            max_connections=50,
        )
    return _redis_client


def is_user_active(user: User) -> bool:
    """Kiểm tra trạng thái tài khoản người dùng còn hoạt động hay không."""
    user_status = getattr(user, "status", UserStatus.ACTIVE)
    if user_status is None:
        return True
    if isinstance(user_status, UserStatus):
        return user_status == UserStatus.ACTIVE
    if isinstance(user_status, str):
        return user_status.lower() == UserStatus.ACTIVE.value
    return True


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_access_token(user_id: str, role: str, session_id: str | None = None) -> str:
    now = int(time.time())
    expire = now + ACCESS_TOKEN_EXPIRE_SECONDS
    payload = {
        "sub": str(user_id),
        "role": role,
        "session_id": str(session_id) if session_id else None,
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


# ─── QUẢN LÝ PHIÊN TRÊN REDIS (TỐI ĐA 4 MÁY - ĐÁ MÁY CŨ NHẤT LRU) ───────────
def create_session(user_id: str, role: str, device_id: str, device_name: str) -> dict[str, Any]:
    client = get_redis_client()
    user_id_str = str(user_id)
    device_id_clean = (device_id or "default_device").strip()
    device_name_clean = (device_name or "Thiết bị không rõ").strip()
    user_sessions_key = f"{KEY_USER_SESSIONS_PREFIX}{user_id_str}"
    # Mili-giây chứ không phải giây: score theo giây bị hoà khi nhiều máy đăng nhập
    # trong cùng một giây, Redis bèn xếp theo session_id (UUID ngẫu nhiên) nên đá
    # nhầm máy khoẻ thay vì máy cũ nhất.
    now_ts = int(time.time() * 1000)

    # 1. Phiên cũ của CÙNG thiết bị: không xoá ngay.
    #    Nếu xoá ngay, thì đăng nhập ở tab/trình duyệt này sẽ giết phiên của
    #    tab khác đang mở cùng trình duyệt -> tab đó bị 401 liên tục và bị đá
    #    ra khỏi trang. Thay vào đó đánh dấu score = 0 (rất cũ) để LRU dọn
    #    khi vượt giới hạn 4 thiết bị.
    existing_sessions = client.zrange(user_sessions_key, 0, -1)
    for old_sid in existing_sessions:
        old_key = f"{KEY_SESSION_PREFIX}{old_sid}"
        if client.hget(old_key, "device_id") == device_id_clean:
            client.zadd(user_sessions_key, {old_sid: 0})

    # 2. Dọn rác các entry cũ trong ZSET (session đã bị xoá nhưng còn sót trong
    #    ZSET) để zcard không bị phình to -> gây đá nhầm phiên đang dùng.
    for stale_sid in client.zrange(user_sessions_key, 0, -1):
        if not client.exists(f"{KEY_SESSION_PREFIX}{stale_sid}"):
            client.zrem(user_sessions_key, stale_sid)

    # 3. Vượt quá 4 thiết bị -> Đá thiết bị ít hoạt động nhất.
    #    Score của mỗi session là thời điểm HOẠT ĐỘNG gần nhất (được cập nhật
    #    mỗi khi người dùng gọi API), không phải thời điểm đăng nhập. Nhờ vậy
    #    phiên đang dùng (web) không bị đá chỉ vì có máy khác đăng nhập sau.
    while client.zcard(user_sessions_key) >= MAX_CONCURRENT_DEVICES:
        oldest = client.zrange(user_sessions_key, 0, 0)
        if not oldest:
            break
        client.delete(f"{KEY_SESSION_PREFIX}{oldest[0]}")
        client.zrem(user_sessions_key, oldest[0])

    # 4. Tạo phiên mới với TTL 30 ngày
    session_id = str(uuid.uuid4())
    refresh_token = secrets.token_urlsafe(48)
    session_key = f"{KEY_SESSION_PREFIX}{session_id}"

    client.hset(
        session_key,
        mapping={
            "session_id": session_id,
            "user_id": user_id_str,
            "role": role,
            "device_id": device_id_clean,
            "device_name": device_name_clean,
            "refresh_token": refresh_token,
            "prev_refresh_token": "",
            "prev_rotated_at": "0",
            "last_active_at": datetime.now(UTC).isoformat(),
        },
    )
    client.expire(session_key, REFRESH_TOKEN_EXPIRE_SECONDS)
    client.zadd(user_sessions_key, {session_id: now_ts})

    access_token = create_access_token(user_id=user_id_str, role=role, session_id=session_id)
    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "session_id": session_id,
    }


def refresh_session(session_id: str, refresh_token: str) -> dict[str, Any]:
    client = get_redis_client()
    session_key = f"{KEY_SESSION_PREFIX}{session_id}"
    data = client.hgetall(session_key)

    if not data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên làm việc đã hết hạn. Vui lòng đăng nhập lại.",
        )

    current_refresh = data.get("refresh_token", "")
    prev_refresh = data.get("prev_refresh_token", "")
    try:
        prev_rotated_at = float(data.get("prev_rotated_at", "0"))
    except (ValueError, TypeError):
        prev_rotated_at = 0.0

    now = time.time()
    now_ts = int(now * 1000)

    is_current = secrets.compare_digest(current_refresh, refresh_token) if current_refresh else False
    is_prev_valid = (
        not is_current
        and bool(prev_refresh)
        and secrets.compare_digest(prev_refresh, refresh_token)
        and (now - prev_rotated_at) < 60.0  # 60s grace period cho request đồng thời
    )

    if not is_current and not is_prev_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên làm việc đã hết hạn. Vui lòng đăng nhập lại.",
        )

    user_id = data["user_id"]
    role = data["role"]

    # Nếu khớp prev_refresh trong thời gian grace period (race condition giữa 2 request song song)
    if is_prev_valid:
        logger.info(
            "Session %s: chấp nhận refresh token trước đó trong thời gian ân hạn 60s.",
            session_id,
        )
        new_access = create_access_token(user_id=user_id, role=role, session_id=session_id)
        return {
            "access_token": new_access,
            "refresh_token": current_refresh,
            "session_id": session_id,
            "token_type": "bearer",
        }

    # Trường hợp bình thường (is_current): Xoay refresh token mới và lưu lại token cũ vào prev
    new_refresh = secrets.token_urlsafe(48)

    # Gia hạn thêm 30 ngày (Sliding Window)
    client.hset(
        session_key,
        mapping={
            "refresh_token": new_refresh,
            "prev_refresh_token": current_refresh,
            "prev_rotated_at": str(now),
            "last_active_at": datetime.now(UTC).isoformat(),
        },
    )
    client.expire(session_key, REFRESH_TOKEN_EXPIRE_SECONDS)
    client.zadd(f"{KEY_USER_SESSIONS_PREFIX}{user_id}", {session_id: now_ts})

    new_access = create_access_token(user_id=user_id, role=role, session_id=session_id)
    return {
        "access_token": new_access,
        "refresh_token": new_refresh,
        "session_id": session_id,
        "token_type": "bearer",
    }


def validate_session(session_id: str) -> bool:
    try:
        return bool(get_redis_client().exists(f"{KEY_SESSION_PREFIX}{session_id}"))
    except redis.RedisError as e:
        logger.error("Lỗi kiểm tra session trên Redis (fail-closed): %s", e)
        return False


def touch_session(session_id: str, user_id: str | None = None) -> None:
    """Đánh dấu phiên vừa được dùng -> cập nhật score LRU.

    Score của session là thời điểm hoạt động gần nhất. Khi vượt giới hạn
    4 thiết bị, hệ thống đá phiên có score nhỏ nhất (lâu không dùng nhất).
    Nếu không cập nhật score, phiên đang mở trên web sẽ bị đá chỉ vì có
    máy khác đăng nhập sau -> người dùng bị đăng xuất oan.
    Throttle theo khoảng 60s để tránh ghi Redis AOF trên mọi request.
    """
    now = time.monotonic()
    last_touched = _session_touch_timestamps.get(session_id)
    if last_touched is not None and (now - last_touched) < _SESSION_TOUCH_INTERVAL_SECONDS:
        return

    if len(_session_touch_timestamps) > 5000:
        cutoff = now - _SESSION_TOUCH_INTERVAL_SECONDS
        stale_keys = [k for k, ts in _session_touch_timestamps.items() if ts < cutoff]
        for k in stale_keys:
            _session_touch_timestamps.pop(k, None)

    _session_touch_timestamps[session_id] = now

    try:
        client = get_redis_client()
        session_key = f"{KEY_SESSION_PREFIX}{session_id}"
        uid = user_id or client.hget(session_key, "user_id")
        if not uid:
            return
        client.zadd(f"{KEY_USER_SESSIONS_PREFIX}{uid}", {session_id: int(time.time() * 1000)})
    except Exception as e:  # noqa: BLE001 - cập nhật LRU không được làm hỏng request
        logger.warning("Lỗi cập nhật hoạt động session: %s", e)


def revoke_session(session_id: str) -> None:
    _session_touch_timestamps.pop(session_id, None)
    try:
        client = get_redis_client()
        session_key = f"{KEY_SESSION_PREFIX}{session_id}"
        user_id = client.hget(session_key, "user_id")
        client.delete(session_key)
        if user_id:
            client.zrem(f"{KEY_USER_SESSIONS_PREFIX}{user_id}", session_id)
    except redis.RedisError as e:
        logger.error("Lỗi khi revoke session: %s", e)


def revoke_other_sessions(user_id: str, current_session_id: str) -> None:
    try:
        client = get_redis_client()
        user_sessions_key = f"{KEY_USER_SESSIONS_PREFIX}{user_id}"
        for sid in client.zrange(user_sessions_key, 0, -1):
            if sid != current_session_id:
                client.delete(f"{KEY_SESSION_PREFIX}{sid}")
                client.zrem(user_sessions_key, sid)
    except redis.RedisError as e:
        logger.error("Lỗi khi revoke other sessions: %s", e)


def revoke_all_user_sessions(user_id: str) -> None:
    """Thu hồi toàn bộ phiên đăng nhập của người dùng trên mọi thiết bị."""
    try:
        client = get_redis_client()
        user_sessions_key = f"{KEY_USER_SESSIONS_PREFIX}{user_id}"
        for sid in client.zrange(user_sessions_key, 0, -1):
            client.delete(f"{KEY_SESSION_PREFIX}{sid}")
        client.delete(user_sessions_key)
    except redis.RedisError as e:
        logger.error("Lỗi khi revoke toàn bộ session của user %s: %s", user_id, e)


# ─── XÁC THỰC CURRENT USER ──────────────────────────────────────────────────
def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Không thể xác thực thông tin đăng nhập",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        session_id = payload.get("session_id")

        if user_id is None:
            raise credentials_exception

        # Nếu có session_id thì kiểm tra xem phiên còn tồn tại trên Redis không
        if session_id and not validate_session(session_id):
            raise credentials_exception

        # Đánh dấu phiên đang hoạt động để LRU đá đúng máy thật sự không dùng
        if session_id:
            touch_session(session_id, str(user_id))

        user_uuid = uuid.UUID(str(user_id))
    except (JWTError, ValueError) as exc:
        raise credentials_exception from exc

    user = db.query(User).filter(User.user_id == user_uuid).first()
    if user is None:
        raise credentials_exception
    if not is_user_active(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tài khoản đã bị khóa hoặc ngừng hoạt động. Vui lòng liên hệ quản trị viên.",
        )
    return user


def get_optional_current_user(
    token: str | None = Depends(oauth2_scheme_optional),
    db: Session = Depends(get_db),
) -> User | None:
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        session_id = payload.get("session_id")
        if user_id is None:
            return None
        if session_id and not validate_session(session_id):
            return None
        user_uuid = uuid.UUID(str(user_id))
    except (JWTError, ValueError):
        return None
    user = db.query(User).filter(User.user_id == user_uuid).first()
    if user is None or not is_user_active(user):
        return None
    return user


def require_roles(*allowed_roles: str) -> Callable:
    """Kiểm tra user hiện tại có thuộc một trong các role được phép hay không."""

    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        user_role = (
            current_user.role.value
            if hasattr(current_user.role, "value")
            else str(current_user.role)
        )
        if user_role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền truy cập",
            )
        return current_user

    return role_checker


def require_role(required_role: str) -> Callable:
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        user_role = (
            current_user.role.value
            if hasattr(current_user.role, "value")
            else str(current_user.role)
        )
        if user_role != required_role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền truy cập",
            )
        return current_user

    return role_checker


def require_any_role(*roles: str) -> Callable:
    def role_checker(current_user: User = Depends(get_current_user)) -> User:
        user_role = (
            current_user.role.value
            if hasattr(current_user.role, "value")
            else str(current_user.role)
        )
        if user_role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bạn không có quyền truy cập",
            )
        return current_user

    return role_checker
