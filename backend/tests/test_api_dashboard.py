"""GET /dashboard from the Demo Dataset, the data_source switch, and restart idempotency."""

import json

import pytest
from sqlalchemy import func, select

from app.core import texts
from app.db.models import Alert, EnergyReading, Inspection
from tests.conftest import login, energy_status_24h

# Fake clock: 2026-12-07 10:30 Asia/Amman. Hours ending 07:00..10:00 are complete today.
TODAY_FRACTION = 0.005 + 0.040 + 0.080 + 0.120  # shape fractions of hours ending 7, 8, 9, 10
TODAY_EXP, TODAY_ACT = 4.05, 3.86                # demo profile day 0 (kWh/kWp)


def cards(client, headers):
    r = client.get("/api/dashboard", headers=headers)
    assert r.status_code == 200
    return r.json()


def test_dashboard_demo_values_are_flagged(client, auth):
    body = cards(client, auth)
    assert body["data_source"] == "demo"
    assert body["is_demo"] is True
    c = body["cards"]
    for key in ("today_production", "today_financial_loss", "monthly_summary", "latest_alert"):
        assert c[key]["error"] is None, key
        assert c[key]["data"]["is_demo"] is True, key
    # Session 14: the System Status card shows the weather (no weather in tests: unavailable); the energy-and-image
    # status of the last 24 hours keeps its rule
    assert c["system_status"] == {"data": {"kind": "unavailable", "status": None, "location": "Amman, Jordan"},
                                  "error": None}
    assert energy_status_24h(client) == "Normal"


def test_today_production_and_loss_follow_demo_dataset(client, auth):
    c = cards(client, auth)["cards"]
    cap = 8.8
    exp = TODAY_EXP * TODAY_FRACTION * cap
    act = TODAY_ACT * TODAY_FRACTION * cap
    assert c["today_production"]["data"]["expected_kwh"] == pytest.approx(exp)
    assert c["today_production"]["data"]["actual_kwh"] == pytest.approx(act)
    assert c["today_financial_loss"]["data"]["loss_jod"] == pytest.approx((exp - act) * 0.072)
    # Today's Production Performance: difference = actual - expected (negative here: production is lower)
    perf = c["today_financial_loss"]["data"]
    assert perf["difference_kwh"] == pytest.approx(act - exp) and perf["difference_kwh"] < 0
    assert perf["expected_kwh"] == pytest.approx(exp) and perf["actual_kwh"] == pytest.approx(act)


def test_monthly_summary_is_consistent_with_daily_data(client, auth):
    """December 1..6 are full demo days (offsets -6..-1), plus today so far."""
    from app.demo.dataset import load_demo_dataset

    ds = client.app.state.demo_dataset
    cap = 8.8
    days = [ds.day_for_offset(o) for o in range(-6, 0)]
    prod = sum(d.actual_kwh_per_kwp for d in days) * cap + TODAY_ACT * TODAY_FRACTION * cap
    loss = sum(max(0, d.expected_kwh_per_kwp - d.actual_kwh_per_kwp) for d in days) * cap * 0.072
    loss += (TODAY_EXP - TODAY_ACT) * TODAY_FRACTION * cap * 0.072
    m = cards(client, auth)["cards"]["monthly_summary"]["data"]
    assert m["month"] == "2026-12"
    assert m["monthly_production_kwh"] == pytest.approx(prod)
    assert m["monthly_financial_loss_jod"] == pytest.approx(loss)


def test_panel_count_and_tariff_rescale_values(client, auth):
    before = cards(client, auth)["cards"]
    client.put("/api/settings/system", headers=auth,
               json={"panel_count": 20, "location": "Amman, Jordan", "tariff_type": "Non-Subsidized"})
    after = cards(client, auth)["cards"]
    ratio = 11.0 / 8.8
    assert after["today_production"]["data"]["actual_kwh"] == pytest.approx(
        before["today_production"]["data"]["actual_kwh"] * ratio)
    assert after["today_financial_loss"]["data"]["loss_jod"] == pytest.approx(
        before["today_financial_loss"]["data"]["loss_jod"] * ratio * 0.164 / 0.072)


