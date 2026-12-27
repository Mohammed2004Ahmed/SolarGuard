"""Sessions 10 and 10b: the expected-energy prediction model, the Session 10b physical features (sun position, clear
sky, panel temperature) and candidates, the training command with its blocked tests and deployment rule, the
estimator switch, the no-mixing guard and the recalculation of stored values (backup, restore test, protected data
unchanged).

Everything runs on synthetic files in pytest's temporary folder; the real prepared data, models/ and
backend/data are never read or written.
"""

import importlib.util
import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from sqlalchemy import func, select

from app.core.config import load_config
from app.db.models import Alert, AnomalyCase, DailyResult, EnergyReading
from app.energy_data import recompute
from app.energy_data.estimator import (
    EstimatorNotAvailable,
    IrradianceBaselineEstimator,
    TrainedModelEstimator,
    make_estimator,
)
from app.energy_data.model import (
    BASE_FEATURES,
    DATE_FEATURES,
    SENSOR_FEATURE,
    SOLAR_CANDIDATE_FEATURES,
    SOLAR_CANDIDATES,
    PhysicsModel,
    RatioRegressor,
    Site,
    SolarTrainedModel,
    TrainedModel,
    azimuth_from_equator,
    candidate_features,
    clear_sky_ghi,
    feature_frame,
    make_solar_candidate,
    panel_temperature,
    solar_frame,
    sun_position,
)
from app.energy_data.replay import Interval
from tests.conftest import login
from tests.real_data import june_days, write_prepared
from tests.test_api_inspections import PNG, post
from tests.test_api_real_data import make_real  # noqa: F401 - fixture

ROOT = Path(__file__).resolve().parents[2]
H = 5 / 60


def linear_model(path: Path, factor: float, daily_mape: float = 9.0) -> Path:
    """A tiny, exact model: expected = irradiance/1000 x factor x 5/60 (LinearRegression on irradiance)."""
    from sklearn.linear_model import LinearRegression

    x = pd.DataFrame({"irradiance_wm2": [0.0, 500.0, 1000.0]})
    est = LinearRegression().fit(x, x["irradiance_wm2"] / 1000.0 * factor * H)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(TrainedModel(estimator=est, features=["irradiance_wm2"], candidate="linear",
                             daylight_irradiance_min_wm2=10.0, interval_minutes=5, daily_mape=daily_mape, version=""),
                path)
    return path


# --- features and predictions -------------------------------------------------------------------------------------

def test_features_use_the_interval_centre_and_the_source_day():
    f = feature_frame([800.0, None], [30.0, None], [12 * 60 - 5, 0], [date(2025, 6, 1), date(2025, 12, 1)],
                      ["pyranometer", "ghi"], 5)
    assert f["hour_sin"][0] == pytest.approx(np.sin(2 * np.pi * (11 + 57.5 / 60) / 24))  # 11:55-12:00 -> 11:57:30
    assert f["doy_sin"][0] == pytest.approx(np.sin(2 * np.pi * 151 / 365))              # Jun 1 = day 152
    assert f["doy_cos"][1] == pytest.approx(np.cos(2 * np.pi * 334 / 365))              # Dec 1 = day 335
    assert np.isnan(f["irradiance_wm2"][1]) and np.isnan(f["temperature_c"][1])
    assert list(f[SENSOR_FEATURE]) == [1.0, 0.0]


def test_no_candidate_uses_production_as_an_input():
    for name in ("linear", "random_forest", "hist_gradient_boosting", "random_forest_ratio"):
        for sensor in (False, True):
            cols = candidate_features(name.removesuffix("_ratio"), sensor)
            assert not any("actual" in c or "power" in c or "production" in c for c in cols)
    assert set(BASE_FEATURES) == {"irradiance_wm2", "temperature_c", "hour_sin", "hour_cos", "doy_sin", "doy_cos"}


def test_prediction_rules_night_missing_and_never_negative(tmp_path):
    from sklearn.linear_model import LinearRegression

    x = pd.DataFrame({"irradiance_wm2": [0.0, 1000.0]})
    m = TrainedModel(LinearRegression().fit(x, [-0.5, 0.01]), ["irradiance_wm2"], "linear", 10.0, 5, 9.0, "")
    p = m.predict(pd.DataFrame({"irradiance_wm2": [None, 5.0, 20.0, 1000.0]}, dtype=float))
    assert np.isnan(p[0]) and p[1] == 0.0 and p[2] == 0.0 and p[3] == pytest.approx(0.01)


