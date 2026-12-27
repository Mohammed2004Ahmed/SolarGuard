"""Real data mode (Session 7): the replay of prepared energy data behind the unchanged API (spec §5.2.3, §5.7).

Uses synthetic prepared files (tests/real_data.py) in the temporary folder. Today is 2026-12-07 10:30 in
Amman; with the 6-month seasonal shift the December dates use June source days:
Nov 30 -> (May 30, not present) Jun 1, Dec 1..7 -> Jun 1..7. Jun 3 produced half of the expected energy,
Jun 4 is not a valid day (Dec 4 uses the nearest valid day, the more recent Jun 5), Jun 5 has gaps.
"""

import json
from datetime import date

import pytest
from sqlalchemy import func, select

from app.core import texts
from app.core.config import load_config
from app.db.models import Alert, AnomalyCase, DailyResult, EnergyReading
from tests.conftest import login, energy_status_24h
from tests.real_data import EXPECTED_DAY, hhmm_range, june_days, write_prepared
from tests.test_api_inspections import PNG, post

CAP = 8.8
TARIFF = 0.072
JUN5 = {"no_irradiance": hhmm_range("12:00", 12), "no_power": hhmm_range("08:00", 6)}  # 18 paired gaps
DAYS = june_days(1, 10, **{"2025-06-03": {"ratio": 0.5}, "2025-06-04": {"valid": False}, "2025-06-05": JUN5})
GAP_DAY = (144 - 18) / 24  # 5.25 kWh/kWp: only intervals where both values exist


@pytest.fixture
def make_real(make_client, tmp_path):
    def _make(days=DAYS, backfill_days=12, shift=6, daily_mape=7.5, write=True, **overrides):
        if write:
            write_prepared(tmp_path / "prepared", days, daily_mape=daily_mape)
        replay = {**load_config().raw["replay"], "backfill_days": backfill_days, "season_shift_months": shift}
        return make_client(data_source="real", replay=replay, **overrides)
    return _make


