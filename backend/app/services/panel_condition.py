"""Panel conditions and their effect on expected energy (Session 14, per panel since Session 16). The ONE place where
image analyses change expected energy; Dashboard, Energy Monitoring, Reports and the day closing all use it.

Rules (docs/ASSUMPTIONS.md C112, C117, C120, C124-C126):
- Only valid analyses with a stored assessment count (app.services.photo_assessment; trained model only). Analyses
  made before Session 14, uncertain and rejected photos never count.
- Every analysis belongs to ONE panel (Inspection.panel_number, 1..N; analyses stored before Session 16 have none and
  count as panel 1, the single "inspected panel" of Sessions 14-15).
- Each panel has its own condition: its latest valid analysis. A new analysis of the same panel REPLACES the
  previous one (losses of one panel never add up); a Clean photo (loss 0) restores that panel's full contribution.
  Different panels are independent, and their losses add up.
- The events are applied in time order. The state at the end of a local day (Asia/Amman) applies to that whole day
  and every later day until the next event; earlier days are never changed.
- All panels are equal (System Settings: N panels of the same rating, capacity = N x panel watts), so each panel's
  original contribution is total / N and the system's expected energy is
      expected x (1 - sum(loss_i) / 100 / N)
  i.e. the sum of N panels, panel i at (1 - loss_i / 100) of its contribution.
- Session 15: an Electrical Fault photo never reduces expected energy by itself. When the fault is confirmed
  independently and the panel stopped producing (confirm_fault), that panel's loss becomes CONFIRMED_FAULT_LOSS_PCT
  (100 %: its expected energy is 0 kWh) from the confirmation. A later valid photo of that panel replaces it.
- Session 16: saving the System Settings (ConditionReset) clears every panel's condition from that moment: the
  original expected energy returns. The analyses stay stored; analyses made after the save count again.
- Actual energy is never changed: it comes only from the replayed readings.
- Stored readings are never changed: the factor is applied when values are read or a day is closed.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ConditionReset, Inspection, PanelAssessment, SystemSettings

CONFIRMED_FAULT_LOSS_PCT = 100.0  # a confirmed, stopped panel produces nothing: its expected energy is 0 kWh
LEGACY_PANEL = 1  # analyses stored before Session 16 have no panel number


@dataclass(frozen=True)
class ConditionChange:
    local_date: date
    inspection_id: int
    class_name: str
    area_pct: float | None
    panel_loss_pct: float
    impact: str
    panel_number: int = LEGACY_PANEL


@dataclass(frozen=True)
class Reset:
    """Saving the System Settings: every panel returns to its original expected energy."""
    local_date: date


class ConditionTimeline:
    """The events (ConditionChange, Reset) in time order. `conditions(day)` is the condition of every affected panel
    on a local day."""

    def __init__(self, changes: list[ConditionChange | Reset], panel_count: int):
        self.changes = changes
        self.panel_count = max(1, int(panel_count))
        # replay the events; the state at the end of each day is that day's state
        state: dict[int, ConditionChange] = {}
        by_day: dict[date, dict[int, ConditionChange]] = {}
        for e in changes:
            if isinstance(e, Reset):
                state = {}
            else:
                state = {**state, e.panel_number: e}
            by_day[e.local_date] = state
        self._days = sorted(by_day)
        self._states = [by_day[d] for d in self._days]

    def conditions(self, day: date) -> dict[int, ConditionChange]:
        """Panel number -> its condition on `day` (only panels with a condition, only panels 1..N)."""
        i = bisect_right(self._days, day)
        if not i:
            return {}
        return {p: c for p, c in self._states[i - 1].items() if 1 <= p <= self.panel_count}

    def on(self, day: date, panel: int) -> ConditionChange | None:
        return self.conditions(day).get(panel)

    def panel_loss_pct(self, day: date, panel: int) -> float:
        c = self.on(day, panel)
        return c.panel_loss_pct if c is not None else 0.0

    def total_loss_pct(self, day: date) -> float:
        """Sum of the panels' losses (each 0..100)."""
        return sum(min(max(c.panel_loss_pct, 0.0), 100.0) for c in self.conditions(day).values())

    def factor(self, day: date) -> float:
        """Multiplier for the SYSTEM's expected energy on `day`: the sum of the panels' remaining shares / N."""
        return max(0.0, 1.0 - self.total_loss_pct(day) / 100.0 / self.panel_count)


