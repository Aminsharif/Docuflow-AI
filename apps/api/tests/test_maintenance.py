"""Maintenance endpoint tests for scheduled n8n workflows."""

from collections.abc import Callable

from fastapi import FastAPI
from tests.helpers import client_for

BASE = "/api/v1"


async def test_demo_cleanup_requires_maintenance_token(
    auth_app_factory: Callable[..., FastAPI],
) -> None:
    app = auth_app_factory(maintenance_token="maintenance-test-token")
    async with client_for(app) as client:
        missing = await client.post(f"{BASE}/automation/maintenance/demo-cleanup")
        wrong = await client.post(
            f"{BASE}/automation/maintenance/demo-cleanup",
            headers={"X-Maintenance-Token": "wrong"},
        )
        accepted = await client.post(
            f"{BASE}/automation/maintenance/demo-cleanup",
            headers={"X-Maintenance-Token": "maintenance-test-token"},
        )

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert accepted.status_code == 200
    assert accepted.json()["cleaned"] == 0


async def test_demo_cleanup_is_disabled_without_token_config(
    auth_app_factory: Callable[..., FastAPI],
) -> None:
    app = auth_app_factory(maintenance_token=None)
    async with client_for(app) as client:
        response = await client.post(
            f"{BASE}/automation/maintenance/demo-cleanup",
            headers={"X-Maintenance-Token": "anything"},
        )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "maintenance_disabled"
