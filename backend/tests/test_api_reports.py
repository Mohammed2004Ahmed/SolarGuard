"""POST /reports/generate: Last 30/60/90 Days and custom periods (spec §9.6; Session 5, periods Session 8)."""

from datetime import timedelta

import pytest
from sqlalchemy import delete, func, select

from app.core import texts
from app.db.models import EnergyReading, Inspection, ReportSnapshot
from app.services.calculations import drop_pct
from app.services.reports import last_n_days, most_frequent_diagnosis
from tests.conftest import login
from tests.test_api_inspections import photo, post

CAP = 8.8
TARIFF = 0.072
# Fake clock: 2026-12-07 10:30 Amman = anchor day. Last 30 Days = 2026-11-08 .. 2026-12-07 (offsets -29..0).
TODAY_FRACTION = 0.005 + 0.040 + 0.080 + 0.120


def report(client, headers, body=None):  # noqa: D103
    r = client.post("/api/reports/generate", headers=headers, json=body if body is not None else {"period": 30})
    assert r.status_code == 200, r.text
    return r.json()


def test_requires_login(client):
    assert client.post("/api/reports/generate", json={"period": 30}).status_code == 401


def test_period_is_last_30_days_including_today(client, auth):
    b = report(client, auth)
    assert b["period"] == {"kind": "last_n_days", "days": 30, "start": "2026-11-08", "end": "2026-12-07"}
    assert b["empty"] is False and b["message"] is None and b["is_demo"] is True and b["errors"] == {}
    assert isinstance(b["snapshot_id"], str) and len(b["snapshot_id"]) == 36  # stored snapshot (Session 8)


def test_no_body_gives_default_report(client, auth):
    r = client.post("/api/reports/generate", headers=auth)
    assert r.status_code == 200 and r.json()["period"]["days"] == 30


@pytest.mark.parametrize("body,expected", [
    ({"period": 60}, {"kind": "last_n_days", "days": 60, "start": "2026-10-09", "end": "2026-12-07"}),
    ({"period": 90}, {"kind": "last_n_days", "days": 90, "start": "2026-09-09", "end": "2026-12-07"}),
    ({"from": "2026-11-01", "to": "2026-11-30"}, {"kind": "custom", "days": 30, "start": "2026-11-01", "end": "2026-11-30"}),
    ({"from": "2026-12-01", "to": "2026-12-07"}, {"kind": "custom", "days": 7, "start": "2026-12-01", "end": "2026-12-07"}),
])
def test_supported_periods(client, auth, body, expected):
    b = report(client, auth, body)
    assert b["period"] == expected


@pytest.mark.parametrize("body,message", [
    ({"period": 45}, texts.MSG_REPORT_PERIOD_INVALID),
    ({"period": "30"}, texts.MSG_REPORT_PERIOD_INVALID),
    ({"period": True}, texts.MSG_REPORT_PERIOD_INVALID),
    ([30], texts.MSG_REPORT_PERIOD_INVALID),
    ({"period": 30, "from": "2026-11-01"}, texts.MSG_REPORT_PERIOD_INVALID),
    ({"from": "2026-11-01"}, texts.MSG_REPORT_DATES_REQUIRED),
    ({"from": "", "to": "2026-11-30"}, texts.MSG_REPORT_DATES_REQUIRED),
    ({"from": "2026-11-01", "to": None}, texts.MSG_REPORT_DATES_REQUIRED),
    ({"from": "2026-11-31", "to": "2026-12-01"}, texts.MSG_REPORT_DATE_INVALID),
    ({"from": "01/11/2026", "to": "2026-12-01"}, texts.MSG_REPORT_DATE_INVALID),
    ({"from": 20261101, "to": "2026-12-01"}, texts.MSG_REPORT_DATE_INVALID),
    ({"from": "2026-12-01", "to": "2026-12-08"}, texts.MSG_REPORT_FUTURE_DATES),
    ({"from": "2026-12-08", "to": "2026-12-09"}, texts.MSG_REPORT_FUTURE_DATES),
    ({"from": "2026-11-30", "to": "2026-11-01"}, texts.MSG_REPORT_FROM_BEFORE_TO),
    ({"from": "2026-11-30", "to": "2026-11-30"}, texts.MSG_REPORT_FROM_BEFORE_TO),
])
def test_invalid_periods_are_rejected_with_messages(client, auth, body, message):
    r = client.post("/api/reports/generate", headers=auth, json=body)
    assert r.status_code == 422
    assert r.json()["detail"] == message
    with client.app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(ReportSnapshot)) == 0  # nothing stored


