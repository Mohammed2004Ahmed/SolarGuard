"""Fixed texts and class names from the spec (§5.5, §5.6, §9). Constants only, no logic."""

from __future__ import annotations

# Display names in the fixed order of spec §5.5.
CLASS_NAMES: tuple[str, ...] = ("Clean", "Dusty", "Bird Droppings", "Physical Damage", "Electrical Fault")

# Raw folder name -> display name (spec §5.5).
FOLDER_TO_CLASS: dict[str, str] = {
    "Clean": "Clean",
    "Dusty": "Dusty",
    "Bird_Droppings": "Bird Droppings",
    "Physical_Damage": "Physical Damage",
    "Electrical_Fault": "Electrical Fault",
}

# Phase 1 file-name keywords (spec §5.5.1), matched case-insensitively.
CLASS_KEYWORDS: dict[str, str] = {
    "clean": "Clean",
    "dust": "Dusty",
    "bird": "Bird Droppings",
    "physical": "Physical Damage",
    "electrical": "Electrical Fault",
}

PRIORITIES: tuple[str, ...] = ("Low", "Medium", "High")

# Alert content (spec §5.6). {confidence} and {drop} use one decimal; {date} like "Nov 16, 2026".
INSPECTION_ALERTS: dict[str, dict[str, str]] = {
    "Dusty": {
        "priority": "Medium",
        "title": "Panel Dust Accumulation Detected",
        "description": "The system detected a dusty panel with {confidence}% confidence.",
        "recommendation": "Clean the panels to restore optimal performance.",
    },
    "Bird Droppings": {
        "priority": "Medium",
        "title": "Bird Droppings Detected",
        "description": "The system detected bird droppings on a panel with {confidence}% confidence.",
        "recommendation": "Clean the affected area of the panel.",
    },
    "Physical Damage": {
        "priority": "High",
        "title": "Physical Damage Detected",
        "description": "The system detected physical damage on a panel with {confidence}% confidence.",
        "recommendation": "Arrange an inspection by a qualified technician.",
    },
    "Electrical Fault": {
        "priority": "High",
        "title": "Electrical Fault Detected",
        "description": "The system detected a possible electrical fault with {confidence}% confidence.",
        "recommendation": "Arrange an electrical inspection.",
    },
}

ENERGY_ALERTS: dict[str, dict[str, str]] = {
    "Low": {
        "title": "Minor Performance Drop",
        "description": "Actual energy was {drop}% lower than expected on {date}.",
        "recommendation": "Monitor the system for further changes.",
    },
    "Medium": {
        "title": "Performance Drop Alert",
        "description": "Actual energy was {drop}% lower than expected on {date}.",
        "recommendation": "Check for shading, dust or panel issues.",
    },
    "High": {
        "title": "Critical Performance Drop",
        "description": "Actual energy was {drop}% lower than expected on {date}.",
        "recommendation": "Inspect the system immediately for faults or heavy soiling.",
    },
}

# Recommendation texts by class (spec §5.6).
PANEL_INSPECTION_RECOMMENDATIONS: dict[str, str] = {
    "Clean": "The panel is in good condition and does not require any action.",
    "Dusty": "Cleaning the panel to remove accumulated dust is recommended.",
    "Bird Droppings": "Cleaning the affected area is recommended.",
    "Physical Damage": "Inspection by a qualified technician is recommended.",
    "Electrical Fault": "An electrical inspection is recommended.",
}

REPORT_RECOMMENDATIONS: dict[str, str] = {
    "Clean": "No action required.",
    "Dusty": "Clean the solar panels.",
    "Bird Droppings": "Clean the affected panel area.",
    "Physical Damage": "Arrange an inspection by a qualified technician.",
    "Electrical Fault": "Arrange an electrical inspection.",
}

SYSTEM_STATUSES: tuple[str, ...] = ("Normal", "Warning", "Critical")

# Decision Engine actions (Session 9, approved plan). One energy alert shows the actions of its own day; a
# report combines the actions of all cases of its period. Listed from the most to the least severe; the spec
# texts are reused wherever they fit, the two new ones are marked.
DIAGNOSIS_ACTIONS: dict[str, str] = {
    "electrical": REPORT_RECOMMENDATIONS["Electrical Fault"],
    "technician": REPORT_RECOMMENDATIONS["Physical Damage"],
    "inverter": "Check the inverter and wiring.",  # new: production stopped while sunlight was measured
    "inspect_high": ENERGY_ALERTS["High"]["recommendation"],
    "check_medium": ENERGY_ALERTS["Medium"]["recommendation"],
    # new: never a cleaning recommendation when the latest inspection found the panel Clean
    "clean_ruled_out": "The panels were inspected and appear clean. Check for shading, inverter or wiring problems.",
    "clean_dust": REPORT_RECOMMENDATIONS["Dusty"],
    "clean_bird": REPORT_RECOMMENDATIONS["Bird Droppings"],
    "monitor": ENERGY_ALERTS["Low"]["recommendation"],
}
NO_ACTION_REQUIRED = REPORT_RECOMMENDATIONS["Clean"]  # "No action required."
CLASS_ACTIONS: dict[str, str] = {
    "Dusty": "clean_dust",
    "Bird Droppings": "clean_bird",
    "Physical Damage": "technician",
    "Electrical Fault": "electrical",
}
BAND_ACTIONS: dict[str, str] = {"Low": "monitor", "Medium": "check_medium", "High": "inspect_high"}

