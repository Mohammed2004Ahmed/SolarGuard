"""Session 15: damage percentage and its fixed descriptions, the approved energy-loss lookup tables, the crack
estimate for Physical Damage, the Electrical Fault confirmation, and the backup before a schema change."""

from __future__ import annotations

import sqlite3

import numpy as np
import pytest
from PIL import Image, ImageDraw
from sqlalchemy import select

from app.core import texts
from app.core.config import load_config
from app.db.models import PanelAssessment
from app.services.inspections import damage_dict
from app.services.panel_surface import analyse_surface, affected_share
from app.services.photo_assessment import assess, interpolate_loss, panel_loss_pct
from tests.conftest import login
from tests.test_api_inspections import post
from tests.test_panel_condition_energy import N, analyse, real, stored_sums, today, week  # noqa: F401 (fixture)
from tests.test_photo_assessment import jpeg, panel, result, with_dust

CFG = load_config().raw["photo_assessment"]
DUST = CFG["energy_loss_tables"]["dust_and_droppings"]
DAMAGE = CFG["energy_loss_tables"]["physical_damage"]

# the APPROVED tables, written out again so that any change in config.yaml is noticed
APPROVED_DUST = {0: 0, 5: 0, 10: 2, 20: 5, 30: 10, 40: 15, 50: 20, 60: 25, 70: 30, 80: 35, 90: 40, 100: 45}
APPROVED_DAMAGE = {0: 0, 5: 0, 10: 5, 20: 10, 30: 20, 40: 35, 50: 50, 60: 65, 70: 80, 80: 90, 90: 100, 100: 100}


def with_cracks(im: Image.Image, share: float, seed: int = 2) -> Image.Image:
    """Thin bright crack lines in random directions over the left `share` of the panel (shattered glass)."""
    im = im.copy()
    d = ImageDraw.Draw(im)
    w, h = im.size
    cut = int(w * share)
    rng = np.random.default_rng(seed)
    for _ in range(int(cut * h / 90)):
        x, y, a, length = rng.uniform(0, cut), rng.uniform(0, h), rng.uniform(0, np.pi), rng.uniform(8, 30)
        d.line([(x, y), (np.clip(x + length * np.cos(a), 0, cut - 1), np.clip(y + length * np.sin(a), 0, h - 1))],
               fill=(240, 240, 245), width=1)
    return im


# --- the approved lookup tables ------------------------------------------------------------------------------------

def test_config_holds_exactly_the_approved_tables():
    assert {int(a): l for a, l in DUST} == APPROVED_DUST
    assert {int(a): l for a, l in DAMAGE} == APPROVED_DAMAGE
    assert CFG["energy_loss_table_of"] == {"Dusty": "dust_and_droppings", "Bird Droppings": "dust_and_droppings",
                                           "Physical Damage": "physical_damage"}  # no table for Electrical Fault


@pytest.mark.parametrize("area,loss", sorted(APPROVED_DUST.items()))
def test_every_dusty_and_bird_droppings_reference_value(area, loss):
    for cls in ("Dusty", "Bird Droppings"):  # both use the same table
        got, kind = panel_loss_pct(cls, float(area), CFG)
        assert got == pytest.approx(loss)
        assert kind == ("applied" if loss > 0 else "below_threshold")


@pytest.mark.parametrize("area,loss", sorted(APPROVED_DAMAGE.items()))
def test_every_physical_damage_reference_value(area, loss):
    got, kind = panel_loss_pct("Physical Damage", float(area), CFG)
    assert got == pytest.approx(loss)
    assert kind == ("applied" if loss > 0 else "below_threshold")


