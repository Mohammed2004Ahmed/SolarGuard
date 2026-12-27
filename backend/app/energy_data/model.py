"""The trained expected-energy model (spec §5.3, Session 10): features, training candidates and metrics.

One module for training (ml/energy/train_energy_model.py) and for the running backend (estimator.py), so the
features are computed the same way in both (no train/serve skew).

Features of one 5-minute interval (spec §5.3): measured irradiance (W/m²), air temperature (°C), sine and cosine
of the hour of day (interval centre) and sine and cosine of the day of year. Optional (approved with conditions):
`sensor_pyranometer` = 1 when the irradiance came from the backup gauge; used only if training shows it helps.

The day of year is that of the SOURCE day: irradiance and temperature belong to the source site, so its season and
solar geometry go with them (the 6-month replay shift changes only the calendar date shown in Jordan).
Target: measured production kWh/kWp of the interval. Outside daylight (irradiance below the daylight threshold)
the expected value is 0 and no model is asked (spec §5.3); without irradiance there is no expected value.

Session 10b (approved deviation from the spec's feature list): no date features. Instead, the physical features of
`solar_frame` - the sun's position at the site where the data were measured (`Site`, from config
expected_energy.site), the clear-sky index (measured / clear-sky irradiance) and the estimated panel temperature
(air temperature + k x irradiance; the dataset has no panel temperature). Candidates: a physics model, a hybrid
(physics x a bounded correction) and a monotonic gradient-boosting model (`make_solar_candidate`). A model file
records its own feature format, site and k (`TrainedModel.frame`), so training and the backend always agree.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd

BASE_FEATURES: tuple[str, ...] = ("irradiance_wm2", "temperature_c", "hour_sin", "hour_cos", "doy_sin", "doy_cos")
SENSOR_FEATURE = "sensor_pyranometer"
MODEL_FORMAT = 1


def day_of_year(d: date) -> int:
    return d.timetuple().tm_yday


def feature_frame(irradiance: Sequence[float | None], temperature: Sequence[float | None],
                  start_minute: Sequence[int], source_day: Sequence[date], sensor: Sequence[str],
                  interval_minutes: int) -> pd.DataFrame:
    """All candidate features (the model picks its own columns). Missing temperature stays NaN."""
    hour = (np.asarray(start_minute, dtype=float) + interval_minutes / 2.0) / 60.0
    doy = np.asarray([day_of_year(d) for d in source_day], dtype=float)
    return pd.DataFrame({
        "irradiance_wm2": np.asarray([np.nan if v is None else v for v in irradiance], dtype=float),
        "temperature_c": np.asarray([np.nan if v is None else v for v in temperature], dtype=float),
        "hour_sin": np.sin(2 * math.pi * hour / 24.0),
        "hour_cos": np.cos(2 * math.pi * hour / 24.0),
        "doy_sin": np.sin(2 * math.pi * (doy - 1) / 365.0),
        "doy_cos": np.cos(2 * math.pi * (doy - 1) / 365.0),
        SENSOR_FEATURE: np.asarray([1.0 if s == "pyranometer" else 0.0 for s in sensor], dtype=float),
    })


class RatioRegressor:
    """Learns the performance ratio (production / incoming insolation of the interval) instead of the energy itself,
    weighted by insolation; prediction = ratio x insolation. Tree models cannot predict above the largest value they
    were trained on; with the ratio the energy still scales with irradiance on the sunniest days."""

    def __init__(self, base, interval_hours: float, max_ratio: float = 1.5):
        self.base = base
        self.interval_hours = interval_hours
        self.max_ratio = max_ratio

    def _insolation(self, X: pd.DataFrame) -> np.ndarray:
        return np.clip(X["irradiance_wm2"].to_numpy(dtype=float), 0.0, None) / 1000.0 * self.interval_hours

    def fit(self, X: pd.DataFrame, y):
        ins = self._insolation(X)
        keep = ins > 0
        ratio = np.clip(np.asarray(y, dtype=float)[keep] / ins[keep], 0.0, self.max_ratio)
        self.base.fit(X.loc[keep], ratio, sample_weight=ins[keep])
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return np.clip(self.base.predict(X), 0.0, self.max_ratio) * self._insolation(X)


def make_candidate(name: str, random_state: int, interval_hours: float = 5 / 60):
    """The spec's three candidates (§5.3); RandomForest and HistGradientBoosting also as performance-ratio models
    (RatioRegressor, added in Session 10 after the first test run, see energy_metrics.json). Linear: irradiance and temperature only (the spec's 'linear baseline on
    irradiance and temperature'); the tree models use every selected feature. Missing temperature: imputed with
    the training median for the linear model; the tree models handle missing values natively."""
    from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LinearRegression
    from sklearn.pipeline import make_pipeline

    if name == "linear":
        return make_pipeline(SimpleImputer(strategy="median"), LinearRegression())
    if name == "random_forest":
        # bounded size: the model file is versioned in models/
        return RandomForestRegressor(n_estimators=60, min_samples_leaf=40, max_depth=16, n_jobs=-1,
                                     random_state=random_state)
    if name == "hist_gradient_boosting":
        return HistGradientBoostingRegressor(max_iter=300, learning_rate=0.08, random_state=random_state)
    if name.endswith("_ratio"):
        return RatioRegressor(make_candidate(name.removesuffix("_ratio"), random_state), interval_hours)
    raise ValueError(f"Unknown candidate {name!r}")


def candidate_features(name: str, with_sensor: bool) -> list[str]:
    cols = ["irradiance_wm2", "temperature_c"] if name == "linear" else list(BASE_FEATURES)
    return cols + [SENSOR_FEATURE] if with_sensor else cols


# --- Session 10b: sun position, clear sky and panel temperature -----------------------------------------------------

SOLAR_FORMAT = 2
STC_PANEL_TEMP_C = 25.0  # standard test conditions: the panel's rated temperature


@dataclass(frozen=True)
class Site:
    """Where the irradiance was measured: latitude (north +), longitude (east +), offset of the data's clock to UTC."""
    latitude: float
    longitude: float
    utc_offset_hours: float

    @classmethod
    def from_dict(cls, raw: dict) -> "Site":
        return cls(float(raw["latitude"]), float(raw["longitude"]), float(raw["utc_offset_hours"]))


def sun_position(doy: np.ndarray, minute_of_day: np.ndarray, site: Site) -> tuple[np.ndarray, np.ndarray]:
    """Sun elevation (degrees above the horizon, no refraction) and azimuth (degrees clockwise from north) at the
    site's clock time. NOAA general solar position equations (accuracy about 0.1-0.5 degrees)."""
    doy = np.asarray(doy, dtype=float)
    hour = np.asarray(minute_of_day, dtype=float) / 60.0
    g = 2 * math.pi / 365.0 * (doy - 1 + (hour - site.utc_offset_hours - 12) / 24.0)
    eqtime = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g) - 0.014615 * np.cos(2 * g)
                       - 0.040849 * np.sin(2 * g))
    decl = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g)
            + 0.000907 * np.sin(2 * g) - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    true_solar_minutes = hour * 60.0 + eqtime + 4.0 * site.longitude - 60.0 * site.utc_offset_hours
    ha = np.radians(true_solar_minutes / 4.0 - 180.0)
    lat = math.radians(site.latitude)
    cosz = np.clip(math.sin(lat) * np.sin(decl) + math.cos(lat) * np.cos(decl) * np.cos(ha), -1.0, 1.0)
    elevation = np.degrees(np.arcsin(cosz))
    azimuth = (np.degrees(np.arctan2(np.sin(ha), np.cos(ha) * math.sin(lat) - np.tan(decl) * math.cos(lat)))
               + 180.0) % 360.0
    return elevation, azimuth


