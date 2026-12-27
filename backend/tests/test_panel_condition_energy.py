"""Session 14: a valid photo analysis changes the inspected panel's expected energy (never actual energy)."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from app.core.config import load_config
from app.db.models import DailyResult, EnergyReading
from app.services.classifier import ClassificationResult, ImageClassifier
from app.services.panel_condition import ConditionChange, ConditionTimeline, panel_breakdown
from app.services.photo_assessment import interpolate_loss
from tests.conftest import login
from tests.real_data import june_days, write_prepared
from tests.test_api_inspections import post
from tests.test_photo_assessment import jpeg, panel, with_dust

CFG = load_config().raw["photo_assessment"]
DUST_TABLE = CFG["energy_loss_tables"]["dust_and_droppings"]
CAP = 8.8
N = 16


class StubClassifier(ImageClassifier):
    """Returns the class it is told (as the trained model would); the photo assessment still runs on the photo."""

    def __init__(self):
        self.next = ("Dusty", 97.0)

    def classify(self, filename, image_bytes=None):
        cls, conf = self.next
        return ClassificationResult(class_name=cls, confidence=conf, is_demo=False, method="model")


@pytest.fixture
def real(make_client, tmp_path):
    write_prepared(tmp_path / "prepared", june_days(1, 12))
    replay = {**load_config().raw["replay"], "backfill_days": 12, "season_shift_months": 6}

    def _make(**overrides):
        client = make_client(data_source="real", replay=replay, **overrides)
        stub = StubClassifier()
        client.app.state.image_classifier = stub
        return client, login(client), stub
    return _make


def today(client, headers):
    return client.get("/api/dashboard", headers=headers).json()["cards"]["today_production"]["data"]


def week(client, headers):
    return {d["date"]: d for d in client.get("/api/energy/last7days", headers=headers).json()["days"]}


def stored_sums(client):
    with client.app.state.session_factory() as db:
        return db.execute(select(func.sum(EnergyReading.expected_kwh_per_kwp),
                                 func.sum(EnergyReading.actual_kwh_per_kwp))).one()


def analyse(client, headers, stub, cls, photo, conf=97.0):
    stub.next = (cls, conf)
    r = post(client, headers, "IMG.jpg", jpeg(photo))
    assert r.status_code == 200, r.text
    return r.json()


def test_heavy_dust_lowers_todays_expected_energy_of_one_panel_only(real):
    client, headers, stub = real()
    before, week_before, stored_before = today(client, headers), week(client, headers), stored_sums(client)
    body = analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0))
    loss = body["energy_impact"]["panel_loss_pct"]
    assert body["energy_impact"]["kind"] == "applied"
    assert loss == pytest.approx(interpolate_loss(DUST_TABLE, body["affected_area"]["pct"]), abs=0.1)
    after = today(client, headers)
    assert after["expected_kwh"] == pytest.approx(before["expected_kwh"] * (1 - loss / 100 / N))
    assert after["actual_kwh"] == before["actual_kwh"]               # actual energy is never changed
    assert week(client, headers) == week_before                        # earlier days are never changed
    assert stored_sums(client) == stored_before                        # stored readings are never changed


def test_per_panel_values_add_up_to_the_total(real):
    client, headers, stub = real()
    loss = analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0))["energy_impact"]["panel_loss_pct"]
    total = today(client, headers)["expected_kwh"]
    b = client.get("/api/energy/panels", headers=headers).json()["breakdown"]
    assert b["panel_count"] == N and b["expected_total_kwh"] == pytest.approx(total)
    (p1,) = b["affected_panels"]  # no panel number sent: panel 1
    assert p1["panel_number"] == 1 and len(b["panels"]) == N
    assert p1["expected_kwh"] == pytest.approx(b["expected_per_unaffected_panel_kwh"] * (1 - loss / 100))
    assert p1["expected_kwh"] + (N - 1) * b["expected_per_unaffected_panel_kwh"] == pytest.approx(total)
    assert p1["condition"]["class_name"] == "Dusty" and p1["condition"]["since"] == "2026-12-07"


def test_repeated_uploads_do_not_stack_and_clean_restores(real):
    client, headers, stub = real()
    base = today(client, headers)["expected_kwh"]
    analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0))
    once = today(client, headers)["expected_kwh"]
    analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0))
    analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0))
    assert today(client, headers)["expected_kwh"] == pytest.approx(once) and once < base
    body = analyse(client, headers, stub, "Clean", panel())
    assert body["affected_area"]["pct"] == 0.0 and body["energy_impact"]["kind"] == "none"
    assert today(client, headers)["expected_kwh"] == pytest.approx(base)


def test_minor_contamination_and_damage_change_nothing(real):
    client, headers, stub = real()
    base = today(client, headers)["expected_kwh"]
    small = analyse(client, headers, stub, "Dusty", with_dust(panel(), 0.04))
    assert small["energy_impact"]["kind"] == "below_threshold"
    assert today(client, headers)["expected_kwh"] == pytest.approx(base)
    body = analyse(client, headers, stub, "Physical Damage", panel())  # no cracks visible: 0 %, no loss
    assert body["affected_area"]["pct"] <= 5.0 and body["energy_impact"]["kind"] == "below_threshold"
    assert today(client, headers)["expected_kwh"] == pytest.approx(base)
    body = analyse(client, headers, stub, "Electrical Fault", panel())  # a photo alone: never a reduction
    assert body["energy_impact"]["kind"] == "not_confirmed" and body["affected_area"]["pct"] is None
    assert today(client, headers)["expected_kwh"] == pytest.approx(base)


def test_uncertain_and_rejected_photos_keep_the_last_valid_condition(real):
    client, headers, stub = real()
    analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0))
    dusty = today(client, headers)["expected_kwh"]
    unsure = analyse(client, headers, stub, "Clean", panel(), conf=float(CFG["min_confidence_pct"]) - 1)
    assert unsure["outcome"] == "uncertain" and today(client, headers)["expected_kwh"] == pytest.approx(dusty)
    from PIL import Image
    sky = Image.new("RGB", (300, 200), (90, 160, 230))
    stub.next = ("Clean", 99.0)
    r = post(client, headers, "IMG.jpg", jpeg(sky))
    assert r.status_code == 422
    assert today(client, headers)["expected_kwh"] == pytest.approx(dusty)


def test_the_photo_day_and_later_days_are_closed_with_the_condition(real, clock):
    client, headers, stub = real()
    loss = analyse(client, headers, stub, "Dusty", with_dust(panel(), 1.0))["energy_impact"]["panel_loss_pct"]
    clock.advance(days=2)
    headers = login(client)  # the session of two days ago has expired
    w = week(client, headers)
    factor = 1 - loss / 100 / N
    for day in ("2026-12-07", "2026-12-08"):  # the photo's day and the day after
        assert w[day]["expected_kwh"] == pytest.approx(6.0 * CAP * factor), day
        assert w[day]["actual_kwh"] == pytest.approx(6.0 * CAP), day
    assert w["2026-12-06"]["expected_kwh"] == pytest.approx(6.0 * CAP)  # before the photo: unchanged
    with client.app.state.session_factory() as db:
        res = {str(r.date): r for r in db.scalars(select(DailyResult).where(DailyResult.is_demo.is_(False)))}
    assert res["2026-12-07"].expected_kwh_per_kwp == pytest.approx(6.0 * factor)
    assert res["2026-12-06"].expected_kwh_per_kwp == pytest.approx(6.0)
    # the expected value fell below the actual one: no drop and no case for those days
    assert res["2026-12-07"].band is None


def test_timeline_rules():
    from datetime import date
    c = lambda d, loss, i: ConditionChange(date.fromisoformat(d), i, "Dusty", 90.0, loss, "applied")
    t = ConditionTimeline([c("2026-12-03", 27.0, 1), c("2026-12-05", 10.0, 2), c("2026-12-05", 0.0, 3)], panel_count=10)
    assert t.factor(date(2026, 12, 2)) == 1.0
    assert t.factor(date(2026, 12, 4)) == pytest.approx(1 - 0.027)
    assert t.factor(date(2026, 12, 5)) == 1.0      # the day's latest analysis wins (a Clean photo restores)
    b = panel_breakdown(100.0, t, date(2026, 12, 4))  # the original baseline, without any condition
    assert b["panels"][0]["expected_kwh"] == pytest.approx(10.0 * 0.73)
    assert b["panels"][0]["expected_kwh"] + 9 * b["expected_per_unaffected_panel_kwh"] == pytest.approx(97.3)
    assert b["expected_total_kwh"] == pytest.approx(97.3)
