"""Decision Engine, pure functions (Session 9): evidence labels, Clean panels, estimator relevance (A, B, C with
their safeguards), per-day actions, combined recommendations and energy alert content."""

from datetime import date

import pytest

from app.core import texts
from app.engine.alerts import alert_for_energy_case
from app.engine.causes import (
    CONFIRMED,
    POSSIBLE,
    RULED_OUT,
    DayEvidence,
    DiagnosisRules,
    EstimatorLimits,
    MonthlyBias,
    backup_sensor_max_apparent_drop,
)
from app.engine.diagnosis import InspectionFact, combine_actions, describe, diagnose_day
from app.engine.loss import daily_loss_jod, financial_loss

DAY = date(2026, 3, 15)
LIMITS = EstimatorLimits(daily_error_pct=7.5, backup_sensor_max_apparent_drop_pct=5.4, margin_pct=5.0)
RULES = DiagnosisRules(inspection_context_days=7, min_stopped_minutes=30, high_temperature_c=35.0,
                       low_sunlight_ratio=0.7, monthly_bias_min_days=15, monthly_bias_min_pct=5.0,
                       backup_sensor_min_share=0.5, estimator=LIMITS)
OBSERVATION_KEYS = {"stopped", "inspection", "low_sunlight"}  # the only things that can ever be Confirmed
CLEANING_WORDS = ("Clean the", "Cleaning", "clean the panels", "Clean the panels")


def ev(drop=30.0, band="Medium", **kw):
    base = dict(day=DAY, drop_pct=drop, band=band, detailed=True, weather_accounted=True, daytime_temp_c=25.0,
                sunlight_ratio=1.0, sunlight_reference_days=30, backup_sensor_share=0.0, monthly_bias=None)
    base.update(kw)
    return DayEvidence(**base)


def insp(cls, day=date(2026, 3, 13)):
    return InspectionFact(cls, day)


def full_text(d):
    return describe(d) + " " + d.recommendation


# --- labels are evidence-based -----------------------------------------------------------------------------------

@pytest.mark.parametrize("cls", ["Dusty", "Bird Droppings", "Physical Damage", "Electrical Fault"])
def test_photo_condition_is_an_observation_and_only_a_possible_cause(cls):
    d = diagnose_day(ev(), insp(cls), RULES)
    assert "inspection" in d.keys(CONFIRMED) and "inspection_condition" in d.keys(POSSIBLE)
    assert d.keys(CONFIRMED) <= OBSERVATION_KEYS  # never a confirmed cause or fault
    assert "caused" not in describe(d).lower() and "confirmed" not in describe(d).lower()
    assert d.actions[0] == texts.CLASS_ACTIONS[cls]


def test_production_stop_is_observed_but_the_fault_is_only_possible():
    d = diagnose_day(ev(drop=45.0, band="High", stopped_minutes=150), None, RULES)
    assert d.keys(CONFIRMED) == {"stopped"}
    assert "stop" in d.keys(POSSIBLE) and "2.5 hours" in describe(d)
    assert d.actions == ("inverter",) and d.recommendation == "Check the inverter and wiring."
    assert d.undetermined is False


def test_a_short_stop_is_not_evidence():
    d = diagnose_day(ev(stopped_minutes=25), None, RULES)
    assert "stopped" not in d.keys(CONFIRMED) and "inverter" not in d.actions


def test_energy_data_never_confirms_a_fault_in_any_combination():
    for stopped in (0, 60):
        for temp in (20.0, 40.0):
            for cls in (None, *texts.CLASS_NAMES):
                for band, drop in (("Low", 11.0), ("Medium", 30.0), ("High", 60.0)):
                    d = diagnose_day(ev(drop=drop, band=band, stopped_minutes=stopped, daytime_temp_c=temp),
                                     insp(cls) if cls else None, RULES)
                    assert d.keys(CONFIRMED) <= OBSERVATION_KEYS


# --- Clean panels ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("band,drop", [("Medium", 30.0), ("High", 55.0)])
def test_clean_panel_with_low_production_never_gets_cleaning(band, drop):
    d = diagnose_day(ev(drop=drop, band=band), insp("Clean"), RULES)
    assert d.actions == ("clean_ruled_out",)
    assert d.recommendation == "The panels were inspected and appear clean. Check for shading, inverter or wiring problems."
    assert "soiling" in d.keys(RULED_OUT) and "soiling" not in d.keys(POSSIBLE)
    assert "classified the panel as Clean" in describe(d)
    assert not any(w in d.recommendation for w in CLEANING_WORDS)
    assert "dust or dirt (no inspection" not in describe(d)