def azimuth_from_equator(azimuth: np.ndarray, latitude: float) -> np.ndarray:
    """Sun azimuth measured from the direction of the equator (south in the northern hemisphere, north in the
    southern), negative in the morning (east) and positive in the afternoon (west), in (-180, 180]. Panels face the
    equator in both hemispheres, so this describes the sun relative to the panels wherever the data come from."""
    wrap = lambda a: (a + 180.0) % 360.0 - 180.0  # noqa: E731
    return wrap(azimuth - 180.0) if latitude >= 0 else -wrap(azimuth)


def clear_sky_ghi(elevation_deg: np.ndarray) -> np.ndarray:
    """Clear-sky global horizontal irradiance (Haurwitz model), W/m²; 0 with the sun below the horizon."""
    cz = np.sin(np.radians(np.asarray(elevation_deg, dtype=float)))
    safe = np.where(cz > 0, cz, 1.0)
    return np.where(cz > 0, 1098.0 * cz * np.exp(-0.057 / safe), 0.0)


def panel_temperature(air_c: np.ndarray, irradiance_wm2: np.ndarray, k_c_per_wm2: float) -> np.ndarray:
    """Estimated panel temperature: air temperature + k x irradiance (the NOCT relation, k = (NOCT - 20) / 800).
    NaN when the air temperature is missing."""
    return np.asarray(air_c, dtype=float) + k_c_per_wm2 * np.clip(np.asarray(irradiance_wm2, dtype=float), 0.0, None)


