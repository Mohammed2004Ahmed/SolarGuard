"""GET /energy/last7days (spec §7, §9.3, A3) and the live reload of the Demo Dataset (§16.2 Session 3)."""

import json
import shutil

import pytest
from sqlalchemy import func, select

from app.core import texts
from app.db.models import EnergyReading
from app.services.energy import summarise
from tests.conftest import login, energy_status_24h

CAP = 8.8  # default 16 panels x 550 W


def last7(client, headers):
    r = client.get("/api/energy/last7days", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_requires_login(client):
    assert client.get("/api/energy/last7days").status_code == 401


def test_window_is_last_7_closed_days(client, auth):
    body = last7(client, auth)
    assert body["period"] == {"start": "2026-11-30", "end": "2026-12-06"}  # today 2026-12-07 excluded
    assert [d["date"] for d in body["days"]] == [
        "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06",
    ]
    assert body["data_source"] == "demo" and body["is_demo"] is True and body["error"] is None


def test_values_follow_demo_dataset_and_capacity(client, auth):
    ds = client.app.state.demo_dataset
    body = last7(client, auth)
    for row, offset in zip(body["days"], range(-7, 0)):
        p = ds.day_for_offset(offset)
        assert row["expected_kwh"] == pytest.approx(p.expected_kwh_per_kwp * CAP)
        assert row["actual_kwh"] == pytest.approx(p.actual_kwh_per_kwp * CAP)
    s = body["summary"]
    assert s["expected_kwh"] == pytest.approx(sum(d["expected_kwh"] for d in body["days"]))
    assert s["actual_kwh"] == pytest.approx(sum(d["actual_kwh"] for d in body["days"]))
    assert s["difference_kwh"] == pytest.approx(s["expected_kwh"] - s["actual_kwh"])
    assert s["difference_pct"] == pytest.approx(s["difference_kwh"] / s["expected_kwh"] * 100)
    assert s["direction"] == "lower"
    assert body["status"] == ds.energy_status_last_7_days == "Normal"


def test_panel_count_rescales(client, auth):
    before = last7(client, auth)["summary"]
    r = client.put("/api/settings/system", headers=auth,
                   json={"panel_count": 20, "location": "Amman, Jordan", "tariff_type": "Subsidized"})
    assert r.status_code == 200, r.text
    after = last7(client, auth)
    assert after["settings"]["capacity_kwp"] == pytest.approx(11.0)
    assert after["summary"]["actual_kwh"] == pytest.approx(before["actual_kwh"] * 20 / 16)
    assert after["summary"]["difference_pct"] == pytest.approx(before["difference_pct"])


def test_consistent_with_dashboard(client, auth):
    """Same stored readings: the 7-day days that fall in the current month add up, with today so far,
    to the dashboard's Monthly Production."""
    days = last7(client, auth)["days"]
    dash = client.get("/api/dashboard", headers=auth).json()["cards"]
    in_month = sum(d["actual_kwh"] for d in days if d["date"].startswith("2026-12"))
    today = dash["today_production"]["data"]["actual_kwh"]
    assert dash["monthly_summary"]["data"]["monthly_production_kwh"] == pytest.approx(in_month + today)


@pytest.mark.parametrize("expected,actual,direction", [
    (100.0, 90.0, "lower"),
    (100.0, 110.0, "higher"),
    (100.0, 100.0, "in_line"),
    (100.0, 99.96, "in_line"),   # 0.04% rounds to 0.0%
    (100.0, 99.9, "lower"),      # 0.1%
    (0.0, 0.0, "in_line"),       # no expected energy: no percentage
])
def test_summary_direction(expected, actual, direction):
    s = summarise(expected, actual)
    assert s["direction"] == direction
    if expected == 0:
        assert s["difference_pct"] is None


def test_real_data_source_returns_no_invented_data(make_client):
    client = make_client(data_source="real")
    body = last7(client, login(client))
    assert body["data_source"] == "real" and body["is_demo"] is False
    assert body["error"] == texts.MSG_REAL_DATA_NOT_AVAILABLE  # the prepared files are missing
    assert body["summary"] is None and body["status"] is None
    assert all(d["expected_kwh"] is None and d["actual_kwh"] is None for d in body["days"])


def test_no_readings_gives_empty_result(client, auth):
    with client.app.state.session_factory() as db:
        db.query(EnergyReading).delete()
        db.commit()

    class Empty(type(client.app.state.data_source)):
        def prepare(self, db, now_utc):
            return None

    src = client.app.state.data_source
    client.app.state.data_source = Empty(src.cfg, src.dataset, None)
    body = last7(client, auth)
    assert body["error"] is None and body["summary"] is None and body["status"] is None
    assert all(d["actual_kwh"] is None for d in body["days"])


# --- live reload: "change a value in the Demo Dataset and reload, and it changes on screen" -----------

@pytest.fixture
def dataset_copy(tmp_path, make_config):
    from app.core.config import load_config

    src = load_config().path("demo_dataset")
    dst = tmp_path / "demo_dataset.json"
    shutil.copyfile(src, dst)
    return dst


def _client_with_dataset(make_client, make_config, dataset_path):
    from app.core.config import load_config

    paths = {**make_config().raw["paths"], "demo_dataset": str(dataset_path)}
    return make_client(paths=paths)


def _edit(path, fn):
    raw = json.loads(path.read_text(encoding="utf-8"))
    fn(raw)
    path.write_text(json.dumps(raw, indent=2), encoding="utf-8")


def _set_day(raw, offset, expected=None, actual=None):
    for d in raw["energy"]["daily_profile"]:
        if d["day_offset"] == offset:
            if expected is not None:
                d["expected_kwh_per_kwp"] = expected
            if actual is not None:
                d["actual_kwh_per_kwp"] = actual


def test_edited_dataset_value_appears_on_next_request(make_client, make_config, dataset_copy):
    client = _client_with_dataset(make_client, make_config, dataset_copy)
    auth = login(client)
    before = last7(client, auth)
    v_before = client.get("/api/changes", headers=auth).json()["version"]

    # Session 9: the banner status comes from the shared status functions (the highest band of the 7 closed days),
    # so the edit adds the Medium case of the lowered day instead of a stored status value.
    _edit(dataset_copy, lambda raw: (_set_day(raw, -1, actual=2.5),
                                     raw["anomaly_cases"].append({"day_offset": -1, "band": "Medium"})))
    after = last7(client, auth)
    assert after["days"][-1]["actual_kwh"] == pytest.approx(2.5 * CAP)
    assert after["days"][-1]["actual_kwh"] != pytest.approx(before["days"][-1]["actual_kwh"])
    assert after["days"][0] == before["days"][0]  # untouched days unchanged
    assert after["status"] == "Warning"
    assert client.get("/api/changes", headers=auth).json()["version"] > v_before

    with client.app.state.session_factory() as db:  # rebuilt, not duplicated
        n = db.scalar(select(func.count()).select_from(EnergyReading))
        distinct = db.scalar(select(func.count(func.distinct(EnergyReading.ts_utc))))
    assert n == distinct


def test_edited_today_value_reaches_dashboard(make_client, make_config, dataset_copy):
    client = _client_with_dataset(make_client, make_config, dataset_copy)
    auth = login(client)
    # Session 9: System Status = the drop of the last 24 hours (shared status functions): yesterday at 10% of the
    # expected energy and today at 80% give a drop above 40% -> Critical.
    _edit(dataset_copy, lambda raw: (_set_day(raw, 0, expected=5.0, actual=4.0), _set_day(raw, -1, actual=0.41)))
    c = client.get("/api/dashboard", headers=auth).json()["cards"]
    frac = 0.005 + 0.040 + 0.080 + 0.120
    assert c["today_production"]["data"]["expected_kwh"] == pytest.approx(5.0 * frac * CAP)
    assert c["today_production"]["data"]["actual_kwh"] == pytest.approx(4.0 * frac * CAP)
    assert energy_status_24h(client) == "Critical"  # Session 14: no longer on the Dashboard card (weather there)


def test_invalid_edit_keeps_previous_values(make_client, make_config, dataset_copy, caplog):
    client = _client_with_dataset(make_client, make_config, dataset_copy)
    auth = login(client)
    before = last7(client, auth)
    dataset_copy.write_text("{ not json", encoding="utf-8")
    assert last7(client, auth) == {**before, "generated_at": before["generated_at"]}
    assert last7(client, auth)["summary"] == before["summary"]
    assert sum("invalid" in r.message for r in caplog.records) == 1  # logged once, not per request


def test_edit_while_stopped_is_applied_at_startup(make_client, make_config, dataset_copy):
    client = _client_with_dataset(make_client, make_config, dataset_copy)
    login(client)
    client.__exit__(None, None, None)
    _edit(dataset_copy, lambda raw: _set_day(raw, -2, actual=1.0))
    client2 = _client_with_dataset(make_client, make_config, dataset_copy)
    body = last7(client2, login(client2))
    assert body["days"][-2]["actual_kwh"] == pytest.approx(1.0 * CAP)
