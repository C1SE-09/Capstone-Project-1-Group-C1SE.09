"""Locust stress test for KinderLog Flutter Mobile App (50% Teacher + 50% Parent)."""

import logging
import os

import requests
from locust import FastHttpUser, between, events, task

logger = logging.getLogger(__name__)

_TEACHER_USERNAME = os.getenv("TEACHER_USERNAME", "comai")
_TEACHER_PASSWORD = os.getenv("TEACHER_PASSWORD", "123456")
_PARENT_USERNAME = os.getenv("PARENT_USERNAME", "tuan")
_PARENT_PASSWORD = os.getenv("PARENT_PASSWORD", "123456")

_mobile_state: dict[str, str | None] = {
    "teacher_token": None,
    "teacher_id": None,
    "class_id": None,
    "parent_token": None,
    "parent_id": None,
    "child_id": None,
}


def _extract_first_value(data: object, key: str) -> str | None:
    """Recursively find the first non-empty string value for a given key in JSON."""
    if isinstance(data, dict):
        if key in data and data[key]:
            return str(data[key])
        for v in data.values():
            found = _extract_first_value(v, key)
            if found:
                return found
    elif isinstance(data, list):
        for item in data:
            found = _extract_first_value(item, key)
            if found:
                return found
    return None


@events.test_start.add_listener
def on_test_start(environment, **kwargs) -> None:
    """Authenticate Teacher and Parent accounts once and discover IDs for load tasks."""
    host = (environment.host or "https://160.191.87.202.sslip.io").rstrip("/")
    try:
        t_resp = requests.post(
            f"{host}/api/auth/login",
            json={
                "username": _TEACHER_USERNAME,
                "password": _TEACHER_PASSWORD,
                "device_id": "locust_mobile_teacher",
                "device_name": "Locust Flutter Teacher",
            },
            timeout=15,
        )
        t_resp.raise_for_status()
        t_json = t_resp.json()
        _mobile_state["teacher_token"] = t_json.get("access_token")
        _mobile_state["teacher_id"] = t_json.get("teacher_id")
        if not _mobile_state["teacher_token"] or not _mobile_state["teacher_id"]:
            raise ValueError("Missing teacher access_token or teacher_id")

        cls_resp = requests.get(
            f"{host}/api/teacher/{_mobile_state['teacher_id']}/classes",
            headers={"Authorization": f"Bearer {_mobile_state['teacher_token']}"},
            timeout=15,
        )
        if cls_resp.ok:
            _mobile_state["class_id"] = _extract_first_value(cls_resp.json(), "class_id")

        p_resp = requests.post(
            f"{host}/api/auth/login",
            json={
                "username": _PARENT_USERNAME,
                "password": _PARENT_PASSWORD,
                "device_id": "locust_mobile_parent",
                "device_name": "Locust Flutter Parent",
            },
            timeout=15,
        )
        p_resp.raise_for_status()
        p_json = p_resp.json()
        _mobile_state["parent_token"] = p_json.get("access_token")
        _mobile_state["parent_id"] = p_json.get("parent_id")
        if not _mobile_state["parent_token"] or not _mobile_state["parent_id"]:
            raise ValueError("Missing parent access_token or parent_id")

        ch_resp = requests.get(
            f"{host}/api/parent/{_mobile_state['parent_id']}/children",
            headers={"Authorization": f"Bearer {_mobile_state['parent_token']}"},
            timeout=15,
        )
        if ch_resp.ok:
            _mobile_state["child_id"] = _extract_first_value(ch_resp.json(), "child_id")

        logger.info(
            "Mobile setup ok: teacher_id=%s class_id=%s parent_id=%s child_id=%s",
            _mobile_state["teacher_id"],
            _mobile_state["class_id"],
            _mobile_state["parent_id"],
            _mobile_state["child_id"],
        )
    except Exception as exc:
        logger.error("Mobile setup login failed: %s", exc)
        if environment.runner:
            environment.runner.quit()


@events.test_stop.add_listener
def on_test_stop(environment, **kwargs) -> None:
    """Revoke Teacher and Parent sessions when test stops."""
    host = (environment.host or "https://160.191.87.202.sslip.io").rstrip("/")
    for role_key in ("teacher_token", "parent_token"):
        token = _mobile_state.get(role_key)
        if not token:
            continue
        try:
            requests.post(
                f"{host}/api/auth/logout",
                headers={"Authorization": f"Bearer {token}"},
                timeout=10,
            )
        except Exception as exc:
            logger.warning("Mobile teardown logout (%s) failed: %s", role_key, exc)


class TeacherUser(FastHttpUser):
    """Simulates Flutter Mobile App Teacher user flow (50% traffic)."""

    weight = 1
    wait_time = between(0.2, 0.5)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {_mobile_state.get('teacher_token') or ''}",
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
        }

    @task
    def get_teacher_profile(self) -> None:
        tid = _mobile_state.get("teacher_id")
        if tid:
            self.client.get(
                f"/api/teacher/{tid}",
                headers=self._headers(),
                name="/api/teacher/[id]",
            )

    @task
    def get_teacher_classes(self) -> None:
        tid = _mobile_state.get("teacher_id")
        if tid:
            self.client.get(
                f"/api/teacher/{tid}/classes",
                headers=self._headers(),
                name="/api/teacher/[id]/classes",
            )

    @task
    def get_class_dashboard(self) -> None:
        cid = _mobile_state.get("class_id")
        if cid:
            self.client.get(
                f"/api/class/{cid}/dashboard",
                headers=self._headers(),
                name="/api/class/[id]/dashboard",
            )

    @task
    def get_class_activities(self) -> None:
        cid = _mobile_state.get("class_id")
        if cid:
            self.client.get(
                f"/api/class/{cid}/activities",
                headers=self._headers(),
                name="/api/class/[id]/activities",
            )


class ParentUser(FastHttpUser):
    """Simulates Flutter Mobile App Parent user flow (50% traffic)."""

    weight = 1
    wait_time = between(0.2, 0.5)
    _last_report_id: str | None = None

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {_mobile_state.get('parent_token') or ''}",
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
        }

    @task(2)
    def get_parent_profile(self) -> None:
        pid = _mobile_state.get("parent_id")
        if pid:
            self.client.get(
                f"/api/parent/{pid}",
                headers=self._headers(),
                name="/api/parent/[id]",
            )

    @task(2)
    def get_parent_children(self) -> None:
        pid = _mobile_state.get("parent_id")
        if pid:
            self.client.get(
                f"/api/parent/{pid}/children",
                headers=self._headers(),
                name="/api/parent/[id]/children",
            )

    @task(2)
    def get_child_reports(self) -> None:
        cid = _mobile_state.get("child_id")
        if not cid:
            return
        resp = self.client.get(
            f"/api/child/{cid}/reports",
            headers=self._headers(),
            name="/api/child/[id]/reports",
        )
        if resp.status_code == 200:
            rid = _extract_first_value(resp.json(), "report_id")
            if rid:
                self._last_report_id = rid

    @task(1)
    def mark_report_read(self) -> None:
        if self._last_report_id:
            self.client.post(
                f"/api/parent/reports/{self._last_report_id}/read",
                headers=self._headers(),
                name="/api/parent/reports/[id]/read",
            )