CLEAR_SKY_FLOOR_WM2 = 20.0  # the clear-sky index is unstable with the sun at the horizon


def solar_frame(irradiance: Sequence[float | None], temperature: Sequence[float | None],
                start_minute: Sequence[int], source_day: Sequence[date], interval_minutes: int, site: Site,
                panel_k: float) -> pd.DataFrame:
    """The Session 10b features of every interval, at the interval centre. No calendar or clock feature."""
    irr = np.asarray([np.nan if v is None else v for v in irradiance], dtype=float)
    air = np.asarray([np.nan if v is None else v for v in temperature], dtype=float)
    minute = np.asarray(start_minute, dtype=float) + interval_minutes / 2.0
    doy = np.asarray([day_of_year(d) for d in source_day], dtype=float)
    elev, az = sun_position(doy, minute, site)
    az_eq = np.radians(azimuth_from_equator(az, site.latitude))
    clear = clear_sky_ghi(elev)
    return pd.DataFrame({
        "irradiance_wm2": irr,
        "temperature_c": air,
        "panel_temp_c": panel_temperature(air, irr, panel_k),
        "sun_elevation_deg": elev,
        "cos_zenith": np.sin(np.radians(elev)),
        "sun_az_eq_sin": np.sin(az_eq),
        "sun_az_eq_cos": np.cos(az_eq),
        "clear_sky_wm2": clear,
        "clear_sky_index": np.clip(irr / np.maximum(clear, CLEAR_SKY_FLOOR_WM2), 0.0, 2.0),
    })


