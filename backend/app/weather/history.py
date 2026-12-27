"""Historical weather for Amman, November-February (Session 14).

    cd backend
    .venv\\Scripts\\python -m app.weather.history          (downloads once; --force downloads again)

Source: the Open-Meteo Historical Weather API (archive-api.open-meteo.com), which serves the ERA5 reanalysis of the
European Centre for Medium-Range Weather Forecasts (ECMWF, Copernicus Climate Change Service), hourly, for the grid
cell nearest to the configured Amman coordinates. A reanalysis is a model reconstruction constrained by observations,
not a weather-station record; docs/DATA_REPORT.md section 8 says what that means.

Files (paths in config/config.yaml):
- paths.weather_raw: one JSON file per winter, exactly as downloaded (UTC times, the API's units). Never edited.
- paths.weather_history: the cleaned hourly CSV: local time Asia/Amman next to UTC, the ORIGINAL units (no
  conversion), empty cells where the source has no value (never filled), only the configured months.
- paths.weather_history_report: counts, missing values and monthly summaries (models/weather_history_report.json).

Use in the application: when no current weather is available (and none was saved), the System Status shows the record
of the same month, day and hour of the most recent winter, clearly labelled as historical (app.weather.service).
Historical weather never changes any energy value.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

# Open-Meteo hourly variable -> (CSV column, unit as delivered; kept unchanged)
VARIABLES: dict[str, tuple[str, str]] = {
    "temperature_2m": ("temperature_c", "°C"),
    "cloud_cover": ("cloud_cover_pct", "%"),
    "precipitation": ("precipitation_mm", "mm (sum of the preceding hour)"),
    "relative_humidity_2m": ("relative_humidity_pct", "%"),
    "wind_speed_10m": ("wind_speed_kmh", "km/h"),
    "shortwave_radiation": ("shortwave_radiation_wm2", "W/m² (mean of the preceding hour)"),
    "weather_code": ("weather_code", "WMO code"),
}
CSV_COLUMNS = ["time_utc", "time_local", "date_local", "month", "hour_local",
               *[c for c, _ in VARIABLES.values()], "missing"]


def winter_range(first_year: int) -> tuple[date, date]:
    """November `first_year` .. the last day of February of the next year."""
    end = date(first_year + 1, 3, 1).toordinal() - 1
    return date(first_year, 11, 1), date.fromordinal(end)


def download_range(first_year: int) -> tuple[date, date]:
    """The UTC dates to request for one winter: the archive is asked in UTC days, and Amman is 2 or 3 hours ahead,
    so the request starts one day early (31 October) to include 1 November from 00:00 local time; the local-month
    filter in `clean_rows` drops the October hours. The end needs nothing extra: 23:00 UTC on the last day of
    February is already 1 or 2 March in Amman."""
    start, end = winter_range(first_year)
    return start - timedelta(days=1), end


def raw_name(location: str, first_year: int) -> str:
    town = location.split(",")[0].strip().lower()
    return f"open_meteo_era5_{town}_{first_year}-11_{first_year + 1}-02.json"


def download(url: str, lat: float, lon: float, start: date, end: date, timeout: float) -> dict[str, Any]:
    query = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "start_date": start.isoformat(), "end_date": end.isoformat(),
        "hourly": ",".join(VARIABLES), "timezone": "GMT",
    })
    req = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": "SolarGuard (graduation project)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (fixed https URL from the config)
        return json.loads(resp.read().decode("utf-8"))


def clean_rows(raw: dict[str, Any], tz: ZoneInfo, months: set[int]) -> list[dict[str, Any]]:
    """Hourly rows in local time; values unchanged; a missing value stays empty and is listed in `missing`."""
    hourly = raw["hourly"]
    out = []
    for i, t in enumerate(hourly["time"]):
        utc = datetime.fromisoformat(t).replace(tzinfo=timezone.utc)
        local = utc.astimezone(tz)
        if local.month not in months:
            continue  # the first hours of 1 November local time can fall on 31 October UTC, and vice versa
        row: dict[str, Any] = {"time_utc": utc.strftime("%Y-%m-%dT%H:%MZ"), "time_local": local.isoformat(timespec="minutes"),
                               "date_local": local.date().isoformat(), "month": local.month, "hour_local": local.hour}
        missing = []
        for var, (col, _) in VARIABLES.items():
            v = hourly.get(var, [None] * len(hourly["time"]))[i]
            row[col] = "" if v is None else v
            if v is None:
                missing.append(col)
        row["missing"] = "|".join(missing)
        out.append(row)
    return out


@dataclass(frozen=True)
class HistoricalRecord:
    time_local: datetime
    temperature_c: float | None
    cloud_cover_pct: float | None
    precipitation_mm: float | None
    relative_humidity_pct: float | None
    wind_speed_kmh: float | None
    shortwave_radiation_wm2: float | None
    weather_code: int | None


def _num(v: str) -> float | None:
    return float(v) if v not in ("", None) else None


class HistoricalWeather:
    """The cleaned CSV, indexed by (month, day, local hour). Loaded once; reloaded when the file changes."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._mtime: float | None = None
        self._index: dict[tuple[int, int, int], list[HistoricalRecord]] = {}

    def _load(self) -> None:
        if not self.path.exists():
            self._index, self._mtime = {}, None
            return
        mtime = self.path.stat().st_mtime
        if mtime == self._mtime:
            return
        index: dict[tuple[int, int, int], list[HistoricalRecord]] = {}
        with self.path.open("r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                t = datetime.fromisoformat(r["time_local"])
                code = _num(r["weather_code"])
                rec = HistoricalRecord(t, _num(r["temperature_c"]), _num(r["cloud_cover_pct"]),
                                       _num(r["precipitation_mm"]), _num(r["relative_humidity_pct"]),
                                       _num(r["wind_speed_kmh"]), _num(r["shortwave_radiation_wm2"]),
                                       int(code) if code is not None else None)
                index.setdefault((t.month, t.day, t.hour), []).append(rec)
        for recs in index.values():
            recs.sort(key=lambda x: x.time_local, reverse=True)
        self._index, self._mtime = index, mtime

    @property
    def available(self) -> bool:
        self._load()
        return bool(self._index)

    def matching(self, local: datetime) -> HistoricalRecord | None:
        """The record of the same month, day and hour from the most recent year (29 February -> 28 February)."""
        self._load()
        day = 28 if (local.month, local.day) == (2, 29) else local.day
        recs = self._index.get((local.month, day, local.hour))
        return recs[0] if recs else None


def summarise(rows: list[dict[str, Any]], cfg_weather: dict[str, Any]) -> dict[str, Any]:
    from app.weather.status import weather_status

    by_month: dict[int, list[dict[str, Any]]] = {}
    for r in rows:
        by_month.setdefault(int(r["month"]), []).append(r)

    def mean(vals):
        vals = [float(v) for v in vals if v != ""]
        return round(sum(vals) / len(vals), 2) if vals else None

    months = {}
    for m, rs in sorted(by_month.items()):
        statuses: dict[str, int] = {}
        for r in rs:
            s = weather_status(_num(r["cloud_cover_pct"]), _num(r["precipitation_mm"]), _num(r["weather_code"]), cfg_weather)
            statuses[str(s)] = statuses.get(str(s), 0) + 1
        days = {r["date_local"] for r in rs}
        rain_days = {r["date_local"] for r in rs if (_num(r["precipitation_mm"]) or 0) >= float(cfg_weather["rain_min_precipitation_mm"])}
        months[str(m)] = {
            "hours": len(rs), "days": len(days),
            "mean_temperature_c": mean(r["temperature_c"] for r in rs),
            "mean_cloud_cover_pct": mean(r["cloud_cover_pct"] for r in rs),
            "mean_relative_humidity_pct": mean(r["relative_humidity_pct"] for r in rs),
            "mean_wind_speed_kmh": mean(r["wind_speed_kmh"] for r in rs),
            "mean_daily_precipitation_mm": round(sum(_num(r["precipitation_mm"]) or 0 for r in rs) / len(days), 2),
            "share_of_days_with_precipitation": round(len(rain_days) / len(days), 3),
            "mean_daily_shortwave_kwh_m2": round(sum(_num(r["shortwave_radiation_wm2"]) or 0 for r in rs) / 1000 / len(days), 2),
            "hours_by_status": statuses,
        }
    missing = {c: sum(c in r["missing"].split("|") for r in rows) for c, _ in VARIABLES.values()}
    return {"rows": len(rows), "missing_values": missing, "months": months}


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from app.core.config import load_config

    ap = argparse.ArgumentParser(description="Download and clean historical weather for Amman (Session 14).")
    ap.add_argument("--force", action="store_true", help="download again even if the raw files exist")
    args = ap.parse_args(argv)
    cfg = load_config()
    w = cfg.raw["weather"]
    h = w["history"]
    lat, lon = w["coordinates"][h["location"]]
    raw_dir = cfg.path("weather_raw")
    raw_dir.mkdir(parents=True, exist_ok=True)
    months = {int(m) for m in h["months"]}
    rows: list[dict[str, Any]] = []
    files = []
    for year in range(int(h["first_winter"]), int(h["last_winter"]) + 1):
        start, end = download_range(year)
        path = raw_dir / raw_name(h["location"], year)
        if args.force or not path.exists():
            print(f"downloading {start} .. {end} ...")
            data = download(w["archive_url"], lat, lon, start, end, float(w["timeout_seconds"]) * 6)
            path.write_text(json.dumps(data), encoding="utf-8")
        raw = json.loads(path.read_text(encoding="utf-8"))
        rows += clean_rows(raw, cfg.timezone, months)
        files.append({"file": path.name, "start": start.isoformat(), "end": end.isoformat(),
                      "grid_latitude": raw.get("latitude"), "grid_longitude": raw.get("longitude"),
                      "elevation_m": raw.get("elevation"), "units": raw.get("hourly_units")})
    rows.sort(key=lambda r: r["time_utc"])
    out = cfg.path("weather_history")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    report = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "session": 14,
        "source": "Open-Meteo Historical Weather API (archive-api.open-meteo.com), ERA5 reanalysis (ECMWF / Copernicus)",
        "location": h["location"], "requested_latitude": lat, "requested_longitude": lon,
        "period": {"winters": f"November {h['first_winter']} - February {int(h['last_winter']) + 1}",
                   "months": sorted(months), "first_hour_local": rows[0]["time_local"] if rows else None,
                   "last_hour_local": rows[-1]["time_local"] if rows else None},
        "time_zone": f"{cfg.raw['timezone']} (local); the raw files are in UTC",
        "units": {col: unit for col, unit in VARIABLES.values()},
        "conversions": "none: every value keeps the provider's unit",
        "raw_files": files,
        "cleaned_file": (out.relative_to(cfg.path("weather_raw").parents[2]).as_posix()
                         if out.is_relative_to(cfg.path("weather_raw").parents[2]) else out.as_posix()),
        **summarise(rows, w),
    }
    rep = cfg.path("weather_history_report")
    rep.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} hourly rows -> {out}")
    print(f"missing values: {report['missing_values']}")
    print(f"report -> {rep}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
