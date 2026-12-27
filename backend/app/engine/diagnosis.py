"""Combined diagnosis of one energy case (Session 9, spec §5.6 and §15.4 with the approved change to D18).

Pure functions, no database access. A case day's evidence (DayEvidence) and the latest inspection before the end
of that day give one Diagnosis: the observations, the possible and ruled-out causes, the priority and the actions.
Rules (approved plan):
* A photo condition is an observation; it is never stated as the confirmed cause of a drop.
* Energy data never confirms a physical or electrical fault; a production stop is an observation.
* A Clean inspection rules out dirt: no cleaning action for that case.
* A drop against expected energy is never put down to weather or season when expected energy already uses the
  measured sunlight.
* The temporary estimator is listed only with case-specific evidence (causes.py A, B, C).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable

from app.core import texts
from app.core.formatting import fmt_date_short, fmt_one_decimal
from app.engine.causes import (
    CONFIRMED,
    POSSIBLE,
    RULED_OUT,
    DayEvidence,
    DiagnosisRules,
    estimator_backup_sensor,
    estimator_monthly_bias,
    estimator_within_daily_error,
    high_temperature,
    low_sunlight,
    production_stopped,
)

_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")
ACTION_ORDER: tuple[str, ...] = tuple(texts.DIAGNOSIS_ACTIONS)


@dataclass(frozen=True)
class InspectionFact:
    class_name: str
    day: date  # local date of the analysis


@dataclass(frozen=True)
class Finding:
    label: str  # Confirmed, Possible or Ruled out
    key: str
    text: str


@dataclass(frozen=True)
class Diagnosis:
    day: date
    drop_pct: float
    band: str
    priority: str
    findings: tuple[Finding, ...]
    undetermined: bool
    actions: tuple[str, ...]

    def items(self, label: str) -> list[Finding]:
        return [f for f in self.findings if f.label == label]

    def keys(self, label: str) -> set[str]:
        return {f.key for f in self.items(label)}

    @property
    def recommendation(self) -> str:
        return combine_actions(self.actions)


def combine_actions(actions: Iterable[str]) -> str:
    """Distinct actions, most severe first, as one text. "Monitor" is dropped when a stronger action exists; no
    action at all gives "No action required."."""
    keys = set(actions)
    if len(keys) > 1:
        keys.discard("monitor")
    ordered = [k for k in ACTION_ORDER if k in keys]
    return " ".join(texts.DIAGNOSIS_ACTIONS[k] for k in ordered) if ordered else texts.NO_ACTION_REQUIRED


def _duration(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} minutes"
    if minutes % 60 == 0:
        hours = minutes // 60
        return f"{hours} hour" if hours == 1 else f"{hours} hours"
    return f"{fmt_one_decimal(minutes / 60)} hours"


def diagnose_day(ev: DayEvidence, inspection: InspectionFact | None, rules: DiagnosisRules) -> Diagnosis:
    findings: list[Finding] = []

    def add(label: str, key: str, text: str) -> None:
        findings.append(Finding(label, key, text))

    stopped = production_stopped(ev, rules)
    clean = inspection is not None and inspection.class_name == "Clean"
    condition = inspection is not None and not clean
    when = fmt_date_short(inspection.day) if inspection else ""

    # Observations (Confirmed): measured or seen, never a cause.
    if stopped:
        add(CONFIRMED, "stopped", texts.DIAG_STOPPED.format(duration=_duration(ev.stopped_minutes)))
    if clean:
        add(CONFIRMED, "inspection", texts.DIAG_INSPECTION_CLEAN.format(date=when))
    elif condition:
        add(CONFIRMED, "inspection", texts.DIAG_INSPECTION_FOUND.format(
            date=when, what=texts.INSPECTION_OBSERVED[inspection.class_name]))
    if low_sunlight(ev, rules):
        add(CONFIRMED, "low_sunlight", texts.DIAG_LOW_SUNLIGHT.format(
            pct=fmt_one_decimal((1.0 - ev.sunlight_ratio) * 100.0), days=ev.sunlight_reference_days))

    # Possible causes: consistent with the evidence of this day, not proven.
    specific = False
    if stopped:
        add(POSSIBLE, "stop", texts.DIAG_CAUSE_STOP)
        specific = True
    if condition:
        what = texts.INSPECTION_OBSERVED[inspection.class_name].removeprefix("a ")
        add(POSSIBLE, "inspection_condition", texts.DIAG_CAUSE_INSPECTION.format(what=what, date=when))
        specific = True
    if high_temperature(ev, rules):
        add(POSSIBLE, "temperature", texts.DIAG_CAUSE_TEMPERATURE.format(temp=fmt_one_decimal(ev.daytime_temp_c)))
        specific = True
    reasons = []
    if estimator_within_daily_error(ev, rules):
        reasons.append(texts.DIAG_EST_DAILY_ERROR.format(err=fmt_one_decimal(rules.estimator.daily_error_pct)))
    if estimator_monthly_bias(ev, rules):
        mb = ev.monthly_bias
        reasons.append(texts.DIAG_EST_MONTHLY_BIAS.format(
            month=_MONTHS[mb.month - 1], bias=fmt_one_decimal(mb.bias_pct), days=mb.days))
    if estimator_backup_sensor(ev, rules):
        reasons.append(texts.DIAG_EST_BACKUP_SENSOR.format(
            dev=fmt_one_decimal(rules.estimator.backup_sensor_max_apparent_drop_pct)))
    if reasons:
        add(POSSIBLE, "estimator", texts.DIAG_CAUSE_ESTIMATOR.format(reasons="; ".join(reasons)))
        specific = True
    if not stopped:
        add(POSSIBLE, "shading", texts.DIAG_CAUSE_SHADING)
        if not condition:
            add(POSSIBLE, "electrical", texts.DIAG_CAUSE_ELECTRICAL)
    if inspection is None:
        add(POSSIBLE, "soiling", texts.DIAG_CAUSE_SOILING.format(days=rules.inspection_context_days))

    # Ruled out: the data contradicts the cause.
    if clean:
        add(RULED_OUT, "soiling", texts.DIAG_RULED_SOILING.format(date=when))
    if ev.weather_accounted:
        add(RULED_OUT, "weather", texts.DIAG_RULED_WEATHER)

    # Actions of this day only.
    actions: list[str] = []
    if stopped:
        actions.append("inverter")
    if condition:
        actions.append(texts.CLASS_ACTIONS[inspection.class_name])
        if ev.band == "High" and inspection.class_name in ("Dusty", "Bird Droppings"):
            actions.append("inspect_high")  # dirt alone may not explain a drop this large
    elif not stopped:
        if clean:
            actions.append("monitor" if ev.band == "Low" else "clean_ruled_out")
        else:
            actions.append(texts.BAND_ACTIONS[ev.band])

    return Diagnosis(day=ev.day, drop_pct=ev.drop_pct, band=ev.band, priority=ev.band, findings=tuple(findings),
                     undetermined=not specific, actions=tuple(actions))


def _sentence_list(items: list[Finding]) -> str:
    return "; ".join(f.text for f in items)


def describe(diag: Diagnosis) -> str:
    """The energy alert description: the spec sentence, then the observations, the causes and what was ruled out."""
    parts = [texts.ENERGY_ALERTS[diag.band]["description"].format(
        drop=fmt_one_decimal(diag.drop_pct), date=fmt_date_short(diag.day))]
    observed = diag.items(CONFIRMED)
    if observed:
        parts.append(texts.DIAG_OBSERVED.format(items=_sentence_list(observed)))
    if diag.undetermined:
        parts.append(texts.DIAG_UNDETERMINED)
    possible = diag.items(POSSIBLE)
    if possible:
        parts.append(texts.DIAG_POSSIBLE.format(items=_sentence_list(possible)))
    ruled = diag.items(RULED_OUT)
    if ruled:
        parts.append(texts.DIAG_RULED_OUT.format(items=_sentence_list(ruled)))
    return " ".join(parts)
