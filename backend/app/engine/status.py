"""Drop bands and statuses (spec §5.4, §5.6). Pure functions, no database access.

Session 7 needs them so the real data source can show the same statuses as the demo one; Session 9 builds the
rest of the Decision Engine (energy alerts, causes, recommendations) on top of them.
"""

from __future__ import annotations

from typing import Iterable

BANDS = ("Low", "Medium", "High")
STATUS_ORDER = ("Normal", "Warning", "Critical")
_BAND_STATUS = {None: "Normal", "Low": "Normal", "Medium": "Warning", "High": "Critical"}
_CLASS_STATUS = {
    "Clean": "Normal",
    "Dusty": "Warning",
    "Bird Droppings": "Warning",
    "Physical Damage": "Critical",
    "Electrical Fault": "Critical",
}


class ThresholdError(ValueError):
    """effective_low is not below medium (spec §5.4: fail startup with a clear message)."""


def effective_low(config_low: float, daily_mape: float | None) -> float:
    """effective_low = max(config low, daily error of the expected-energy estimator) (spec §5.4)."""
    return max(config_low, daily_mape) if daily_mape is not None else config_low


def check_thresholds(low: float, medium: float, high: float) -> None:
    if not (low < medium < high):
        raise ThresholdError(
            f"Drop thresholds are not increasing: effective low {low:.1f}%, medium {medium:.1f}%, high {high:.1f}%. "
            "The expected-energy error is too large for the configured bands.")


def band_for_drop(drop: float | None, low: float, medium: float, high: float) -> str | None:
    """below low = no band; low..medium = Low; medium..high = Medium; high or more = High."""
    if drop is None or drop < low:
        return None
    if drop < medium:
        return "Low"
    if drop < high:
        return "Medium"
    return "High"


def status_for_band(band: str | None) -> str:
    return _BAND_STATUS[band]


def worst_status(statuses: Iterable[str]) -> str:
    return max(statuses, key=STATUS_ORDER.index, default="Normal")


def energy_status(bands: Iterable[str | None]) -> str:
    """Energy status of a window of closed days: the highest band (none or Low = Normal)."""
    return worst_status(status_for_band(b) for b in bands)


def image_status(classes: Iterable[str]) -> str:
    """The worst inspection result in the window; no inspections = Normal."""
    return worst_status(_CLASS_STATUS[c] for c in classes)


def overall_status(energy: str, image: str) -> str:
    return worst_status((energy, image))
