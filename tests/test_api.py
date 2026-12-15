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


def test_default_export_prefers_demo_over_tiny_sample(tmp_path, monkeypatch) -> None:
    from pulse import api as api_mod

    missing_raw = tmp_path / "missing_raw.csv"
    demo = tmp_path / "demo.csv"
    sample = tmp_path / "sample.csv"
    demo.write_text("review_id,rating,text,reviewed_at\n1,5,ok,2026-12-01\n", encoding="utf-8")
    sample.write_text("review_id,rating,text,reviewed_at\n1,1,bad,2026-12-01\n", encoding="utf-8")
    monkeypatch.setattr(api_mod, "DEFAULT_EXPORT", missing_raw)
    monkeypatch.setattr(api_mod, "DEMO_EXPORT", demo)
    monkeypatch.setattr(api_mod, "SAMPLE_EXPORT", sample)
    assert api_mod._default_export_path() == demo


def _isolate_run_store(tmp_path, monkeypatch) -> None:
    """Keep API tests from writing into the live output/run_history.json."""
    from pulse import run_store

    store = tmp_path / "run_history.json"
    monkeypatch.setattr(run_store, "_default_path", lambda: store)


def test_runs_accepts_custom_period_for_short_windows(client: TestClient, tmp_path, monkeypatch) -> None:
    """2w/4w chips send period_start/period_end; API must accept them."""
    from pulse import api as api_mod

    _isolate_run_store(tmp_path, monkeypatch)
    monkeypatch.setattr(api_mod, "OUTPUT_DIR", tmp_path / "output")
    (tmp_path / "output").mkdir()

    export = tmp_path / "export.csv"
    export.write_text(
        "review_id,rating,title,text,reviewed_at,app_version\n"
        "r1,2,KYC stuck,Account opening is stuck on KYC verification after I submitted PAN details today.,2026-12-10,1.0\n"
        "r2,1,Withdraw slow,Withdrawal to my bank is still pending and the payment status has not changed yet.,2026-12-12,1.0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(api_mod, "DEFAULT_EXPORT", export)
    monkeypatch.setattr(api_mod, "DEMO_EXPORT", export)
    monkeypatch.setattr(api_mod, "SAMPLE_EXPORT", export)

    started = {"count": 0}

    def _fake_execute(run_id: str, request) -> None:  # noqa: ANN001
        started["count"] += 1
        from pulse import run_store

        run_store.update_run(run_id, status="succeeded", success=True, stage="done", reason="")

    monkeypatch.setattr(api_mod, "_execute_run", _fake_execute)

    response = client.post(
        "/runs",
        json={
            "period_start": "2026-12-01",
            "period_end": "2026-12-15",
            "publish_docs": False,
            "send_email": False,
        },
        headers={"X-API-KEY": "test-run-key"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["weeks"] == 2
    assert body["period_start"] == "2026-12-01"
    assert body["period_end"] == "2026-12-15"
    assert started["count"] == 1


def test_runs_accepts_four_week_chip_period(client: TestClient, tmp_path, monkeypatch) -> None:
    """Dashboard 4w chip uses Nov 17 → Dec 15 style spans; weeks must stay 4."""
    from pulse import api as api_mod

    _isolate_run_store(tmp_path, monkeypatch)
    monkeypatch.setattr(api_mod, "OUTPUT_DIR", tmp_path / "output")
    (tmp_path / "output").mkdir()

    export = tmp_path / "export.csv"
    export.write_text(
        "review_id,rating,title,text,reviewed_at,app_version\n"
        "r1,2,KYC stuck,Account opening is stuck on KYC verification after I submitted PAN details today.,2026-12-10,1.0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(api_mod, "DEFAULT_EXPORT", export)
    monkeypatch.setattr(api_mod, "DEMO_EXPORT", export)
    monkeypatch.setattr(api_mod, "SAMPLE_EXPORT", export)

    started = {"count": 0}

    def _fake_execute(run_id: str, request) -> None:  # noqa: ANN001
        started["count"] += 1
        from pulse import run_store

        run_store.update_run(run_id, status="succeeded", success=True, stage="done", reason="")

    monkeypatch.setattr(api_mod, "_execute_run", _fake_execute)

    response = client.post(
        "/runs",
        json={
            "period_start": "2026-11-17",
            "period_end": "2026-12-15",
            "publish_docs": False,
            "send_email": False,
            "fast": True,
        },
        headers={"X-API-KEY": "test-run-key"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["weeks"] == 4
    assert body["period_start"] == "2026-11-17"
    assert body["period_end"] == "2026-12-15"
    assert body.get("fast") is True
    assert started["count"] == 1


def test_fast_run_returns_cached_pulse_without_pipeline(
    client: TestClient, tmp_path, monkeypatch
) -> None:
    """Second 4w chip click should hit cache and skip _execute_run."""
    from pulse import api as api_mod
    from pulse.pulse_cache import save_pulse

    _isolate_run_store(tmp_path, monkeypatch)
    output = tmp_path / "output"
    output.mkdir()
    monkeypatch.setattr(api_mod, "OUTPUT_DIR", output)
    monkeypatch.setattr(api_mod, "_execute_run", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("pipeline")))

    cached = {
        "title": "Groww Weekly Review Pulse",
        "period_start": "2026-11-17",
        "period_end": "2026-12-15",
        "window_weeks": 4,
        "review_count": 42,
        "themes": [],
        "top_themes": [],
        "quotes": [],
        "actions": [],
        "body": "cached",
        "word_count": 1,
    }
    save_pulse(output, 4, cached)

    response = client.post(
        "/runs",
        json={
            "period_start": "2026-11-17",
            "period_end": "2026-12-15",
            "publish_docs": False,
            "send_email": False,
            "fast": True,
        },
        headers={"X-API-KEY": "test-run-key"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    assert body.get("cached") is True
    assert body["weeks"] == 4
    assert isinstance(body.get("pulse"), dict)
    assert body["pulse"]["review_count"] == 42

    latest = client.get("/pulse/latest?weeks=4")
    assert latest.status_code == 200
    assert latest.json()["review_count"] == 42


def test_stale_queued_run_is_not_reused(client: TestClient, tmp_path, monkeypatch) -> None:
    """Dead queued rows must not block 2w→4w forever."""
    from datetime import datetime, timedelta, timezone

    from pulse import api as api_mod
    from pulse import run_store

    _isolate_run_store(tmp_path, monkeypatch)
    monkeypatch.setattr(api_mod, "OUTPUT_DIR", tmp_path / "output")
    (tmp_path / "output").mkdir()

    export = tmp_path / "export.csv"
    export.write_text(
        "review_id,rating,title,text,reviewed_at,app_version\n"
        "r1,2,KYC stuck,Account opening is stuck on KYC verification after I submitted PAN details today.,2026-12-10,1.0\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(api_mod, "DEFAULT_EXPORT", export)
    monkeypatch.setattr(api_mod, "DEMO_EXPORT", export)
    monkeypatch.setattr(api_mod, "SAMPLE_EXPORT", export)

    stale = run_store.create_run(
        weeks=4,
        publish_docs=False,
        send_email=False,
        period_start="2026-11-17",
        period_end="2026-12-15",
    )
    old = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    run_store.update_run(stale["id"], created_at=old, updated_at=old, status="queued")

    started = {"count": 0}

    def _fake_execute(run_id: str, request) -> None:  # noqa: ANN001
        started["count"] += 1
        run_store.update_run(run_id, status="succeeded", success=True, stage="done", reason="")

    monkeypatch.setattr(api_mod, "_execute_run", _fake_execute)

    response = client.post(
        "/runs",
        json={
            "period_start": "2026-11-17",
            "period_end": "2026-12-15",
            "fast": True,
        },
        headers={"X-API-KEY": "test-run-key"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] != stale["id"]
    assert body.get("reused") is not True
    assert started["count"] == 1
    expired = run_store.get_run(stale["id"])
    assert expired is not None
    assert expired["status"] == "failed"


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
