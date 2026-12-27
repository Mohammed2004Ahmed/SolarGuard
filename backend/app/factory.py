"""Application factory. The ASGI entry point is app.main:app."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import alerts, auth, data, energy, inspections, reports, settings
from app.core.clock import Clock, system_clock
from app.core.config import AppConfig, load_config
from app.core.security import load_or_create_secret
from app.db.base import make_engine, make_session_factory
from app.db.init_db import create_tables, initialise
from app.db.migrations import backup_before_schema_change, run_migrations
from app.demo.dataset import DemoDataset, load_demo_dataset
from app.services.classifier import ClassifierNotAvailable, make_image_classifier
from app.services.data_source import make_data_source

log = logging.getLogger("solarguard")


def create_app(
    config: AppConfig | None = None,
    db_path: Path | None = None,
    clock: Clock | None = None,
    weather_fetcher=None,
) -> FastAPI:
    cfg = config or load_config()
    clock = clock or system_clock
    database = db_path or cfg.path("database")

    # The Demo Dataset is always loaded (it also holds the confidences of the seeded demo inspections, D14);
    # whether energy screens use it is decided only by data_source.
    demo: DemoDataset = load_demo_dataset(cfg.path("demo_dataset"))

    engine = make_engine(database)
    session_factory = make_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        backup_before_schema_change(engine, Path(database))  # Session 15: verified copy before any table/column is added
        create_tables(engine)
        run_migrations(engine)  # additive only: adds columns introduced after the database was created
        with session_factory() as db:
            initialise(db, cfg, demo, clock())
            # Picks up a demo_dataset.json edited while the server was stopped (rebuilds demo energy).
            app.state.data_source.prepare(db, clock())
        log.info("SolarGuard started: data_source=%s, image_classifier=%s, db=%s",
                 cfg.data_source, cfg.image_classifier, database)
        refresher = None
        if cfg.raw["weather"]["enabled"]:  # Session 14: current weather now and every refresh_minutes
            from app.weather.service import WeatherRefresher

            refresher = WeatherRefresher(app.state.weather, float(cfg.raw["weather"]["refresh_minutes"]))
            refresher.start()
        app.state.weather_refresher = refresher
        yield
        if refresher is not None:
            refresher.stop()
        engine.dispose()

    app = FastAPI(title="SolarGuard API", version="0.5.0 (Session 5)", lifespan=lifespan)
    app.state.config = cfg
    app.state.clock = clock
    app.state.session_factory = session_factory
    app.state.engine = engine
    app.state.jwt_secret = load_or_create_secret(database.parent / ".jwt_secret")
    app.state.avatar_dir = database.parent / "avatars"  # profile photos live next to their database
    app.state.demo_dataset = demo
    app.state.data_source = make_data_source(cfg, demo)
    try:
        app.state.image_classifier = make_image_classifier(cfg, demo)
    except ClassifierNotAvailable as exc:
        log.warning("%s", exc)
        app.state.image_classifier = None
    # Session 14: features of the project's photos for the "not a solar panel" check (missing: share check only)
    from app.services.photo_assessment import ReferenceSet

    app.state.photo_reference = ReferenceSet.load(cfg.path("image_reference"),
                                                  int(cfg.raw["photo_assessment"]["reference_neighbours"]))
    # Session 14: weather for the System Status (the refresh thread starts in the lifespan when enabled)
    from app.weather.service import WeatherService

    app.state.weather = WeatherService(cfg, session_factory, clock, weather_fetcher)
    app.state.weather_refresher = None

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # One clear message instead of Pydantic's error list (spec §7: clear error messages).
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        msg = first.get("msg", "Invalid request.")
        return JSONResponse(status_code=422, content={"detail": f"{loc}: {msg}" if loc else msg})

    app.include_router(auth.router, prefix="/api")
    app.include_router(settings.router, prefix="/api")
    app.include_router(data.router, prefix="/api")
    app.include_router(energy.router, prefix="/api")
    app.include_router(inspections.router, prefix="/api")
    app.include_router(alerts.router, prefix="/api")
    app.include_router(reports.router, prefix="/api")

    return app

