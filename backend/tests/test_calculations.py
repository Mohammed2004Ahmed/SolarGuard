import pytest

from app.core.formatting import fmt_date_short, fmt_one_decimal
from app.services.calculations import (
    ValidationFailed,
    capacity_kwp,
    daily_loss_jod,
    drop_pct,
    period_loss_jod,
    validate_login_input,
    validate_system_settings,
)

LOCS = ["Amman, Jordan", "Irbid, Jordan"]
TARIFFS = ["Subsidized", "Non-Subsidized"]


@pytest.mark.parametrize("panels,expected", [(5, 2.75), (16, 8.8), (20, 11.0), (100, 55.0)])
def test_capacity_formula(panels, expected):
    assert capacity_kwp(panels, 550) == pytest.approx(expected)


def test_drop_pct():
    assert drop_pct(4.0, 3.5) == pytest.approx(12.5)
    assert drop_pct(4.0, 4.4) == 0.0          # surplus -> no negative drop
    assert drop_pct(0.0, 1.0) is None         # expected not positive -> not evaluated


def test_daily_loss_is_clipped_and_uses_tariff():
    assert daily_loss_jod(10.0, 8.0, 0.072) == pytest.approx(0.144)
    assert daily_loss_jod(10.0, 12.0, 0.072) == 0.0
    assert daily_loss_jod(10.0, 8.0, 0.164) == pytest.approx(0.328)


def test_period_loss_surplus_never_offsets():
    # day 1 loses 2 kWh, day 2 has a 5 kWh surplus -> loss is still 2 kWh x tariff
    assert period_loss_jod([(10, 8), (10, 15)], 0.1) == pytest.approx(0.2)


def _settings(**kw):
    payload = {"panel_count": 16, "location": "Amman, Jordan", "tariff_type": "Subsidized", **kw}
    return validate_system_settings(payload, panel_min=5, panel_max=100, locations=LOCS, tariff_types=TARIFFS)


def test_settings_valid():
    s = _settings(panel_count=20)
    assert (s.panel_count, s.location, s.tariff_type) == (20, "Amman, Jordan", "Subsidized")
    assert _settings(panel_count=5).panel_count == 5
    assert _settings(panel_count=100).panel_count == 100


@pytest.mark.parametrize("bad", [3, 4, 101, 150, 16.5, 16.0, "16", True, None])
def test_settings_rejects_bad_panel_count(bad):
    with pytest.raises(ValidationFailed, match="whole number from 5 to 100"):
        _settings(panel_count=bad)


@pytest.mark.parametrize("bad", ["Paris, France", "Amman", "", None, 5])
def test_settings_rejects_location_outside_list(bad):
    with pytest.raises(ValidationFailed, match="Location"):
        _settings(location=bad)


@pytest.mark.parametrize("bad", ["Commercial", "subsidized", None])
def test_settings_rejects_unknown_tariff(bad):
    with pytest.raises(ValidationFailed, match="Tariff"):
        _settings(tariff_type=bad)


@pytest.mark.parametrize(
    "email,password,message",
    [
        ("", "123456", "Email is required."),
        ("   ", "123456", "Email is required."),
        (None, "123456", "Email is required."),
        ("admin@solarguard.com", "", "Password is required."),
        ("not-an-email", "123456", "Please enter a valid email address."),
        ("a@b", "123456", "Please enter a valid email address."),
    ],
)
def test_login_validation_messages(email, password, message):
    with pytest.raises(ValidationFailed) as exc:
        validate_login_input(email, password)
    assert str(exc.value) == message


def test_login_email_normalised():
    assert validate_login_input("  Admin@SolarGuard.COM ", "x") == ("admin@solarguard.com", "x")


def test_formatting():
    from datetime import date

    assert fmt_date_short(date(2026, 11, 16)) == "Nov 16, 2026"
    assert fmt_date_short(date(2026, 12, 4)) == "Dec 4, 2026"
    assert fmt_one_decimal(12.5) == "12.5"
    assert fmt_one_decimal(14.0476) == "14.0"
    assert fmt_one_decimal(92) == "92.0"
