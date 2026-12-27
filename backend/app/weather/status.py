"""The three weather statuses of the System Status (Session 14). Pure functions.

- Rainy: precipitation of at least `rain_min_precipitation_mm`, or a WMO weather code for drizzle, rain, freezing
  rain, snow, showers or thunderstorm (only three statuses exist, so snow counts as Rainy).
- Cloudy: cloud cover of at least `cloudy_min_cloud_cover_pct` (5/8 of the sky: mostly cloudy or overcast), or fog.
- Normal / Clear: everything else, including partly cloudy skies.
"""

from __future__ import annotations

from typing import Any

CLEAR = "Normal / Clear"
CLOUDY = "Cloudy"
RAINY = "Rainy"
WEATHER_STATUSES = (CLEAR, CLOUDY, RAINY)

# WMO weather interpretation codes (as used by Open-Meteo)
PRECIPITATION_CODES = frozenset({51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99})
FOG_CODES = frozenset({45, 48})
OVERCAST_CODE = 3


def weather_status(cloud_cover_pct: float | None, precipitation_mm: float | None, weather_code: int | None,
                   cfg_weather: dict[str, Any]) -> str | None:
    """None when nothing is known (all three values missing)."""
    if cloud_cover_pct is None and precipitation_mm is None and weather_code is None:
        return None
    code = int(weather_code) if weather_code is not None else None
    if (precipitation_mm is not None and precipitation_mm >= float(cfg_weather["rain_min_precipitation_mm"])) \
            or code in PRECIPITATION_CODES:
        return RAINY
    if (cloud_cover_pct is not None and cloud_cover_pct >= float(cfg_weather["cloudy_min_cloud_cover_pct"])) \
            or code in FOG_CODES or code == OVERCAST_CODE:
        return CLOUDY
    return CLEAR