def test_linear_interpolation_between_reference_points():
    assert interpolate_loss(DUST, 15) == pytest.approx(3.5)        # between 10 % (2) and 20 % (5)
    assert interpolate_loss(DUST, 7.5) == pytest.approx(1.0)       # between 5 % (0) and 10 % (2)
    assert interpolate_loss(DUST, 95) == pytest.approx(42.5)
    assert interpolate_loss(DAMAGE, 15) == pytest.approx(7.5)      # between 10 % (5) and 20 % (10)
    assert interpolate_loss(DAMAGE, 45) == pytest.approx(42.5)     # between 40 % (35) and 50 % (50)
    assert interpolate_loss(DAMAGE, 33.3) == pytest.approx(20 + 15 * 0.33)
    assert interpolate_loss(DAMAGE, 85) == pytest.approx(95.0)


def test_thresholds_and_cap():
    for area in (0.0, 1.0, 4.99, 5.0):  # 0 % up to and including 5 %: no loss
        assert interpolate_loss(DUST, area) == 0.0 and interpolate_loss(DAMAGE, area) == 0.0
    assert interpolate_loss(DUST, 5.1) > 0.0
    assert interpolate_loss(DUST, 130) == 45.0 and interpolate_loss(DAMAGE, 250) == 100.0  # capped at 100 %
    assert interpolate_loss(DUST, -3) == 0.0


def test_the_loss_is_never_the_area_and_the_formula_is_expected_times_one_minus_rate():
    loss, _ = panel_loss_pct("Physical Damage", 50.0, CFG)
    assert loss == 50.0
    original = 2.0
    assert original * (1 - loss / 100) == pytest.approx(1.0)        # the example of the approved specification
    for area in (20.0, 60.0, 90.0):
        assert panel_loss_pct("Dusty", area, CFG)[0] != area


def test_electrical_fault_never_uses_a_table():
    for area in (None, 0.0, 50.0, 100.0):
        assert panel_loss_pct("Electrical Fault", area, CFG) == (0.0, "not_confirmed")


# --- damage percentage and the fixed descriptions --------------------------------------------------------------------

def test_exact_fixed_descriptions():
    assert damage_dict("Clean", 37.0) == {"pct": 0, "description": "No damage detected."}  # Clean is always 0 %
    assert damage_dict("Dusty", 30.4) == {"pct": 30, "description": "30% of the panel surface is affected by dust."}
    assert damage_dict("Bird Droppings", 4.6) == {
        "pct": 5, "description": "5% of the panel surface is affected by bird droppings."}
    assert damage_dict("Physical Damage", 49.5) == {
        "pct": 50, "description": "50% of the panel surface is physically damaged."}  # Python rounds half to even
    assert damage_dict("Electrical Fault", 80.0) == {"pct": None, "description": "Electrical fault detected."}
    assert damage_dict("Dusty", 104.0)["pct"] == 100
    assert damage_dict("Dusty", None) == {"pct": None, "description": None}  # never an invented number
    assert texts.DAMAGE_DESCRIPTIONS == {
        "Clean": "No damage detected.",
        "Dusty": "{pct}% of the panel surface is affected by dust.",
        "Bird Droppings": "{pct}% of the panel surface is affected by bird droppings.",
        "Physical Damage": "{pct}% of the panel surface is physically damaged.",
        "Electrical Fault": "Electrical fault detected.",
    }


def test_a_clean_result_always_reports_zero_even_on_a_dusty_looking_photo():
    a = assess(result("Clean", 95.0), with_dust(panel(), 0.8), CFG, None)
    assert a.area_pct == 0.0 and a.panel_loss_pct == 0.0 and a.impact == "none"


# --- crack estimate (Physical Damage) -------------------------------------------------------------------------------

def test_the_grid_alone_is_not_damage():
    assert affected_share(analyse_surface(panel()), "Physical Damage") == 0.0


def test_the_crack_share_follows_the_cracked_part():
    shares = [affected_share(analyse_surface(with_cracks(panel(), s)), "Physical Damage") for s in (0.25, 0.5, 0.75)]
    assert shares == sorted(shares)
    for got, want in zip(shares, (25, 50, 75)):
        assert got == pytest.approx(want, abs=10)
    a = assess(result("Physical Damage"), with_cracks(panel(), 0.5), CFG, None)
    assert a.impact == "applied" and a.panel_loss_pct == pytest.approx(interpolate_loss(DAMAGE, a.area_pct), abs=0.01)