class PhysicsModel:
    """expected = c x insolation x (1 + gamma x (panel temperature - 25)) x (1 - b x (1/cos z - 1)).

    Three fitted numbers: c (conversion of measured sunlight into energy), gamma (temperature coefficient, bounded
    to the physically possible -0.6..0 % per °C; the fitted value is reported, also when it reaches a bound) and b
    (sun-angle term for panels whose tilt is unknown; bounded). Missing air temperature -> the training median."""

    GAMMA_BOUNDS = (-0.006, 0.0)
    B_BOUNDS = (-0.5, 0.5)
    MIN_COS_Z = 0.1

    def __init__(self, interval_hours: float):
        self.interval_hours = interval_hours
        self.params_: tuple[float, float, float] | None = None
        self.temp_fill_: float = STC_PANEL_TEMP_C

    def _terms(self, X: pd.DataFrame):
        ins = np.clip(X["irradiance_wm2"].to_numpy(dtype=float), 0.0, None) / 1000.0 * self.interval_hours
        tp = X["panel_temp_c"].to_numpy(dtype=float)
        tp = np.where(np.isnan(tp), self.temp_fill_, tp)
        geo = 1.0 / np.clip(X["cos_zenith"].to_numpy(dtype=float), self.MIN_COS_Z, 1.0) - 1.0
        return ins, tp, geo

    @staticmethod
    def _formula(p, ins, tp, geo):
        c, gamma, b = p
        return c * ins * (1.0 + gamma * (tp - STC_PANEL_TEMP_C)) * np.clip(1.0 - b * geo, 0.0, 2.0)

    def fit(self, X: pd.DataFrame, y, sample_weight=None):
        from scipy.optimize import least_squares

        tp_all = X["panel_temp_c"].to_numpy(dtype=float)
        self.temp_fill_ = float(np.nanmedian(tp_all)) if np.isfinite(tp_all).any() else STC_PANEL_TEMP_C
        ins, tp, geo = self._terms(X)
        y = np.asarray(y, dtype=float)
        res = least_squares(lambda p: self._formula(p, ins, tp, geo) - y, x0=[0.5, -0.004, 0.0],
                            bounds=([0.0, self.GAMMA_BOUNDS[0], self.B_BOUNDS[0]],
                                    [2.0, self.GAMMA_BOUNDS[1], self.B_BOUNDS[1]]))
        self.params_ = tuple(float(v) for v in res.x)
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return np.clip(self._formula(self.params_, *self._terms(X)), 0.0, None)

    def describe(self) -> dict:
        c, gamma, b = self.params_
        return {"c": c, "gamma_pct_per_c": gamma * 100, "b": b,
                "gamma_at_bound": bool(math.isclose(gamma, self.GAMMA_BOUNDS[0], abs_tol=1e-6)
                                       or math.isclose(gamma, self.GAMMA_BOUNDS[1], abs_tol=1e-6)),
                "temp_fill_c": self.temp_fill_}


def _monotonic_gb(random_state: int, constraints: dict, max_iter: int = 300):
    from sklearn.ensemble import HistGradientBoostingRegressor

    # leaves of at least 150 intervals (more than one day's daylight): a single day or week cannot get its own value
    return HistGradientBoostingRegressor(max_iter=max_iter, learning_rate=0.05, max_leaf_nodes=15,
                                         min_samples_leaf=150, monotonic_cst=constraints, random_state=random_state)


class HybridModel:
    """The physics model x a correction factor learned from the sky and sun conditions and the panel temperature,
    bounded to 1 +/- max_correction and constrained not to rise with panel temperature (warmer panels never get a
    higher expected value)."""

    def __init__(self, interval_hours: float, random_state: int, correction_features: Sequence[str],
                 max_correction: float = 0.2):
        self.physics = PhysicsModel(interval_hours)
        self.correction_features = list(correction_features)
        self.max_correction = max_correction
        self.correction = _monotonic_gb(random_state, {"panel_temp_c": -1}, max_iter=200)

    def fit(self, X: pd.DataFrame, y, sample_weight=None):
        self.physics.fit(X, y)
        p = self.physics.predict(X)
        keep = p > 0
        lo, hi = 1 - self.max_correction, 1 + self.max_correction
        factor = np.clip(np.asarray(y, dtype=float)[keep] / p[keep], lo, hi)
        self.correction.fit(X.loc[keep, self.correction_features], factor, sample_weight=p[keep])
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        f = np.clip(self.correction.predict(X[self.correction_features]), 1 - self.max_correction,
                    1 + self.max_correction)
        return self.physics.predict(X) * f

    def describe(self) -> dict:
        return {"physics": self.physics.describe(), "max_correction": self.max_correction}


SOLAR_CANDIDATES: tuple[str, ...] = ("physics", "hybrid", "monotonic_gb")
_SKY_SUN = ["sun_elevation_deg", "sun_az_eq_sin", "sun_az_eq_cos", "clear_sky_index"]
SOLAR_CANDIDATE_FEATURES: dict[str, list[str]] = {
    "physics": ["irradiance_wm2", "panel_temp_c", "cos_zenith"],
    "hybrid": ["irradiance_wm2", "panel_temp_c", "cos_zenith", *_SKY_SUN],
    "monotonic_gb": ["irradiance_wm2", "panel_temp_c", *_SKY_SUN],
}
DATE_FEATURES = ("hour_sin", "hour_cos", "doy_sin", "doy_cos")