def test_spec_messages_are_exact():
    assert texts.MSG_REPORT_DATES_REQUIRED == "Please select both From Date and To Date."
    assert texts.MSG_REPORT_FROM_BEFORE_TO == "From Date must be earlier than To Date."
    assert texts.MSG_REPORT_FUTURE_DATES == "Future dates are not allowed. Please select a valid date range."
    assert texts.MSG_REPORT_EXPIRED == "This report has expired. Please generate it again."


def test_custom_period_uses_the_range_in_every_section(client, auth):
    """Dec 1..6 only: energy of those days, the demo case of offset -3 (Dec 4), inspections of offsets -6..-1."""
    ds = client.app.state.demo_dataset
    b = report(client, auth, {"from": "2026-12-01", "to": "2026-12-06"})
    days = [ds.day_for_offset(o) for o in range(-6, 0)]
    exp = sum(d.expected_kwh_per_kwp for d in days) * CAP
    act = sum(d.actual_kwh_per_kwp for d in days) * CAP
    assert b["energy_production"]["expected_kwh"] == pytest.approx(exp)
    assert b["energy_production"]["actual_kwh"] == pytest.approx(act)
    loss = sum(max(0, d.expected_kwh_per_kwp - d.actual_kwh_per_kwp) for d in days) * CAP * TARIFF
    assert b["losses_and_recommendations"]["financial_loss_jod"] == pytest.approx(loss)
    a = b["analysis_results"]["anomaly_detection"]
    d4 = ds.day_for_offset(-3)
    assert a["total_detected_cases"] == 1
    assert a["average_performance_drop_pct"] == pytest.approx(drop_pct(d4.expected_kwh_per_kwp, d4.actual_kwh_per_kwp))
    # seeded inspections at offsets -6, -2, -1 fall in Dec 1..6 (offsets -20, -12, -9 do not)
    counts = b["analysis_results"]["image_classification"]["counts"]
    assert sum(counts.values()) == 3
    assert a["system_status"] in texts.SYSTEM_STATUSES


def test_longer_periods_contain_the_shorter_ones(client, auth):
    r30, r60, r90 = (report(client, auth, {"period": n}) for n in (30, 60, 90))
    # The demo history covers 31 days, so 60 and 90 days contain the same energy as 30 + one more day at most
    assert r60["energy_production"]["actual_kwh"] >= r30["energy_production"]["actual_kwh"]
    assert r90["energy_production"]["actual_kwh"] == pytest.approx(r60["energy_production"]["actual_kwh"])
    for key in ("Clean", "Dusty", "Bird Droppings", "Physical Damage", "Electrical Fault"):
        assert r90["analysis_results"]["image_classification"]["counts"][key] >= r30["analysis_results"]["image_classification"]["counts"][key]


def test_period_before_any_data_is_empty(client, auth):
    b = report(client, auth, {"from": "2025-01-01", "to": "2025-01-31"})
    assert b["empty"] is True and b["message"] == texts.MSG_REPORT_NO_DATA and b["snapshot_id"] is None
    assert b["analysis_results"]["anomaly_detection"]["system_status"] is None


