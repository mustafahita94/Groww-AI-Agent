"""Per-window pulse cache helpers."""

from __future__ import annotations

from pathlib import Path

from pulse.pulse_cache import load_pulse, save_pulse


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    payload = {
        "window_weeks": 4,
        "period_start": "2026-11-17",
        "period_end": "2026-12-15",
        "review_count": 10,
    }
    path = save_pulse(tmp_path, 4, payload)
    assert path.exists()
    loaded = load_pulse(tmp_path, 4, period_start="2026-11-17", period_end="2026-12-15")
    assert loaded == payload


def test_load_rejects_mismatched_period(tmp_path: Path) -> None:
    save_pulse(
        tmp_path,
        2,
        {
            "window_weeks": 2,
            "period_start": "2026-12-01",
            "period_end": "2026-12-15",
            "review_count": 3,
        },
    )
    assert load_pulse(tmp_path, 2, period_start="2026-11-01", period_end="2026-12-15") is None
    assert load_pulse(tmp_path, 4) is None
