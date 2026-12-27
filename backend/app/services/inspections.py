"""POST /inspections/analyze (spec §5.5, §5.6, §9.4, §15.5).

Validate the upload -> classify through the single ImageClassifier -> assess the photo (Session 14: not a panel ->
rejected; low confidence -> uncertain; otherwise the approximate affected area and the panel's energy loss) ->
decide the alert with alert_for_inspection -> store the inspection, its assessment and its alert in ONE transaction
-> bump change_version. Nothing is stored when the image is invalid, not a panel, uncertain or the classification
fails.

Session 16: every analysis belongs to one panel (panel_number, 1..N). The recommendation follows the damage
percentage (above photo_assessment.action_threshold_pct only). A Physical Damage result above the threshold creates
ONE active alert per panel (a repeated result updates it); a later Clean analysis of the same panel resolves it (the
alert stays stored, it is no longer listed as active).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import texts
from app.core.clock import iso_utc, local_date, to_naive_utc
from app.core.config import AppConfig
from app.core.formatting import fmt_one_decimal
from app.db.meta import bump_change_version
from app.db.models import Alert, Inspection, PanelAssessment, User
from app.engine.alerts import alert_for_inspection
from app.services.classifier import ClassificationResult, ImageClassifier
from app.services.image_model import open_image
from app.services.panel_condition import LEGACY_PANEL, load_timeline, user_analyses
from app.services.panel_surface import METHOD_CRACKS, METHOD_DEPOSITS, METHOD_DUST, METHOD_NOT_ESTIMATED
from app.services.photo_assessment import OUTCOME_UNCERTAIN, Assessment, ReferenceSet, assess

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")


class InvalidUpload(Exception):
    """User-facing validation message (HTTP 422)."""


def image_kind(data: bytes) -> str | None:
    """Detect JPG, PNG or WEBP from the file content (the extension alone is not trusted)."""
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def validate_image(data: bytes, max_mb: float) -> str:
    if not data or len(data) > max_mb * 1024 * 1024 or image_kind(data) is None:
        raise InvalidUpload(texts.MSG_INVALID_IMAGE.format(max_mb=f"{max_mb:g}"))
    return image_kind(data)


def validate_request_id(request_id: str | None) -> str:
    if not request_id or not REQUEST_ID_RE.match(request_id):
        raise InvalidUpload(texts.MSG_REQUEST_ID_INVALID)
    return request_id


@dataclass
class AnalysisOutcome:
    inspection: Inspection | None          # None: an uncertain result (nothing stored)
    alert: Alert | None
    duplicate: bool
    assessment: PanelAssessment | None = None
    uncertain: ClassificationResult | None = None


def _existing(db: Session, request_id: str) -> AnalysisOutcome | None:
    insp = db.scalars(select(Inspection).where(Inspection.request_id == request_id)).first()
    if insp is None:
        return None
    alert = db.scalars(select(Alert).where(Alert.dedupe_key == f"image:{request_id}")).first()
    return AnalysisOutcome(insp, alert, duplicate=True, assessment=db.get(PanelAssessment, insp.id))


def analyze(
    db: Session, classifier: ImageClassifier, user: User, filename: str, data: bytes, request_id: str,
    max_mb: float, now_utc: datetime, cfg: AppConfig | None = None, reference: ReferenceSet | None = None,
    panel_number: int | None = None, panel_count: int | None = None,
) -> AnalysisOutcome:
    """Raises InvalidUpload, ClassificationFailed or PhotoRejected (all store nothing). `cfg`: needed for the photo
    assessment (Session 14, trained model only); without it the analysis is stored without one. `panel_number`: the
    panel the photo shows (Session 16; 1..panel_count, default panel 1)."""
    validate_request_id(request_id)
    validate_image(data, max_mb)
    panel = validate_panel_number(panel_number, panel_count)

    previous = _existing(db, request_id)  # the same request sent twice: answer it again, store nothing new
    if previous is not None:
        return previous

    result = classifier.classify(filename, data)  # may raise ClassificationFailed
    checked: Assessment | None = None
    # Only the trained model looks at the photo; the Phase 1 file-name classifier (a demonstration) gets no
    # assessment, so its analyses never change expected energy.
    if cfg is not None and result.method == "model":
        image = result.image if result.image is not None else open_image(data)
        checked = assess(result, image, cfg.raw["photo_assessment"], reference)  # may raise PhotoRejected
        if checked.outcome == OUTCOME_UNCERTAIN:
            return AnalysisOutcome(None, None, duplicate=False, uncertain=result)
    created = to_naive_utc(now_utc)
    inspection = Inspection(
        user_id=user.id, class_name=result.class_name, confidence=result.confidence, created_at=created,
        is_demo=result.is_demo, request_id=request_id, panel_number=panel,
    )
    db.add(inspection)
    row = None
    if checked is not None:
        db.flush()  # the inspection id
        row = PanelAssessment(
            inspection_id=inspection.id, area_pct=checked.area_pct, area_method=checked.area_method,
            panel_loss_pct=checked.panel_loss_pct, impact=checked.impact, similarity=checked.similarity,
            panel_share=checked.panel_share, local_date=local_date(now_utc, cfg.timezone), created_at=created,
        )
        db.add(row)
    alert = None
    if checked is not None and result.class_name in ("Physical Damage", "Clean"):
        # Session 16: Physical Damage alerts belong to a panel and follow the damage percentage
        alert = _physical_damage_alert(db, cfg, user, panel, result, checked, request_id, created)
    else:
        content = alert_for_inspection(result.class_name, result.confidence)
        if content is not None:
            alert = Alert(
                user_id=user.id, source=content.source, dedupe_key=f"image:{request_id}", priority=content.priority,
                title=content.title, description=content.description, recommendation=content.recommendation,
                created_at=created, is_demo=result.is_demo,
            )
            db.add(alert)
    try:
        db.flush()
        bump_change_version(db)
        db.commit()  # inspection and alert together, or neither
    except IntegrityError:
        db.rollback()  # a concurrent duplicate of the same request won the race
        previous = _existing(db, request_id)
        if previous is None:
            raise
        return previous
    return AnalysisOutcome(inspection, alert, duplicate=False, assessment=row)


def validate_panel_number(panel_number: int | None, panel_count: int | None) -> int:
    """Session 16: the inspected panel, 1..panel_count. Not given: panel 1 (callers made before Session 16)."""
    if panel_number is None:
        return LEGACY_PANEL
    if not isinstance(panel_number, int) or isinstance(panel_number, bool) or panel_number < 1 or \
            (panel_count is not None and panel_number > panel_count):
        raise InvalidUpload(texts.MSG_PANEL_NUMBER_INVALID.format(count=panel_count or 1))
    return panel_number


def action_threshold(cfg: AppConfig | None) -> float:
    """Damage percentage above which a recommendation and a Physical Damage alert are given (5 %)."""
    if cfg is None:
        return 5.0
    return float(cfg.raw["photo_assessment"].get("action_threshold_pct", 5))


def above_threshold(pct: int | None, threshold: float) -> bool:
    """The rule uses the whole-number percentage the user sees: 5 % (also 5.4 % shown as 5 %) is not above 5 %."""
    return pct is not None and pct > threshold


def _active_damage_alerts(db: Session, user: User, panel: int) -> list[Alert]:
    return list(db.scalars(select(Alert).where(
        Alert.user_id == user.id, Alert.panel_number == panel, Alert.resolved_at.is_(None))))


def _physical_damage_alert(db: Session, cfg: AppConfig, user: User, panel: int, result: ClassificationResult,
                           checked: Assessment, request_id: str, created: datetime) -> Alert | None:
    """Physical Damage above the threshold: one active alert per panel (a repeated result updates its text instead of
    adding another). Clean: the panel's active Physical Damage alerts are resolved (kept, no longer listed)."""
    active = _active_damage_alerts(db, user, panel)
    if result.class_name == "Clean":
        for a in active:
            a.resolved_at = created
        return None
    pct = damage_dict(result.class_name, checked.area_pct)["pct"]
    if not above_threshold(pct, action_threshold(cfg)):
        return None  # 5 % or less: no alert (and no recommendation)
    c = texts.PHYSICAL_DAMAGE_PANEL_ALERT
    description = c["description"].format(panel=panel, pct=pct, confidence=fmt_one_decimal(result.confidence))
    if active:  # already alerted for this panel: keep one alert, with the latest result
        active[0].description = description
        return active[0]
    alert = Alert(
        user_id=user.id, source="image", dedupe_key=f"image:{request_id}", priority=c["priority"],
        title=c["title"].format(panel=panel), description=description, recommendation=c["recommendation"],
        created_at=created, is_demo=result.is_demo, panel_number=panel,
    )
    db.add(alert)
    return alert