def make_solar_candidate(name: str, random_state: int, interval_hours: float = 5 / 60):
    """The fixed Session 10b candidates (no settings are searched)."""
    if name == "physics":
        return PhysicsModel(interval_hours)
    if name == "hybrid":
        return HybridModel(interval_hours, random_state, ["panel_temp_c", *_SKY_SUN])
    if name == "monotonic_gb":
        # expected energy never falls when sunlight rises, never rises when the panel gets warmer
        return _monotonic_gb(random_state, {"irradiance_wm2": 1, "panel_temp_c": -1})
    raise ValueError(f"Unknown candidate {name!r}")


@dataclass
class TrainedModel:
    """What models/energy_model.joblib holds."""
    estimator: Any
    features: list[str]
    candidate: str
    daylight_irradiance_min_wm2: float
    interval_minutes: int
    daily_mape: float | None
    version: str          # short id of this model (hash of the training result), stored with recalculated data
    format: int = MODEL_FORMAT

    def frame(self, irradiance, temperature, start_minute, source_day, sensor) -> pd.DataFrame:
        """The features this model was trained with, for intervals given by their source day and start minute."""
        return feature_frame(irradiance, temperature, start_minute, source_day, sensor, self.interval_minutes)

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        """kWh/kWp per interval; NaN without irradiance; 0 outside daylight; never negative."""
        irr = frame["irradiance_wm2"].to_numpy(dtype=float)
        out = np.full(len(frame), np.nan)
        day = ~np.isnan(irr) & (irr >= self.daylight_irradiance_min_wm2)
        out[~np.isnan(irr) & ~day] = 0.0
        if day.any():
            out[day] = np.clip(self.estimator.predict(frame.loc[day, self.features]), 0.0, None)
        return out


@dataclass
class SolarTrainedModel(TrainedModel):
    """A Session 10b model (format 2): its features come from solar_frame with the stored site and k. A subclass, so
    that a Session 10 model (TrainedModel) is stored exactly as before and keeps its id."""
    site: dict | None = None            # where the measurements were taken (Site), for the sun position
    panel_temp_k: float | None = None   # k of the panel temperature estimate, °C per W/m²
    format: int = SOLAR_FORMAT

    def frame(self, irradiance, temperature, start_minute, source_day, sensor) -> pd.DataFrame:
        return solar_frame(irradiance, temperature, start_minute, source_day, self.interval_minutes,
                           Site.from_dict(self.site), float(self.panel_temp_k))


# --- metrics (the same definitions as the interim baseline, app.energy_data.prepare._metrics) ---------------------

def interval_and_daily_metrics(local_date: Iterable, irradiance: np.ndarray, actual: np.ndarray, expected: np.ndarray,
                               daylight_min: float) -> dict[str, Any]:
    df = pd.DataFrame({"local_date": list(local_date), "irr": irradiance, "y": actual, "p": expected})
    d = df[df["irr"] >= daylight_min]
    err = d["p"] - d["y"]
    ss_res = float((err ** 2).sum())
    ss_tot = float(((d["y"] - d["y"].mean()) ** 2).sum())
    daily = df.groupby("local_date")[["y", "p"]].sum()
    daily = daily[daily["p"] > 0]
    ape = (daily["p"] - daily["y"]).abs() / daily["y"].where(daily["y"] > 0)
    return {
        "days": int(df["local_date"].nunique()),
        "daylight_intervals": int(len(d)),
        "mae_kwh_per_kwp": float(err.abs().mean()) if len(d) else None,
        "rmse_kwh_per_kwp": float(math.sqrt((err ** 2).mean())) if len(d) else None,
        "r2": float(1 - ss_res / ss_tot) if ss_tot > 0 else None,
        "daily_mape_pct": float(ape.dropna().mean() * 100) if ape.notna().any() else None,
        "daily_median_ape_pct": float(ape.dropna().median() * 100) if ape.notna().any() else None,
        # expected / actual - 1 over the period: positive = the estimate is too high (false drops), negative = too
        # low (production looks better than expected)
        "daily_bias_pct": float((daily["p"].sum() / daily["y"].sum() - 1) * 100) if daily["y"].sum() > 0 else None,
    }
