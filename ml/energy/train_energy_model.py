"""Train the expected-energy prediction model (spec §5.3; Session 10, revised in Session 10b). One command:

    backend/.venv/Scripts/python ml/energy/train_energy_model.py      (Windows)
    backend/.venv/bin/python ml/energy/train_energy_model.py          (macOS/Linux)

Reads only the prepared file (paths.energy_prepared, built by `python -m app.energy_data.prepare`); the original
dataset is never opened. Writes paths.energy_model (models/energy_model.joblib) and paths.energy_metrics
(models/energy_metrics.json). Settings: `expected_energy` in config/config.yaml.

Session 10b procedure (approved 2026-12-10; the rules below were fixed before the first run):
1. Rows: valid days, intervals where production and irradiance both exist; fitting uses daylight intervals without
   outage intervals and without the documented fault days (DATA_REPORT section 4); fault days are also left out of
   every error measure and checked separately.
2. Features: no date or clock features. Sun position at the measurement site, clear-sky index and the estimated
   panel temperature (app.energy_data.model.solar_frame).
3. Candidates (fixed, nothing searched): physics, hybrid, monotonic_gb. References on the same days: the Session 10
   random forest (with its date features, refitted in every test exactly like the candidates) and the interim
   irradiance baseline (recalibrated in every test).
4. Tests, each fitted only on days outside the tested period and outside `blocked_buffer_days` (14) on both sides:
   E1 blocked month-out for every source month (the Jordan winter months first);
   E2 the whole Jordan winter (source May-Aug) out at once: the model has seen no winter at all;
   E3 the Session 10 chronological test (fit on the training + validation days, the last 48 days tested).
5. Selection: the candidate with the lowest mean daily error over the Jordan winter months in E1.
6. Deployment rule: the selected candidate replaces the Session 10 model only if it is better than the Session 10
   model in E1 (winter months) AND in E2 AND not worse in E3. Otherwise the Session 10 model is written again
   (the same model, refitted the same way) and the report says why.
7. Final model: the deployed choice fitted on the training + validation days (as in Session 10); its E3 daily error
   is its daily_mape (spec §5.4 effective_low).
8. Report also: the memorisation gap (error on fitted days vs E1), winter breakdowns (air and panel temperature,
   sky, sun height, the dullest days), sensitivity to the panel temperature coefficient, the fitted physics
   numbers, and the Jordan winter coverage (Amman sun geometry; Amman is never a model input).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from app.core.config import load_config  # noqa: E402
from app.energy_data.model import (  # noqa: E402
    BASE_FEATURES,
    SOLAR_CANDIDATE_FEATURES,
    SOLAR_CANDIDATES,
    Site,
    SolarTrainedModel,
    TrainedModel,
    azimuth_from_equator,
    clear_sky_ghi,
    day_of_year,
    feature_frame,
    interval_and_daily_metrics,
    make_candidate,
    make_solar_candidate,
    solar_frame,
    sun_position,
)
from app.energy_data.prepare import PrepSettings, chronological_split, outage_mask  # noqa: E402

REFERENCE = "random_forest"  # the Session 10 model (date features), refitted in every test like the candidates
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
MIN_CELL_INTERVALS, MIN_CELL_DAYS = 200, 5


def _f(value, spec: str) -> str:
    """Format a metric for the progress output; n/a when it cannot be computed (for example on tiny data)."""
    return "n/a" if value is None else format(value, spec)


# --- data ---------------------------------------------------------------------------------------------------------

def load_rows(prepared: Path, s: PrepSettings, fault_days: set[date], site: Site, panel_k: float):
    df = pd.read_csv(prepared, dtype={"irradiance_source": "string"})
    df["local_date"] = pd.to_datetime(df["local_date"]).dt.date
    ts = pd.to_datetime(df["ts_local"])
    df["start_minute"] = ts.dt.hour * 60 + ts.dt.minute
    valid_days = sorted(set(df.loc[df["day_valid"] == 1, "local_date"]))
    rows = df[(df["day_valid"] == 1) & df["actual_kwh_per_kwp"].notna() & df["irradiance_wm2"].notna()].copy()
    rows["irradiance_source"] = rows["irradiance_source"].fillna("")
    rows["outage"] = outage_mask(rows, s)
    rows["fault_day"] = rows["local_date"].isin(fault_days)
    args = (rows["irradiance_wm2"].tolist(), rows["temperature_c"].where(rows["temperature_c"].notna(), None).tolist(),
            rows["start_minute"].tolist(), rows["local_date"].tolist())
    old = feature_frame(*args, rows["irradiance_source"].tolist(), s.interval_minutes)
    new = solar_frame(*args, s.interval_minutes, site, panel_k)
    for f in (old, new):
        f.index = rows.index
    rows = pd.concat([rows, old.drop(columns=["irradiance_wm2", "temperature_c"]),
                      new.drop(columns=["irradiance_wm2", "temperature_c"])], axis=1)
    rows["month"] = rows["local_date"].map(lambda d: d.month)
    return rows, valid_days


def fit_rows(rows: pd.DataFrame, s: PrepSettings) -> pd.DataFrame:
    """Training rows: daylight, no outage interval, no documented fault day."""
    return rows[(rows["irradiance_wm2"] >= s.daylight_irradiance_min_wm2) & ~rows["outage"] & ~rows["fault_day"]]


def eval_rows(rows: pd.DataFrame) -> pd.DataFrame:
    """Evaluation rows: every paired interval (night included: daily sums need them), without fault days."""
    return rows[~rows["fault_day"]]


def outside(rows: pd.DataFrame, first: date, last: date, buffer_days: int) -> pd.DataFrame:
    """Rows whose day is more than buffer_days before `first` or after `last` (the blocked training set)."""
    lo, hi = first - timedelta(days=buffer_days), last + timedelta(days=buffer_days)
    d = rows["local_date"]
    return rows[(d < lo) | (d > hi)]


# --- candidates -----------------------------------------------------------------------------------------------------

def features_of(name: str) -> list[str]:
    return list(BASE_FEATURES) if name == REFERENCE else SOLAR_CANDIDATE_FEATURES[name]


def fit_model(name: str, train: pd.DataFrame, s: PrepSettings, rs: int, site: Site, panel_k: float) -> TrainedModel:
    feats = features_of(name)
    solar = name != REFERENCE
    est = make_solar_candidate(name, rs, s.interval_hours) if solar else make_candidate(name, rs, s.interval_hours)
    est.fit(train[feats], train["actual_kwh_per_kwp"])
    if not solar:  # exactly the Session 10 model object
        return TrainedModel(estimator=est, features=feats, candidate=name,
                            daylight_irradiance_min_wm2=s.daylight_irradiance_min_wm2,
                            interval_minutes=s.interval_minutes, daily_mape=None, version="")
    return SolarTrainedModel(estimator=est, features=feats, candidate=name,
                             daylight_irradiance_min_wm2=s.daylight_irradiance_min_wm2,
                             interval_minutes=s.interval_minutes, daily_mape=None, version="",
                             site=dict(vars(site)), panel_temp_k=panel_k)


def baseline_factors(train: pd.DataFrame, s: PrepSettings) -> dict[str, float]:
    """The interim baseline's calibration (prepare.calibrate_baseline) on the given rows."""
    out = {}
    for src, g in train.groupby("irradiance_source"):
        ins = (g["irradiance_wm2"] / 1000.0 * s.interval_hours).sum()
        if ins > 0 and len(g) >= 500:
            out[str(src)] = float(g["actual_kwh_per_kwp"].sum() / ins)
    return out


