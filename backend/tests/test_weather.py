"""Session 14: historical and current weather for the System Status; weather never changes energy values."""

from __future__ import annotations

import csv
import json
import threading
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.core.config import load_config
from app.db.models import SystemSettings
from app.factory import create_app
from app.weather.history import CSV_COLUMNS, HistoricalWeather, clean_rows, download_range, summarise, winter_range
from app.weather.service import WeatherRefresher, WeatherUnavailable, parse_current
from app.weather.status import CLEAR, CLOUDY, RAINY, weather_status
from tests.conftest import login

W = load_config().raw["weather"]
AMMAN = ZoneInfo("Asia/Amman")


def answer(cloud=10, rain=0.0, code=1, temp=12.5, time="2026-12-07T07:15"):
    """An Open-Meteo forecast answer with current values (the shape of the real service, times in GMT)."""
    return {"latitude": 31.97, "longitude": 35.94, "current_units": {"temperature_2m": "°C"},
            "current": {"time": time, "interval": 900, "temperature_2m": temp, "relative_humidity_2m": 55,
                        "precipitation": rain, "cloud_cover": cloud, "weather_code": code, "wind_speed_10m": 9.4,
                        "shortwave_radiation": 410.0, "is_day": 1}}


class FakeService:
    def __init__(self):
        self.calls: list[tuple[float, float]] = []
        self.reply = answer()
        self.fail = False

    def __call__(self, lat, lon):
        self.calls.append((lat, lon))
        if self.fail:
            raise WeatherUnavailable("no internet")
        return self.reply


@pytest.fixture
def weather_client(tmp_path, clock, make_config):
    fake = FakeService()

    def _make(history_rows=None, **overrides):
        cfg = make_config(**overrides)
        if history_rows is not None:
            path = cfg.path("weather_history")
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, lineterminator="\n")
                w.writeheader()
                w.writerows(history_rows)
        app = create_app(config=cfg, db_path=tmp_path / "w.db", clock=clock, weather_fetcher=fake)
        client = TestClient(app)
        client.__enter__()
        return client, login(client)

    yield _make, fake


def card(client, headers):
    c = client.get("/api/dashboard", headers=headers).json()["cards"]["system_status"]
    assert c["error"] is None
    return c["data"]


def hist_row(local: datetime, cloud=90, rain=0.0, code=3):
    utc = local.astimezone(timezone.utc)
    return {"time_utc": utc.strftime("%Y-%m-%dT%H:%MZ"), "time_local": local.isoformat(timespec="minutes"),
            "date_local": local.date().isoformat(), "month": local.month, "hour_local": local.hour,
            "temperature_c": 8.1, "cloud_cover_pct": cloud, "precipitation_mm": rain, "relative_humidity_pct": 80,
            "wind_speed_kmh": 14.0, "shortwave_radiation_wm2": 120.0, "weather_code": code, "missing": ""}


# --- the three statuses ----------------------------------------------------------------------------------------------

def test_weather_status_rules():
    assert weather_status(0, 0.0, 0, W) == CLEAR
    assert weather_status(50, 0.0, 2, W) == CLEAR            # partly cloudy is still clear
    assert weather_status(62.5, 0.0, 2, W) == CLOUDY         # 5/8 of the sky
    assert weather_status(20, 0.0, 45, W) == CLOUDY          # fog
    assert weather_status(30, 0.1, 61, W) == RAINY
    assert weather_status(100, 0.0, 63, W) == RAINY          # rain code without measured amount yet
    assert weather_status(100, 0.0, 73, W) == RAINY          # snow: only three statuses exist
    assert weather_status(None, None, None, W) is None
    assert "Critical" not in (CLEAR, CLOUDY, RAINY)


def test_parse_current_keeps_units_and_times():
    rec = parse_current(answer(cloud=75, temp=7.25), "Amman, Jordan", W, datetime(2026, 12, 7, 7, 20, tzinfo=timezone.utc))
    assert rec["status"] == CLOUDY and rec["temperature_c"] == 7.25 and rec["cloud_cover_pct"] == 75.0
    assert rec["observed_at"] == "2026-12-07T07:15:00Z" and rec["fetched_at"] == "2026-12-07T07:20:00Z"
    with pytest.raises(WeatherUnavailable):
        parse_current({"current": {}}, "Amman, Jordan", W, datetime.now(timezone.utc))


# --- current, saved, historical, unavailable --------------------------------------------------------------------------

