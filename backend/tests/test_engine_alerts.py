"""alert_for_inspection (spec §5.6, D2)."""

import pytest

from app.engine.alerts import alert_for_inspection


def test_clean_creates_no_alert():
    assert alert_for_inspection("Clean", 92.0) is None


@pytest.mark.parametrize("cls,priority,title,description,recommendation", [
    ("Dusty", "Medium", "Panel Dust Accumulation Detected",
     "The system detected a dusty panel with 92.0% confidence.", "Clean the panels to restore optimal performance."),
    ("Bird Droppings", "Medium", "Bird Droppings Detected",
     "The system detected bird droppings on a panel with 92.0% confidence.", "Clean the affected area of the panel."),
    ("Physical Damage", "High", "Physical Damage Detected",
     "The system detected physical damage on a panel with 92.0% confidence.", "Arrange an inspection by a qualified technician."),
    ("Electrical Fault", "High", "Electrical Fault Detected",
     "The system detected a possible electrical fault with 92.0% confidence.", "Arrange an electrical inspection."),
])
def test_non_clean_alert_content(cls, priority, title, description, recommendation):
    a = alert_for_inspection(cls, 92.0)
    assert (a.source, a.priority, a.title, a.description, a.recommendation) == ("image", priority, title, description, recommendation)


def test_confidence_one_decimal():
    assert "87.5%" in alert_for_inspection("Dusty", 87.46).description


def test_unknown_class_rejected():
    with pytest.raises(ValueError):
        alert_for_inspection("Snow", 90.0)