def baseline_predict(factors: dict[str, float], rows: pd.DataFrame, s: PrepSettings) -> np.ndarray:
    f = rows["irradiance_source"].map(factors).astype(float).to_numpy()
    irr = rows["irradiance_wm2"].to_numpy(dtype=float)
    return np.where(irr >= s.daylight_irradiance_min_wm2, irr / 1000.0 * f * s.interval_hours, 0.0)


def metrics(rows: pd.DataFrame, pred: np.ndarray, s: PrepSettings) -> dict:
    return interval_and_daily_metrics(rows["local_date"], rows["irradiance_wm2"].to_numpy(),
                                      rows["actual_kwh_per_kwp"].to_numpy(), pred, s.daylight_irradiance_min_wm2)


def short(m: dict) -> dict:
    return {k: m[k] for k in ("days", "daily_mape_pct", "daily_bias_pct", "rmse_kwh_per_kwp", "r2")}


def mean_of(values) -> float | None:
    vals = [v for v in values if v is not None]
    return float(np.mean(vals)) if vals else None


# --- the decision rule (fixed before the first run) -------------------------------------------------------------------

def deploy_decision(sel: dict, ref: dict) -> dict:
    """sel / ref: {"e1_winter": mean daily MAPE, "e2_winter": ..., "e3": ...} of the selected candidate and of the
    Session 10 model. Deploy only if better in E1 and E2 (strictly) and not worse in E3."""
    def lt(a, b):
        return a is not None and b is not None and a < b

    def le(a, b):
        return a is not None and b is not None and a <= b

    checks = {
        "better_in_E1_winter": lt(sel["e1_winter"], ref["e1_winter"]),
        "better_in_E2_whole_winter_out": lt(sel["e2_winter"], ref["e2_winter"]),
        "not_worse_in_E3_chronological_test": le(sel["e3"], ref["e3"]),
    }
    return {"checks": checks, "deploy": all(checks.values()), "selected": sel, "session10_model": ref}


