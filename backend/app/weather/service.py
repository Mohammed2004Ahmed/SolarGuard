"""Current weather for the System Status (Session 14).

- Fetched by the BACKEND (the browser never calls the provider; Open-Meteo needs no API key, so no secret exists)
  at startup and every `refresh_minutes` (30) by a background thread, for the location of System Settings when it
  has coordinates in config.yaml, otherwise for `fallback_location` (Amman). A location change triggers a fetch.
- Every successful result is saved in the database (meta table, key weather_current) with its time.
- What the System Status shows, in this order:
    1. current: the saved result of the LAST attempt, not older than `current_max_age_minutes`, same location;
    2. saved: the last saved result (labelled "last updated ..."), when the latest attempt failed or it is older;
    3. historical: the record of the same month, day and hour from the most recent winter of the historical Amman
       dataset (labelled as historical, with its date; never called current);
    4. unavailable.
- Weather is used ONLY for the System Status display. It never changes any energy value.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.parse
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import iso_utc
from app.core.config import AppConfig
from app.db.meta import bump_change_version, get_meta, set_meta
from app.db.models import SystemSettings
from app.weather.history import HistoricalWeather
from app.weather.status import weather_status

log = logging.getLogger(__name__)

META_CURRENT = "weather_current"
META_ATTEMPT = "weather_last_attempt"
CURRENT_FIELDS = ("temperature_2m", "relative_humidity_2m", "precipitation", "cloud_cover", "weather_code",
                  "wind_speed_10m", "shortwave_radiation", "is_day")

Fetcher = Callable[[float, float], dict[str, Any]]


class WeatherUnavailable(Exception):
    pass


def open_meteo_fetcher(cfg_weather: dict[str, Any]) -> Fetcher:
    def fetch(lat: float, lon: float) -> dict[str, Any]:
        query = urllib.parse.urlencode({"latitude": lat, "longitude": lon, "current": ",".join(CURRENT_FIELDS),
                                        "timezone": "GMT"})
        req = urllib.request.Request(f"{cfg_weather['current_url']}?{query}",
                                     headers={"User-Agent": "SolarGuard (graduation project)"})
        try:
            with urllib.request.urlopen(req, timeout=float(cfg_weather["timeout_seconds"])) as resp:  # noqa: S310
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - network, HTTP and JSON errors all mean "unavailable"
            raise WeatherUnavailable(str(exc)) from exc
    return fetch


def _f(v) -> float | None:
    return float(v) if v is not None else None


def parse_current(raw: dict[str, Any], location: str, cfg_weather: dict[str, Any], fetched_at: datetime) -> dict[str, Any]:
    cur = raw.get("current") or {}
    if "time" not in cur:
        raise WeatherUnavailable("The weather service answered without current values.")
    observed = datetime.fromisoformat(cur["time"]).replace(tzinfo=timezone.utc)
    code = cur.get("weather_code")
    record = {
        "location": location,
        "observed_at": iso_utc(observed),
        "fetched_at": iso_utc(fetched_at),
        "temperature_c": _f(cur.get("temperature_2m")),
        "cloud_cover_pct": _f(cur.get("cloud_cover")),
        "precipitation_mm": _f(cur.get("precipitation")),
        "relative_humidity_pct": _f(cur.get("relative_humidity_2m")),
        "wind_speed_kmh": _f(cur.get("wind_speed_10m")),
        "shortwave_radiation_wm2": _f(cur.get("shortwave_radiation")),
        "weather_code": int(code) if code is not None else None,
        "is_day": bool(cur.get("is_day")) if cur.get("is_day") is not None else None,
        "provider": "Open-Meteo",
    }
    record["status"] = weather_status(record["cloud_cover_pct"], record["precipitation_mm"], record["weather_code"],
                                      cfg_weather)
    if record["status"] is None:
        raise WeatherUnavailable("The weather service answered without cloud, rain or weather-code values.")
    return record


def location_of(db: Session, cfg: AppConfig) -> tuple[str, float, float]:
    """The System Settings location if it has coordinates, otherwise the fallback location (Amman)."""
    w = cfg.raw["weather"]
    loc = db.scalar(select(SystemSettings.location).limit(1))
    if loc not in w["coordinates"]:
        loc = w["fallback_location"]
    lat, lon = w["coordinates"][loc]
    return loc, float(lat), float(lon)


class WeatherService:
    def __init__(self, cfg: AppConfig, session_factory, clock: Callable[[], datetime], fetcher: Fetcher | None = None):
        self.cfg = cfg
        self.w = cfg.raw["weather"]
        self.session_factory = session_factory
        self.clock = clock
        self.fetcher = fetcher or open_meteo_fetcher(self.w)
        self.history = HistoricalWeather(cfg.path("weather_history"))
        self._lock = threading.Lock()

    # --- fetching ----------------------------------------------------------------------------------------------
    def refresh(self) -> bool:
        """One attempt. Saves the result (and bumps change_version so open screens refresh). Never raises."""
        with self._lock, self.session_factory() as db:
            now = self.clock()
            loc, lat, lon = location_of(db, self.cfg)
            try:
                record = parse_current(self.fetcher(lat, lon), loc, self.w, now)
            except Exception as exc:  # noqa: BLE001
                set_meta(db, META_ATTEMPT, json.dumps({"at": iso_utc(now), "ok": False, "location": loc,
                                                       "error": str(exc)[:200]}))
                bump_change_version(db)  # open screens switch from "current" to "last saved"
                db.commit()
                log.warning("Current weather not available (%s): %s", loc, exc)
                return False
            set_meta(db, META_CURRENT, json.dumps(record))
            set_meta(db, META_ATTEMPT, json.dumps({"at": iso_utc(now), "ok": True, "location": loc}))
            bump_change_version(db)
            db.commit()
            return True

    # --- what the System Status shows ---------------------------------------------------------------------------
    def status(self, db: Session, now_utc: datetime) -> dict[str, Any]:
        loc, _, _ = location_of(db, self.cfg)
        saved = json.loads(get_meta(db, META_CURRENT) or "null")
        attempt = json.loads(get_meta(db, META_ATTEMPT) or "null")
        if saved is not None and saved.get("location") == loc:
            fetched = datetime.fromisoformat(saved["fetched_at"].replace("Z", "+00:00"))
            fresh = now_utc - fetched <= timedelta(minutes=float(self.w["current_max_age_minutes"]))
            last_ok = attempt is None or bool(attempt.get("ok"))  # every attempt is recorded: the latest decides
            return {**self._shown(saved), "kind": "current" if (fresh and last_ok) else "saved"}
        record = self.history.matching(now_utc.astimezone(self.cfg.timezone))
        if record is not None:
            status = weather_status(record.cloud_cover_pct, record.precipitation_mm, record.weather_code, self.w)
            return {
                "kind": "historical", "status": status, "location": self.w["history"]["location"],
                "observed_at": iso_utc(record.time_local.astimezone(timezone.utc)),
                "historical_date": record.time_local.date().isoformat(),
                "temperature_c": record.temperature_c, "cloud_cover_pct": record.cloud_cover_pct,
                "precipitation_mm": record.precipitation_mm, "relative_humidity_pct": record.relative_humidity_pct,
                "wind_speed_kmh": record.wind_speed_kmh, "is_day": (record.shortwave_radiation_wm2 or 0) > 0,
                "provider": "Open-Meteo (ERA5 reanalysis)",
            }
        return {"kind": "unavailable", "status": None, "location": loc}

    @staticmethod
    def _shown(saved: dict[str, Any]) -> dict[str, Any]:
        keys = ("status", "location", "observed_at", "fetched_at", "temperature_c", "cloud_cover_pct",
                "precipitation_mm", "relative_humidity_pct", "wind_speed_kmh", "is_day", "provider")
        return {k: saved.get(k) for k in keys}


class WeatherRefresher:
    """Background thread: one attempt at startup, then every refresh_minutes; `wake()` asks for an early attempt
    (location changed). Stopped with the application."""

    def __init__(self, service: WeatherService, minutes: float):
        self.service = service
        self.interval = max(1.0, float(minutes) * 60.0)
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._run, name="weather-refresh", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def wake(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.service.refresh()
            except Exception:  # noqa: BLE001 - the thread must keep running
                log.exception("Weather refresh failed")
            self._wake.wait(self.interval)
            self._wake.clear()