def test_current_weather_is_fetched_saved_and_shown(weather_client):
    make, fake = weather_client
    client, headers = make()
    v0 = client.get("/api/changes", headers=headers).json()["version"]
    fake.reply = answer(cloud=95, rain=0.6, code=63)
    assert client.app.state.weather.refresh() is True
    c = card(client, headers)
    assert c["kind"] == "current" and c["status"] == RAINY and c["location"] == "Amman, Jordan"
    assert c["temperature_c"] == 12.5 and c["precipitation_mm"] == 0.6
    assert fake.calls[-1] == tuple(W["coordinates"]["Amman, Jordan"])
    assert client.get("/api/changes", headers=headers).json()["version"] == v0 + 1  # open screens refresh


def test_failed_refresh_shows_the_last_saved_result_labelled(weather_client, clock):
    make, fake = weather_client
    client, headers = make()
    client.app.state.weather.refresh()
    fake.fail = True
    v1 = client.get("/api/changes", headers=headers).json()["version"]
    assert client.app.state.weather.refresh() is False  # same second as the success: still labelled saved
    assert card(client, headers)["kind"] == "saved"
    assert client.get("/api/changes", headers=headers).json()["version"] == v1 + 1
    clock.advance(minutes=30)
    assert client.app.state.weather.refresh() is False
    c = card(client, headers)
    assert c["kind"] == "saved" and c["status"] == CLEAR and c["fetched_at"] == "2026-12-07T07:30:00Z"


def test_a_result_older_than_the_limit_is_no_longer_current(weather_client, clock):
    make, _ = weather_client
    client, headers = make()
    client.app.state.weather.refresh()
    clock.advance(minutes=float(W["current_max_age_minutes"]) + 1)
    headers = login(client)
    assert card(client, headers)["kind"] == "saved"


def test_without_any_saved_result_the_matching_historical_hour_is_shown(weather_client):
    make, fake = weather_client
    fake.fail = True
    # the clock is 2026-12-07 10:30 Amman: the record of 7 December, 10:00, of the most recent winter is used
    rows = [hist_row(datetime(2024, 12, 7, 10, tzinfo=AMMAN), cloud=10, code=1),
            hist_row(datetime(2025, 12, 7, 10, tzinfo=AMMAN), cloud=95, code=3),
            hist_row(datetime(2025, 12, 7, 11, tzinfo=AMMAN), cloud=0, rain=2.0, code=61)]
    client, headers = make(history_rows=rows)
    client.app.state.weather.refresh()
    c = card(client, headers)
    assert c["kind"] == "historical" and c["status"] == CLOUDY and c["historical_date"] == "2025-12-07"
    assert c["location"] == "Amman, Jordan"


def test_nothing_known_means_unavailable(weather_client):
    make, fake = weather_client
    fake.fail = True
    client, headers = make()
    client.app.state.weather.refresh()
    assert card(client, headers) == {"kind": "unavailable", "status": None, "location": "Amman, Jordan"}


def test_the_settings_location_is_used_and_a_change_fetches_at_once(weather_client):
    make, fake = weather_client
    client, headers = make()
    woke = threading.Event()
    client.app.state.weather_refresher = type("R", (), {"wake": lambda self: woke.set()})()
    r = client.put("/api/settings/system", headers=headers,
                   json={"panel_count": 16, "location": "Irbid, Jordan", "tariff_type": "Subsidized"})
    assert r.status_code == 200 and woke.is_set()
    client.app.state.weather.refresh()
    assert fake.calls[-1] == tuple(W["coordinates"]["Irbid, Jordan"])
    assert card(client, headers)["location"] == "Irbid, Jordan"
    with client.app.state.session_factory() as db:  # a location without coordinates: Amman is used
        db.execute(update(SystemSettings).values(location="Somewhere"))
        db.commit()
    client.app.state.weather.refresh()
    assert fake.calls[-1] == tuple(W["coordinates"]["Amman, Jordan"])


def test_weather_never_changes_energy_values(weather_client):
    make, fake = weather_client
    client, headers = make()

    def energy():
        d = client.get("/api/dashboard", headers=headers).json()["cards"]
        return (d["today_production"], d["today_financial_loss"], d["monthly_summary"],
                client.get("/api/energy/last7days", headers=headers).json()["summary"])

    fake.reply = answer(cloud=0, code=0)
    client.app.state.weather.refresh()
    clear = energy()
    fake.reply = answer(cloud=100, rain=5.0, code=65)
    client.app.state.weather.refresh()
    assert card(client, headers)["status"] == RAINY
    assert energy() == clear