# --- reports ---------------------------------------------------------------------------------------------------------

def cell(rows: pd.DataFrame, pred: np.ndarray) -> dict:
    y = rows["actual_kwh_per_kwp"].to_numpy(dtype=float)
    n, days = int(len(rows)), int(rows["local_date"].nunique())
    out = {"intervals": n, "days": days}
    if n < MIN_CELL_INTERVALS or days < MIN_CELL_DAYS or y.sum() <= 0:
        out["result"] = "not enough data to judge"
        return out
    out["bias_pct"] = float((pred.sum() / y.sum() - 1) * 100)
    out["abs_error_pct"] = float(np.abs(pred - y).sum() / y.sum() * 100)  # interval errors / production
    return out


def breakdowns(day_rows: pd.DataFrame, names: list[str]) -> dict:
    """Winter (E1, out of fold) results by condition; day_rows: daylight rows with a prediction column per name."""
    groups = {
        "air_temperature_c": pd.cut(day_rows["temperature_c"], [-np.inf, 5, 10, 15, 20, np.inf],
                                    labels=["below 5", "5-10", "10-15", "15-20", "20 and above"], right=False),
        "panel_temperature_c": pd.cut(day_rows["panel_temp_c"], [-np.inf, 20, 30, 40, 50, np.inf],
                                      labels=["below 20", "20-30", "30-40", "40-50", "50 and above"], right=False),
        "sky": pd.cut(day_rows["clear_sky_index"], [-np.inf, 0.3, 0.7, np.inf],
                      labels=["overcast (index below 0.3)", "partly cloudy (0.3-0.7)", "clear (0.7 and above)"],
                      right=False),
        "sun_elevation_deg": pd.cut(day_rows["sun_elevation_deg"], [-np.inf, 15, 30, np.inf],
                                    labels=["low sun (below 15)", "15-30", "30 and above"], right=False),
    }
    out = {}
    for gname, labels in groups.items():
        out[gname] = {}
        for lab in labels.cat.categories:
            m = (labels == lab).to_numpy()
            out[gname][str(lab)] = {n: cell(day_rows[m], day_rows[f"pred_{n}"].to_numpy()[m]) for n in names}
    return out


def daily_table(oof_eval: pd.DataFrame, names: list[str]) -> dict:
    """Daily results of the winter days (E1): within +-5 / +-10 %, and the dullest quarter of days."""
    agg = {"y": ("actual_kwh_per_kwp", "sum"), "ins": ("irradiance_wm2", "sum")}
    agg.update({n: (f"pred_{n}", "sum") for n in names})
    d = oof_eval.groupby("local_date").agg(**agg)
    d = d[d["y"] > 0]
    dull = d["ins"] <= d["ins"].quantile(0.25)
    out = {}
    for n in names:
        e = (d[n] - d["y"]) / d["y"] * 100
        out[n] = {"days": int(len(d)), "within_5_pct_share": float((e.abs() <= 5).mean()),
                  "within_10_pct_share": float((e.abs() <= 10).mean()),
                  "dullest_quarter_days": {"days": int(dull.sum()), "daily_mape_pct": float(e[dull].abs().mean()),
                                           "daily_bias_pct": float((d.loc[dull, n].sum() / d.loc[dull, "y"].sum() - 1) * 100)},
                  "other_days": {"days": int((~dull).sum()), "daily_mape_pct": float(e[~dull].abs().mean())}}
    return out