def test_clean_panel_low_band_is_monitored():
    d = diagnose_day(ev(drop=12.0, band="Low"), insp("Clean"), RULES)
    assert d.recommendation == "Monitor the system for further changes."


def test_clean_panel_with_a_stop_points_to_the_inverter_only():
    d = diagnose_day(ev(drop=45.0, band="High", stopped_minutes=60), insp("Clean"), RULES)
    assert d.actions == ("inverter",)


def test_weather_is_ruled_out_for_a_drop_against_expected():
    d = diagnose_day(ev(sunlight_ratio=0.5), insp("Clean"), RULES)
    assert "weather" in d.keys(RULED_OUT) and "expected energy already uses the measured sunlight" in describe(d)
    assert "low_sunlight" in d.keys(CONFIRMED)  # an observation about kWh, never a cause of the drop
    assert "weather" not in d.keys(POSSIBLE) and "low_sunlight" not in d.keys(POSSIBLE)
    assert "50.0% below the average of the previous 30 days" in describe(d)


def test_no_weather_claim_when_expected_does_not_use_measured_sunlight():
    d = diagnose_day(DayEvidence(day=DAY, drop_pct=30.0, band="Medium"), None, RULES)  # demo: drop and band only
    assert "weather" not in d.keys(RULED_OUT) and d.keys(CONFIRMED) == set()
    assert d.recommendation == "Check for shading, dust or panel issues."


def test_temperature_boundary():
    assert "temperature" in diagnose_day(ev(daytime_temp_c=35.0), None, RULES).keys(POSSIBLE)
    assert "temperature" not in diagnose_day(ev(daytime_temp_c=34.9), None, RULES).keys(POSSIBLE)


def test_undetermined_cause_is_said_clearly():
    d = diagnose_day(ev(), None, RULES)
    assert d.undetermined and texts.DIAG_UNDETERMINED in describe(d)
    assert {"shading", "electrical", "soiling"} <= d.keys(POSSIBLE)


# --- temporary estimator: only with case-specific evidence --------------------------------------------------------

def est(d):
    return "estimator" in d.keys(POSSIBLE)


def test_estimator_not_listed_without_evidence():
    assert not est(diagnose_day(ev(drop=30.0), None, RULES))


def test_estimator_a_within_daily_error():
    assert est(diagnose_day(ev(drop=12.5, band="Low"), None, RULES))       # 7.5 + 5
    assert not est(diagnose_day(ev(drop=12.6, band="Low"), None, RULES))
    no_error = RULES.__class__(**{**RULES.__dict__, "estimator": EstimatorLimits(None, None, 5.0)})
    assert not est(diagnose_day(ev(drop=11.0, band="Low"), None, no_error))


def test_estimator_b_monthly_bias_needs_enough_days():
    bias = MonthlyBias(month=3, bias_pct=15.0, days=15)
    d = diagnose_day(ev(drop=20.0, band="Low", monthly_bias=bias), None, RULES)
    assert est(d) and "in March, actual energy is typically 15.0% below the estimate (15 days)" in describe(d)
    few = MonthlyBias(month=3, bias_pct=15.0, days=14)
    assert not est(diagnose_day(ev(drop=20.0, band="Low", monthly_bias=few), None, RULES))


def test_estimator_b_needs_a_real_bias_and_a_drop_within_it():
    small = MonthlyBias(month=3, bias_pct=4.9, days=25)
    assert not est(diagnose_day(ev(drop=13.0, band="Low", monthly_bias=small), None, RULES))
    bias = MonthlyBias(month=3, bias_pct=15.0, days=25)
    assert not est(diagnose_day(ev(drop=20.1, band="Low", monthly_bias=bias), None, RULES))  # beyond bias + margin
    assert not est(diagnose_day(ev(drop=60.0, band="High", monthly_bias=bias), None, RULES))