# Diagnosis wording (alert descriptions). What a photo shows, as an observation and as a possible cause.
INSPECTION_OBSERVED: dict[str, str] = {
    "Dusty": "dust",
    "Bird Droppings": "bird droppings",
    "Physical Damage": "physical damage",
    "Electrical Fault": "a possible electrical fault",
}
DIAG_OBSERVED = "Observed: {items}."
DIAG_POSSIBLE = "Possible causes: {items}."
DIAG_RULED_OUT = "Ruled out: {items}."
DIAG_UNDETERMINED = "The cause cannot be determined from the available data."
DIAG_STOPPED = "production stayed near zero for {duration} while sunlight was measured"
DIAG_INSPECTION_FOUND = "the inspection of {date} detected {what}"
DIAG_INSPECTION_CLEAN = "the inspection of {date} classified the panel as Clean"
DIAG_LOW_SUNLIGHT = ("sunlight was {pct}% below the average of the previous {days} days, which lowers expected and "
                     "actual energy alike")
DIAG_CAUSE_STOP = "an inverter, grid or wiring problem"
DIAG_CAUSE_INSPECTION = "the {what} detected on {date}"
DIAG_CAUSE_SOILING = "dust or dirt (no inspection in the previous {days} days)"
DIAG_CAUSE_SHADING = "shading"
DIAG_CAUSE_ELECTRICAL = "an inverter or wiring problem"
DIAG_CAUSE_TEMPERATURE = ("high temperature (daytime average {temp} °C; the temporary estimate does not account for "
                          "temperature)")
DIAG_CAUSE_ESTIMATOR = "a limitation of the temporary expected-energy estimate ({reasons})"
DIAG_EST_DAILY_ERROR = "the drop is within its known daily error of about {err}%"
DIAG_EST_MONTHLY_BIAS = "in {month}, actual energy is typically {bias}% below the estimate ({days} days)"
DIAG_EST_BACKUP_SENSOR = ("most of the expected energy came from the backup sunlight sensor, whose documented seasonal "
                          "deviation can make the estimate up to {dev}% too high")
DIAG_RULED_SOILING = "dust or dirt (the inspection of {date} classified the panel as Clean)"
DIAG_RULED_WEATHER = "weather and season (expected energy already uses the measured sunlight)"

# Messages
MSG_EMAIL_REQUIRED = "Email is required."
MSG_PASSWORD_REQUIRED = "Password is required."
MSG_EMAIL_INVALID = "Please enter a valid email address."
MSG_INVALID_CREDENTIALS = "Invalid email or password."
MSG_NOT_AUTHENTICATED = "Not authenticated."
MSG_ANALYSIS_FAILED = "Analysis failed. Please try again."
MSG_ENERGY_MODEL_NOT_AVAILABLE = ("The energy prediction model has not been trained yet. Run: "
                                  "python ml/energy/train_energy_model.py")
MSG_REAL_DATA_NOT_AVAILABLE = "Real energy data has not been prepared yet. Run: python -m app.energy_data.prepare"
MSG_REPORT_NO_DATA = "No data available for the selected period"
# Report period validation (spec §9.6) and the PDF (Session 8)
REPORT_PERIOD_DAYS: tuple[int, ...] = (30, 60, 90)
MSG_REPORT_PERIOD_INVALID = "Please select a valid report period."
MSG_REPORT_DATES_REQUIRED = "Please select both From Date and To Date."
MSG_REPORT_DATE_INVALID = "Please enter valid dates."
MSG_REPORT_FROM_BEFORE_TO = "From Date must be earlier than To Date."
MSG_REPORT_FUTURE_DATES = "Future dates are not allowed. Please select a valid date range."
MSG_REPORT_EXPIRED = "This report has expired. Please generate it again."
MSG_REPORT_NOT_FOUND = "This report is no longer available. Please generate it again."
MSG_REPORT_NOTHING_TO_DOWNLOAD = "No report is available to download for this period."
MSG_PDF_FAILED = "Failed to generate the PDF. Please try again."

# Most Frequent Diagnosis ties go to the more severe class (A7).
SEVERITY_ORDER: tuple[str, ...] = ("Electrical Fault", "Physical Damage", "Bird Droppings", "Dusty", "Clean")