def day_length_hours(lat: float, doy: int) -> float:
    """Daylight hours (sun centre above -0.833 degrees, standard refraction) from the declination of the day."""
    g = 2 * math.pi / 365.0 * (doy - 1)
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    phi = math.radians(lat)
    x = (math.sin(math.radians(-0.833)) - math.sin(phi) * math.sin(decl)) / (math.cos(phi) * math.cos(decl))
    return 2 * math.degrees(math.acos(max(-1.0, min(1.0, x)))) / 15.0


def jordan_coverage(fit_all: pd.DataFrame, amman: Site, site: Site, shift: int, jordan_months: list[int]) -> dict:
    """Is Jordan's winter sun geometry inside what the model learned? Amman's sun is computed for every 5 minutes of
    the Jordan winter (1 Nov - 28 Feb) and compared with the measured (source) daylight intervals. Amman is never a
    model input."""
    first, last = date(2026, 11, 1), date(2027, 2, 28)
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    days = [d for d in days if d.month in jordan_months]
    minutes = np.arange(0, 1440, 5) + 2.5
    elev_all, az_all, clear_all = [], [], []
    noon, length, src_noon, src_length = [], [], [], []
    for d in days:
        e, a = sun_position(np.full(minutes.size, day_of_year(d)), minutes, amman)
        up = e > 0
        elev_all.append(e[up])
        az_all.append(azimuth_from_equator(a[up], amman.latitude))
        clear_all.append(clear_sky_ghi(e[up]))
        noon.append(float(e.max()))
        length.append(day_length_hours(amman.latitude, day_of_year(d)))
        sd = date(2025, (d.month - 1 + shift) % 12 + 1, min(d.day, 28))  # the replayed source day (approx.)
        es, _ = sun_position(np.full(minutes.size, day_of_year(sd)), minutes, site)
        src_noon.append(float(es.max()))
        src_length.append(day_length_hours(site.latitude, day_of_year(sd)))
    elev, az_eq, clear = np.concatenate(elev_all), np.concatenate(az_all), np.concatenate(clear_all)
    eb, ab = np.arange(0, 95, 5), np.arange(-180, 195, 15)
    src_az = np.degrees(np.arctan2(fit_all["sun_az_eq_sin"], fit_all["sun_az_eq_cos"]))
    hist, _, _ = np.histogram2d(fit_all["sun_elevation_deg"], src_az, bins=[eb, ab])
    ji = np.clip(np.digitize(elev, eb) - 1, 0, len(eb) - 2)
    ja = np.clip(np.digitize(az_eq, ab) - 1, 0, len(ab) - 2)
    covered = hist[ji, ja] >= 50
    w = clear / clear.sum()
    src_winter_months = [(m - 1 - shift) % 12 + 1 for m in jordan_months]
    src_winter = fit_all[fit_all["month"].isin(src_winter_months)]
    cold_sunny = fit_all[(fit_all["temperature_c"] < 10) & (fit_all["irradiance_wm2"] >= 500)]
    return {
        "note": "Amman's sun is computed only for this check; the model's inputs use the measurement site.",
        "amman_winter": {"days": len(days), "noon_sun_elevation_deg": [round(min(noon), 1), round(max(noon), 1)],
                         "day_length_h": [round(min(length), 2), round(max(length), 2)],
                         "max_clear_sky_ghi_wm2": round(float(clear.max()), 0)},
        "replayed_source_days": {"noon_sun_elevation_deg": [round(min(src_noon), 1), round(max(src_noon), 1)],
                                 "day_length_h": [round(min(src_length), 2), round(max(src_length), 2)]},
        "sun_geometry_covered_share": {
            "of_amman_winter_daylight_intervals": round(float(covered.mean()), 3),
            "weighted_by_clear_sky_energy": round(float((covered * w).sum()), 3),
            "rule": "a 5 x 15 degree cell (sun height x direction from the equator) counts as covered with at least "
                    "50 measured daylight intervals in the training data (all months)",
        },
        "source_winter_intervals_with_sun_at_or_below_amman_lowest_noon": {
            "amman_lowest_noon_sun_deg": round(min(noon), 1),
            "intervals": int((src_winter["sun_elevation_deg"] <= min(noon)).sum()),
            "share_of_source_winter_daylight": round(float((src_winter["sun_elevation_deg"] <= min(noon)).mean()), 3)
            if len(src_winter) else None},
        "cold_and_sunny_in_data": {"daylight_intervals_air_below_10c_and_irradiance_500_or_more": int(len(cold_sunny)),
                                   "statement": "Too few for any model to learn: the cold-weather effect rests on the "
                                                "panel temperature estimate and the fitted temperature coefficient."},
        "temperature_and_clouds": "The dataset has no Jordanian weather, so Jordan's temperatures and cloudiness cannot "
                                  "be compared with it. The winter breakdowns show the model in the coldest, cloudiest "
                                  "and lowest-sun conditions that the data contain.",
    }


