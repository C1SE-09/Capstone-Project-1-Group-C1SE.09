"""Proxy kiểm tra và tải bản cập nhật APK từ GitHub Releases (hỗ trợ Private Repo)."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path
from fastapi.responses import StreamingResponse

from app.config import settings
from app.core.security import get_current_user
from app.models.user import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/app-updates", tags=["app-updates"])

_RELEASE_CACHE_TTL = 120.0
_release_cache: dict[str, Any] = {"expires_at": 0.0, "payload": None}


def _github_headers(accept: str = "application/vnd.github+json") -> dict[str, str]:
    headers = {
        "Accept": accept,
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "KinderLog-Backend-Updater",
    }
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    return headers


def _parse_latest_release(raw: dict[str, Any]) -> dict[str, Any]:
    tag_name = str(raw.get("tag_name") or "").strip()
    version = tag_name.lstrip("vV").strip()
    assets = raw.get("assets") or []
    apk_asset = next(
        (
            a
            for a in assets
            if isinstance(a, dict) and str(a.get("name") or "").lower().endswith(".apk")
        ),
        None,
    )
    if apk_asset is None:
        raise HTTPException(
            status_code=404,
            detail="Chưa có tệp cài đặt APK trong bản phát hành mới nhất.",
        )

    asset_id = int(apk_asset["id"])
    return {
        "version": version,
        "tag_name": tag_name,
        "release_notes": str(raw.get("body") or "").strip(),
        "asset_id": asset_id,
        "file_name": str(apk_asset.get("name") or "KinderLog.apk"),
        "file_size": int(apk_asset.get("size") or 0),
        "published_at": raw.get("published_at"),
        "download_url": f"/api/app-updates/download/{asset_id}",
    }


async def _fetch_latest_release() -> dict[str, Any]:
    if not settings.github_token.strip():
        raise HTTPException(
            status_code=503,
            detail="Chưa cấu hình kết nối cập nhật ứng dụng trên máy chủ.",
        )

    now = time.monotonic()
    cached = _release_cache.get("payload")
    if cached is not None and now < float(_release_cache.get("expires_at", 0.0)):
        return cached

    url = f"https://api.github.com/repos/{settings.github_repo}/releases/latest"
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, headers=_github_headers())
    except httpx.HTTPError as exc:
        logger.warning("[AppUpdates] Lỗi kết nối GitHub Releases: %s", exc)
        raise HTTPException(
            status_code=502,
            detail="Không thể kết nối máy chủ phát hành ứng dụng.",
        ) from exc

    if resp.status_code == 404:
        raise HTTPException(
            status_code=404,
            detail="Chưa có bản phát hành nào trên hệ thống.",
        )
    if resp.status_code >= 400:
        logger.warning(
            "[AppUpdates] GitHub API trả mã %s: %s", resp.status_code, resp.text[:200]
        )
        raise HTTPException(
            status_code=502,
            detail="Không thể kiểm tra phiên bản mới lúc này.",
        )

    payload = _parse_latest_release(resp.json())
    _release_cache["payload"] = payload
    _release_cache["expires_at"] = now + _RELEASE_CACHE_TTL
    return payload


@router.get(
    "/latest",
    summary="Kiểm tra phiên bản APK mới nhất từ GitHub Releases",
)
async def get_latest_app_update(
    _current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return await _fetch_latest_release()


@router.get(
    "/download/{asset_id}",
    summary="Tải file APK cập nhật qua Backend Proxy",
)
async def download_app_update(
    asset_id: int = Path(..., ge=1),
    _current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    if not settings.github_token.strip():
        raise HTTPException(
            status_code=503,
            detail="Chưa cấu hình kết nối cập nhật ứng dụng trên máy chủ.",
        )

    asset_url = (
        f"https://api.github.com/repos/{settings.github_repo}/releases/assets/{asset_id}"
    )
    client = httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=15.0), follow_redirects=True)
    req = client.build_request(
        "GET",
        asset_url,
        headers=_github_headers("application/octet-stream"),
    )
    try:
        resp = await client.send(req, stream=True)
    except httpx.HTTPError as exc:
        await client.aclose()
        logger.warning("[AppUpdates] Lỗi stream APK asset %s: %s", asset_id, exc)
        raise HTTPException(
            status_code=502,
            detail="Không thể tải tệp cài đặt lúc này.",
        ) from exc

    if resp.status_code >= 400:
        await resp.aclose()
        await client.aclose()
        raise HTTPException(
            status_code=404 if resp.status_code == 404 else 502,
            detail="Không tìm thấy tệp cài đặt ứng dụng.",
        )

    headers: dict[str, str] = {
        "Content-Disposition": f'attachment; filename="KinderLog-{asset_id}.apk"',
    }
    content_length = resp.headers.get("content-length")
    if content_length:
        headers["Content-Length"] = content_length

    async def _iter_bytes():
        try:
            async for chunk in resp.aiter_bytes(chunk_size=65536):
                yield chunk
        finally:
            await resp.aclose()
            await client.aclose()

    return StreamingResponse(
        _iter_bytes(),
        media_type="application/vnd.android.package-archive",
        headers=headers,
    )
