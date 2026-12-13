"""Locust stress test for KinderLog School Admin Web APIs."""

import logging
import os
import uuid

import requests
from locust import FastHttpUser, between, events, task

logger = logging.getLogger(__name__)

_ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
_ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "123456")

_auth_state: dict[str, str | None] = {"token": None}


@events.test_start.add_listener
def on_test_start(environment, **kwargs) -> None:
    """Authenticate once before load generation and share the bearer token."""
    host = (environment.host or "https://160.191.87.202.sslip.io").rstrip("/")
    try:
        resp = requests.post(
            f"{host}/api/school-admin/login",
            json={
                "username": _ADMIN_USERNAME,
                "password": _ADMIN_PASSWORD,
                "device_id": "locust_school_admin",
                "device_name": "Locust School Admin",
            },
            timeout=15,
        )
        resp.raise_for_status()
        token = resp.json().get("access_token")
        if not token:
            raise ValueError("Missing access_token in /api/school-admin/login response")
        _auth_state["token"] = token
        logger.info("School Admin login succeeded for user '%s'", _ADMIN_USERNAME)
    except Exception as exc:
        logger.error("School Admin setup login failed: %s", exc)
        if environment.runner:
            environment.runner.quit()


@events.test_stop.add_listener
def on_test_stop(environment, **kwargs) -> None:
    """Revoke the shared School Admin session after load generation ends."""
    token = _auth_state.get("token")
    if not token:
        return
    host = (environment.host or "https://160.191.87.202.sslip.io").rstrip("/")
    try:
        requests.post(
            f"{host}/api/school-admin/logout",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
    except Exception as exc:
        logger.warning("School Admin teardown logout failed: %s", exc)


class SchoolAdminUser(FastHttpUser):
    """Simulates School Admin mixed read and self-cleaning CRUD traffic."""

    weight = 1
    wait_time = between(1.0, 2.5)

    def _headers(self) -> dict[str, str]:
        token = _auth_state.get("token") or ""
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
        }

    @task(1)
    def list_teachers(self) -> None:
        self.client.get("/api/admin/teachers", headers=self._headers())

    @task(1)
    def list_classes(self) -> None:
        self.client.get("/api/admin/classes", headers=self._headers())

    @task(1)
    def list_parents(self) -> None:
        self.client.get("/api/admin/parents", headers=self._headers())

    @task(1)
    def list_children(self) -> None:
        self.client.get("/api/admin/children", headers=self._headers())

    @task(1)
    def list_schedules(self) -> None:
        self.client.get("/api/admin/schedules", headers=self._headers())

    @task(1)
    def list_time_slots(self) -> None:
        self.client.get("/api/admin/time-slots", headers=self._headers())

    @task(1)
    def list_rooms(self) -> None:
        self.client.get("/api/admin/rooms", headers=self._headers())

    @task(1)
    def child_crud_lifecycle(self) -> None:
        headers = self._headers()
        with self.client.post(
            "/api/admin/children",
            json={
                "full_name": f"LOCUST_TEST_{uuid.uuid4().hex[:8]}",
                "nickname": "LocustStress",
                "gender": "male",
                "date_of_birth": "2022-05-15",
                "status": "enrolled",
            },
            headers=headers,
            catch_response=True,
        ) as create_resp:
            if create_resp.status_code != 201:
                create_resp.failure(f"Expected 201, got {create_resp.status_code}")
                return
            child_id = create_resp.json().get("id")
            if not child_id:
                create_resp.failure("Missing id in create child response")
                return

        self.client.put(
            f"/api/admin/children/{child_id}",
            json={"nickname": "LocustUpdated", "care_notes": "Stress test auto cleanup"},
            headers=headers,
            name="/api/admin/children/[id]",
        )
        self.client.delete(
            f"/api/admin/children/{child_id}",
            headers=headers,
            name="/api/admin/children/[id]",
        )