def recommendation_for(class_name: str, damage: dict[str, Any] | None, threshold: float) -> str | None:
    """Session 16: from the damage percentage, never the confidence. Dusty / Bird Droppings above the threshold:
    "Panel needs cleaning."; Physical Damage above it: "Technician inspection required."; 5 % or less and Clean: none.
    Electrical Fault (no percentage) keeps its recommendation. Without an assessment (an analysis stored before
    Session 14, or the Phase 1 file-name demonstration) the class recommendation is shown as before."""
    if damage is None:
        return texts.PANEL_INSPECTION_RECOMMENDATIONS[class_name]
    if class_name == "Electrical Fault":
        return texts.PANEL_INSPECTION_RECOMMENDATIONS[class_name]
    if class_name in texts.DAMAGE_RECOMMENDATIONS and above_threshold(damage.get("pct"), threshold):
        return texts.DAMAGE_RECOMMENDATIONS[class_name]
    return None


_AREA_NOTES = {
    METHOD_DUST: texts.AREA_NOTE_APPROXIMATE,
    METHOD_DEPOSITS: texts.AREA_NOTE_NOT_VALIDATED,
    METHOD_NOT_ESTIMATED: texts.AREA_NOTE_NOT_ESTIMATED,
    METHOD_CRACKS: texts.AREA_NOTE_CRACKS,
}


