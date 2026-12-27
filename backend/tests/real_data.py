"""Synthetic prepared energy files for real-mode tests (Session 7). TEST FIXTURES ONLY: they are written to
pytest's temporary folder and never replace the real prepared data.

Every source day is a simple, fully known profile: irradiance 1000 W/m² from 06:00 to 18:00 (144 intervals),
0 otherwise; with the performance factor 0.5 the expected energy of one daylight interval is
1000/1000 x 0.5 x 5/60 = 1/24 kWh/kWp, so a full day expects 6.0 kWh/kWp.
"""

from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from pathlib import Path

from app.energy_data.prepare import PREPARED_COLUMNS

FACTOR = 0.5
INTERVAL_H = 5 / 60
EXPECTED_INTERVAL = 1.0 * FACTOR * INTERVAL_H   # 1/24 kWh/kWp
EXPECTED_DAY = 144 * EXPECTED_INTERVAL           # 6.0 kWh/kWp


def write_prepared(folder: Path, days: dict[date, dict], daily_mape: float | None = 7.5) -> tuple[Path, Path]:
    """days: {source date: {"ratio": actual/expected, "valid": bool, "no_irradiance": set of HH:MM,
    "no_power": set of HH:MM, "zero_power": set of HH:MM (production 0 in daylight = a stop), "temp": °C,
    "source": "ghi" or "pyranometer"}}. Returns (prepared csv, baseline json)."""
    folder.mkdir(parents=True, exist_ok=True)
    csv_path = folder / "energy_prepared.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(PREPARED_COLUMNS)
        for d, spec in sorted(days.items()):
            ratio = spec.get("ratio", 1.0)
            for i in range(288):
                hhmm = f"{i * 5 // 60:02d}:{i * 5 % 60:02d}"
                daylight = 72 <= i < 216  # 06:00 .. 17:55
                irr = 1000.0 if daylight else 0.0
                actual = EXPECTED_INTERVAL * ratio if daylight else 0.0
                if hhmm in spec.get("zero_power", set()):
                    actual = 0.0
                quality = []
                if hhmm in spec.get("no_irradiance", set()):
                    irr_s, src = "", ""
                    quality.append("irradiance_missing")
                else:
                    irr_s, src = repr(irr), spec.get("source", "ghi")
                if hhmm in spec.get("no_power", set()):
                    act_s = ""
                    quality.append("power_missing")
                else:
                    act_s = repr(actual)
                w.writerow([f"{d.isoformat()} {hhmm}:00", d.isoformat(), "", act_s, irr_s, src, repr(spec.get("temp", 25.0)),
                            1 if spec.get("valid", True) else 0, "|".join(quality) or "ok"])
    baseline = folder / "energy_baseline.json"
    baseline.write_text(json.dumps({
        "method": "irradiance_baseline",
        "performance_factors": {"ghi": FACTOR, "pyranometer": FACTOR},
        "daylight_irradiance_min_wm2": 10.0,
        "daily_mape": daily_mape,
    }), encoding="utf-8")
    return csv_path, baseline


def june_days(first: int = 1, last: int = 10, **special: dict) -> dict[date, dict]:
    """Source days 2025-06-first..last (the 6-month shift maps December dates onto June)."""
    out = {}
    d = date(2025, 6, first)
    while d <= date(2025, 6, last):
        out[d] = dict(special.get(d.isoformat(), {}))
        d += timedelta(days=1)
    return out


def hhmm_range(start: str, count: int) -> set[str]:
    h, m = map(int, start.split(":"))
    t = h * 60 + m
    return {f"{(t + 5 * k) // 60:02d}:{(t + 5 * k) % 60:02d}" for k in range(count)}