def last7(client, headers):
    r = client.get("/api/energy/last7days", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def report(client, headers, raw=False):
    r = client.post("/api/reports/generate", headers=headers, json={"period": 30})
    assert r.status_code == 200, r.text
    return r.text if raw else r.json()


def counts(client):
    with client.app.state.session_factory() as db:
        return tuple(db.scalar(select(func.count()).select_from(t).where(t.is_demo.is_(False)))
                     for t in (EnergyReading, DailyResult, AnomalyCase))


def test_energy_monitoring_uses_replayed_real_data(make_real):
    client = make_real()
    body = last7(client, login(client))
    assert body["data_source"] == "real" and body["is_demo"] is False and body["error"] is None
    per_kwp = {  # date: (expected, actual)
        "2026-11-30": (6.0, 6.0), "2026-12-01": (6.0, 6.0), "2026-12-02": (6.0, 6.0), "2026-12-03": (6.0, 3.0),
        "2026-12-04": (GAP_DAY, GAP_DAY), "2026-12-05": (GAP_DAY, GAP_DAY), "2026-12-06": (6.0, 6.0),
    }
    for row in body["days"]:
        e, a = per_kwp[row["date"]]
        assert row["expected_kwh"] == pytest.approx(e * CAP), row["date"]
        assert row["actual_kwh"] == pytest.approx(a * CAP), row["date"]
    s = body["summary"]
    assert s["difference_kwh"] == pytest.approx(3.0 * CAP)
    assert s["direction"] == "lower"
    assert body["status"] == "Critical"  # Dec 3: drop 50% -> High band


def test_seasonal_mapping_and_source_day_are_internal(make_real):
    client = make_real()
    headers = login(client)
    with client.app.state.session_factory() as db:
        src = dict(db.execute(select(EnergyReading.local_date, EnergyReading.source_day)
                              .where(EnergyReading.is_demo.is_(False)).distinct()).all())
    assert src[date(2026, 12, 1)] == "2025-06-01"   # December -> June (winter in the source)
    assert src[date(2026, 12, 4)] == "2025-06-05"   # Jun 4 invalid -> the nearest valid day
    assert src[date(2026, 11, 30)] == "2025-06-01"  # May 30 not in the data -> nearest valid
    texts_ = [client.get(u, headers=headers).text for u in ("/api/energy/last7days", "/api/dashboard")]
    texts_.append(report(client, headers, raw=True))
    for text in texts_:
        assert "2025-" not in text and "source_day" not in text  # never shown on screen


def test_same_month_and_day_without_shift(make_real):
    client = make_real(days={date(2025, 12, d): {} for d in range(1, 8)}, shift=0)
    login(client)
    with client.app.state.session_factory() as db:
        days = set(db.scalars(select(EnergyReading.source_day).where(EnergyReading.local_date == date(2026, 12, 3))))
    assert days == {"2025-12-03"}


def test_units_per_kwp_times_capacity_and_rescale(make_real):
    client = make_real()
    headers = login(client)
    before = last7(client, headers)["summary"]
    r = client.put("/api/settings/system", headers=headers,
                   json={"panel_count": 20, "location": "Amman, Jordan", "tariff_type": "Subsidized"})
    assert r.status_code == 200, r.text
    after = last7(client, headers)
    assert after["settings"]["capacity_kwp"] == pytest.approx(11.0)
    assert after["summary"]["actual_kwh"] == pytest.approx(before["actual_kwh"] * 11.0 / 8.8)
    assert after["summary"]["difference_pct"] == pytest.approx(before["difference_pct"])


def test_today_grows_live_and_dashboard_cards(make_real, clock):
    client = make_real()
    headers = login(client)
    cards = client.get("/api/dashboard", headers=headers).json()["cards"]
    # 10:30: daylight intervals 06:00..10:25 have ended = 54 x 1/24 kWh/kWp
    assert cards["today_production"]["data"]["actual_kwh"] == pytest.approx(54 / 24 * CAP)
    assert cards["today_production"]["data"]["expected_kwh"] == pytest.approx(54 / 24 * CAP)
    assert cards["today_financial_loss"]["data"]["loss_jod"] == pytest.approx(0.0)
    assert cards["today_financial_loss"]["data"]["difference_kwh"] == pytest.approx(0.0)  # as expected: 0.00, no loss
    assert energy_status_24h(client) == "Normal"  # last 24 h without drop, no inspections (Session 14: off the card)
    m = cards["monthly_summary"]["data"]
    month_actual = 6 + 6 + 3 + GAP_DAY + GAP_DAY + 6 + 54 / 24
    assert m["monthly_production_kwh"] == pytest.approx(month_actual * CAP)
    assert m["monthly_financial_loss_jod"] == pytest.approx(3.0 * CAP * TARIFF)  # Dec 3 only, no offsets
    latest = cards["latest_alert"]["data"]  # Session 9: the energy alert of the Dec 3 case (within 7 days)
    assert latest["title"] == "Critical Performance Drop" and latest["priority"] == "High"
    clock.advance(hours=1)
    later = client.get("/api/dashboard", headers=headers).json()["cards"]["today_production"]["data"]
    assert later["actual_kwh"] == pytest.approx(66 / 24 * CAP)


def test_report_uses_real_energy_and_cases(make_real):
    client = make_real()
    b = report(client, login(client))
    assert b["data_source"] == "real" and b["empty"] is False and b["errors"] == {}
    # Readings exist from Nov 25 (backfill 12 days); Nov 25..30 all use Jun 1 (6 days of 6.0)
    expected = 6 * 6.0 + 6.0 + 6.0 + 6.0 + GAP_DAY + GAP_DAY + 6.0 + 54 / 24
    assert b["energy_production"]["expected_kwh"] == pytest.approx(expected * CAP)
    assert b["energy_production"]["actual_kwh"] == pytest.approx((expected - 3.0) * CAP)
    ad = b["analysis_results"]["anomaly_detection"]
    assert ad["total_detected_cases"] == 1 and ad["average_performance_drop_pct"] == pytest.approx(50.0)
    assert ad["system_status"] == "Critical"
    assert b["losses_and_recommendations"]["financial_loss_jod"] == pytest.approx(3.0 * CAP * TARIFF)


def test_restarts_create_no_duplicates(make_real):
    c1 = counts(make_real())
    c2 = counts(make_real(write=False))
    c3 = counts(make_real(write=False))
    assert c1 == c2 == c3
    readings, results, cases = c1
    assert results == 12 and cases == 1  # Nov 25 .. Dec 6 closed; one banded day
    assert readings == 12 * 288 + 126  # 12 closed days + today's 126 ended intervals at 10:30


def test_daily_results_follow_bands_and_effective_low(make_real):
    # daily error 15% raises the lowest band to 15% (spec §5.4): a 12% drop is then not a case
    days = june_days(1, 10, **{"2025-06-02": {"ratio": 0.88}, "2025-06-03": {"ratio": 0.70}})
    client = make_real(days=days, daily_mape=15.0)
    login(client)
    with client.app.state.session_factory() as db:
        rows = {r.date: r for r in db.scalars(select(DailyResult).where(DailyResult.is_demo.is_(False)))}
    assert rows[date(2026, 12, 2)].drop_pct == pytest.approx(12.0) and rows[date(2026, 12, 2)].band is None
    assert rows[date(2026, 12, 3)].drop_pct == pytest.approx(30.0) and rows[date(2026, 12, 3)].band == "Medium"
    assert rows[date(2026, 12, 1)].drop_pct == pytest.approx(0.0) and rows[date(2026, 12, 1)].band is None


def test_missing_values_are_never_filled(make_real):
    client = make_real()
    login(client)
    with client.app.state.session_factory() as db:
        day = list(db.scalars(select(EnergyReading).where(EnergyReading.local_date == date(2026, 12, 5))))
    no_irr = [r for r in day if r.irradiance is None]
    no_power = [r for r in day if r.actual_kwh_per_kwp is None]
    assert len(no_irr) == 12 and all(r.expected_kwh_per_kwp is None for r in no_irr)
    assert len(no_power) == 6
    assert all(r.expected_kwh_per_kwp == 0.0 for r in day if r.irradiance == 0.0)  # night: expected 0


def test_real_mode_hides_demo_seed_but_lists_user_analyses(make_client, make_real):
    demo = make_client()  # demo start seeds the Demo Dataset alerts and inspections
    with demo.app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(Alert)) == 3
    client = make_real()
    headers = login(client)
    before = client.get("/api/alerts", headers=headers).json()  # only the Session 9 energy alert of Dec 3
    assert [a["source"] for a in before["alerts"]] == ["energy"] and before["active_count"] == 1
    r = post(client, headers, "Dusty 1.jpeg", PNG, content_type="image/png")
    assert r.status_code == 200, r.text
    alerts = client.get("/api/alerts", headers=headers).json()
    assert alerts["active_count"] == 2 and alerts["alerts"][0]["title"] == "Panel Dust Accumulation Detected"
    rep = report(client, headers)
    assert rep["analysis_results"]["image_classification"]["counts"]["Dusty"] == 1  # seed inspections not counted
    assert rep["analysis_results"]["anomaly_detection"]["system_status"] == "Critical"
    assert energy_status_24h(client) == "Warning"  # energy Normal in the last 24 h, Dusty inspection -> Warning


