"""Decision Engine on (synthetic) real data through the API (Session 9).

Today is 2026-12-07 10:30 in Amman; December dates use June source days (tests/real_data.py, 6-month shift).
Energy alerts: one per case day within 7 days, created once, insert only. Inspection alerts unchanged. Reports
combine the actions of the period's cases. Estimator evidence (A, B, C) only with case-specific evidence.
"""

from datetime import date

import pytest
from sqlalchemy import select

from app.core import texts
from app.core.config import load_config
from app.db.models import Alert
from app.engine.alerts import alert_for_inspection
from app.engine.causes import POSSIBLE
from app.engine.diagnosis import combine_actions
from app.services.decision import diagnose_case, rules_for
from tests.conftest import login, energy_status_24h
from tests.real_data import hhmm_range, june_days, write_prepared
from tests.test_api_inspections import PNG, post
from tests.test_api_real_data import DAYS, make_real  # noqa: F401 - fixture

CLEAN_RULED_OUT = texts.DIAGNOSIS_ACTIONS["clean_ruled_out"]
INSPECT_HIGH = texts.DIAGNOSIS_ACTIONS["inspect_high"]


def energy_alerts(client):
    with client.app.state.session_factory() as db:
        return {a.dedupe_key: a for a in db.scalars(select(Alert).where(Alert.source == "energy", Alert.is_demo.is_(False)))}


def all_alert_rows(client):
    with client.app.state.session_factory() as db:
        return {a.id: (a.source, a.dedupe_key, a.priority, a.title, a.description, a.recommendation, a.created_at)
                for a in db.scalars(select(Alert).where(Alert.is_demo.is_(False)))}