def user_analyses():
    """The user's own analyses (every upload carries a request id), not the Demo Dataset seed. Shared by the real
    data source and the replay's day closing."""
    return Inspection.request_id.is_not(None)


def load_timeline(db: Session, inspection_filter=None, panel_count: int | None = None) -> ConditionTimeline:
    """`inspection_filter`: which inspections belong to the active data source (DataSource.inspection_filter)."""
    query = (select(PanelAssessment, Inspection.class_name, Inspection.panel_number)
             .join(Inspection, Inspection.id == PanelAssessment.inspection_id)
             .order_by(PanelAssessment.created_at, PanelAssessment.inspection_id))
    if inspection_filter is not None:
        query = query.where(inspection_filter)
    timed: list[tuple[Any, int, ConditionChange | Reset]] = []
    for a, cls, panel in db.execute(query).all():
        panel = panel if panel is not None else LEGACY_PANEL
        timed.append((a.created_at, 0, ConditionChange(a.local_date, a.inspection_id, cls, a.area_pct,
                                                       float(a.panel_loss_pct), a.impact, panel)))
        if a.fault_confirmed_at is not None and a.fault_confirmed_on is not None:
            timed.append((a.fault_confirmed_at, 0, ConditionChange(a.fault_confirmed_on, a.inspection_id, cls,
                                                                   a.area_pct, CONFIRMED_FAULT_LOSS_PCT,
                                                                   "confirmed_stopped", panel)))
    for r in db.scalars(select(ConditionReset)):
        timed.append((r.created_at, 1, Reset(r.local_date)))  # at the same instant: the reset comes last
    timed.sort(key=lambda t: (t[0], t[1]))  # stable: equal times keep the query order
    changes = [c for _, _, c in timed]
    if panel_count is None:
        panel_count = db.scalar(select(SystemSettings.panel_count).limit(1)) or 1
    return ConditionTimeline(changes, panel_count)


def panel_breakdown(baseline_total_kwh: float, timeline: ConditionTimeline, day: date) -> dict[str, Any]:
    """Expected energy per panel on `day`. `baseline_total_kwh`: the system's expected energy WITHOUT any panel
    condition (the original baseline). Each panel's original contribution is baseline / N; the affected panels are
    reduced by their own loss; the parts add up to the total the Dashboard shows."""
    n = timeline.panel_count
    per_panel = baseline_total_kwh / n
    conditions = timeline.conditions(day)
    panels = []
    for p in range(1, n + 1):
        c = conditions.get(p)
        loss = min(max(c.panel_loss_pct, 0.0), 100.0) if c is not None else 0.0
        panels.append({
            "panel_number": p,
            "original_kwh": per_panel,
            "loss_pct": loss,
            "expected_kwh": per_panel * (1.0 - loss / 100.0),
            "condition": None if c is None else {
                "class_name": c.class_name, "area_pct": c.area_pct, "impact": c.impact,
                "since": c.local_date.isoformat(), "inspection_id": c.inspection_id,
            },
        })
    return {
        "panel_count": n,
        "baseline_total_kwh": baseline_total_kwh,
        "expected_total_kwh": sum(x["expected_kwh"] for x in panels),
        "expected_per_unaffected_panel_kwh": per_panel,
        "affected_panels": [x for x in panels if x["loss_pct"] > 0],  # a Clean condition is not a loss
        "panels": panels,
    }
