"""Session 16: every analysis belongs to one panel. Per-panel losses add up to the system's expected energy, a new
analysis of the same panel replaces its previous one, Clean restores it, saving the System Settings restores the
original baseline (history kept), recommendations follow the damage percentage (above 5 % only), and Physical Damage
alerts belong to a panel (one active alert per panel; a later Clean analysis resolves it)."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core import texts
from app.db.models import Alert, ConditionReset, Inspection, PanelAssessment
from app.factory import create_app
from app.services.inspections import InvalidUpload, recommendation_for, validate_panel_number
from app.services.panel_condition import ConditionChange, ConditionTimeline, Reset, panel_breakdown
from app.services.photo_assessment import interpolate_loss
from tests.conftest import login
from tests.test_api_inspections import rid
from tests.test_damage_energy_tables import DAMAGE, DUST, with_cracks
from tests.test_panel_condition_energy import N, real, stored_sums, today  # noqa: F401 (fixture)
from tests.test_photo_assessment import jpeg, panel, with_dust

SETTINGS = {"panel_count": N, "location": "Amman, Jordan", "tariff_type": "Subsidized"}


def analyse(client, headers, stub, cls, photo, panel_number=None, conf=97.0):
    stub.next = (cls, conf)
    data = {"request_id": rid()}
    if panel_number is not None:
        data["panel_number"] = str(panel_number)
    r = client.post("/api/inspections/analyze", headers=headers,
                    files={"file": ("IMG.jpg", jpeg(photo), "image/jpeg")}, data=data)
    assert r.status_code == 200, r.text
    return r.json()


def expected(client, headers):
    return today(client, headers)["expected_kwh"]


def loss_of(body):
    return body["energy_impact"]["panel_loss_pct"]


def active_alerts(client, headers):
    return client.get("/api/alerts", headers=headers).json()["alerts"]


def save_settings(client, headers, **changes):
    r = client.put("/api/settings/system", headers=headers, json={**SETTINGS, **changes})
    assert r.status_code == 200, r.text


# --- per-panel losses and aggregation ----------------------------------------------------------------------------------

def test_two_panels_add_their_own_losses_and_a_reinspection_replaces(real):
    client, headers, stub = real()
    base = expected(client, headers)
    actual = today(client, headers)["actual_kwh"]
    stored = stored_sums(client)

    a = analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0), panel_number=3)        # scenario A
    la = loss_of(a)
    assert a["panel_number"] == 3 and la == pytest.approx(interpolate_loss(DUST, a["affected_area"]["pct"]), abs=0.1)
    after_a = expected(client, headers)
    assert after_a == pytest.approx(base * (1 - la / 100 / N))                  # one panel, not the whole system
    assert after_a > base * (1 - la / 100) + 1e-9

    b = analyse(client, headers, stub, "Physical Damage", with_cracks(panel(), 0.5), panel_number=7)  # scenario B
    lb = loss_of(b)
    assert lb > 0
    after_b = expected(client, headers)
    assert after_b == pytest.approx(base * (1 - (la + lb) / 100 / N))           # independent losses add up

    c = analyse(client, headers, stub, "Dusty", with_dust(panel(), 0.5), panel_number=3)       # scenario C
    lc = loss_of(c)
    assert lc != pytest.approx(la)
    assert expected(client, headers) == pytest.approx(base * (1 - (lc + lb) / 100 / N))  # replaced, not stacked
    analyse(client, headers, stub, "Dusty", with_dust(panel(), 0.5), panel_number=3)       # the same again
    assert expected(client, headers) == pytest.approx(base * (1 - (lc + lb) / 100 / N))

    analyse(client, headers, stub, "Clean", panel(), panel_number=7)                       # scenario D
    assert expected(client, headers) == pytest.approx(base * (1 - lc / 100 / N))
    analyse(client, headers, stub, "Clean", panel(), panel_number=3)
    assert expected(client, headers) == pytest.approx(base)                    # every panel restored

    assert today(client, headers)["actual_kwh"] == actual and stored_sums(client) == stored  # actual never changes


def test_dashboard_energy_monitoring_and_panel_split_agree(real, clock):
    client, headers, stub = real()
    base_em = client.get("/api/energy/last7days", headers=headers).json()
    a = analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0), panel_number=2)
    b5 = analyse(client, headers, stub, "Physical Damage", with_cracks(panel(), 0.5), panel_number=5)
    factor = 1 - (loss_of(a) + loss_of(b5)) / 100 / N
    dash = expected(client, headers)
    day = client.get("/api/energy/panels", headers=headers).json()
    em = client.get("/api/energy/last7days", headers=headers).json()
    assert em["today"]["expected_kwh"] == pytest.approx(dash)                       # Energy Monitoring = Dashboard
    assert em["today"]["expected_kwh"] == pytest.approx(base_em["today"]["expected_kwh"] * factor)
    assert em["today"]["actual_kwh"] == base_em["today"]["actual_kwh"]
    assert em["summary"] == base_em["summary"]                                      # closed days unchanged
    b = day["breakdown"]
    assert b["expected_total_kwh"] == pytest.approx(dash) == pytest.approx(day["expected_total_kwh"])
    assert sum(p["expected_kwh"] for p in b["panels"]) == pytest.approx(dash)
    assert [p["panel_number"] for p in b["affected_panels"]] == [2, 5]
    for p in b["affected_panels"]:
        assert p["expected_kwh"] == pytest.approx(b["baseline_total_kwh"] / N * (1 - p["loss_pct"] / 100))
    # the next day, the closed photo day in Energy Monitoring carries the same factor
    photo_day = day["date"]
    clock.advance(days=1)
    em = client.get("/api/energy/last7days", headers=login(client)).json()  # a new login: the token has expired
    row = {r["date"]: r for r in em["days"]}[photo_day]
    with client.app.state.session_factory() as db:
        src, cap = client.app.state.data_source, 8.8
        d = date.fromisoformat(photo_day)
        stored = src._stored_daily_energy(db, d, d, client.app.state.clock())[0].expected_kwh_per_kwp * cap
    assert row["expected_kwh"] == pytest.approx(stored * factor)


def test_the_example_of_20_panels_of_550_w():
    # 20 panels, 32.50 kWh expected: one panel at 44.5 % loss lowers the total by 32.50 / 20 x 0.445 = 0.723 kWh
    t = ConditionTimeline([ConditionChange(date(2026, 12, 26), 1, "Dusty", 98.9, 44.5, "applied", 4)], 20)
    b = panel_breakdown(32.50, t, date(2026, 12, 26))
    assert b["expected_total_kwh"] == pytest.approx(32.50 - 1.625 * 0.445)
    assert 32.50 * t.factor(date(2026, 12, 26)) == pytest.approx(b["expected_total_kwh"])
    assert b["panels"][3]["expected_kwh"] == pytest.approx(1.625 * 0.555)
    assert all(p["expected_kwh"] == pytest.approx(1.625) for p in b["panels"] if p["panel_number"] != 4)


def test_timeline_per_panel_rules():
    d = date.fromisoformat
    c = lambda day, loss, i, p: ConditionChange(d(day), i, "Dusty", 50.0, loss, "applied", p)  # noqa: E731
    t = ConditionTimeline([c("2026-12-01", 20.0, 1, 1), c("2026-12-02", 10.0, 2, 2), c("2026-12-03", 5.0, 3, 1),
                           Reset(d("2026-12-04")), c("2026-12-06", 30.0, 4, 2), c("2026-12-07", 0.0, 5, 2)], 10)
    assert t.total_loss_pct(d("2026-11-30")) == 0
    assert t.total_loss_pct(d("2026-12-01")) == 20
    assert t.total_loss_pct(d("2026-12-02")) == 30          # two panels
    assert t.total_loss_pct(d("2026-12-03")) == 15          # panel 1 replaced: 5 + 10
    assert t.total_loss_pct(d("2026-12-05")) == 0           # reset: the original baseline
    assert t.total_loss_pct(d("2026-12-06")) == 30          # a new analysis after the reset counts
    assert t.total_loss_pct(d("2026-12-08")) == 0           # Clean restores
    assert t.factor(d("2026-12-02")) == pytest.approx(1 - 0.30 / 10)
    # a panel number above the current panel count no longer counts
    assert ConditionTimeline([c("2026-12-01", 20.0, 1, 12)], 10).factor(d("2026-12-02")) == 1.0


def test_the_panel_number_is_checked(real):
    client, headers, stub = real()
    stub.next = ("Dusty", 97.0)
    for bad in ("0", str(N + 1), "-2"):
        r = client.post("/api/inspections/analyze", headers=headers,
                        files={"file": ("IMG.jpg", jpeg(panel()), "image/jpeg")},
                        data={"request_id": rid(), "panel_number": bad})
        assert r.status_code == 422
        assert r.json()["detail"] == texts.MSG_PANEL_NUMBER_INVALID.format(count=N)
    assert validate_panel_number(None, N) == 1
    with pytest.raises(InvalidUpload):
        validate_panel_number(True, N)


# --- Settings reset ----------------------------------------------------------------------------------------------------

def test_saving_unchanged_settings_restores_the_baseline_and_keeps_history(real, clock):
    client, headers, stub = real()
    base = expected(client, headers)
    analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0), panel_number=1)
    analyse(client, headers, stub, "Physical Damage", with_cracks(panel(), 0.5), panel_number=2)
    assert expected(client, headers) < base
    with client.app.state.session_factory() as db:
        stored_before = db.scalar(select(func.count()).select_from(PanelAssessment))

    save_settings(client, headers)                                                          # scenario E
    assert expected(client, headers) == pytest.approx(base)
    clock.advance(seconds=1)  # the test clock stands still; real analyses come after the save
    with client.app.state.session_factory() as db:
        assert db.scalar(select(func.count()).select_from(PanelAssessment)) == stored_before  # history kept
        assert db.scalar(select(func.count()).select_from(Inspection).where(Inspection.panel_number.is_not(None))) == 2
        assert db.scalar(select(func.count()).select_from(ConditionReset)) == 1

    again = analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0), panel_number=1)
    assert expected(client, headers) == pytest.approx(base * (1 - loss_of(again) / 100 / N))  # from the baseline


def test_changed_settings_use_the_new_baseline(real):
    client, headers, stub = real()
    analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0), panel_number=1)
    base16 = today(client, headers)
    save_settings(client, headers, panel_count=20)
    after = expected(client, headers)
    # 20 panels of the same rating: capacity x 20/16, and no image-derived loss any more
    original16 = client.get("/api/energy/panels", headers=headers).json()["breakdown"]["baseline_total_kwh"]
    assert after == pytest.approx(original16)
    assert after > base16["expected_kwh"]


def test_conditions_and_the_reset_persist_after_a_backend_restart(real, make_config, tmp_path, clock):
    client, headers, stub = real()
    base = expected(client, headers)
    body = analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0), panel_number=4)
    reduced = expected(client, headers)
    assert reduced < base
    cfg = client.app.state.config

    def restart():
        app = create_app(config=cfg, db_path=tmp_path / "test.db", clock=clock)
        c = TestClient(app)
        c.__enter__()
        c.app.state.image_classifier = stub
        return c

    second = restart()
    try:
        h = login(second)
        assert expected(second, h) == pytest.approx(reduced)
        assert expected(second, h) == pytest.approx(base * (1 - loss_of(body) / 100 / N))
        save_settings(second, h)
    finally:
        second.__exit__(None, None, None)
    third = restart()
    try:
        assert expected(third, login(third)) == pytest.approx(base)
    finally:
        third.__exit__(None, None, None)


# --- recommendations ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cls,pct,text", [
    ("Dusty", 4, None), ("Dusty", 5, None), ("Dusty", 6, "Panel needs cleaning."),
    ("Bird Droppings", 5, None), ("Bird Droppings", 36, "Panel needs cleaning."),
    ("Physical Damage", 0, None), ("Physical Damage", 5, None), ("Physical Damage", 6, "Technician inspection required."),
    ("Clean", 0, None),
])
def test_recommendation_follows_the_damage_percentage(cls, pct, text):
    assert recommendation_for(cls, {"pct": pct, "description": "x"}, 5.0) == text


def test_recommendation_never_uses_the_confidence(real):
    client, headers, stub = real()
    low = analyse(client, headers, stub, "Dusty", panel(), panel_number=1, conf=99.9)    # a clean-looking surface
    assert low["damage"]["pct"] <= 5 and low["recommendation"] is None
    high = analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0), panel_number=1, conf=61.0)
    assert high["damage"]["pct"] > 5 and high["recommendation"] == "Panel needs cleaning."
    clean = analyse(client, headers, stub, "Clean", panel(), panel_number=1)
    assert clean["damage"]["pct"] == 0 and clean["recommendation"] is None


# --- Physical Damage alerts -------------------------------------------------------------------------------------------

def test_physical_damage_alert_per_panel_and_clean_resolves_it(real):
    client, headers, stub = real()
    n0 = len(active_alerts(client, headers))
    first = analyse(client, headers, stub, "Physical Damage", with_cracks(panel(), 0.5), panel_number=6, conf=95.0)
    pct = first["damage"]["pct"]
    assert pct > 5 and first["recommendation"] == "Technician inspection required."
    alerts = active_alerts(client, headers)
    assert len(alerts) == n0 + 1 and first["active_count"] == n0 + 1
    assert alerts[0]["title"] == "Physical Damage Detected on Panel 6"
    assert alerts[0]["description"] == (f"The system detected physical damage on Panel 6 ({pct}% of the panel surface) "
                                        f"with 95.0% confidence.")

    again = analyse(client, headers, stub, "Physical Damage", with_cracks(panel(), 1.0), panel_number=6, conf=90.0)
    alerts = active_alerts(client, headers)
    assert len(alerts) == n0 + 1                                                # no duplicate for the same panel
    assert f"({again['damage']['pct']}% of the panel surface) with 90.0%" in alerts[0]["description"]

    analyse(client, headers, stub, "Physical Damage", with_cracks(panel(), 0.5), panel_number=8)
    assert len(active_alerts(client, headers)) == n0 + 2                        # another panel: its own alert

    clean = analyse(client, headers, stub, "Clean", panel(), panel_number=6)
    assert clean["active_count"] == n0 + 1
    titles = [a["title"] for a in active_alerts(client, headers)]
    assert "Physical Damage Detected on Panel 6" not in titles and "Physical Damage Detected on Panel 8" in titles
    with client.app.state.session_factory() as db:  # resolved, not deleted
        row = db.scalars(select(Alert).where(Alert.panel_number == 6)).one()
        assert row.resolved_at is not None


def test_no_physical_damage_alert_at_5_percent_or_less(real):
    client, headers, stub = real()
    n0 = len(active_alerts(client, headers))
    small = analyse(client, headers, stub, "Physical Damage", panel(), panel_number=9)   # no cracks: about 0 %
    assert small["damage"]["pct"] <= 5
    assert small["recommendation"] is None and small["alert"] is None
    assert len(active_alerts(client, headers)) == n0
    assert loss_of(small) == pytest.approx(interpolate_loss(DAMAGE, small["affected_area"]["pct"]), abs=0.1) == 0


def test_other_classes_keep_their_existing_alerts(real):
    client, headers, stub = real()
    body = analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0), panel_number=1)
    assert body["alert"]["title"] == texts.INSPECTION_ALERTS["Dusty"]["title"]


# --- schema update with backup -----------------------------------------------------------------------------------------

def test_a_session15_database_is_backed_up_then_updated_without_losing_rows(real, tmp_path):
    import sqlite3

    from app.db.base import make_engine
    from app.db.init_db import create_tables
    from app.db.migrations import backup_before_schema_change, pending_schema_changes, run_migrations

    client, headers, stub = real()
    analyse(client, headers, stub, "Physical Damage", with_cracks(panel(), 0.5), panel_number=2)
    client.__exit__(None, None, None)
    db_path = tmp_path / "test.db"
    con = sqlite3.connect(db_path)  # make it look like a Session 15 database
    con.execute("DROP TABLE condition_resets")
    for table, col in (("inspections", "panel_number"), ("alerts", "panel_number"), ("alerts", "resolved_at")):
        con.execute(f"ALTER TABLE {table} DROP COLUMN {col}")
    con.commit()
    rows_before = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                   for t in ("inspections", "alerts", "panel_assessments", "energy_readings")}
    con.close()

    engine = make_engine(db_path)
    assert pending_schema_changes(engine) == ["table condition_resets", "column inspections.panel_number",
                                              "column alerts.panel_number", "column alerts.resolved_at"]
    backup = backup_before_schema_change(engine, db_path)
    assert backup is not None and backup.exists()
    old = sqlite3.connect(backup)
    assert "panel_number" not in {r[1] for r in old.execute("PRAGMA table_info(inspections)")}
    old.close()
    create_tables(engine)
    run_migrations(engine)
    assert pending_schema_changes(engine) == []
    engine.dispose()
    con = sqlite3.connect(db_path)
    assert {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in rows_before} == rows_before
    assert con.execute("SELECT COUNT(*) FROM inspections WHERE panel_number IS NOT NULL").fetchone()[0] == 0
    con.close()