def test_energy_production_from_demo_data(client, auth):
    ds = client.app.state.demo_dataset
    days = [ds.day_for_offset(o) for o in range(-29, 0)]
    exp = sum(d.expected_kwh_per_kwp for d in days) * CAP + 4.05 * TODAY_FRACTION * CAP
    act = sum(d.actual_kwh_per_kwp for d in days) * CAP + 3.86 * TODAY_FRACTION * CAP
    e = report(client, auth)["energy_production"]
    assert e["expected_kwh"] == pytest.approx(exp)
    assert e["actual_kwh"] == pytest.approx(act)
    assert e["difference_kwh"] == pytest.approx(exp - act)
    assert e["difference_pct"] == pytest.approx((exp - act) / exp * 100)
    assert e["direction"] == "lower"


def test_anomaly_detection(client, auth):
    ds = client.app.state.demo_dataset
    a = report(client, auth)["analysis_results"]["anomaly_detection"]
    drops = [drop_pct(ds.day_for_offset(o).expected_kwh_per_kwp, ds.day_for_offset(o).actual_kwh_per_kwp) for o in (-17, -3)]
    assert a["total_detected_cases"] == 2
    assert a["average_performance_drop_pct"] == pytest.approx(sum(drops) / 2)
    assert a["average_performance_drop_pct"] > 0  # A6: positive
    assert a["system_status"] == "Warning"


def test_image_classification_counts_all_five_classes(client, auth):
    counts = report(client, auth)["analysis_results"]["image_classification"]["counts"]
    # seeded inspections at offsets -20, -12, -9, -6, -2, -1: Clean x4, Bird Droppings, Dusty
    assert counts == {"Clean": 4, "Dusty": 1, "Bird Droppings": 1, "Physical Damage": 0, "Electrical Fault": 0}


def test_losses_and_recommendation(client, auth):
    ds = client.app.state.demo_dataset
    days = [ds.day_for_offset(o) for o in range(-29, 0)]
    loss = sum(max(0, d.expected_kwh_per_kwp - d.actual_kwh_per_kwp) for d in days) * CAP * TARIFF
    loss += (4.05 - 3.86) * TODAY_FRACTION * CAP * TARIFF
    l = report(client, auth)["losses_and_recommendations"]
    assert l["financial_loss_jod"] == pytest.approx(loss)
    assert l["most_frequent_diagnosis"] == "Clean"
    # Session 9: the recommendation reflects the period's cases, not the most frequent diagnosis alone: two Low
    # energy cases (demo days -17 and -3, each after a Clean inspection) and no unresolved inspection
    # (the Dusty result of day -2 is followed by the Clean result of day -1).
    assert l["recommendation"] == "Monitor the system for further changes."


def test_new_inspections_are_counted_and_change_the_diagnosis(client, auth):
    for i in range(1, 5):
        post(client, auth, f"Dusty {i}.jpeg", photo(f"Dusty {i}.jpeg"))
    b = report(client, auth)
    assert b["analysis_results"]["image_classification"]["counts"]["Dusty"] == 5
    assert b["losses_and_recommendations"]["most_frequent_diagnosis"] == "Dusty"
    assert b["losses_and_recommendations"]["recommendation"] == "Clean the solar panels."


def test_tie_goes_to_more_severe_class():
    assert most_frequent_diagnosis({"Clean": 2, "Dusty": 2, "Bird Droppings": 0, "Physical Damage": 0, "Electrical Fault": 0}) == "Dusty"
    assert most_frequent_diagnosis({"Clean": 1, "Dusty": 1, "Bird Droppings": 1, "Physical Damage": 1, "Electrical Fault": 1}) == "Electrical Fault"
    assert most_frequent_diagnosis({"Clean": 0, "Dusty": 0, "Bird Droppings": 0, "Physical Damage": 0, "Electrical Fault": 0}) is None


def test_last_n_days_definition():
    from datetime import date
    assert last_n_days(date(2026, 11, 26), 30) == (date(2026, 10, 28), date(2026, 11, 26))


