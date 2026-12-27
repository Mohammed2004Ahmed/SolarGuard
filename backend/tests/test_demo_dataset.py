"""Consistency of the central Demo Dataset (spec §5.7 rule 4: no contradictions between screens)."""

import json
from datetime import date, timedelta

import pytest

from app.core.config import load_config
from app.core.texts import CLASS_NAMES
from app.demo.dataset import DemoDatasetError, load_demo_dataset
from app.services.calculations import drop_pct


@pytest.fixture(scope="module")
def cfg():
    return load_config()


@pytest.fixture(scope="module")
def ds(cfg):
    return load_demo_dataset(cfg.path("demo_dataset"))


def band(drop, t):
    if drop is None or drop < t["low"]:
        return None
    if drop < t["medium"]:
        return "Low"
    if drop < t["high"]:
        return "Medium"
    return "High"


def test_dataset_loads_with_one_entry_per_day(ds, cfg):
    assert ds.profile_length == 31
    assert [d.day_offset for d in ds.daily_profile] == list(range(-30, 1))
    assert cfg.demo_history_days <= ds.profile_length  # every materialised day is a distinct profile day
    assert sum(ds.interval_shape.values()) == pytest.approx(1.0)


def test_confidence_fixed_per_class(ds):
    assert set(ds.classifier_confidence_pct) == set(CLASS_NAMES)
    assert ds.classifier_confidence_pct["Dusty"] == 92.0  # value readable in the design


def test_energy_alert_priorities_match_d7_bands(ds, cfg):
    t = cfg.drop_thresholds_pct
    for alert in ds.energy_alerts:
        d = ds.day_for_offset(alert.day_offset)
        assert band(drop_pct(d.expected_kwh_per_kwp, d.actual_kwh_per_kwp), t) == alert.priority
        assert -cfg.alert_backfill_days <= alert.day_offset < 0  # only recent cases create alerts (A5)


def test_every_recent_case_day_has_an_alert(ds, cfg):
    t = cfg.drop_thresholds_pct
    alerted = {a.day_offset for a in ds.energy_alerts}
    for d in ds.daily_profile:
        if -cfg.alert_backfill_days <= d.day_offset < 0 and band(drop_pct(d.expected_kwh_per_kwp, d.actual_kwh_per_kwp), t):
            assert d.day_offset in alerted


def test_system_status_consistent_with_data(ds, cfg):
    """Demo status is Normal: no day reaches Medium, and the last 24 h hold no non-Clean inspection."""
    assert ds.system_status == "Normal"
    t = cfg.drop_thresholds_pct
    for d in ds.daily_profile:
        assert band(drop_pct(d.expected_kwh_per_kwp, d.actual_kwh_per_kwp), t) in (None, "Low")
    for insp in ds.inspections:
        if insp.day_offset >= -1:
            assert insp.class_name == "Clean"


def test_energy_status_last_7_days_consistent_with_data(ds, cfg):
    """Banner status (approved U1 extension): highest band among the last 7 closed days (spec §5.6);
    none or Low = Normal, Medium = Warning, High = Critical."""
    t = cfg.drop_thresholds_pct
    bands = {band(drop_pct(d.expected_kwh_per_kwp, d.actual_kwh_per_kwp), t) for d in ds.daily_profile if -7 <= d.day_offset <= -1}
    worst = "High" if "High" in bands else "Medium" if "Medium" in bands else None
    assert ds.energy_status_last_7_days == {"High": "Critical", "Medium": "Warning", None: "Normal"}[worst]


def test_cycling_gives_same_values_for_same_date(ds):
    anchor = date(2026, 12, 7)
    for offset in (-40, -31, -30, -1, 0, 1, 31, 400):
        day = anchor + timedelta(days=offset)
        i1, d1 = ds.day_for_date(day, anchor)
        i2, d2 = ds.day_for_date(day, anchor)
        assert (i1, d1) == (i2, d2)
    assert ds.day_for_date(anchor, anchor)[1].day_offset == 0
    assert ds.day_for_date(anchor + timedelta(days=1), anchor)[1].day_offset == -30  # cycles


def test_malformed_dataset_is_rejected(tmp_path, cfg):
    raw = json.loads(cfg.path("demo_dataset").read_text(encoding="utf-8"))
    raw["system_status"] = "Excellent"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(DemoDatasetError):
        load_demo_dataset(bad)


def test_invalid_energy_status_is_rejected(tmp_path, cfg):
    raw = json.loads(cfg.path("demo_dataset").read_text(encoding="utf-8"))
    raw["energy_status_last_7_days"] = "Fine"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(DemoDatasetError):
        load_demo_dataset(bad)


IMAGE_STATUS = {"Clean": "Normal", "Dusty": "Warning", "Bird Droppings": "Warning",
                "Physical Damage": "Critical", "Electrical Fault": "Critical"}
ORDER = ["Normal", "Warning", "Critical"]


def test_anomaly_cases_are_exactly_the_banded_days(ds, cfg):
    """Session 5: anomaly_cases lists every daily_profile day whose drop reaches a D7 band, with that band."""
    t = cfg.drop_thresholds_pct
    expected = {d.day_offset: band(drop_pct(d.expected_kwh_per_kwp, d.actual_kwh_per_kwp), t) for d in ds.daily_profile}
    expected = {k: v for k, v in expected.items() if v}
    assert {c.day_offset: c.band for c in ds.anomaly_cases} == expected
    assert all(c.day_offset < 0 for c in ds.anomaly_cases)  # only closed days are cases


def test_report_status_last_30_days_consistent_with_data(ds, cfg):
    """Worst of the energy status (highest band of the closed days) and the image status of the seeded
    inspections in the last 30 days (offsets -29..0)."""
    t = cfg.drop_thresholds_pct
    bands = {band(drop_pct(d.expected_kwh_per_kwp, d.actual_kwh_per_kwp), t) for d in ds.daily_profile if -29 <= d.day_offset <= -1}
    energy = "Critical" if "High" in bands else "Warning" if "Medium" in bands else "Normal"
    image = max((IMAGE_STATUS[i.class_name] for i in ds.inspections if i.day_offset >= -29), key=ORDER.index, default="Normal")
    assert ds.report_status_last_30_days == max(energy, image, key=ORDER.index) == "Warning"


@pytest.mark.parametrize("field,value", [
    ("report_status_last_30_days", "Healthy"),
    ("anomaly_cases", [{"day_offset": -3, "band": "Severe"}]),
    ("anomaly_cases", [{"day_offset": -3, "band": "Low"}, {"day_offset": -3, "band": "Low"}]),
    ("anomaly_cases", [{"day_offset": -99, "band": "Low"}]),
])
def test_invalid_report_fields_rejected(tmp_path, cfg, field, value):
    raw = json.loads(cfg.path("demo_dataset").read_text(encoding="utf-8"))
    raw[field] = value
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(DemoDatasetError):
        load_demo_dataset(bad)
