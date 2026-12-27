"""Small pure business functions with unit tests (spec §1 rule 6)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

from app.core import texts
from app.engine.loss import daily_loss_jod, financial_loss  # noqa: F401 - daily_loss_jod is re-exported

# A pragmatic email shape check: something@something.tld, no spaces.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ValidationFailed(ValueError):
    """Carries a user-facing message."""


# --- capacity / energy / loss -------------------------------------------------

def capacity_kwp(panel_count: int, panel_watts: float) -> float:
    """capacity_kwp = panel_count x panel_watts / 1000 (spec §5.1)."""
    return round(panel_count * panel_watts / 1000.0, 4)


def drop_pct(expected: float, actual: float) -> float | None:
    """max(0, (expected - actual) / expected x 100); None when expected is not positive (spec §5.4)."""
    if expected is None or actual is None or expected <= 0:
        return None
    return max(0.0, (expected - actual) / expected * 100.0)


def period_loss_jod(daily_pairs_kwh: Iterable[tuple[float, float]], tariff_jod_per_kwh: float) -> float:
    """Sum of per-day clipped losses; a surplus day never offsets another day (A4). The Decision Engine's
    financial_loss (Session 9); kept under this name for the existing callers."""
    return financial_loss(daily_pairs_kwh, tariff_jod_per_kwh)


# --- validation ----------------------------------------------------------------

def is_valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.match(value))


def validate_login_input(email: Any, password: Any) -> tuple[str, str]:
    """Return (normalised email, password) or raise ValidationFailed with the spec message (§9.1)."""
    email_s = email.strip() if isinstance(email, str) else ""
    password_s = password if isinstance(password, str) else ""
    if not email_s:
        raise ValidationFailed(texts.MSG_EMAIL_REQUIRED)
    if not password_s:
        raise ValidationFailed(texts.MSG_PASSWORD_REQUIRED)
    if not is_valid_email(email_s):
        raise ValidationFailed(texts.MSG_EMAIL_INVALID)
    return email_s.lower(), password_s


@dataclass(frozen=True)
class SystemSettingsInput:
    panel_count: int
    location: str
    tariff_type: str


def validate_system_settings(
    payload: Any,
    *,
    panel_min: int,
    panel_max: int,
    locations: list[str],
    tariff_types: list[str],
) -> SystemSettingsInput:
    """Server-side validation of PUT /settings/system (spec §7). Strict: 16.5, "16" and true are rejected."""
    if not isinstance(payload, dict):
        raise ValidationFailed("Invalid request body.")
    panel = payload.get("panel_count")
    # bool is a subclass of int in Python, so exclude it explicitly.
    if isinstance(panel, bool) or not isinstance(panel, int) or not (panel_min <= panel <= panel_max):
        raise ValidationFailed(f"Number of solar panels must be a whole number from {panel_min} to {panel_max}.")
    location = payload.get("location")
    if not isinstance(location, str) or location not in locations:
        raise ValidationFailed("Location must be one of the listed locations in Jordan.")
    tariff = payload.get("tariff_type")
    if not isinstance(tariff, str) or tariff not in tariff_types:
        raise ValidationFailed(f"Tariff type must be one of: {', '.join(tariff_types)}.")
    return SystemSettingsInput(panel_count=panel, location=location, tariff_type=tariff)