def test_the_refresh_thread_runs_at_start_and_on_wake():
    calls = []
    done = threading.Event()

    class S:
        def refresh(self):
            calls.append(1)
            if len(calls) >= 2:
                done.set()
            return True

    r = WeatherRefresher(S(), minutes=30)
    r.start()
    r.wake()
    assert done.wait(5)
    r.stop()
    assert len(calls) >= 2 and not r._thread.is_alive()


def test_the_lifespan_starts_and_stops_the_thread_only_when_enabled(tmp_path, clock, make_config):
    fake = FakeService()
    app = create_app(config=make_config(weather={**W, "enabled": True}), db_path=tmp_path / "t.db", clock=clock,
                     weather_fetcher=fake)
    with TestClient(app):
        thread = app.state.weather_refresher._thread
        for _ in range(50):
            if fake.calls:
                break
            threading.Event().wait(0.1)
        assert fake.calls and thread.is_alive()
    assert not thread.is_alive()


# --- historical dataset ------------------------------------------------------------------------------------------

def test_cleaning_converts_time_zones_keeps_units_and_missing_values():
    raw = {"hourly": {"time": ["2020-12-01T00:00", "2023-12-01T00:00", "2023-12-01T01:00", "2023-10-31T20:00"],
                      "temperature_2m": [10.5, 11.0, None, 9.0], "cloud_cover": [80, 20, 30, 0],
                      "precipitation": [0.2, 0.0, 0.0, 0.0], "relative_humidity_2m": [90, 60, 61, 50],
                      "wind_speed_10m": [12.0, 8.0, 7.5, 3.0], "shortwave_radiation": [0.0, 0.0, 0.0, 0.0],
                      "weather_code": [61, 1, 1, 0]}}
    rows = clean_rows(raw, AMMAN, {11, 12, 1, 2})
    assert rows[0]["time_local"] == "2020-12-01T02:00+02:00"   # winter time before October 2022: UTC+2
    assert rows[1]["time_local"] == "2023-12-01T03:00+03:00"   # permanent UTC+3 since October 2022
    assert rows[0]["temperature_c"] == 10.5 and rows[0]["wind_speed_kmh"] == 12.0  # units unchanged
    assert rows[2]["temperature_c"] == "" and rows[2]["missing"] == "temperature_c"  # never filled
    # 31 Oct 20:00 UTC = 23:00 local: still October, so it is filtered out
    assert all(r["month"] in (11, 12, 1, 2) for r in rows) and len(rows) == 3
    s = summarise(rows, W)
    assert s["missing_values"]["temperature_c"] == 1 and s["months"]["12"]["hours"] == 3


def test_historical_lookup_takes_the_most_recent_winter(tmp_path):
    path = tmp_path / "h.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, lineterminator="\n")
        w.writeheader()
        for y in (2021, 2023, 2022):
            w.writerow(hist_row(datetime(y, 2, 28, 9, tzinfo=AMMAN), cloud=y - 2000))
    h = HistoricalWeather(path)
    assert h.matching(datetime(2026, 2, 28, 9, 40, tzinfo=AMMAN)).cloud_cover_pct == 23
    assert h.matching(datetime(2028, 2, 29, 9, 5, tzinfo=AMMAN)).cloud_cover_pct == 23   # 29 Feb -> 28 Feb
    assert h.matching(datetime(2026, 6, 1, 9, tzinfo=AMMAN)) is None                     # outside the months
    assert HistoricalWeather(tmp_path / "none.csv").available is False


def test_winter_range_includes_leap_days():
    assert winter_range(2023)[1].isoformat() == "2024-02-29" and winter_range(2024)[1].isoformat() == "2025-02-28"


def test_the_download_starts_a_day_early_so_1_november_starts_at_midnight_local():
    start, end = download_range(2022)
    assert start.isoformat() == "2022-10-31" and end.isoformat() == "2023-02-28"
    raw = {"hourly": {"time": ["2022-10-31T20:00", "2022-10-31T21:00"], "temperature_2m": [14.0, 13.5],
                      "cloud_cover": [0, 0], "precipitation": [0, 0], "relative_humidity_2m": [50, 52],
                      "wind_speed_10m": [5, 5], "shortwave_radiation": [0, 0], "weather_code": [0, 0]}}
    rows = clean_rows(raw, AMMAN, {11, 12, 1, 2})  # Amman is UTC+3 since October 2022
    assert [r["time_local"] for r in rows] == ["2022-11-01T00:00+03:00"]  # 20:00 UTC is 23:00 on 31 October: dropped
