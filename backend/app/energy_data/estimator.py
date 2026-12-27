"""Expected energy of one interval (spec §5.3 runtime meaning).

Session 7 provides the interim `IrradianceBaselineEstimator` (models/energy_baseline.json, written by
`python -m app.energy_data.prepare`). Session 10 adds the trained prediction model `TrainedModelEstimator`
(models/energy_model.joblib, written by ml/energy/train_energy_model.py) behind the same interface, so the replay,
the screens and the drop logic do not change. `expected_energy.method` in config.yaml selects one (make_estimator).
"""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from datetime import date
from pathlib import Path
from typing import Sequence

from app.core import texts


class EstimatorNotAvailable(RuntimeError):
    """The estimator file is missing or invalid. The message is shown to the user."""


class ExpectedEnergyEstimator(ABC):
    method: str
    daily_mape: float | None  # daily error on the test days, in percent (spec §5.4 effective_low)
    id: str                   # identifies the estimator and its parameters (stored with the recalculated values)

    def expected_for_day(self, intervals: Sequence, source_day: date, interval_hours: float) -> list[float | None]:
        """Expected energy of every interval of one source day (objects with start_minute, irradiance_wm2,
        irradiance_source, temperature_c). Default: one interval at a time."""
        return [self.expected_kwh_per_kwp(iv.irradiance_wm2, iv.irradiance_source, iv.temperature_c, interval_hours)
                for iv in intervals]

    @abstractmethod
    def expected_kwh_per_kwp(
        self, irradiance_wm2: float | None, irradiance_source: str, temperature_c: float | None,
        interval_hours: float,
    ) -> float | None:
        """Expected energy of the interval; None when it cannot be estimated (never a guess)."""


class IrradianceBaselineEstimator(ExpectedEnergyEstimator):
    method = "irradiance_baseline"

    def __init__(self, factors: dict[str, float], daylight_min_wm2: float, daily_mape: float | None):
        if not factors or any(not (0 < f < 2) for f in factors.values()):
            raise EstimatorNotAvailable("The expected-energy baseline has invalid performance factors.")
        self.factors = dict(factors)
        self.daylight_min_wm2 = daylight_min_wm2
        self.daily_mape = daily_mape
        self.id = "irradiance_baseline:" + hashlib.sha256(
            json.dumps([sorted(self.factors.items()), daylight_min_wm2], sort_keys=True).encode()).hexdigest()[:12]

    @classmethod
    def from_file(cls, path: Path) -> "IrradianceBaselineEstimator":
        if not path.exists():
            raise EstimatorNotAvailable(texts.MSG_REAL_DATA_NOT_AVAILABLE)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return cls(
                {str(k): float(v) for k, v in raw["performance_factors"].items()},
                float(raw["daylight_irradiance_min_wm2"]),
                float(raw["daily_mape"]) if raw.get("daily_mape") is not None else None,
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise EstimatorNotAvailable(f"The expected-energy baseline file is invalid: {exc}") from exc

    def expected_kwh_per_kwp(self, irradiance_wm2, irradiance_source, temperature_c, interval_hours):
        if irradiance_wm2 is None:
            return None
        factor = self.factors.get(irradiance_source)
        if factor is None:
            return None
        if irradiance_wm2 < self.daylight_min_wm2:
            return 0.0  # outside daylight the expected value is 0 (spec §5.3)
        return irradiance_wm2 / 1000.0 * factor * interval_hours


class TrainedModelEstimator(ExpectedEnergyEstimator):
    """The trained prediction model (spec §5.3, Session 10/10b). Features: app.energy_data.model (the model file
    records its own feature format)."""
    method = "trained_model"

    def __init__(self, model, model_id: str):
        from app.energy_data.model import TrainedModel

        if not isinstance(model, TrainedModel) or not model.features:
            raise EstimatorNotAvailable("The energy model file is not a SolarGuard expected-energy model.")
        self.model = model
        self.daily_mape = model.daily_mape
        self.daylight_min_wm2 = model.daylight_irradiance_min_wm2
        self.id = model_id

    @classmethod
    def from_file(cls, path: Path) -> "TrainedModelEstimator":
        if not path.exists():
            raise EstimatorNotAvailable(texts.MSG_ENERGY_MODEL_NOT_AVAILABLE)
        try:
            import joblib

            data = path.read_bytes()
            model = joblib.load(path)  # our own file, written by ml/energy/train_energy_model.py
        except Exception as exc:  # noqa: BLE001
            raise EstimatorNotAvailable(f"The energy model file is invalid: {exc}") from exc
        return cls(model, "trained_model:" + hashlib.sha256(data).hexdigest()[:12])

    def expected_for_day(self, intervals, source_day, interval_hours):
        if not intervals:
            return []
        frame = self.model.frame([iv.irradiance_wm2 for iv in intervals], [iv.temperature_c for iv in intervals],
                                 [iv.start_minute for iv in intervals], [source_day] * len(intervals),
                                 [iv.irradiance_source for iv in intervals])
        return [None if v != v else float(v) for v in self.model.predict(frame)]  # NaN -> None (no irradiance)

    def expected_kwh_per_kwp(self, irradiance_wm2, irradiance_source, temperature_c, interval_hours):
        raise NotImplementedError("The trained model needs the interval's time and source day: use expected_for_day.")


def make_estimator(cfg) -> ExpectedEnergyEstimator:
    """expected_energy.method: model -> the trained model; baseline -> the interim irradiance baseline."""
    method = cfg.raw.get("expected_energy", {}).get("method", "baseline")
    if method == "model":
        return TrainedModelEstimator.from_file(cfg.path("energy_model"))
    if method == "baseline":
        return IrradianceBaselineEstimator.from_file(cfg.path("energy_baseline"))
    raise EstimatorNotAvailable(f"config.yaml: expected_energy.method must be model or baseline, got {method!r}")