# --- end to end: expected energy, actual energy, Dashboard and Energy Monitoring ----------------------------------

def panels(client, headers):
    return client.get("/api/energy/panels", headers=headers).json()["breakdown"]


def test_physical_damage_uses_its_table_end_to_end(real):  # noqa: F811
    client, headers, stub = real()
    base, stored = today(client, headers), stored_sums(client)
    body = analyse(client, headers, stub, "Physical Damage", with_cracks(panel(), 0.5))
    area, loss = body["affected_area"]["pct"], body["energy_impact"]["panel_loss_pct"]
    assert body["damage"]["description"] == f"{round(area)}% of the panel surface is physically damaged."
    assert loss == pytest.approx(interpolate_loss(DAMAGE, area), abs=0.1)
    after = today(client, headers)
    assert after["expected_kwh"] == pytest.approx(base["expected_kwh"] * (1 - loss / 100 / N))
    assert after["actual_kwh"] == base["actual_kwh"] and stored_sums(client) == stored
    b = panels(client, headers)
    p1 = b["affected_panels"][0]
    assert p1["expected_kwh"] == pytest.approx(b["expected_per_unaffected_panel_kwh"] * (1 - loss / 100))
    assert b["expected_total_kwh"] == pytest.approx(after["expected_kwh"])  # Dashboard = sum of the panels
    em = client.get("/api/energy/last7days", headers=headers).json()
    assert em["error"] is None


def test_bird_droppings_and_dust_share_one_table_end_to_end(real):  # noqa: F811
    client, headers, stub = real()
    body = analyse(client, headers, stub, "Bird Droppings", with_dust(panel(), 1.0))
    area = body["affected_area"]["pct"]
    assert body["energy_impact"]["panel_loss_pct"] == pytest.approx(interpolate_loss(DUST, area), abs=0.1)


# --- Electrical Fault confirmation -----------------------------------------------------------------------------------

def confirm(client, headers, inspection_id, stopped=True):
    return client.post(f"/api/inspections/{inspection_id}/confirm-fault", headers=headers,
                       json={"panel_stopped": stopped})


def test_an_unconfirmed_fault_changes_nothing_and_a_confirmed_stopped_panel_expects_zero(real):  # noqa: F811
    client, headers, stub = real()
    base = today(client, headers)
    week_before, stored = week(client, headers), stored_sums(client)
    fault = analyse(client, headers, stub, "Electrical Fault", panel())
    assert fault["energy_impact"]["kind"] == "not_confirmed" and fault["damage"]["pct"] is None
    assert today(client, headers)["expected_kwh"] == pytest.approx(base["expected_kwh"])
    v0 = client.get("/api/changes", headers=headers).json()["version"]

    assert confirm(client, headers, fault["inspection_id"], stopped=False).status_code == 422
    r = confirm(client, headers, fault["inspection_id"])
    assert r.status_code == 200, r.text
    assert r.json()["fault_confirmed"] is True and r.json()["energy_impact"]["kind"] == "confirmed_stopped"
    assert r.json()["damage"] == {"pct": None, "description": "Electrical fault detected."}
    assert client.get("/api/changes", headers=headers).json()["version"] == v0 + 1
    after = today(client, headers)
    assert after["expected_kwh"] == pytest.approx(base["expected_kwh"] * (1 - 1 / N))
    assert after["actual_kwh"] == base["actual_kwh"]
    assert week(client, headers) == week_before and stored_sums(client) == stored  # history untouched
    b = panels(client, headers)
    p1 = b["affected_panels"][0]
    assert p1["expected_kwh"] == 0.0 and p1["loss_pct"] == 100.0
    assert p1["expected_kwh"] + (N - 1) * b["expected_per_unaffected_panel_kwh"] == pytest.approx(
        after["expected_kwh"])

    assert confirm(client, headers, fault["inspection_id"]).status_code == 200  # idempotent: nothing stacks
    assert today(client, headers)["expected_kwh"] == pytest.approx(after["expected_kwh"])
    analyse(client, headers, stub, "Clean", panel())  # a new valid Clean photo restores the panel
    assert today(client, headers)["expected_kwh"] == pytest.approx(base["expected_kwh"])
    # the old fault is no longer the current condition: it cannot be confirmed any more
    assert confirm(client, headers, fault["inspection_id"]).status_code == 409