def test_ratio_regressor_scales_with_irradiance():
    from sklearn.tree import DecisionTreeRegressor

    x = pd.DataFrame({"irradiance_wm2": [200.0, 400.0, 600.0]})
    r = RatioRegressor(DecisionTreeRegressor(), H).fit(x, x["irradiance_wm2"] / 1000.0 * 0.5 * H)
    # 1200 W/m² was never seen: the ratio model still doubles the 600 W/m² value
    assert r.predict(pd.DataFrame({"irradiance_wm2": [1200.0]}))[0] == pytest.approx(1.2 * 0.5 * H)


# --- the training command ---------------------------------------------------------------------------------------------

def _load_trainer():
    spec = importlib.util.spec_from_file_location("train_energy_model", ROOT / "ml/energy/train_energy_model.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _year_of_days():
    """Three days per month (source year 2025) with a seasonal production ratio, plus the fault day Oct 4."""
    days = {}
    for m in range(1, 13):
        for d in (5, 15, 25):
            days[date(2025, m, d)] = {"ratio": float(0.9 + 0.1 * np.cos(2 * np.pi * (m - 1) / 12)),
                                      "temp": 20.0 + m, "source": "pyranometer" if m in (8, 9) else "ghi"}
    days[date(2025, 10, 4)] = {"ratio": 0.2}
    return days


WINTER_SOURCE_MONTHS = [5, 6, 7, 8]  # Jordan Nov, Dec, Jan, Feb with the 6-month replay shift


def _run(trainer, tmp_path, csv_path, tag="m"):
    out_m, out_j = tmp_path / f"{tag}.joblib", tmp_path / f"{tag}.json"
    assert trainer.main(["--prepared", str(csv_path), "--output-model", str(out_m), "--output-metrics", str(out_j)]) == 0
    return out_m, json.loads(out_j.read_text(encoding="utf-8"))


def test_training_command_end_to_end_with_blocked_tests(tmp_path, monkeypatch):
    csv_path, _ = write_prepared(tmp_path / "p", _year_of_days())
    trainer = _load_trainer()
    calls = []
    real_fit = trainer.fit_model

    def spy(name, train, *a, **k):
        calls.append((name, set(train["local_date"])))
        return real_fit(name, train, *a, **k)

    monkeypatch.setattr(trainer, "fit_model", spy)
    out_m, metrics = _run(trainer, tmp_path, csv_path)
    n = len(trainer.SOLAR_CANDIDATES) + 1                          # the candidates and the Session 10 reference
    month_days = lambda m: [d for d in _year_of_days() if d.month == m]  # noqa: E731
    # E1: the winter months are tested first, and no training day lies within 14 days of the tested month
    for i, m in enumerate(WINTER_SOURCE_MONTHS):
        days = month_days(m)
        for name, train in calls[i * n:(i + 1) * n]:
            assert all(t < days[0] - timedelta(days=14) or t > days[-1] + timedelta(days=14) for t in train), (m, name)
    # E2 (after the 12 months of E1): no winter day and no day within 14 days of the winter is trained on
    winter_days = sorted(d for m in WINTER_SOURCE_MONTHS for d in month_days(m))
    for name, train in calls[12 * n:13 * n]:
        assert all(t < winter_days[0] - timedelta(days=14) or t > winter_days[-1] + timedelta(days=14) for t in train)
    # E3: trained on the training + validation days only
    split = metrics["split"]
    for name, train in calls[13 * n:14 * n]:
        assert max(train) <= date.fromisoformat(split["validation"]["last"])
    assert [r["jordan_month"] for r in metrics["E1_blocked_month_out"]][:4] == ["Nov", "Dec", "Jan", "Feb"]
    assert set(metrics["E2_whole_winter_out"]["monotonic_gb"]["months"]) == {"Nov", "Dec", "Jan", "Feb"}
    assert set(metrics["seasonal_target"]["months"]) == {"Nov", "Dec", "Jan", "Feb"}
    # selection on the E1 winter months; the deployment rule applied as fixed
    w = metrics["E1_winter_mean_daily_mape_pct"]
    assert metrics["selected_candidate"] == min(trainer.SOLAR_CANDIDATES, key=lambda c: w[c])
    d = metrics["decision"]
    assert d == trainer.deploy_decision(d["selected"], d["session10_model"])
    assert metrics["deployed_model"] == (metrics["selected_candidate"] if d["deploy"] else "random_forest")
    # no candidate uses a date or clock feature; the deployed model is the one in the file
    for feats in metrics["candidates"].values():
        assert not set(feats) & set(DATE_FEATURES)
    est = TrainedModelEstimator.from_file(out_m)
    assert est.model.candidate == metrics["deployed_model"] and est.daily_mape == pytest.approx(metrics["daily_mape"])
    checks = {f["source_day"]: f for f in metrics["fault_days_check"]}
    assert checks["2025-10-04"]["drop_pct"] > 60  # the fault day is still detected as a large drop
    assert metrics["jordan_winter_coverage"]["amman_winter"]["noon_sun_elevation_deg"][0] == pytest.approx(34.6, abs=0.3)
    assert "memorisation_check" in metrics and "winter_detail_E1" in metrics
    ivs = [Interval(12 * 60, None, 1000.0, "ghi", 25.0), Interval(0, None, 0.0, "ghi", 20.0),
           Interval(13 * 60, None, None, "", None)]
    e = est.expected_for_day(ivs, date(2025, 6, 15), H)
    assert e[0] > 0 and e[1] == 0.0 and e[2] is None


@pytest.mark.parametrize("deploy", [True, False])
def test_the_file_holds_the_rule_s_choice(tmp_path, monkeypatch, deploy):
    csv_path, _ = write_prepared(tmp_path / "p", _year_of_days())
    trainer = _load_trainer()
    real = trainer.deploy_decision
    monkeypatch.setattr(trainer, "deploy_decision", lambda sel, ref: {**real(sel, ref), "deploy": deploy})
    out_m, metrics = _run(trainer, tmp_path, csv_path)
    model = joblib.load(out_m)
    if deploy:
        assert isinstance(model, SolarTrainedModel) and model.candidate == metrics["selected_candidate"]
        assert model.site == load_config().raw["expected_energy"]["site"]
    else:
        assert type(model) is TrainedModel and model.candidate == "random_forest"  # the Session 10 model, as before
    assert metrics["test"] == metrics["E3_chronological_test"][model.candidate]


def test_deployment_rule():
    trainer = _load_trainer()
    ref = {"e1_winter": 4.0, "e2_winter": 6.0, "e3": 11.0}
    assert trainer.deploy_decision({"e1_winter": 3.9, "e2_winter": 5.9, "e3": 11.0}, ref)["deploy"] is True
    for worse in ({"e1_winter": 4.0}, {"e2_winter": 6.5}, {"e3": 11.1}, {"e1_winter": None}):
        sel = {"e1_winter": 3.9, "e2_winter": 5.9, "e3": 10.0, **worse}
        assert trainer.deploy_decision(sel, ref)["deploy"] is False, worse


def test_blocked_training_rows():
    trainer = _load_trainer()
    days = [date(2025, 6, 1) + timedelta(days=i) for i in range(-30, 60)]
    rows = pd.DataFrame({"local_date": days})
    kept = set(trainer.outside(rows, date(2025, 6, 1), date(2025, 6, 30), 14)["local_date"])
    assert date(2025, 5, 18) not in kept and date(2025, 5, 17) in kept   # Jun 1 - 14 days = May 18
    assert date(2025, 7, 14) not in kept and date(2025, 7, 15) in kept


# --- Session 10b physics -------------------------------------------------------------------------------------------

AMMAN, SOURCE = Site(31.95, 35.93, 3.0), Site(-25.24, 130.99, 9.5)


def _noon(site, d):
    minutes = np.arange(0, 1440, 1.0)
    e, a = sun_position(np.full(minutes.size, d.timetuple().tm_yday), minutes, site)
    i = int(e.argmax())
    return e[i], a, minutes[i]


def test_sun_position_matches_known_geometry():
    e, _, _ = _noon(AMMAN, date(2026, 12, 21))
    assert e == pytest.approx(90 - 31.95 - 23.44, abs=0.3)      # Amman's lowest noon sun, about 34.6 degrees
    e, _, _ = _noon(SOURCE, date(2025, 6, 21))
    assert e == pytest.approx(90 - 25.24 - 23.44, abs=0.3)      # the measurement site's winter noon, about 41.3
    e, _, _ = _noon(AMMAN, date(2026, 6, 21))
    assert e == pytest.approx(90 - 31.95 + 23.44, abs=0.3)
    trainer = _load_trainer()
    assert trainer.day_length_hours(31.95, 355) == pytest.approx(10.0, abs=0.15)


def test_azimuth_from_the_equator_is_the_same_in_both_hemispheres():
    for site, d in ((AMMAN, date(2026, 12, 21)), (SOURCE, date(2025, 6, 21))):
        minutes = np.array([9 * 60.0, 12 * 60 + 35.0, 16 * 60.0])
        if site is SOURCE:
            minutes = minutes + 12  # local solar noon is later at the measurement site
        _, a = sun_position(np.full(3, d.timetuple().tm_yday), minutes, site)
        eq = azimuth_from_equator(a, site.latitude)
        assert eq[0] < -30 and abs(eq[1]) < 5 and eq[2] > 30   # morning east (-), noon at the equator, afternoon west


def test_clear_sky_and_panel_temperature():
    assert list(clear_sky_ghi(np.array([-5.0, 0.0]))) == [0.0, 0.0]
    assert 900 < clear_sky_ghi(np.array([90.0]))[0] < 1100
    t = panel_temperature(np.array([5.0, np.nan]), np.array([600.0, 600.0]), 0.031)
    assert t[0] == pytest.approx(5 + 0.031 * 600) and np.isnan(t[1])   # a cold sunny day: panel about 24 °C


def test_solar_features_have_no_date_or_clock_column():
    f = solar_frame([800.0, None], [10.0, None], [12 * 60, 0], [date(2025, 6, 1)] * 2, 5, SOURCE, 0.031)
    assert not set(f.columns) & set(DATE_FEATURES)
    assert f["panel_temp_c"][0] == pytest.approx(10 + 0.031 * 800)
    for name, feats in SOLAR_CANDIDATE_FEATURES.items():
        assert not set(feats) & set(DATE_FEATURES), name
        assert not any("actual" in c or "power" in c for c in feats)


def _synthetic_solar(n=4000, seed=0):
    rng = np.random.default_rng(seed)
    doy = rng.integers(1, 366, n)
    minute = rng.integers(7 * 60, 17 * 60, n)
    elev, az = sun_position(doy, minute, SOURCE)
    keep = elev > 5
    irr = np.clip(clear_sky_ghi(elev) * rng.uniform(0.2, 1.05, n), 0, None)
    air = rng.uniform(0, 40, n)
    tp = panel_temperature(air, irr, 0.031)
    y = irr / 1000 * H * 0.5 * (1 - 0.004 * (tp - 25)) * rng.normal(1, 0.02, n)
    eq = np.radians(azimuth_from_equator(az, SOURCE.latitude))
    X = pd.DataFrame({"irradiance_wm2": irr, "temperature_c": air, "panel_temp_c": tp, "sun_elevation_deg": elev,
                      "cos_zenith": np.sin(np.radians(elev)), "sun_az_eq_sin": np.sin(eq), "sun_az_eq_cos": np.cos(eq),
                      "clear_sky_wm2": clear_sky_ghi(elev),
                      "clear_sky_index": np.clip(irr / np.maximum(clear_sky_ghi(elev), 20), 0, 2)})[keep]
    return X.reset_index(drop=True), pd.Series(y[keep])


def test_candidates_never_expect_more_from_a_warmer_panel():
    X, y = _synthetic_solar()
    for name in SOLAR_CANDIDATES:
        feats = SOLAR_CANDIDATE_FEATURES[name]
        est = make_solar_candidate(name, 0, H).fit(X[feats], y)
        probe = X.iloc[:200].copy()
        cold, warm = probe.copy(), probe.copy()
        cold["panel_temp_c"], warm["panel_temp_c"] = 10.0, 60.0
        assert (est.predict(warm[feats]) <= est.predict(cold[feats]) + 1e-12).all(), name
    phys = PhysicsModel(H).fit(X[SOLAR_CANDIDATE_FEATURES["physics"]], y)
    d = phys.describe()
    assert -0.6 <= d["gamma_pct_per_c"] <= 0.0
    assert d["gamma_pct_per_c"] == pytest.approx(-0.4, abs=0.1)  # recovers the temperature effect in the data


def test_solar_model_file_runs_in_the_backend_estimator(tmp_path):
    X, y = _synthetic_solar()
    feats = SOLAR_CANDIDATE_FEATURES["physics"]
    model = SolarTrainedModel(estimator=PhysicsModel(H).fit(X[feats], y), features=feats, candidate="physics",
                              daylight_irradiance_min_wm2=10.0, interval_minutes=5, daily_mape=9.0, version="",
                              site=dict(vars(SOURCE)), panel_temp_k=0.031)
    path = tmp_path / "m.joblib"
    joblib.dump(model, path)
    est = TrainedModelEstimator.from_file(path)
    ivs = [Interval(12 * 60, None, 800.0, "ghi", 10.0), Interval(12 * 60, None, 800.0, "ghi", 35.0),
           Interval(0, None, 0.0, "ghi", 5.0), Interval(13 * 60, None, None, "", None)]
    e = est.expected_for_day(ivs, date(2025, 6, 15), H)
    assert e[0] > e[1] > 0          # the same sunlight on a cold day gives more energy than on a hot day
    assert e[2] == 0.0 and e[3] is None
    assert est.model.format == 2 and est.daily_mape == 9.0


# --- estimator switch -------------------------------------------------------------------------------------------------

def test_make_estimator_follows_the_config(tmp_path):
    base = load_config()
    model_path = linear_model(tmp_path / "m.joblib", 0.5)
    _, baseline = write_prepared(tmp_path / "p", june_days(1, 2))
    paths = {**base.raw["paths"], "energy_model": str(model_path), "energy_baseline": str(baseline)}
    cfg = lambda method: load_config(overrides={"paths": paths, "expected_energy": {**base.raw["expected_energy"], "method": method}})  # noqa: E731
    assert isinstance(make_estimator(cfg("model")), TrainedModelEstimator)
    assert isinstance(make_estimator(cfg("baseline")), IrradianceBaselineEstimator)
    with pytest.raises(EstimatorNotAvailable):
        make_estimator(cfg("magic"))
    missing = load_config(overrides={"paths": {**paths, "energy_model": str(tmp_path / "none.joblib")},
                                     "expected_energy": {**base.raw["expected_energy"], "method": "model"}})
    with pytest.raises(EstimatorNotAvailable, match="has not been trained"):
        make_estimator(missing)


def test_real_mode_with_the_model(make_real, tmp_path):
    linear_model(tmp_path / "prepared" / "energy_model.joblib", 0.6, daily_mape=12.0)
    write_prepared(tmp_path / "prepared", june_days(1, 10))
    client = make_real(write=False, expected_energy={**load_config().raw["expected_energy"], "method": "model"})
    login(client)
    with client.app.state.session_factory() as db:
        r = db.scalars(select(DailyResult).where(DailyResult.date == date(2026, 12, 1))).one()
    assert r.expected_kwh_per_kwp == pytest.approx(144 * 0.6 * H)        # 7.2 kWh/kWp from the model
    assert r.drop_pct == pytest.approx((7.2 - 6.0) / 7.2 * 100) and r.band == "Low"  # 16.7% >= max(10, 12)
    assert client.app.state.data_source.replay.low == pytest.approx(12.0)  # effective_low from the model's error
    limits = client.app.state.data_source.estimator_limits()
    assert limits.daily_error_pct == pytest.approx(12.0)
    assert limits.backup_sensor_max_apparent_drop_pct is None  # rule C has no calibration factors to use


# --- no mixing and the recalculation ------------------------------------------------------------------------------

def _db_path(client) -> Path:
    return Path(client.app.state.engine.url.database)


def test_mismatch_guard_and_recalculation(make_real, tmp_path, clock, caplog):
    client = make_real(days=june_days(1, 10, **{"2025-06-03": {"ratio": 0.5}}))   # baseline: factor 0.5
    headers = login(client)
    post(client, headers, "dusty_1.jpg", PNG)  # an inspection and its alert, which must stay unchanged
    db = _db_path(client)
    plan_before = recompute.plan(db)
    protected = recompute.fingerprints(db, recompute.PROTECTED_QUERIES)
    with client.app.state.session_factory() as s:
        alerts_before = [(a.id, a.description, a.recommendation, a.created_at) for a in s.scalars(select(Alert))]
        readings_before = s.scalar(select(func.count()).select_from(EnergyReading))

    # the configured estimator changes: the server adds nothing until the recalculation ran
    linear_model(tmp_path / "prepared" / "energy_model.joblib", 0.6)
    model_cfg = {**load_config().raw["expected_energy"], "method": "model"}
    switched = make_real(write=False, expected_energy=model_cfg)
    clock.advance(hours=2)
    login(switched)
    switched.get("/api/dashboard", headers=login(switched))
    with switched.app.state.session_factory() as s:
        assert s.scalar(select(func.count()).select_from(EnergyReading)) == readings_before
    assert any("no new readings are added" in r.message for r in caplog.records)

    # backup + restore test
    backup = recompute.backup_and_verify(db, tmp_path / "backups")
    assert backup.exists() and recompute.integrity_ok(backup)
    assert recompute.fingerprints(backup, recompute.ALL_DATA_QUERIES) == recompute.fingerprints(db, recompute.ALL_DATA_QUERIES)

    source = switched.app.state.data_source
    with switched.app.state.session_factory() as s:
        summary = recompute.recalculate(s, switched.app.state.config, source.replay, clock())
        s.commit()
    assert summary["readings_updated"] == plan_before["real readings (expected value recalculated)"]
    assert recompute.fingerprints(db, recompute.PROTECTED_QUERIES) == protected  # measured data, alerts, inspections
    with switched.app.state.session_factory() as s:
        assert [(a.id, a.description, a.recommendation, a.created_at) for a in s.scalars(select(Alert))] == alerts_before
        dec1 = s.scalars(select(DailyResult).where(DailyResult.date == date(2026, 12, 1))).one()
        assert dec1.expected_kwh_per_kwp == pytest.approx(7.2) and dec1.band == "Low"   # rebuilt from the model
        banded = s.scalar(select(func.count()).select_from(DailyResult).where(DailyResult.band.is_not(None)))
        assert s.scalar(select(func.count()).select_from(AnomalyCase)) == banded > 0  # one case per banded day
        assert s.scalar(select(func.count()).select_from(Alert).where(Alert.source == "energy")) == 1  # no new alert
    # now the server writes again
    switched.get("/api/dashboard", headers=login(switched))
    with switched.app.state.session_factory() as s:
        assert s.scalar(select(func.count()).select_from(EnergyReading)) > readings_before


def test_failed_backup_check_changes_nothing(make_real, tmp_path, monkeypatch):
    client = make_real()
    login(client)
    db = _db_path(client)
    before = recompute.fingerprints(db, recompute.ALL_DATA_QUERIES)
    monkeypatch.setattr(recompute, "integrity_ok", lambda p: False)
    with pytest.raises(RuntimeError, match="nothing was changed"):
        recompute.backup_and_verify(db, tmp_path / "backups")
    assert recompute.fingerprints(db, recompute.ALL_DATA_QUERIES) == before


def test_recalculation_stops_if_a_reading_does_not_match_the_prepared_data(make_real, tmp_path):
    client = make_real()
    login(client)
    with client.app.state.session_factory() as s:
        s.execute(EnergyReading.__table__.update().where(EnergyReading.local_date == date(2026, 12, 2))
                  .values(source_day="2025-06-09"))
        s.commit()
        before = recompute.fingerprints(_db_path(client), recompute.ALL_DATA_QUERIES)
        with pytest.raises(RuntimeError, match="does not match"):
            recompute.recalculate(s, client.app.state.config, client.app.state.data_source.replay, client.app.state.clock())
        s.rollback()
    assert recompute.fingerprints(_db_path(client), recompute.ALL_DATA_QUERIES) == before