def test_switching_back_to_demo_restores_demo_values(make_real, make_client):
    real = make_real()
    real_body = last7(real, login(real))
    demo = make_client()
    body = last7(demo, login(demo))
    ds = demo.app.state.demo_dataset
    assert body["data_source"] == "demo" and body["is_demo"] is True
    assert body["days"][0]["actual_kwh"] == pytest.approx(ds.day_for_offset(-7).actual_kwh_per_kwp * CAP)
    assert body["summary"] != real_body["summary"]


def test_missing_prepared_files_give_the_honest_message(make_real):
    client = make_real(write=False)
    body = last7(client, login(client))
    assert body["error"] == texts.MSG_REAL_DATA_NOT_AVAILABLE
    assert all(d["expected_kwh"] is None and d["actual_kwh"] is None for d in body["days"])


def test_changes_version_grows_with_new_readings(make_real, clock):
    client = make_real()
    headers = login(client)
    v1 = client.get("/api/changes", headers=headers).json()["version"]
    assert client.get("/api/changes", headers=headers).json()["version"] == v1  # nothing new
    clock.advance(minutes=10)
    assert client.get("/api/changes", headers=headers).json()["version"] > v1


def test_thresholds_not_increasing_fail_startup(make_real):
    with pytest.raises(Exception, match="not increasing"):
        make_real(daily_mape=30.0)  # effective low 30% >= medium 25%


