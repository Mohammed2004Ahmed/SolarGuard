"""Photo assessment after classification (Session 14): is the photo usable, how much of the panel surface looks
affected, and what does that mean for the panel's expected energy.

Three outcomes:
- rejected: the photo does not show a recognisable solar panel (feature similarity to the 73 project photos below
  `min_similarity`, or less than `min_panel_share` of the photo recognised as panel surface). Nothing is stored.
- uncertain: the model's confidence is below `min_confidence_pct`. The most likely condition is shown with a warning;
  nothing is stored (no inspection, no alert, no energy change), so the last valid condition stays.
- valid: stored as an inspection with its assessment; the latest valid assessment sets the panel's condition.

The affected area is an approximate estimate (app.services.panel_surface). It is NOT the energy loss: since Session 15
the loss of the inspected panel comes from the approved lookup tables `energy_loss_tables` in config.yaml (linear
interpolation between their reference points; docs/ASSUMPTIONS.md C111). Clean: no loss. Electrical Fault: never a
table; no loss until a fault is confirmed independently (then 100 %: panel_condition.confirm_fault).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from app.core import texts
from app.services.classifier import ClassificationResult
from app.services.panel_surface import AREA_METHODS, analyse_surface, affected_share

log = logging.getLogger(__name__)

OUTCOME_VALID = "valid"
OUTCOME_UNCERTAIN = "uncertain"
OUTCOME_REJECTED = "rejected"


class PhotoRejected(Exception):
    """The photo does not show a recognisable solar panel. The message is user-facing (HTTP 422)."""

    def __init__(self, message: str = texts.MSG_NOT_A_PANEL):
        super().__init__(message)


class ReferenceSet:
    """Unit-length MobileNetV2 features of the project's photos (models/image_reference.npz, written by
    ml/images/evaluate_assessment.py from the same model file)."""

    def __init__(self, unit_features: np.ndarray, neighbours: int):
        self.unit = np.asarray(unit_features, dtype=np.float32)
        self.neighbours = max(1, min(int(neighbours), len(self.unit)))

    @classmethod
    def load(cls, path: Path, neighbours: int) -> "ReferenceSet | None":
        if not Path(path).exists():
            log.warning("The photo reference features (paths.image_reference) are missing: the 'not a solar panel' "
                        "check uses only the panel-surface share. Run ml/images/evaluate_assessment.py.")
            return None
        with np.load(path) as data:
            return cls(data["unit_features"], neighbours)

    def similarity(self, features: np.ndarray) -> float:
        """Mean cosine similarity to the `neighbours` most similar project photos (-1..1)."""
        f = np.asarray(features, dtype=np.float32)
        norm = float(np.linalg.norm(f))
        if norm == 0.0:
            return -1.0
        sims = self.unit @ (f / norm)
        return float(np.sort(sims)[-self.neighbours:].mean())


@dataclass(frozen=True)
class Assessment:
    outcome: str                 # valid / uncertain (rejected raises PhotoRejected)
    similarity: float | None     # None: not checked (no features or no reference file)
    panel_share: float           # share of the photo recognised as panel surface (0-1)
    area_pct: float | None       # approximate affected share of the panel surface; None = not estimated
    area_method: str
    panel_loss_pct: float        # energy loss of the inspected panel used for expected energy (0 = none)
    impact: str                  # see IMPACT_*


IMPACT_NONE = "none"                          # Clean
IMPACT_BELOW_THRESHOLD = "below_threshold"    # area at or below the table's 5 % point: no loss
IMPACT_APPLIED = "applied"                    # loss from the lookup table
IMPACT_NOT_ESTIMATED = "not_estimated"        # no area could be estimated: no loss assumed
IMPACT_NOT_CONFIRMED = "not_confirmed"        # Electrical Fault seen on a photo only: no loss
IMPACT_CONFIRMED_STOPPED = "confirmed_stopped"  # Electrical Fault confirmed independently, panel stopped: 0 kWh


def interpolate_loss(table: list[list[float]], area_pct: float) -> float:
    """Energy loss in percent for an affected area, from [area, loss] reference points sorted by area: linear
    between the two nearest points; the area is capped to the table's range (above 100 % counts as 100 %)."""
    points = sorted((float(a), float(b)) for a, b in table)
    area = min(max(float(area_pct), points[0][0]), points[-1][0])
    for (a0, l0), (a1, l1) in zip(points, points[1:]):
        if area <= a1:
            return l0 if a1 == a0 else l0 + (l1 - l0) * (area - a0) / (a1 - a0)
    return points[-1][1]


def panel_loss_pct(class_name: str, area_pct: float | None, cfg_assessment: dict[str, Any]) -> tuple[float, str]:
    """Energy loss of the inspected panel in percent (from a photo alone) and why. Never the area itself."""
    if class_name == "Clean":
        return 0.0, IMPACT_NONE
    if class_name == "Electrical Fault":
        return 0.0, IMPACT_NOT_CONFIRMED  # a photo cannot confirm an electrical fault (confirm_fault does)
    if area_pct is None:
        return 0.0, IMPACT_NOT_ESTIMATED
    table = cfg_assessment["energy_loss_tables"][cfg_assessment["energy_loss_table_of"][class_name]]
    loss = interpolate_loss(table, area_pct)
    return (loss, IMPACT_APPLIED) if loss > 0 else (0.0, IMPACT_BELOW_THRESHOLD)


def assess(result: ClassificationResult, image, cfg_assessment: dict[str, Any],
           reference: ReferenceSet | None) -> Assessment:
    """`image`: the upright RGB photo. Raises PhotoRejected for a photo without a recognisable panel."""
    masks = analyse_surface(image)
    similarity = None
    if result.features is not None and reference is not None:
        similarity = reference.similarity(result.features)
    if (similarity is not None and similarity < float(cfg_assessment["min_similarity"])) or \
            masks.panel_share < float(cfg_assessment["min_panel_share"]):
        raise PhotoRejected()
    if result.confidence < float(cfg_assessment["min_confidence_pct"]):
        return Assessment(OUTCOME_UNCERTAIN, similarity, masks.panel_share, None, AREA_METHODS[result.class_name],
                          0.0, IMPACT_NONE)
    area = affected_share(masks, result.class_name)
    if area is not None:
        area = round(min(area, 100.0), 1)
    loss, impact = panel_loss_pct(result.class_name, area, cfg_assessment)
    return Assessment(OUTCOME_VALID, similarity, masks.panel_share, area, AREA_METHODS[result.class_name],
                      round(loss, 2), impact)
