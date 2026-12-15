"""API auth and health smoke tests (no full pipeline)."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

# Ensure a key exists before importing the app module's dependency path.
os.environ.setdefault("RUN_API_KEY", "test-run-key")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:5173")

from pulse.api import app  # noqa: E402


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


def test_health_ok(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["service"] == "groww-weekly-review-pulse"


def test_runs_requires_api_key(client: TestClient) -> None:
    response = client.post("/runs", json={"weeks": 10})
    assert response.status_code == 401


def test_runs_rejects_bad_key(client: TestClient) -> None:
    response = client.post(
        "/runs",
        json={"weeks": 10},
        headers={"X-API-KEY": "wrong"},
    )
    assert response.status_code == 401


def test_pulse_latest_or_404(client: TestClient) -> None:
    response = client.get("/pulse/latest")
    assert response.status_code in {200, 404}


def test_pulse_latest_seeds_demo_fixture(client: TestClient, tmp_path, monkeypatch) -> None:
    from pulse import api as api_mod

    monkeypatch.setattr(api_mod, "OUTPUT_DIR", tmp_path)
    response = client.get("/pulse/latest")
    assert response.status_code == 200
    body = response.json()
    assert body.get("is_demo_fixture") is True
    assert body.get("review_count", 0) > 0
    assert (tmp_path / "pulse_latest.json").exists()


def test_deliver_email_requires_api_key(client: TestClient) -> None:
    response = client.post("/deliver/email", json={"dry_run": True})
    assert response.status_code == 401


def test_deliver_email_rejects_bad_key(client: TestClient) -> None:
    response = client.post(
        "/deliver/email",
        json={"dry_run": True},
        headers={"X-API-KEY": "wrong"},
    )
    assert response.status_code == 401