# --- Session 8: report periods on real data ---------------------------------------------------------------------

def gen(client, headers, body):
    r = client.post("/api/reports/generate", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_custom_range_without_the_drop_day_is_normal(make_real):
    """Dec 4..6 use Jun 5, Jun 5, Jun 6: no case, no loss, Normal, energy of exactly those days."""
    client = make_real()
    b = gen(client, login(client), {"from": "2026-12-04", "to": "2026-12-06"})
    assert b["period"] == {"kind": "custom", "days": 3, "start": "2026-12-04", "end": "2026-12-06"}
    assert b["energy_production"]["expected_kwh"] == pytest.approx((GAP_DAY + GAP_DAY + 6.0) * CAP)
    assert b["energy_production"]["actual_kwh"] == pytest.approx((GAP_DAY + GAP_DAY + 6.0) * CAP)
    ad = b["analysis_results"]["anomaly_detection"]
    assert ad["total_detected_cases"] == 0 and ad["average_performance_drop_pct"] is None
    assert ad["system_status"] == "Normal"
    assert b["losses_and_recommendations"]["financial_loss_jod"] == pytest.approx(0.0)
    assert b["snapshot_id"]


def test_custom_range_with_the_drop_day_is_critical(make_real):
    client = make_real()
    b = gen(client, login(client), {"from": "2026-12-02", "to": "2026-12-04"})
    ad = b["analysis_results"]["anomaly_detection"]
    assert ad["total_detected_cases"] == 1 and ad["average_performance_drop_pct"] == pytest.approx(50.0)
    assert ad["system_status"] == "Critical"  # the High band of Dec 3, from the shared status functions
    assert b["losses_and_recommendations"]["financial_loss_jod"] == pytest.approx(3.0 * CAP * TARIFF)
    assert b["energy_production"]["actual_kwh"] == pytest.approx((6.0 + 3.0 + GAP_DAY) * CAP)


def test_period_status_includes_only_the_period_inspections(make_real, clock):
    client = make_real()
    headers = login(client)
    clock.advance(days=-4)  # analyse an Electrical Fault photo on Dec 3
    headers = login(client)
    post(client, headers, "Electrical Fault 1.png", PNG)
    clock.advance(days=4)
    headers = login(client)
    assert gen(client, headers, {"from": "2026-12-04", "to": "2026-12-06"})["analysis_results"]["anomaly_detection"]["system_status"] == "Normal"
    b = gen(client, headers, {"from": "2026-12-03", "to": "2026-12-04"})
    assert b["analysis_results"]["image_classification"]["counts"]["Electrical Fault"] == 1
    assert b["losses_and_recommendations"]["most_frequent_diagnosis"] == "Electrical Fault"


def test_60_and_90_days_cover_the_same_readings_as_the_backfill(make_real):
    client = make_real()
    headers = login(client)
    r30, r60, r90 = (gen(client, headers, {"period": n}) for n in (30, 60, 90))
    assert r60["period"]["start"] == "2026-10-09" and r90["period"]["start"] == "2026-09-09"
    # the backfill covers 12 days, so the three periods hold the same energy and the same case
    for r in (r60, r90):
        assert r["energy_production"]["actual_kwh"] == pytest.approx(r30["energy_production"]["actual_kwh"])
        assert r["analysis_results"]["anomaly_detection"] == r30["analysis_results"]["anomaly_detection"]