def damage_dict(class_name: str, area_pct: float | None) -> dict[str, Any]:
    """Session 15: the damage percentage (the estimated affected share of the panel surface, never the confidence)
    and its APPROVED fixed description. Clean is always 0 %. Electrical Fault has no percentage (not measurable)."""
    if class_name == "Clean":
        pct: int | None = 0
    elif class_name == "Electrical Fault" or area_pct is None:
        pct = None
    else:
        pct = int(round(min(max(area_pct, 0.0), 100.0)))
    template = texts.DAMAGE_DESCRIPTIONS[class_name]
    if pct is None and "{pct}" in template:  # no estimate for this photo: no invented number
        return {"pct": None, "description": None}
    return {"pct": pct, "description": template.format(pct=pct)}


def assessment_dict(a: PanelAssessment | None, class_name: str) -> dict[str, Any]:
    """The affected area and the energy effect, kept apart from the model confidence (Session 14)."""
    limitation = texts.ELECTRICAL_FAULT_LIMITATION if class_name == "Electrical Fault" else None
    if a is None:  # an analysis stored before Session 14, or without an assessment
        return {"affected_area": None, "energy_impact": None, "limitation": limitation, "damage": None,
                "fault_confirmed": False}
    confirmed = a.fault_confirmed_at is not None
    impact = "confirmed_stopped" if confirmed else a.impact
    loss = 100.0 if confirmed else round(a.panel_loss_pct, 1)
    return {
        "damage": damage_dict(class_name, a.area_pct),
        "fault_confirmed": confirmed,
        "affected_area": {"pct": a.area_pct, "method": a.area_method, "approximate": a.area_pct is not None and
                          a.area_method != "none", "note": _AREA_NOTES.get(a.area_method)},
        "energy_impact": {"kind": impact, "panel_loss_pct": loss,
                          "text": texts.ENERGY_IMPACT_TEXTS[impact].format(loss=f"{loss:g}")},
        "limitation": limitation,
    }