MSG_INVALID_IMAGE = "Please select a valid image file (JPG, PNG or WEBP, up to {max_mb} MB)."
MSG_ALERT_NOT_FOUND = "Alert not found."
MSG_PHONE_INVALID = "Please enter a valid phone number."
# Account Settings: name and Change Password (spec §9.7, Session 12)
MSG_NAME_REQUIRED = "Name is required."
MSG_CURRENT_PASSWORD_INCORRECT = "Current password is incorrect."
MSG_NEW_PASSWORD_TOO_SHORT = "New password must be at least {n} characters."
MSG_NEW_PASSWORDS_DO_NOT_MATCH = "New passwords do not match."
MSG_PASSWORD_CHANGED = "Password changed successfully."
MSG_PASSWORD_CHANGE_FAILED = "Failed to change password. Please try again."
MSG_AVATAR_NOT_FOUND = "No profile photo."
MSG_REQUEST_ID_INVALID = "A valid request id is required."
MSG_MODEL_NOT_AVAILABLE = "The trained image model is not available. Run: python ml/images/train_image_model.py"

# --- Session 14: photo assessment (affected area, unsuitable photos) -------------------------------------------------
MSG_NOT_A_PANEL = ("No solar panel could be recognised in this photo. "
                   "Please upload a clear photo of the panel surface.")
MSG_UNCERTAIN_RESULT = ("The photo could not be classified with enough confidence. The result was not saved; "
                        "please take a clearer, closer photo of the panel surface.")
AREA_NOTE_APPROXIMATE = "Approximate estimate from the photo's colours, not a measurement."
AREA_NOTE_NOT_VALIDATED = ("Approximate estimate from the photo's colours, not a measurement; its accuracy could not "
                           "be checked for bird droppings (sun glare looks similar).")
AREA_NOTE_NOT_ESTIMATED = "Not estimated: burn marks and electrical faults cannot be measured reliably from a photo."
AREA_NOTE_CRACKS = ("Approximate estimate from the pattern of cracks in the photo, not a measurement; checked only on "
                    "test images made from the project's own photos.")
ELECTRICAL_FAULT_LIMITATION = ("A photo shows only visible signs such as burn marks or discoloration. Electrical "
                               "faults without visible signs cannot be detected from a photo.")
ENERGY_IMPACT_TEXTS: dict[str, str] = {
    "none": "No reduction of this panel's expected energy.",
    "below_threshold": "No reduction of this panel's expected energy (affected area too small to matter).",
    "applied": "Expected energy of this panel reduced by {loss}% from the day of this photo.",
    "not_estimated": "Expected energy is not reduced: the affected area could not be estimated from this photo.",
    "not_confirmed": "Expected energy is not reduced: a photo alone cannot confirm an electrical fault.",
    "confirmed_stopped": "Fault confirmed and the panel stopped producing: its expected energy is 0 kWh.",
    # analyses stored under the Session 14 rules keep their stored effect
    "below_deadband": "No reduction of this panel's expected energy (affected area too small to matter).",
    "not_modelled": "Expected energy is not reduced: the effect of this condition cannot be estimated from a photo.",
}

# Session 15: the APPROVED fixed descriptions shown below the damage percentage (exact wording; X = the affected
# share of the panel surface). Do not change them without the project owner's approval.
DAMAGE_DESCRIPTIONS: dict[str, str] = {
    "Clean": "No damage detected.",
    "Dusty": "{pct}% of the panel surface is affected by dust.",
    "Bird Droppings": "{pct}% of the panel surface is affected by bird droppings.",
    "Physical Damage": "{pct}% of the panel surface is physically damaged.",
    "Electrical Fault": "Electrical fault detected.",
}
MSG_FAULT_CONFIRM_NOT_ALLOWED = ("Only the current Electrical Fault result can be confirmed. Analyse the panel again if "
                                 "its condition changed.")
MSG_FAULT_CONFIRM_STOPPED_REQUIRED = "Confirm that the panel has stopped producing energy."
MSG_INSPECTION_NOT_FOUND = "Inspection not found."

# Session 16: recommendations follow the DAMAGE PERCENTAGE (never the confidence): only above
# photo_assessment.action_threshold_pct (5 %). Clean and 5 % or less: no recommendation. Electrical Fault has no
# percentage and keeps its recommendation (PANEL_INSPECTION_RECOMMENDATIONS).
DAMAGE_RECOMMENDATIONS: dict[str, str] = {
    "Dusty": "Panel needs cleaning.",
    "Bird Droppings": "Panel needs cleaning.",
    "Physical Damage": "Technician inspection required.",
}
# Session 16: the alert of a Physical Damage result above the threshold names the panel. One active alert per panel;
# a later Clean analysis of that panel resolves it.
PHYSICAL_DAMAGE_PANEL_ALERT: dict[str, str] = {
    "priority": "High",
    "title": "Physical Damage Detected on Panel {panel}",
    "description": ("The system detected physical damage on Panel {panel} ({pct}% of the panel surface) with "
                    "{confidence}% confidence."),
    "recommendation": "Arrange an inspection by a qualified technician.",
}
MSG_PANEL_NUMBER_INVALID = "Choose a panel number from 1 to {count}."