def test_estimator_c_backup_sensor_alone_is_not_evidence():
    no_doc = RULES.__class__(**{**RULES.__dict__, "estimator": EstimatorLimits(None, None, 5.0)})
    assert not est(diagnose_day(ev(drop=10.0, band="Low", backup_sensor_share=1.0), None, no_doc))
    only_c = RULES.__class__(**{**RULES.__dict__, "estimator": EstimatorLimits(None, 5.4, 5.0)})
    d = diagnose_day(ev(drop=10.0, band="Low", backup_sensor_share=0.9), None, only_c)
    assert est(d) and "backup sunlight sensor" in describe(d)
    assert not est(diagnose_day(ev(drop=10.0, band="Low", backup_sensor_share=0.4), None, only_c))  # not most
    assert not est(diagnose_day(ev(drop=10.5, band="Low", backup_sensor_share=0.9), None, only_c))  # > 5.4 + 5


def test_backup_sensor_deviation_from_the_documented_range():
    factors = {"ghi": 0.526843062813116, "pyranometer": 0.5069272363641825}
    assert backup_sensor_max_apparent_drop([0.91, 1.24], factors) == pytest.approx(5.42, abs=0.01)
    assert backup_sensor_max_apparent_drop(None, factors) is None
    assert backup_sensor_max_apparent_drop([], factors) is None
    assert backup_sensor_max_apparent_drop([1.0, 1.2], factors) is None  # can only be too low: no false drop


def test_estimator_is_never_a_fault():
    d = diagnose_day(ev(drop=11.0, band="Low"), None, RULES)
    assert est(d) and d.keys(CONFIRMED) == set() and d.recommendation == "Monitor the system for further changes."


# --- actions and recommendations ------------------------------------------------------------------------------------

def test_actions_of_one_day_follow_its_evidence():
    assert diagnose_day(ev(band="Low", drop=12.6), None, RULES).actions == ("monitor",)
    assert diagnose_day(ev(band="Medium"), None, RULES).actions == ("check_medium",)
    assert diagnose_day(ev(band="High", drop=50.0), None, RULES).actions == ("inspect_high",)
    assert diagnose_day(ev(band="High", drop=50.0), insp("Dusty"), RULES).actions == ("clean_dust", "inspect_high")
    assert diagnose_day(ev(band="Medium"), insp("Bird Droppings"), RULES).actions == ("clean_bird",)
    assert diagnose_day(ev(band="Medium", stopped_minutes=40), insp("Electrical Fault"), RULES).actions == \
        ("inverter", "electrical")


def test_combine_actions_order_dedupe_and_monitor():
    assert combine_actions([]) == "No action required."
    assert combine_actions(["monitor", "monitor"]) == "Monitor the system for further changes."
    assert combine_actions(["clean_dust", "monitor", "electrical", "clean_dust"]) == \
        "Arrange an electrical inspection. Clean the solar panels."
    assert combine_actions(["clean_ruled_out", "inspect_high"]) == (
        "Inspect the system immediately for faults or heavy soiling. "
        "The panels were inspected and appear clean. Check for shading, inverter or wiring problems.")


def test_energy_alert_content():
    d = diagnose_day(ev(drop=32.44, band="Medium"), insp("Clean", date(2026, 3, 14)), RULES)
    a = alert_for_energy_case(d)
    assert (a.source, a.priority, a.title) == ("energy", "Medium", "Performance Drop Alert")
    assert a.description.startswith("Actual energy was 32.4% lower than expected on Mar 15, 2026. ")
    assert "Observed: the inspection of Mar 14, 2026 classified the panel as Clean." in a.description
    assert "Ruled out: dust or dirt (the inspection of Mar 14, 2026 classified the panel as Clean)" in a.description
    assert a.recommendation == d.recommendation


@pytest.mark.parametrize("band,priority", [("Low", "Low"), ("Medium", "Medium"), ("High", "High")])
def test_energy_alert_priority_follows_the_band(band, priority):
    assert alert_for_energy_case(diagnose_day(ev(band=band), None, RULES)).priority == priority


# --- financial loss -----------------------------------------------------------------------------------------------

def test_financial_loss_is_clipped_and_proportional_to_the_tariff():
    pairs = [(10.0, 8.0), (5.0, 6.0), (4.0, 1.0)]
    assert financial_loss(pairs, 0.072) == pytest.approx(5.0 * 0.072)  # the surplus day offsets nothing
    assert financial_loss(pairs, 0.164) / financial_loss(pairs, 0.072) == pytest.approx(0.164 / 0.072)
    assert daily_loss_jod(5.0, 6.0, 0.072) == 0.0
