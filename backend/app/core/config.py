"""Loads config/config.yaml (spec §4.3). All tunable numbers come from here, never from code."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

# backend/app/core/config.py -> project root is three levels above "app".
PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"

DATA_SOURCES = ("demo", "real")
IMAGE_CLASSIFIERS = ("filename", "model")


class ConfigError(RuntimeError):
    """Raised at startup when config.yaml is missing a key or has an invalid value."""


@dataclass(frozen=True)
class AppConfig:
    raw: dict[str, Any]
    project_root: Path

    # --- switches -------------------------------------------------------
    @property
    def data_source(self) -> str:
        return self.raw["data_source"]

    @property
    def image_classifier(self) -> str:
        return self.raw["image_classifier"]

    # --- time -----------------------------------------------------------
    @property
    def timezone(self) -> ZoneInfo:
        return ZoneInfo(self.raw["timezone"])

    # --- system ---------------------------------------------------------
    @property
    def panel_watts(self) -> float:
        return float(self.raw["panel_watts"])

    @property
    def panel_count_min(self) -> int:
        return int(self.raw["panel_count"]["min"])

    @property
    def panel_count_max(self) -> int:
        return int(self.raw["panel_count"]["max"])

    @property
    def panel_count_default(self) -> int:
        return int(self.raw["panel_count"]["default"])

    @property
    def locations(self) -> list[str]:
        return list(self.raw["locations"])

    @property
    def default_location(self) -> str:
        return self.raw["default_location"]

    @property
    def tariffs(self) -> dict[str, float]:
        return {k: float(v) for k, v in self.raw["tariffs_jod_per_kwh"].items()}

    @property
    def default_tariff_type(self) -> str:
        return self.raw["default_tariff_type"]

    @property
    def drop_thresholds_pct(self) -> dict[str, float]:
        return {k: float(v) for k, v in self.raw["drop_thresholds_pct"].items()}

    @property
    def alert_backfill_days(self) -> int:
        return int(self.raw["replay"]["alert_backfill_days"])

    @property
    def diagnosis(self) -> dict[str, Any]:
        """Decision Engine evidence settings (Session 9)."""
        return dict(self.raw["diagnosis"])

    @property
    def session_hours(self) -> float:
        return float(self.raw["session_hours"])

    @property
    def report_snapshot_hours(self) -> float:
        """Lifetime of a stored report snapshot (spec §6: deleted after 24 hours)."""
        return float(self.raw.get("report_snapshot_hours", 24))

    @property
    def upload_max_mb(self) -> float:
        return float(self.raw["upload_max_mb"])

    @property
    def avatar_max_mb(self) -> float:
        return float(self.raw["avatar_max_mb"])

    @property
    def demo_history_days(self) -> int:
        return int(self.raw["demo"]["history_days"])

    # --- paths ----------------------------------------------------------
    def path(self, key: str) -> Path:
        p = Path(self.raw["paths"][key])
        return p if p.is_absolute() else self.project_root / p


REQUIRED_KEYS = (
    "data_source", "image_classifier", "timezone", "panel_watts", "panel_count",
    "default_location", "locations", "default_tariff_type", "tariffs_jod_per_kwh",
    "drop_thresholds_pct", "min_expected_kwh_per_kwp_for_evaluation", "replay",
    "session_hours", "poll_seconds", "min_password_length", "upload_max_mb",
    "avatar_max_mb", "daylight_irradiance_min_wm2", "energy_data", "image_set", "demo", "paths", "diagnosis",
)


def validate_config(raw: dict[str, Any]) -> None:
    missing = [k for k in REQUIRED_KEYS if k not in raw]
    if missing:
        raise ConfigError(f"config.yaml is missing keys: {', '.join(missing)}")
    if raw["data_source"] not in DATA_SOURCES:
        raise ConfigError(f"config.yaml: data_source must be one of {DATA_SOURCES}, got {raw['data_source']!r}")
    if raw["image_classifier"] not in IMAGE_CLASSIFIERS:
        raise ConfigError(
            f"config.yaml: image_classifier must be one of {IMAGE_CLASSIFIERS}, got {raw['image_classifier']!r}"
        )
    if raw["default_location"] not in raw["locations"]:
        raise ConfigError("config.yaml: default_location must be one of locations")
    if raw["default_tariff_type"] not in raw["tariffs_jod_per_kwh"]:
        raise ConfigError("config.yaml: default_tariff_type must be a key of tariffs_jod_per_kwh")
    pc = raw["panel_count"]
    if not (pc["min"] <= pc["default"] <= pc["max"]):
        raise ConfigError("config.yaml: panel_count.default must lie between min and max")
    try:
        ZoneInfo(raw["timezone"])
    except Exception as exc:  # noqa: BLE001
        raise ConfigError(f"config.yaml: unknown timezone {raw['timezone']!r}") from exc


def load_config(path: str | os.PathLike | None = None, overrides: dict[str, Any] | None = None) -> AppConfig:
    """Load config.yaml. `SOLARGUARD_CONFIG` overrides the default path. `overrides` (tests) are shallow-merged."""
    cfg_path = Path(path or os.environ.get("SOLARGUARD_CONFIG") or DEFAULT_CONFIG_PATH)
    if not cfg_path.exists():
        raise ConfigError(f"Configuration file not found: {cfg_path}")
    with cfg_path.open("r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    if overrides:
        raw = {**raw, **overrides}
    validate_config(raw)
    return AppConfig(raw=raw, project_root=PROJECT_ROOT)
