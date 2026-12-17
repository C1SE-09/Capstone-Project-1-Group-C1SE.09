from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api import app_updates
from app.core.security import get_current_user
from app.main import app


def _dummy_user():
    return SimpleNamespace(user_id="00000000-0000-0000-0000-000000000001", role="parent")


def test_latest_update_requires_auth():
    app.dependency_overrides.clear()
    client = TestClient(app)
    res = client.get("/api/app-updates/latest")
    assert res.status_code in (401, 403)


def test_latest_update_returns_503_when_token_missing(monkeypatch):
    app_updates._release_cache["payload"] = None
    app_updates._release_cache["expires_at"] = 0.0
    monkeypatch.setattr(app_updates.settings, "github_token", "")
    app.dependency_overrides[get_current_user] = _dummy_user
    try:
        client = TestClient(app)
        res = client.get("/api/app-updates/latest")
        assert res.status_code == 503
    finally:
        app.dependency_overrides.clear()


def test_latest_update_returns_apk_metadata(monkeypatch):
    app_updates._release_cache["payload"] = None
    app_updates._release_cache["expires_at"] = 0.0
    monkeypatch.setattr(app_updates.settings, "github_token", "ghp_test_token")

    class _FakeResp:
        status_code = 200
        text = ""

        def json(self):
            return {
                "tag_name": "v1.0.42",
                "body": "Sửa lỗi thông báo và thêm tính năng mới",
                "published_at": "2026-12-17T12:00:00Z",
                "assets": [
                    {"id": 98765, "name": "KinderLog-v1.0.42.apk", "size": 52428800}
                ],
            }

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            assert headers["Authorization"] == "Bearer ghp_test_token"
            return _FakeResp()

    monkeypatch.setattr(app_updates.httpx, "AsyncClient", _FakeAsyncClient)
    app.dependency_overrides[get_current_user] = _dummy_user
    try:
        client = TestClient(app)
        res = client.get("/api/app-updates/latest")
        assert res.status_code == 200
        body = res.json()
        assert body["version"] == "1.0.42"
        assert body["asset_id"] == 98765
        assert body["file_name"] == "KinderLog-v1.0.42.apk"
        assert body["file_size"] == 52428800
        assert body["download_url"] == "/api/app-updates/download/98765"
    finally:
        app.dependency_overrides.clear()


def test_simplify_release_notes_cleans_github_changelog():
    raw = """## What's Changed
* feat: Đồng bộ thông báo chat ở chuông by @user1 in https://github.com/org/repo/pull/12
* fix(stt): Chống ảo giác khi không có âm thanh by @user2 in https://github.com/org/repo/pull/13
* Merge pull request #14 from org/branch
* Thêm thông tin phụ huynh và nút gọi điện by @user1 in https://github.com/org/repo/pull/15
* Cập nhật giao diện chuông tổng quan by @user3 in https://github.com/org/repo/pull/16
* Sửa thêm chi tiết nhỏ thứ 5 by @user1 in https://github.com/org/repo/pull/17

## New Contributors
* @user3 made their first contribution in https://github.com/org/repo/pull/16

**Full Changelog**: https://github.com/org/repo/compare/v1.0.37...v1.0.38
"""
    cleaned = app_updates._simplify_release_notes(raw)
    lines = cleaned.splitlines()
    assert len(lines) == 4
    assert "What's Changed" not in cleaned
    assert "https://" not in cleaned
    assert "@user" not in cleaned
    assert "feat:" not in cleaned
    assert lines[0] == "• Đồng bộ thông báo chat ở chuông"
    assert lines[1] == "• Chống ảo giác khi không có âm thanh"