def test_consistent_with_dashboard_and_energy_monitoring(client, auth):
    """Same stored readings: the report's actual energy = the 7 days of Energy Monitoring + today
    + the other 22 days; December days + today = Monthly Production."""
    rep = report(client, auth)["energy_production"]
    en = client.get("/api/energy/last7days", headers=auth).json()
    dash = client.get("/api/dashboard", headers=auth).json()["cards"]
    ds = client.app.state.demo_dataset
    others = sum(ds.day_for_offset(o).actual_kwh_per_kwp for o in range(-29, -7)) * CAP
    seven = sum(d["actual_kwh"] for d in en["days"])
    today = dash["today_production"]["data"]["actual_kwh"]
    assert rep["actual_kwh"] == pytest.approx(others + seven + today)


def test_capacity_and_tariff_rescale(client, auth):
    before = report(client, auth)
    r = client.put("/api/settings/system", headers=auth, json={"panel_count": 32, "location": "Irbid, Jordan", "tariff_type": "Non-Subsidized"})
    assert r.status_code == 200
    after = report(client, auth)
    assert after["energy_production"]["actual_kwh"] == pytest.approx(before["energy_production"]["actual_kwh"] * 2)
    assert after["energy_production"]["difference_pct"] == pytest.approx(before["energy_production"]["difference_pct"])
    assert after["losses_and_recommendations"]["financial_loss_jod"] == pytest.approx(
        before["losses_and_recommendations"]["financial_loss_jod"] * 2 * 0.164 / 0.072)
    assert after["analysis_results"]["anomaly_detection"] == before["analysis_results"]["anomaly_detection"]


def test_empty_period_gives_na_and_message(client, auth):
    class NoPrepare(type(client.app.state.data_source)):
        def prepare(self, db, now_utc):
            return None

    with client.app.state.session_factory() as db:
        db.execute(delete(EnergyReading))
        db.execute(delete(Inspection))
        db.commit()
    src = client.app.state.data_source
    client.app.state.data_source = NoPrepare(src.cfg, src.dataset, None)
    b = report(client, auth)
    assert b["empty"] is True and b["message"] == "No data available for the selected period"
    assert set(b["energy_production"].values()) == {None}
    assert b["analysis_results"]["anomaly_detection"] == {"total_detected_cases": None, "average_performance_drop_pct": None, "system_status": None}
    assert set(b["analysis_results"]["image_classification"]["counts"].values()) == {None}
    assert set(b["losses_and_recommendations"].values()) == {None}


def test_only_inspections_still_reports_them(client, auth):
    class NoPrepare(type(client.app.state.data_source)):
        def prepare(self, db, now_utc):
            return None

    with client.app.state.session_factory() as db:
        db.execute(delete(EnergyReading))
        db.commit()
    src = client.app.state.data_source
    client.app.state.data_source = NoPrepare(src.cfg, src.dataset, None)
    b = report(client, auth)
    assert b["empty"] is False
    assert b["energy_production"]["actual_kwh"] is None
    assert b["analysis_results"]["anomaly_detection"]["total_detected_cases"] is None
    assert b["analysis_results"]["image_classification"]["counts"]["Clean"] == 4


def test_real_data_source_invents_nothing(make_client):
    client = make_client(data_source="real")
    b = report(client, login(client))
    assert b["data_source"] == "real" and b["is_demo"] is False
    assert b["energy_production"]["actual_kwh"] is None
    assert b["analysis_results"]["anomaly_detection"]["system_status"] is None
    assert b["errors"]["energy"] == texts.MSG_REAL_DATA_NOT_AVAILABLE  # the prepared files are missing
    assert b["empty"] is True


def test_report_has_exactly_three_sections(client, auth):
    b = report(client, auth)
    sections = [k for k in b if k in ("energy_production", "analysis_results", "losses_and_recommendations")]
    assert sections == ["energy_production", "analysis_results", "losses_and_recommendations"]
    assert set(b["analysis_results"]) == {"anomaly_detection", "image_classification"}