def outcome_dict(o: AnalysisOutcome, active_count: int | None, threshold: float = 5.0) -> dict[str, Any]:
    if o.inspection is None:  # uncertain: shown with a warning, nothing stored
        r = o.uncertain
        return {
            "outcome": "uncertain", "stored": False, "inspection_id": None, "class_name": r.class_name,
            "confidence": r.confidence, "recommendation": None, "is_demo": r.is_demo, "created_at": None,
            "alert": None, "active_count": active_count, "duplicate": False, "warning": texts.MSG_UNCERTAIN_RESULT,
            "affected_area": None, "energy_impact": None, "limitation": None, "damage": None, "fault_confirmed": False,
            "panel_number": None,
        }
    i = o.inspection
    details = assessment_dict(o.assessment, i.class_name)
    return {
        "outcome": "valid",
        "stored": True,
        "inspection_id": i.id,
        "class_name": i.class_name,
        "confidence": i.confidence,
        "recommendation": recommendation_for(i.class_name, details["damage"], threshold),
        "panel_number": i.panel_number,
        "is_demo": i.is_demo,
        "created_at": iso_utc(i.created_at),
        "alert": None if o.alert is None else {
            "id": o.alert.id, "priority": o.alert.priority, "title": o.alert.title,
            "description": o.alert.description, "created_at": iso_utc(o.alert.created_at),
        },
        "active_count": active_count,
        "duplicate": o.duplicate,
        "warning": None,
        **details,
    }


class FaultConfirmationRejected(Exception):
    """User-facing message; `status` is the HTTP status (404, 409 or 422)."""

    def __init__(self, message: str, status: int):
        super().__init__(message)
        self.status = status


def confirm_fault(db: Session, cfg: AppConfig, user: User, inspection_id: int, panel_stopped: bool,
                  now_utc: datetime) -> dict[str, Any]:
    """Session 15: records that the Electrical Fault of the user's CURRENT valid analysis was confirmed independently
    and that the panel stopped producing. From today's local date the inspected panel's expected energy is 0 kWh
    (app.services.panel_condition). Idempotent. Nothing else changes (actual energy, readings, closed days)."""
    inspection = db.get(Inspection, inspection_id)
    if inspection is None or inspection.user_id != user.id or inspection.request_id is None:
        raise FaultConfirmationRejected(texts.MSG_INSPECTION_NOT_FOUND, 404)
    if not panel_stopped:
        raise FaultConfirmationRejected(texts.MSG_FAULT_CONFIRM_STOPPED_REQUIRED, 422)
    a = db.get(PanelAssessment, inspection_id)
    today = local_date(now_utc, cfg.timezone)
    panel = inspection.panel_number if inspection.panel_number is not None else LEGACY_PANEL
    current = load_timeline(db, user_analyses()).on(today, panel)  # the current condition of THIS panel
    if inspection.class_name != "Electrical Fault" or a is None or current is None or \
            current.inspection_id != inspection_id:
        raise FaultConfirmationRejected(texts.MSG_FAULT_CONFIRM_NOT_ALLOWED, 409)
    if a.fault_confirmed_at is None:
        a.fault_confirmed_at = to_naive_utc(now_utc)
        a.fault_confirmed_on = today
        bump_change_version(db)  # Dashboard and Energy Monitoring refresh
        db.commit()
    return {"inspection_id": inspection_id, "class_name": inspection.class_name,
            **assessment_dict(a, inspection.class_name)}
