"""Test fixtures: every test app uses a temporary database and a controllable clock; the real
backend/data database and models/dataset_stats.json are never touched."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import load_config  # noqa: E402
from app.factory import create_app  # noqa: E402

# 2026-12-07 10:30 in Asia/Amman (UTC+3) = 07:30 UTC.
DEFAULT_NOW = datetime(2026, 12, 7, 7, 30, tzinfo=timezone.utc)


class FakeClock:
    def __init__(self, now: datetime = DEFAULT_NOW):
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now = self.now + timedelta(**kwargs)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def make_config(tmp_path):
    def _make(**overrides):
        # Tests never read the real prepared energy files: real-mode tests write synthetic ones into tmp_path
        # (tests/real_data.py). The existing Phase 1 tests run in demo mode whatever config.yaml says.
        cfg = load_config()
        paths = {
            **cfg.raw["paths"],
            "dataset_stats": str(tmp_path / "dataset_stats.json"),
            "energy_prepared": str(tmp_path / "prepared" / "energy_prepared.csv"),
            "energy_baseline": str(tmp_path / "prepared" / "energy_baseline.json"),
            "energy_data_report": str(tmp_path / "prepared" / "energy_data_report.json"),
            "energy_model": str(tmp_path / "prepared" / "energy_model.joblib"),
            "energy_metrics": str(tmp_path / "prepared" / "energy_metrics.json"),
            "image_model": str(tmp_path / "image_model.tflite"),
            "image_metrics": str(tmp_path / "image_metrics.json"),
            "image_confusion_matrix": str(tmp_path / "image_confusion_matrix.png"),
            "image_reference": str(tmp_path / "image_reference.npz"),
            "image_assessment_metrics": str(tmp_path / "image_assessment.json"),
            "weather_raw": str(tmp_path / "weather" / "raw"),
            "weather_history": str(tmp_path / "weather" / "history.csv"),
            "weather_history_report": str(tmp_path / "weather" / "report.json"),
        }
        # Real-mode tests use the synthetic baseline of tests/real_data.py unless a test asks for the model.
        expected_energy = {**cfg.raw["expected_energy"], "method": "baseline"}
        # The Phase 1 tests use the file-name classifier; image-model tests ask for "model" with a test model file.
        # Session 14: tests never call the weather service (no background thread; weather tests inject a fetcher).
        weather = {**cfg.raw["weather"], "enabled": False}
        return load_config(overrides={"data_source": "demo", "image_classifier": "filename", "paths": paths,
                                      "expected_energy": expected_energy, "weather": weather, **overrides})

    return _make


@pytest.fixture
def make_client(tmp_path, clock, make_config):
    """Factory: make_client(**config_overrides) -> started TestClient on the shared temp DB."""
    clients: list[TestClient] = []

    def _make(**overrides) -> TestClient:
        app = create_app(config=make_config(**overrides), db_path=tmp_path / "test.db", clock=clock)
        client = TestClient(app)
        client.__enter__()  # runs the lifespan (create tables + seed)
        clients.append(client)
        return client

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()


def login(client: TestClient, email: str = "admin@solarguard.com", password: str = "123456") -> dict:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def energy_status_24h(client: TestClient) -> str:
    """The energy-and-image status of the last 24 hours (Normal/Warning/Critical; shared status functions). Session
    14 replaced it on the Dashboard's System Status by the weather; the rule itself is unchanged and still tested."""
    with client.app.state.session_factory() as db:
        return client.app.state.data_source.system_status(db, client.app.state.clock())


@pytest.fixture
def auth(client) -> dict:
    return login(client)
