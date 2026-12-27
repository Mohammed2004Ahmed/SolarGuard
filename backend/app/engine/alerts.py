"""Alert content for inspection results (spec §5.6). Pure function, no database access."""

from __future__ import annotations

from dataclasses import dataclass

from app.core import texts
from app.core.formatting import fmt_one_decimal


@dataclass(frozen=True)
class AlertContent:
    source: str
    priority: str
    title: str
    description: str
    recommendation: str


def alert_for_energy_case(diagnosis) -> AlertContent:
    """Energy alert of one case day (spec §5.6, Session 9): priority and title from the band; the spec description
    sentence followed by that day's observations and causes; the recommendation of that day only."""
    from app.engine.diagnosis import describe  # local import: diagnosis imports texts/formatting only

    if diagnosis.band not in texts.ENERGY_ALERTS:
        raise ValueError(f"Unknown band: {diagnosis.band!r}")
    return AlertContent(
        source="energy",
        priority=diagnosis.priority,
        title=texts.ENERGY_ALERTS[diagnosis.band]["title"],
        description=describe(diagnosis),
        recommendation=diagnosis.recommendation,
    )


def alert_for_inspection(class_name: str, confidence_pct: float) -> AlertContent | None:
    """Every non-Clean result creates one alert (D2 priorities, §5.6 texts); Clean creates none.
    The confidence is written with one decimal ("92.0")."""
    if class_name not in texts.CLASS_NAMES:
        raise ValueError(f"Unknown class: {class_name!r}")
    if class_name == "Clean":
        return None
    content = texts.INSPECTION_ALERTS[class_name]
    return AlertContent(
        source="image",
        priority=content["priority"],
        title=content["title"],
        description=content["description"].format(confidence=fmt_one_decimal(confidence_pct)),
        recommendation=content["recommendation"],
    )