def test_only_an_electrical_fault_of_this_user_can_be_confirmed(real):  # noqa: F811
    client, headers, stub = real()
    dusty = analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0))
    assert confirm(client, headers, dusty["inspection_id"]).status_code == 409
    assert confirm(client, headers, 999999).status_code == 404
    assert client.post(f"/api/inspections/{dusty['inspection_id']}/confirm-fault",
                       json={"panel_stopped": True}).status_code == 401


def test_a_confirmed_fault_on_a_single_panel_timeline():
    # Settings allow 5-100 panels; the timeline must still handle one panel without dividing by zero
    from datetime import date

    from app.services.panel_condition import ConditionChange, ConditionTimeline, panel_breakdown

    t = ConditionTimeline([ConditionChange(date(2026, 12, 7), 1, "Electrical Fault", None, 100.0,
                                           "confirmed_stopped")], panel_count=1)
    assert t.factor(date(2026, 12, 7)) == 0.0
    b = panel_breakdown(5.0, t, date(2026, 12, 7))
    assert b["panels"][0]["expected_kwh"] == 0.0 and b["expected_total_kwh"] == 0.0


# --- backup before a schema change -----------------------------------------------------------------------------------

def test_the_database_is_backed_up_before_columns_are_added(make_client, tmp_path):
    client = make_client()  # a full, current database
    db_path = tmp_path / "test.db"
    client.__exit__(None, None, None)
    con = sqlite3.connect(db_path)  # make it look like a Session 14 database (no confirmation columns)
    con.execute("ALTER TABLE panel_assessments DROP COLUMN fault_confirmed_on")
    con.execute("ALTER TABLE panel_assessments DROP COLUMN fault_confirmed_at")
    con.commit()
    con.close()
    from app.db.migrations import backup_before_schema_change, pending_schema_changes, run_migrations
    from app.db.base import make_engine

    engine = make_engine(db_path)
    assert pending_schema_changes(engine) == ["column panel_assessments.fault_confirmed_at",
                                              "column panel_assessments.fault_confirmed_on"]
    backup = backup_before_schema_change(engine, db_path)
    assert backup is not None and backup.exists() and backup.parent.name == "backups"
    old = sqlite3.connect(backup)
    assert "fault_confirmed_at" not in {r[1] for r in old.execute("PRAGMA table_info(panel_assessments)")}
    old.close()
    run_migrations(engine)
    assert pending_schema_changes(engine) == []
    assert backup_before_schema_change(engine, db_path) is None  # up to date: no new backup
    engine.dispose()


def test_a_new_database_needs_no_backup(tmp_path):
    from app.db.migrations import backup_before_schema_change
    from app.db.base import make_engine

    engine = make_engine(tmp_path / "new.db")
    assert backup_before_schema_change(engine, tmp_path / "new.db") is None
    assert not (tmp_path / "backups").exists()
    engine.dispose()


def test_stored_assessment_rows_keep_their_confirmation(real):  # noqa: F811
    client, headers, stub = real()
    fault = analyse(client, headers, stub, "Electrical Fault", panel())
    confirm(client, headers, fault["inspection_id"])
    with client.app.state.session_factory() as db:
        row = db.scalar(select(PanelAssessment).where(PanelAssessment.inspection_id == fault["inspection_id"]))
        assert row.fault_confirmed_at is not None and str(row.fault_confirmed_on) == "2026-12-07"
        assert row.panel_loss_pct == 0.0 and row.impact == "not_confirmed"  # the photo's own result is kept