def test_latest_alert_is_newest_demo_alert(client, auth):
    a = cards(client, auth)["cards"]["latest_alert"]["data"]
    assert a["title"] == "Panel Dust Accumulation Detected"
    assert a["priority"] == "Medium"
    assert a["description"] == "The system detected a dusty panel with 92.0% confidence."
    assert a["created_at"] == "2026-12-05T11:30:00Z"  # Dec 5, 02:30 PM Asia/Amman


def test_seeded_alerts_match_spec_texts(client):
    with client.app.state.session_factory() as db:
        alerts = {a.title: a for a in db.scalars(select(Alert))}
    assert set(alerts) == {"Panel Dust Accumulation Detected", "Bird Droppings Detected", "Minor Performance Drop"}
    energy = alerts["Minor Performance Drop"]
    assert energy.priority == "Low" and energy.source == "energy"
    assert energy.description == "Actual energy was 12.5% lower than expected on Dec 4, 2026."
    assert energy.recommendation == "Monitor the system for further changes."
    assert all(a.is_demo for a in alerts.values())


def test_doughnut_empty_without_stats_then_reads_file(client, auth, make_config):
    c = cards(client, auth)["cards"]["panel_condition_distribution"]
    assert c == {"data": None, "error": None}  # frontend shows "No inspection data available yet."

    v1 = client.get("/api/changes", headers=auth).json()["version"]
    stats = client.app.state.config.path("dataset_stats")
    stats.write_text(json.dumps({"counts": {"Clean": 25, "Dusty": 10, "Bird Droppings": 10,
                                            "Physical Damage": 13, "Electrical Fault": 15}}), encoding="utf-8")
    assert client.get("/api/changes", headers=auth).json()["version"] == v1 + 1  # §15.2
    d = cards(client, auth)["cards"]["panel_condition_distribution"]["data"]
    assert d["total"] == 73
    assert [x["count"] for x in d["classes"]] == [25, 10, 10, 13, 15]
    assert d["classes"][0]["percent"] == pytest.approx(25 / 73 * 100)


def test_real_data_source_returns_no_invented_data(make_client):
    client = make_client(data_source="real")
    body = cards(client, login(client))
    assert body["data_source"] == "real" and body["is_demo"] is False
    for key in ("today_production", "today_financial_loss", "monthly_summary"):
        assert body["cards"][key]["data"] is None, key
        assert body["cards"][key]["error"] == texts.MSG_REAL_DATA_NOT_AVAILABLE  # prepared files missing
    assert body["cards"]["latest_alert"] == {"data": None, "error": None}  # no alerts: "No active alerts."
    with client.app.state.session_factory() as db:  # nothing demo was seeded in real mode
        assert db.scalar(select(func.count()).select_from(EnergyReading)) == 0
        assert db.scalar(select(func.count()).select_from(Alert)) == 0


def counts(client):
    with client.app.state.session_factory() as db:
        return tuple(db.scalar(select(func.count()).select_from(t)) for t in (EnergyReading, Inspection, Alert))


def test_restart_creates_no_duplicates(make_client):
    first = make_client()
    c1 = counts(first)
    assert c1[1] == 6 and c1[2] == 3
    first.__exit__(None, None, None)
    second = make_client()
    third = make_client()
    assert counts(second) == counts(third) == c1


def test_readings_grow_with_time_and_bump_version(client, auth, clock):
    readings_before = counts(client)[0]
    v1 = client.get("/api/changes", headers=auth).json()["version"]
    clock.advance(hours=1)  # the hour ending 11:00 local is now complete
    v2 = client.get("/api/changes", headers=auth).json()["version"]
    assert counts(client)[0] == readings_before + 1
    assert v2 == v1 + 1


def test_deleted_demo_alert_is_not_reseeded(make_client):
    first = make_client()
    with first.app.state.session_factory() as db:
        db.delete(db.scalars(select(Alert).where(Alert.source == "energy")).one())
        db.commit()
    first.__exit__(None, None, None)
    second = make_client()
    assert counts(second)[2] == 2