def gen(client, headers, body):
    r = client.post("/api/reports/generate", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def recommendation(client, headers, body):
    return gen(client, headers, body)["losses_and_recommendations"]["recommendation"]


def diagnosis_for(client, day):
    cfg, source, now = client.app.state.config, client.app.state.data_source, client.app.state.clock()
    with client.app.state.session_factory() as db:
        [case] = source.anomaly_cases(db, day, day, now)
        return diagnose_case(db, cfg, source, case, rules_for(cfg, source))


# --- energy alerts: once, insert only, no duplicates -------------------------------------------------------------

def test_one_energy_alert_per_case_day_and_none_after_restarts(make_real):
    a1 = energy_alerts(make_real())
    a2 = energy_alerts(make_real(write=False))
    a3 = energy_alerts(make_real(write=False))
    assert list(a1) == ["energy:2026-12-03"]
    assert {k: (v.id, v.description) for k, v in a1.items()} == {k: (v.id, v.description) for k, v in a3.items()}
    assert a2.keys() == a3.keys()
    alert = a1["energy:2026-12-03"]
    assert (alert.priority, alert.title) == ("High", "Critical Performance Drop")
    assert alert.description.startswith("Actual energy was 50.0% lower than expected on Dec 3, 2026.")
    assert str(alert.created_at) == "2026-12-03 21:00:00"  # A5: end of its day, local midnight (UTC+3)


def test_deleted_energy_alert_is_not_created_again(make_real):
    client = make_real()
    headers = login(client)
    alert_id = energy_alerts(client)["energy:2026-12-03"].id
    assert client.delete(f"/api/alerts/{alert_id}", headers=headers).status_code == 200
    restarted = make_real(write=False)
    login(restarted)
    restarted.get("/api/dashboard", headers=login(restarted))
    assert energy_alerts(restarted) == {}


def test_only_cases_within_seven_days_create_alerts(make_real):
    # Nov 25 .. Dec 1 all use the source day Jun 1 (half production): 7 cases, alerts only from Nov 30 (today - 7)
    client = make_real(days=june_days(1, 10, **{"2025-06-01": {"ratio": 0.5}}))
    headers = login(client)
    assert gen(client, headers, {"period": 30})["analysis_results"]["anomaly_detection"]["total_detected_cases"] == 7
    assert sorted(energy_alerts(client)) == ["energy:2026-11-30", "energy:2026-12-01"]


def test_existing_alerts_are_never_modified_and_inspection_alerts_unchanged(make_real, clock):
    client = make_real(days=june_days(1, 10, **{"2025-06-03": {"ratio": 0.5}, "2025-06-08": {"ratio": 0.5}}))
    headers = login(client)
    r = post(client, headers, "Dusty 1.jpeg", PNG, content_type="image/png")
    assert r.status_code == 200, r.text
    inspection = [a for a in client.get("/api/alerts", headers=headers).json()["alerts"] if a["source"] == "image"]
    expected = alert_for_inspection("Dusty", r.json()["confidence"])
    assert [(a["priority"], a["title"], a["description"], a["recommendation"]) for a in inspection] == \
        [(expected.priority, expected.title, expected.description, expected.recommendation)]
    before = all_alert_rows(client)

    clock.advance(days=2)  # Dec 9: Dec 8 closes with a case
    headers = login(client)
    client.get("/api/dashboard", headers=headers)
    after = all_alert_rows(client)
    assert {k: after[k] for k in before} == before  # nothing changed
    new = set(after) - set(before)
    assert [after[k][1] for k in new] == ["energy:2026-12-08"]
    # the Dec 8 alert is about Dec 8: the Dusty result of Dec 7 is its context
    dec8 = energy_alerts(client)["energy:2026-12-08"]
    assert dec8.recommendation == combine_actions(["clean_dust", "inspect_high"])
    assert "the inspection of Dec 7, 2026 detected dust" in dec8.description
    assert "dust detected on Dec 7, 2026" in dec8.description  # a possible cause, not a confirmed one


# --- Clean panels and per-day recommendations ---------------------------------------------------------------------

def test_clean_inspection_never_leads_to_cleaning_and_alerts_stay_per_day(make_real, clock):
    client = make_real(days=june_days(1, 10, **{"2025-06-03": {"ratio": 0.5}, "2025-06-08": {"ratio": 0.5}}))
    headers = login(client)
    assert post(client, headers, "clean_1.jpg", PNG).json()["class_name"] == "Clean"
    clock.advance(days=2)
    headers = login(client)
    client.get("/api/dashboard", headers=headers)
    alerts = energy_alerts(client)
    dec3, dec8 = alerts["energy:2026-12-03"], alerts["energy:2026-12-08"]
    assert dec3.recommendation == INSPECT_HIGH          # no inspection before Dec 3 ended
    assert dec8.recommendation == CLEAN_RULED_OUT       # the Clean result of Dec 7
    for word in ("Clean the", "Clean the panels", "Clean the solar panels"):
        assert word not in dec8.recommendation and word not in dec8.description
    assert "Ruled out: dust or dirt (the inspection of Dec 7, 2026 classified the panel as Clean)" in dec8.description
    assert "weather and season (expected energy already uses the measured sunlight)" in dec8.description

    # Reports combine the actions of the period's own cases only
    assert recommendation(client, headers, {"from": "2026-12-01", "to": "2026-12-09"}) == \
        combine_actions(["inspect_high", "clean_ruled_out"])
    assert recommendation(client, headers, {"from": "2026-12-08", "to": "2026-12-09"}) == CLEAN_RULED_OUT
    assert recommendation(client, headers, {"from": "2026-12-04", "to": "2026-12-06"}) == "No action required."


def test_report_counts_unresolved_inspections_only(make_real, clock):
    client = make_real(days=june_days(1, 10))  # no energy case at all
    headers = login(client)
    period = {"from": "2026-12-01", "to": "2026-12-07"}
    assert recommendation(client, headers, period) == "No action required."
    post(client, headers, "dusty_1.jpg", PNG)
    assert recommendation(client, headers, period) == "Clean the solar panels."
    assert energy_status_24h(client) == "Warning"
    clock.advance(minutes=5)
    headers = login(client)
    post(client, headers, "clean_1.jpg", PNG)  # cleaned: the Dusty case is resolved
    assert recommendation(client, headers, period) == "No action required."
    clock.advance(minutes=5)
    headers = login(client)
    post(client, headers, "electrical_1.jpg", PNG)
    assert recommendation(client, headers, period) == "Arrange an electrical inspection."
    assert energy_status_24h(client) == "Critical"
    rep = gen(client, headers, period)["losses_and_recommendations"]
    assert rep["most_frequent_diagnosis"] == "Electrical Fault"  # ties go to the more severe class (A7), unchanged


# --- evidence from the interval data -------------------------------------------------------------------------------

def test_production_stop_is_observed_and_points_to_the_inverter(make_real):
    stop = {"ratio": 0.7, "zero_power": hhmm_range("10:00", 24)}  # 2 hours at 0 under 1000 W/m²
    client = make_real(days=june_days(1, 10, **{"2025-06-06": stop}))
    login(client)
    alert = energy_alerts(client)["energy:2026-12-06"]
    assert alert.priority == "High"
    assert "Observed: production stayed near zero for 2 hours while sunlight was measured." in alert.description
    assert "Possible causes: an inverter, grid or wiring problem; dust or dirt (no inspection" in alert.description
    assert "shading" not in alert.description  # a stop to zero is not a partial shortfall
    assert alert.recommendation == "Check the inverter and wiring."
    assert "confirmed" not in alert.description.lower()


def test_high_temperature_is_only_possible(make_real):
    client = make_real(days=june_days(1, 10, **{"2025-06-06": {"ratio": 0.6, "temp": 38.0}}))
    login(client)
    d = diagnosis_for(client, date(2026, 12, 6))
    assert "temperature" in d.keys(POSSIBLE) and "daytime average 38.0 °C" in energy_alerts(client)["energy:2026-12-06"].description


def _may_days(**special):
    days = {date(2025, 5, n): {"ratio": 0.85} for n in range(1, 32)}  # November dates use May source days
    days.update(june_days(1, 10))
    for k, v in special.items():
        days[date.fromisoformat(k)] = v
    return days


def test_monthly_bias_b_with_enough_days(make_real):
    client = make_real(days=_may_days(**{"2025-05-20": {"ratio": 0.80}, "2025-05-21": {"ratio": 0.5}}), backfill_days=45)
    login(client)
    d = diagnosis_for(client, date(2026, 11, 20))  # drop 20% <= bias 15% + 5
    est = [f.text for f in d.items(POSSIBLE) if f.key == "estimator"]
    assert est and "in November, actual energy is typically 15.0% below the estimate (29 days)" in est[0]
    assert "estimator" not in diagnosis_for(client, date(2026, 11, 21)).keys(POSSIBLE)  # 50%: far beyond the bias


def test_monthly_bias_b_not_reported_without_enough_days(make_real):
    diag = {**load_config().raw["diagnosis"], "monthly_bias_min_days": 30}
    client = make_real(days=_may_days(**{"2025-05-20": {"ratio": 0.80}}), backfill_days=45, diagnosis=diag)
    login(client)
    assert "estimator" not in diagnosis_for(client, date(2026, 11, 20)).keys(POSSIBLE)  # 29 days < 30


def test_backup_sensor_c_only_with_a_documented_limitation(make_real):
    days = june_days(1, 10, **{"2025-06-06": {"ratio": 0.88, "source": "pyranometer"}})  # drop 12%
    # no daily error (A off); the documented range 0.91..1.24 with equal factors allows 9% + 5% margin
    client = make_real(days=days, daily_mape=None)
    login(client)
    assert "backup sunlight sensor" in energy_alerts(client)["energy:2026-12-06"].description
    undocumented = {**load_config().raw["diagnosis"], "backup_sensor_ratio_range": []}
    client = make_real(days=days, daily_mape=None, diagnosis=undocumented)
    login(client)
    assert "estimator" not in diagnosis_for(client, date(2026, 12, 6)).keys(POSSIBLE)


def test_ghi_day_never_mentions_the_backup_sensor(make_real):
    client = make_real(days=june_days(1, 10, **{"2025-06-06": {"ratio": 0.88}}), daily_mape=None)
    login(client)
    assert "estimator" not in diagnosis_for(client, date(2026, 12, 6)).keys(POSSIBLE)


# --- spec Session 9 checklist: the loss follows the tariff -------------------------------------------------------

def test_changing_the_tariff_changes_the_loss_in_proportion(make_real):
    client = make_real()
    headers = login(client)
    sub = gen(client, headers, {"period": 30})["losses_and_recommendations"]["financial_loss_jod"]
    r = client.put("/api/settings/system", headers=headers,
                   json={"panel_count": 16, "location": "Amman, Jordan", "tariff_type": "Non-Subsidized"})
    assert r.status_code == 200, r.text
    non = gen(client, headers, {"period": 30})["losses_and_recommendations"]["financial_loss_jod"]
    assert sub > 0 and non / sub == pytest.approx(0.164 / 0.072)