# --- main --------------------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Train the expected-energy prediction model (Session 10b).")
    ap.add_argument("--output-model", type=Path)
    ap.add_argument("--output-metrics", type=Path)
    ap.add_argument("--prepared", type=Path)
    args = ap.parse_args(argv)
    cfg = load_config()
    s = PrepSettings.from_config(cfg.raw)
    ee = cfg.raw["expected_energy"]
    t = ee["training"]
    rs = int(t["random_state"])
    shift = int(cfg.raw["replay"].get("season_shift_months", 0))
    faults = {date.fromisoformat(str(d)) for d in t["excluded_fault_days"]}
    site, amman = Site.from_dict(ee["site"]), Site.from_dict(ee["jordan_coverage_site"])
    panel_k = float(ee["panel_temp_coefficient_c_per_wm2"])
    buffer_days = int(t["blocked_buffer_days"])
    jordan_months = [int(m) for m in t["priority_jordan_months"]]
    winter = [(m - 1 - shift) % 12 + 1 for m in jordan_months]           # source months, in Jordan order
    prepared = args.prepared or cfg.path("energy_prepared")
    out_model = args.output_model or cfg.path("energy_model")
    out_metrics = args.output_metrics or cfg.path("energy_metrics")
    started = time.time()

    rows, valid_days = load_rows(prepared, s, faults, site, panel_k)
    split = chronological_split(valid_days, s)
    part = {k: rows[rows["local_date"].isin(v)] for k, v in split.items()}
    names = [*SOLAR_CANDIDATES, REFERENCE]
    allnames = [*names, "baseline"]
    jname = lambda m: MONTHS[(m - 1 + shift) % 12]  # noqa: E731  (Jordan month of a source month)
    print(f"rows {len(rows)}, valid days {len(valid_days)}; winter (Jordan {', '.join(jname(m) for m in winter)}) = "
          f"source months {winter}; buffer {buffer_days} days")

    # E1 blocked month-out (winter first), with out-of-fold predictions kept for the winter breakdowns
    e1, oof_parts = {}, []
    for m in winter + [m for m in range(1, 13) if m not in winter]:
        month_rows = rows[rows["month"] == m]
        test = eval_rows(month_rows).copy()
        if test.empty:
            continue
        days = sorted(set(month_rows["local_date"]))
        train = fit_rows(outside(rows, days[0], days[-1], buffer_days), s)
        res = {"source_month": MONTHS[m - 1], "jordan_month": jname(m), "days": int(test["local_date"].nunique())}
        for n in names:
            test[f"pred_{n}"] = fit_model(n, train, s, rs, site, panel_k).predict(test)
        test["pred_baseline"] = baseline_predict(baseline_factors(train, s), test, s)
        for n in allnames:
            res[n] = short(metrics(test, test[f"pred_{n}"].to_numpy(), s))
        e1[m] = res
        if m in winter:
            oof_parts.append(test)
        print(f"  E1 Jordan {res['jordan_month']} (source {res['source_month']}, {res['days']} d): " + " | ".join(
            f"{n} {_f(res[n]['daily_mape_pct'], '.2f')}% ({_f(res[n]['daily_bias_pct'], '+.1f')})" for n in allnames))
    e1_winter = {n: mean_of(e1[m][n]["daily_mape_pct"] for m in winter if m in e1) for n in allnames}
    e1_all = {n: mean_of(r[n]["daily_mape_pct"] for r in e1.values()) for n in allnames}

    # E2 the whole winter out
    wrows = rows[rows["month"].isin(winter)]
    wdays = sorted(set(wrows["local_date"]))
    train = fit_rows(outside(rows, wdays[0], wdays[-1], buffer_days), s)
    wtest = eval_rows(wrows).copy()
    for n in names:
        wtest[f"pred_{n}"] = fit_model(n, train, s, rs, site, panel_k).predict(wtest)
    wtest["pred_baseline"] = baseline_predict(baseline_factors(train, s), wtest, s)
    e2 = {}
    for n in allnames:
        per = {jname(m): short(metrics(wtest[wtest["month"] == m], wtest.loc[wtest["month"] == m, f"pred_{n}"].to_numpy(), s))
               for m in winter if (wtest["month"] == m).any()}
        e2[n] = {"months": per, "mean_daily_mape_pct": mean_of(v["daily_mape_pct"] for v in per.values())}
    print("  E2 whole winter out, mean daily MAPE: " + " | ".join(f"{n} {_f(e2[n]['mean_daily_mape_pct'], '.2f')}%" for n in e2))

    # E3 chronological test (fit on train + validation)
    trv = fit_rows(pd.concat([part["train"], part["validation"]]), s)
    te = eval_rows(part["test"])
    e3, e3_models = {}, {}
    for n in names:
        e3_models[n] = fit_model(n, trv, s, rs, site, panel_k)
        e3[n] = metrics(te, e3_models[n].predict(te), s)
    e3["baseline"] = metrics(te, baseline_predict(baseline_factors(fit_rows(part["train"], s), s), te, s), s)
    print("  E3 chronological test, daily MAPE (bias): " + " | ".join(
        f"{n} {_f(e3[n]['daily_mape_pct'], '.2f')}% ({_f(e3[n]['daily_bias_pct'], '+.1f')})" for n in e3))

    # selection and the deployment rule
    selected = min(SOLAR_CANDIDATES, key=lambda n: (e1_winter[n] is None, e1_winter[n] or 0.0))
    score = lambda n: {"e1_winter": e1_winter[n], "e2_winter": e2[n]["mean_daily_mape_pct"],  # noqa: E731
                       "e3": e3[n]["daily_mape_pct"]}
    decision = deploy_decision(score(selected), score(REFERENCE))
    deployed = selected if decision["deploy"] else REFERENCE
    print(f"selected {selected}; deploy: {decision['deploy']} {decision['checks']}")

    # memorisation gap: error on the days a model was fitted on vs E1
    fit_all, ev_all = fit_rows(rows, s), eval_rows(rows)
    memo = {}
    for n in names:
        ins = metrics(ev_all, fit_model(n, fit_all, s, rs, site, panel_k).predict(ev_all), s)["daily_mape_pct"]
        memo[n] = {"fitted_days_daily_mape_pct": ins, "e1_mean_daily_mape_pct": e1_all[n],
                   "gap_points": None if ins is None or e1_all[n] is None else e1_all[n] - ins}

    # winter breakdowns (E1, out of fold)
    winter_detail = {}
    if oof_parts:
        oof = pd.concat(oof_parts)
        day = oof[oof["irradiance_wm2"] >= s.daylight_irradiance_min_wm2]
        winter_detail = {"by_condition": breakdowns(day, allnames), "daily": daily_table(oof, allnames)}

    # sensitivity to the panel temperature coefficient (E1 winter months, selected candidate)
    sens = {}
    for factor in (0.7, 1.0, 1.3):
        k = panel_k * factor
        r2 = rows.copy()
        r2["panel_temp_c"] = r2["temperature_c"] + k * r2["irradiance_wm2"].clip(lower=0)
        vals = []
        for m in winter:
            mrows = r2[r2["month"] == m]
            if mrows.empty:
                continue
            days = sorted(set(mrows["local_date"]))
            tr_ = fit_rows(outside(r2, days[0], days[-1], buffer_days), s)
            ts_ = eval_rows(mrows)
            model = fit_model(selected, tr_, s, rs, site, k)
            vals.append(metrics(ts_, model.predict(ts_), s)["daily_mape_pct"])
        sens[f"k={k:.4f}"] = mean_of(vals)

    # final model: the deployed choice, fitted on train + validation (its E3 result is its daily error)
    final = e3_models[deployed]
    final.daily_mape = e3[deployed]["daily_mape_pct"]
    fault_check = []
    for d, g in rows[rows["fault_day"]].groupby("local_date"):
        exp, act = float(np.nansum(final.predict(g))), float(g["actual_kwh_per_kwp"].sum())
        fault_check.append({"source_day": str(d), "expected": round(exp, 3), "actual": round(act, 3),
                            "drop_pct": round((exp - act) / exp * 100, 1) if exp > 0 else None})
    print("fault days:", fault_check)
    physics_numbers = {n: e3_models[n].estimator.describe() for n in SOLAR_CANDIDATES
                       if hasattr(e3_models[n].estimator, "describe")}

    out_model.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(final, out_model, compress=3)
    digest = hashlib.sha256(out_model.read_bytes()).hexdigest()
    target = float(t["seasonal_bias_target_pct"])
    order = sorted(e1, key=lambda m: (m not in winter, winter.index(m) if m in winter else (m - 1 + shift) % 12))
    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "session": "10b",
        "model_file": out_model.name, "model_sha256": digest,
        "deployed_model": deployed, "selected_candidate": selected, "decision": decision,
        "features": final.features,
        "candidates": {n: SOLAR_CANDIDATE_FEATURES[n] for n in SOLAR_CANDIDATES},
        "reference_features": list(BASE_FEATURES),
        "site_for_sun_position": dict(vars(site)), "panel_temp_coefficient_c_per_wm2": panel_k,
        "priority": {"jordan_months": [MONTHS[m - 1] for m in jordan_months],
                     "source_months": [MONTHS[m - 1] for m in winter], "blocked_buffer_days": buffer_days},
        "split": {k: {"days": len(v), "first": str(v[0]), "last": str(v[-1])} for k, v in split.items()},
        "excluded_fault_days": sorted(str(d) for d in faults),
        "E1_blocked_month_out": [e1[m] for m in order],
        "E1_winter_mean_daily_mape_pct": e1_winter,
        "E1_all_months_mean_daily_mape_pct": e1_all,
        "E2_whole_winter_out": e2,
        "E3_chronological_test": e3,
        "test": e3[deployed],
        "daily_mape": final.daily_mape,
        "seasonal_target": {
            "target_abs_daily_bias_pct": target, "note": "a target, not a constraint of the fit (E1)",
            "months": {e1[m]["jordan_month"]: {n: {"bias_pct": e1[m][n]["daily_bias_pct"],
                                                   "met": e1[m][n]["daily_bias_pct"] is not None
                                                   and abs(e1[m][n]["daily_bias_pct"]) <= target}
                                               for n in allnames} for m in winter if m in e1},
        },
        "memorisation_check": memo,
        "winter_detail_E1": winter_detail,
        "panel_temp_coefficient_sensitivity_E1_winter_mean_daily_mape_pct": {"candidate": selected, **sens},
        "fitted_physics_E3_models": physics_numbers,
        "jordan_winter_coverage": jordan_coverage(fit_all, amman, site, shift, jordan_months),
        "fault_days_check": fault_check,
        "training_seconds": round(time.time() - started, 1),
    }
    out_metrics.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"wrote {out_model} ({out_model.stat().st_size / 1e6:.2f} MB; deployed: {deployed}) and {out_metrics}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
