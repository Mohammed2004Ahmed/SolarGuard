"""Financial loss (spec §5.6, A4). Pure functions, no database access."""

from __future__ import annotations

from typing import Iterable


def daily_loss_jod(expected_kwh: float, actual_kwh: float, tariff_jod_per_kwh: float) -> float:
    """max(0, expected - actual) x tariff (spec §5.6, A4). A surplus never produces a negative loss."""
    return max(0.0, expected_kwh - actual_kwh) * tariff_jod_per_kwh


def financial_loss(daily_pairs_kwh: Iterable[tuple[float, float]], tariff_jod_per_kwh: float) -> float:
    """A period's loss: the sum of its clipped daily losses; a surplus day never offsets another day (A4)."""
    return sum(daily_loss_jod(e, a, tariff_jod_per_kwh) for e, a in daily_pairs_kwh)
