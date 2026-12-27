"""Create tables and seed on first start (spec §6). Idempotent: safe on every restart."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.core.clock import to_naive_utc
from app.core.config import AppConfig
from app.core.security import hash_password
from app.db.base import Base
from app.db.meta import CHANGE_VERSION, get_meta, set_meta
from app.db.models import SystemSettings, User
from app.demo.dataset import DemoDataset
from app.demo.seed import ensure_demo_energy, seed_demo_records
from app.services.account_service import DEFAULT_PHONE
from app.services.changes import sync_dataset_stats_marker
from app.services.settings_service import default_settings

DEMO_USER_EMAIL = "admin@solarguard.com"
DEMO_USER_PASSWORD = "123456"
DEMO_USER_NAME = "Mohammed Ahmed"
META_DEFAULT_PHONE = "default_phone_applied"


def create_tables(engine: Engine) -> None:
    from app.db import models  # noqa: F401  (register tables)

    Base.metadata.create_all(engine)


def apply_default_phone_once(db: Session, user: User) -> None:
    """Give the demo account its initial phone number (C57) exactly once per database.

    A database created before this change has an empty phone: it receives DEFAULT_PHONE once. Only an
    EMPTY phone is filled, and the meta flag makes sure a number the user later clears or changes is
    never overwritten on a restart. Nothing else in the row is touched."""
    if get_meta(db, META_DEFAULT_PHONE) is not None:
        return
    if not user.phone:
        user.phone = DEFAULT_PHONE
    set_meta(db, META_DEFAULT_PHONE, "1")


def seed_user_and_settings(db: Session, cfg: AppConfig, now_utc: datetime) -> User:
    user = db.scalars(select(User).where(func.lower(User.email) == DEMO_USER_EMAIL)).first()
    if user is None:
        user = User(
            email=DEMO_USER_EMAIL,
            password_hash=hash_password(DEMO_USER_PASSWORD),
            name=DEMO_USER_NAME,
            phone=DEFAULT_PHONE,
            avatar_path=None,  # default avatar icon
            created_at=to_naive_utc(now_utc),
        )
        db.add(user)
        db.flush()
    apply_default_phone_once(db, user)
    if db.get(SystemSettings, user.id) is None:
        db.add(default_settings(cfg, user.id, now_utc))
    if get_meta(db, CHANGE_VERSION) is None:
        set_meta(db, CHANGE_VERSION, "1")
    db.commit()
    return user


def initialise(db: Session, cfg: AppConfig, demo: DemoDataset | None, now_utc: datetime) -> None:
    user = seed_user_and_settings(db, cfg, now_utc)
    if cfg.data_source == "demo" and demo is not None:
        seed_demo_records(db, cfg, demo, now_utc, user.id)  # once; at least one alert (spec §6)
        ensure_demo_energy(db, cfg, demo, now_utc)
    sync_dataset_stats_marker(db, cfg.path("dataset_stats"))
    db.commit()
