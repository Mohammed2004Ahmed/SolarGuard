# SolarGuard – Master Specification for Claude Code

*Smart Solar Panel Monitoring and Dust & Fault Detection System · Graduation project · Master version 2.0 · 7 December 2026*

This document merges `SPEC.md` (version 1.0, sections 0–15, the base reference) with the "Merge Notes, version 2" (additions, corrections and decisions). Where the two disagree, the later and clearer decision is applied and the replaced instruction is removed. Anything that could not be settled is listed in §17 Unresolved Items. The two original files are not modified.

Section numbers follow the original SPEC (§0–§15). New material is in §5.7 (Demo Dataset and replaceability contract), §12 (two phases, 13 sessions), §16 (testing protocol) and §17 (Unresolved Items).

---

## 0. How to use this document

1. Save this file as `SOLARGUARD_MASTER_SPEC.md` in `Design and Documentation/Project Requirement/` (next to the original `SPEC.md`). The project root is `Solar_Guard/` (see §4.2). Start Claude Code in the project root.
2. **Setup and Phase 0 (discovery) are already finished.** Do not repeat them, and do not inspect the energy dataset again (its results are recorded in §5.2.1). Development starts at Session 1 (§12).
3. Paste this starter message into Claude Code: "Read SOLARGUARD_MASTER_SPEC.md completely. Execute Session 1 only. Do not start Session 2 until I confirm. After every session update PROGRESS.md."
4. After each session: read the report, run the tests in §16, and only then tell Claude Code to continue. The confirmation message after a passed session is: "Session N passed my tests. Commit the work with the message Session N done."

### 0.1 Files the human provides

| Path (relative to `Solar_Guard/`) | Content |
| --- | --- |
| `Design and Documentation/Project Requirement/SPEC.md` | The original specification (kept unchanged) |
| `Design and Documentation/Project Requirement/SOLARGUARD_MASTER_SPEC.md` | This file |
| `Design and Documentation/UI_UX_Screens/Login` | Reference Login screen |
| `Design and Documentation/UI_UX_Screens/Login_bg` | Wide solar-field photo, used on the left side of Login |
| `Design and Documentation/UI_UX_Screens/Sidebar_bottom` | Single tilted solar panel photo, used at the bottom of the sidebar |
| `Design and Documentation/UI_UX_Screens/Dashboard`, `Energy_monitoring`, `Alerts`, `Reports`, `Settings` | Reference screens |
| `Design and Documentation/UI_UX_Screens/Panel_inspection` | The approved revised Panel Inspection layout (content area only; the sidebar and top bar are the shared ones) |
| `Data/Dataset/Energy_dataset` | The energy dataset (the actual file is `Yulara_2025.csv`) |
| `Data/Raw_images/<Class>/` | Panel photos, one folder per class (five classes, 73 images, see §4.2) |

File names in the table have no extension; the real files have one (jpg, png, …). Detect extensions automatically. There is no Profile screen (the Profile page was removed; its functions live in Settings).

---

## 1. Working rules for Claude Code

1. Implement only what this document states. No extra pages, cards, charts, filters, buttons or features.
2. The design images are visual references. Numbers inside them are illustrative: never hardcode them in UI components. When an image and this text disagree, this text wins.
3. Never fabricate data and never present demo data as real. Everything displayed comes from the database (through the backend) or the models. If a value is unavailable, show N/A or the exact empty-state message given here. Two sources of non-measured data are allowed and must stay documented and labelled: (a) in Phase 1 only, the central **Demo Dataset** of §5.7, flagged `is_demo` in the data layer; (b) in Phase 2, the dataset replay of §5.2.3, documented as a simulation. Random values written inside UI components are forbidden at all times.
4. Inspect before assuming. Never assume dataset columns, units, time zones or file formats. Phase 0 already inspected the energy dataset (§5.2.1): do not inspect it again. Inspect anything new before relying on it.
5. Work session by session (§12). At the end of each session stop, update `PROGRESS.md` (what is done, files touched, how it was verified, open issues, and what was NOT finished or was skipped) and wait for the human. End every session report with a section titled "How to test this session" giving the exact commands.
6. Put business logic in small pure functions with unit tests: capacity formula, drop bands, status functions, loss calculation, date validation, report aggregation, number formatting, filename classification.
7. Keep tunable numbers (thresholds, tariffs, panel wattage, polling interval, data source switch) in `config/config.yaml`, never inside code.
8. All UI text is English, exactly as written in this document.
9. Do not alter the approved Sidebar and Top Bar on any internal page.
10. Security basics: hash passwords, use the ORM (no string-built SQL), validate every upload (type and size), commit no secrets.
11. If a requirement is impossible or contradictory, stop and ask the human with concrete options. Do not silently choose. Small implementation details that this document does not cover are yours to decide; record them in `docs/ASSUMPTIONS.md`.
12. Keep dependencies minimal and pinned (requirements.txt, package.json).
13. Store timestamps in UTC. Display times and compute day boundaries in the Asia/Amman time zone.
14. Software only. Do not design hardware, sensors or circuits.
15. Do not describe the Phase 1 filename classification as artificial intelligence, and do not present its confidence value as a model output, in any UI text or documentation.
16. Replaceability (§5.7) is a hard requirement of Phase 1: moving from demo data to real data and from the filename classifier to the trained model must not change any layout, text, colour or button.

---

## 2. Product overview

SolarGuard monitors the performance of a solar system, compares actual with expected energy, detects abnormal drops, classifies panel photos, and produces a combined diagnosis with recommendations and an estimated financial loss in Jordanian dinar (JOD).

**Three analytical models**

1. **Prediction Model** – expected energy output.
2. **Anomaly Detection** – compares actual with expected energy and detects abnormal drops (rule-based, see §5.4).
3. **Image Classification Model** – classifies a panel photo into exactly one of: Clean, Dusty, Bird Droppings, Physical Damage, Electrical Fault.

**Decision Engine** – a rule-based module that combines the model outputs into: overall system status (Normal, Warning, Critical), alerts, recommendations and the financial loss.

**Pages:** Login, Dashboard, Energy Monitoring, Panel Inspection, Alerts, Reports, Settings. One demo user only. No registration. There is no Profile page.

Not every function must use AI: use ordinary programming wherever it is enough (anomaly rules, status logic, loss calculation, reports, PDF).

---

## 3. Fixed decisions (do not reopen)

| # | Decision |
| --- | --- |
| D1 | There is no voltage data, so there is no voltage alert. A Low-priority "Minor Performance Drop" alert generated from small real energy drops replaces it. |
| D2 | Alert priority by type: Dusty = Medium, Bird Droppings = Medium, Physical Damage = High, Electrical Fault = High, Clean = no alert. Energy-drop alerts follow D7. |
| D3 | Lost-energy cost uses one fixed JOD/kWh rate per tariff type, kept in config. Placeholder values: Subsidized 0.072, Non-Subsidized 0.164, each marked `TODO(verify)` in the config file; the human must verify them against the Energy and Minerals Regulatory Commission tariff table or a real bill. |
| D4 | Each successful analysis stores one inspection row (class, confidence, time, user). No image file is stored. Failed analyses are not stored. |
| D5 | Web application. Take Photo is a file input with the `capture` attribute (opens the camera on phones, falls back to the file chooser on desktop). No webcam streaming UI. |
| D6 | One seeded demo user with a hashed password. Email is read-only. The session token lives in sessionStorage and expires after 8 hours. A new password must have at least 6 characters. Change Password stays fully functional (activated in Session 12). |
| D7 | Daily drop thresholds: below 10% = no case; 10% to below 25% = Low; 25% to below 40% = Medium; 40% or more = High. Effective lowest threshold = the larger of 10% and the measured daily-total error of the prediction model (§5.4). One day equals one case. |
| D8 | System status = the worst of the energy status and the image status, computed by ONE shared function used by Dashboard (window: last 24 hours) and Reports (window: selected period). Order: Normal < Warning < Critical. |
| D9 | In Phase 2 a real measured PV dataset (`Yulara_2025.csv`, 366 days) is replayed as a simulated live feed. Values are stored per kWp and multiplied by the current system capacity when read. The Settings location is stored and displayed only; it does not change the data. |
| D10 | Every non-Clean analysis creates its own alert. Only technical duplicates are prevented (§5.6). |
| D11 | The frontend polls every 30 seconds. Automatic updates apply only to Dashboard, the bell counter and the Alerts list. Polling is activated in Session 12; before that, data refreshes when a page opens and right after the user's own actions. |
| D12 | Logout confirmation text: "Are you sure you want to log out?" with the buttons OK and Cancel. |
| D13 | **Demo Dataset until Session 10.** In Phase 1 and until Session 10 the data source for energy values is a single, central, organised Demo Dataset (§5.7). Real energy data replaces it in Session 10 by switching `data_source` from `demo` to `real`, with no change to any screen. |
| D14 | **Phase 1 classification and confidence.** Phase 1 classifies a photo from its file name (§5.5). The confidence shown is a fixed value per class, as in the design (for example 92%), stored in the Demo Dataset (not in UI code) and flagged `is_demo`. It is not shown as "N/A". |
| D15 | **Energy dataset already inspected.** The inspection of the energy dataset is finished and must not be repeated (§5.2.1). The data source stays the Demo Dataset until Session 10; the dataset is cleaned and used for the prediction model in Session 7. |
| D16 | **Image model approach.** The image dataset is small (73 photos). The trained model uses a frozen pre-trained network as feature extractor with a simple classifier on top, image augmentation and cross-validation (not a 70/15/15 split). Reported accuracy is an estimate on little data (§5.5). |
| D17 | **Alert deletion is delivered in Session 4** (Phase 1), with a confirmation dialog. |
| D18 | No "probable cause" output exists in the Decision Engine (agreed decision, §15.4). |

Assumptions made by the specification author without asking the human are listed in §13. Keep them, and copy them into `docs/ASSUMPTIONS.md`.

---

## 4. Technology stack and repository layout

### 4.1 Technologies

```
Frontend   React
           builds the user interface and the screens
              ⬇⬆
Backend    Python + FastAPI
           system logic, API, data processing and the AI models
              ⬇⬆
Database   SQLite
           stores system data, settings and alerts
```

**Development tools:** Node.js (installed), Git (installed). **Python is also required** (backend and models) and was not listed among the installed tools: it must be installed before Session 1; version 3.11 is suitable for TensorFlow.

**Frontend:** React 18, Vite, React Router, Tailwind CSS, Recharts (doughnut and line charts). Desktop-first layout (16:9), usable on a phone browser.

**Backend:** Python (3.11, or a version supported by the TensorFlow release you pin), FastAPI, SQLAlchemy 2, Pydantic, SQLite, bcrypt, PyJWT, python-multipart, APScheduler (replay scheduler), ReportLab (PDF, pure Python).

**ML:** TensorFlow/Keras (image model, MobileNetV2 feature extractor), scikit-learn, pandas, numpy, joblib, Pillow.

**Tests:** pytest for backend and engine logic.

**Training environment:** training scripts must run both locally and in Google Colab (free GPU). Provide a short `ml/README.md` with Colab steps.

### 4.2 Folder structure

The human created these folders; Claude Code builds `backend`, `frontend`, `models`, `config`, `docs` and `PROGRESS.md` beside them (inside `Solar_Guard/`).

```
Solar_Guard/
├── Design and Documentation/
│   ├── Project Requirement/
│   │   ├── SPEC.md
│   │   └── SOLARGUARD_MASTER_SPEC.md
│   └── UI_UX_Screens/
│       ├── Login
│       ├── Login_bg
│       ├── Sidebar_bottom
│       ├── Dashboard
│       ├── Energy_monitoring
│       ├── Panel_inspection
│       ├── Alerts
│       ├── Reports
│       └── Settings
│
├── Data/
│   ├── Dataset/
│   │   └── Energy_dataset            (file: Yulara_2025.csv)
│   │
│   └── Raw_images/
│       ├── Clean/              (Clean_1 ... Clean_25)
│       ├── Dusty/              (Dusty_1 ... Dusty_10)
│       ├── Bird_Droppings/     (Bird_Droppings_1 ... Bird_Droppings_10)
│       ├── Physical_Damage/    (Physical_Damage_1 ... Physical_Damage_13)
│       └── Electrical_Fault/   (Electrical_Fault_1 ... Electrical_Fault_15)
│
├── config/config.yaml
├── backend/app/{api,core,db,engine,services,schemas}   backend/tests
├── frontend/src/{pages,components,api,hooks,utils}
├── ml/energy/  ml/images/  ml/README.md
├── models/   (image_classifier.keras, class_names.json, energy_model.joblib, *_metrics.json, dataset_stats.json)
├── docs/DATA_REPORT.md  docs/ASSUMPTIONS.md  docs/LIMITATIONS.md
├── PROGRESS.md  README.md
```

The prepared-data folders (energy prepared data and any image working folders) are created by Claude Code under `Data/`.

**Path replacements (the original SPEC paths no longer apply):**

| Old path in SPEC.md | Path to use |
| --- | --- |
| `design/` | `Design and Documentation/UI_UX_Screens/` |
| `design/login.png` … `settings.png` | `Login`, `Login_bg`, `Sidebar_bottom`, `Dashboard`, `Energy_monitoring`, `Panel_inspection`, `Alerts`, `Reports`, `Settings` |
| `SPEC.md` (root) | `Design and Documentation/Project Requirement/SPEC.md` (and this master file) |
| `data/energy_raw/` | `Data/Dataset/` |
| `data/images_raw/<class>/` | `Data/Raw_images/<class>/` |
| `data/energy_prepared/`, `data/images/` | created under `Data/` by Claude Code |

**Image dataset facts:** 73 photos: Clean 25, Dusty 10, Bird Droppings 10, Physical Damage 13, Electrical Fault 15. The file names contain the words clean, dust, bird, physical, electrical, so a class can be read from the name in Phase 1.

### 4.3 config/config.yaml must contain at least

- `data_source: demo` (allowed values `demo` or `real`; `real` answers "not available yet" until Session 10 and never returns invented data).
- `timezone: Asia/Amman`, `panel_watts: 550`, `panel_count: {min: 5, max: 100, default: 16}`, `default_location: "Amman, Jordan"`, `default_tariff_type: Subsidized`.
- `tariffs_jod_per_kwh: {Subsidized: 0.072, Non-Subsidized: 0.164}` with the `TODO(verify)` comments.
- `drop_thresholds_pct: {low: 10, medium: 25, high: 40}`, `min_expected_kwh_per_kwp_for_evaluation: 0.1`.
- `replay: {backfill_days: 400, tick_seconds: 60, alert_backfill_days: 7}`.
- `session_hours: 8`, `poll_seconds: 30`, `min_password_length: 6`, `upload_max_mb: 10`, `avatar_max_mb: 2`.
- `daylight_irradiance_min_wm2: 10`.
- Image-set rules: minimum 5 images per class (stop if lower), warn if a class has fewer than 10.

---

## 5. Data, models and engine

### 5.1 Terms

- **kWp** = installed capacity. `capacity_kwp = panel_count × 550 ÷ 1000` (5 panels = 2.75, 16 panels = 8.8, 20 panels = 11, 100 panels = 55). The value is computed, read-only, and also stored when settings are saved.
- **Per-kWp value** = energy in kWh divided by capacity in kWp. The database stores per-kWp values; the API multiplies by the current capacity, so changing the panel count rescales the whole history (documented limitation). This holds for both demo and real data.
- **Case** = one closed calendar day (Asia/Amman) whose actual energy is below expected energy by at least the effective lowest threshold.

### 5.2 Energy dataset

#### 5.2.1 Inspection results (finished, for reference only; do not repeat)

| Item | Result |
| --- | --- |
| Size and duration | 105,466 rows, every 5 minutes, from 2025-01-01 to 2026-01-01 (366 days), no duplicate timestamps |
| Production column | `3050_Total_Site_PV_Generation_Active_Power` (kilowatt; negative values at night are treated as zero) |
| Irradiance column | `3052_Environment_DG_Weather_Station_Global_Horizontal_Radiation`; fallback `3052_Environment_DG_Weather_Station_Pyranometer_1` |
| Temperature column | `3052_Environment_DG_Weather_Station_Weather_Temperature_Celsius` |
| Error code | 99999.9 in about 16% of irradiance values; any value below −20 or above 1300 is treated as missing |
| Gaps | about 12.3% of rows have no irradiance after filling from the fallback gauge |
| Valid day | a day is evaluated if irradiance and production are available for at least 70% of the 06:00–18:00 intervals (about 320 of 366 days) |
| Rated capacity | not in the file; use the value in `SOURCE.txt` if it exists, otherwise the fallback: the 99th percentile of the cleaned production (about 1,106 kW) |
| Expected quality (first trial) | R² about 0.83, daily error about 15% |

Because coverage is 366 days (not under 365), irradiance and temperature exist, and the rated capacity has a defined fallback, none of the "stop and ask" conditions of the original Phase 0 applies. Record these results in `docs/DATA_REPORT.md` if that file does not already contain them.

#### 5.2.2 Normalisation (Session 7)

`actual_kwh_per_kwp = power_kW ÷ rated_kWp × interval_hours` (interval = 5 minutes). Treat negative power as zero. Remove physically impossible values (values far above rated capacity, invalid sensor values) from model training, but keep genuine dips in the replayed data because they are what the anomaly logic must detect.

#### 5.2.3 Replay (Phase 2, simulated live feed)

Activated when `data_source` becomes `real` (Session 10).

**Replay mapping.** For each calendar date D, choose a source day among the valid days (§5.2.1): use the dataset day with the same month and day (nearest available; for a missing 29 February use 28 February; if several years existed use the most recent one); if the dataset has fewer days than needed, cycle through the available days using `D.toordinal() mod N`. Store `source_day` on every row for traceability.

**Backfill.** On first start, create readings for every interval of every date from `today − backfill_days` through yesterday. Compute and store the expected value of each reading with the prediction model.

**Live ticks.** Every `tick_seconds`, insert today's readings whose local timestamp is not later than now, so that Today's Production grows through the day. Everything must be idempotent: unique constraint on the reading timestamp, no duplicates after restarts.

**Day closing.** When a local day ends (and on startup for any missed day), compute the daily result, the anomaly case and the alert (§5.4, §5.6).

This replay is a documented simulation of a sensor feed, because hardware is out of scope. Describe it in `docs/LIMITATIONS.md`.

### 5.3 Prediction model (Session 7)

- **Target:** actual power per kWp per interval, daylight intervals only (irradiance above `daylight_irradiance_min_wm2`); outside daylight the expected value is 0.
- **Features:** irradiance, temperature, sine and cosine of hour of day, sine and cosine of day of year.
- **Training data:** the cleaned `Yulara_2025.csv` (§5.2), quality-filtered (exclude outages: high irradiance with near-zero power, and invalid sensor values). Document the filter in `docs/DATA_REPORT.md`.
- **Split:** chronological 70% train, 15% validation, 15% test. No shuffling, no target leakage.
- **Candidates:** a linear baseline on irradiance and temperature, RandomForestRegressor, HistGradientBoostingRegressor. Select by validation RMSE.
- **Report on the test set:** MAE, RMSE, R², and `daily_mape` = mean absolute percentage error of daily totals. Save to `models/energy_metrics.json`; save the model to `models/energy_model.joblib`. The first trial gave R² about 0.83 and a daily error about 15%; a large difference from these numbers needs an explanation.
- **Runtime meaning:** expected energy is a weather-informed estimate using each interval's measured irradiance and temperature (no forecast). State this in `docs/LIMITATIONS.md`.
- Because of the daily error, the effective lowest drop threshold may become about 15% instead of 10% (§5.4).

### 5.4 Daily results and anomaly detection (rule-based, Session 9)

For every closed day: `expected` and `actual` are the sums of per-kWp values. `drop_pct = max(0, (expected − actual) ÷ expected × 100)`. Skip the evaluation (store NULL) when expected is below `min_expected_kwh_per_kwp_for_evaluation`, and for days that are not valid (§5.2.1).

`effective_low = max(config low, daily_mape from energy_metrics.json)`. Assign the band: below effective_low = none; effective_low to below medium = Low; medium to below high = Medium; high or more = High. Fail startup with a clear message if `effective_low` is not below `medium`.

Store one `anomaly_cases` row per day with a band. Never create two cases for the same date.

### 5.5 Image classification

**Classes (display names, fixed order):** Clean, Dusty, Bird Droppings, Physical Damage, Electrical Fault. Map the raw folder names `Clean`, `Dusty`, `Bird_Droppings`, `Physical_Damage`, `Electrical_Fault` to these display names in `models/class_names.json`.

#### 5.5.1 Phase 1 – temporary classification from the file name (Session 4)

Used instead of a trained model so that Panel Inspection is fully working and demonstrable.

1. The user selects a solar panel photo.
2. The system reads the file name (for example `dusty_1.jpg`) and derives the class from it.
3. It shows the class, the recommendation, and a confidence that is a fixed value taken from the Demo Dataset (D14), flagged `is_demo`.

Rules:

- Keywords, case-insensitive: `clean`, `dust`, `bird`, `physical`, `electrical`.
- A name that matches none of them returns "Analysis failed. Please try again." and stores nothing.
- Keep the classification behind the single `ImageClassifier` interface (§5.7), so the page never knows where the number comes from.

#### 5.5.2 Phase 2 – trained model (Session 8)

- **Training data:** the photos in `Data/Raw_images/` (73 photos), and other photos if needed. The idea of training on more than 800 photos or on a large public set is cancelled.
- **Method (for this small set):** a frozen pre-trained MobileNetV2 (ImageNet, 224×224 input) used as feature extractor, with a simple classifier on top; data augmentation (flip, small rotation, brightness change); **cross-validation instead of a 70/15/15 split** (use a stratified fold count suitable for the smallest class and record it in `docs/ASSUMPTIONS.md`). Class weights if classes are imbalanced.
- **Evaluation:** cross-validated accuracy (mean and standard deviation), per-class precision, recall and F1, and the confusion matrix image. Save `models/image_metrics.json` and `models/image_confusion_matrix.png`. Report honestly; state that the accuracy is an estimate on little data and may be optimistic. An accuracy of 100% is suspicious: check for leakage between near-identical photos.
- **Set-size rules:** at least 5 photos per class (stop and ask if fewer); warn the human if a class has fewer than 10.
- **Dataset statistics:** write `models/dataset_stats.json` with the number of training photos per class and the total (it feeds the Dashboard doughnut); with the current set it must match 25, 10, 10, 13, 15 (total 73).
- **Inference:** resize and preprocess exactly as in training, output one class (top-1) and confidence = its probability. It replaces the file-name classification and the fixed confidence behind `ImageClassifier`; the actual confidence appears in the same place and design, with no other change. Classification must take under two seconds.
- Scripts run locally and in Colab; one command retrains.

### 5.6 Decision Engine (`backend/app/engine`, Session 9; inspection alerts exist from Session 4)

Pure functions with unit tests: `band_for_drop`, `energy_status(window)`, `image_status(window)`, `overall_status(window)`, `alert_for_inspection`, `alert_for_energy_case`, `financial_loss`.

**Energy status of a window.** Windows of at least one day: the highest band among the closed days in the window (none or Low = Normal, Medium = Warning, High = Critical). The 24-hour Dashboard window: compute `drop_pct` over all readings of the last 24 hours (expected vs actual sums) and map it with the same bands.

**Image status of a window.** The worst result among inspections in the window: Clean = Normal; Dusty and Bird Droppings = Warning; Physical Damage and Electrical Fault = Critical; no inspections = Normal.

**Overall status** = the worse of the two. It is independent of how many alerts are active, so it can be Warning or Critical with zero alerts.

**Financial loss.** `daily_loss_jod = max(0, expected_kwh − actual_kwh) × tariff_rate`, where kWh = per-kWp value × current capacity, and the rate comes from the saved tariff type. A period's loss is the sum of its daily losses. Today's loss uses today's readings so far. A surplus never produces a negative loss and never offsets another day.

**Alert generation.**

- *Inspection alerts:* every successful analysis whose class is not Clean creates one alert immediately.
- *Energy alerts:* created when a day closes and has a case, only for dates within `alert_backfill_days` of today (older historical cases are stored for Reports but do not create alerts, so the first start does not flood the Alerts page).
- *Technical duplicate protection:* the analyze request carries a client-generated request id and the Analyze button is disabled while running; energy alerts use the unique key `energy:<date>`.
- An alert row is never created if saving the inspection or case failed.

**Alert content (title / description / recommendation):**

| Source | Priority | Title | Description | Recommendation |
| --- | --- | --- | --- | --- |
| Dusty | Medium | Panel Dust Accumulation Detected | The system detected a dusty panel with {confidence}% confidence. | Clean the panels to restore optimal performance. |
| Bird Droppings | Medium | Bird Droppings Detected | The system detected bird droppings on a panel with {confidence}% confidence. | Clean the affected area of the panel. |
| Physical Damage | High | Physical Damage Detected | The system detected physical damage on a panel with {confidence}% confidence. | Arrange an inspection by a qualified technician. |
| Electrical Fault | High | Electrical Fault Detected | The system detected a possible electrical fault with {confidence}% confidence. | Arrange an electrical inspection. |
| Energy, Low | Low | Minor Performance Drop | Actual energy was {drop}% lower than expected on {date}. | Monitor the system for further changes. |
| Energy, Medium | Medium | Performance Drop Alert | Actual energy was {drop}% lower than expected on {date}. | Check for shading, dust or panel issues. |
| Energy, High | High | Critical Performance Drop | Actual energy was {drop}% lower than expected on {date}. | Inspect the system immediately for faults or heavy soiling. |

Confidence and drop use one decimal place.

**Recommendation texts by class (three sets, use exactly):**

| Class | Panel Inspection result | Reports |
| --- | --- | --- |
| Clean | The panel is in good condition and does not require any action. | No action required. |
| Dusty | Cleaning the panel to remove accumulated dust is recommended. | Clean the solar panels. |
| Bird Droppings | Cleaning the affected area is recommended. | Clean the affected panel area. |
| Physical Damage | Inspection by a qualified technician is recommended. | Arrange an inspection by a qualified technician. |
| Electrical Fault | An electrical inspection is recommended. | Arrange an electrical inspection. |

### 5.7 Demo Dataset and replaceability contract (new; designed in Phase 1, verified in Session 10)

Moving the screens from demo data to real data must not change any design, text or button. Phase 1 must therefore be built so that this works; if the screens read demo data directly, they would have to be rewritten in Phase 2.

**Demo Dataset.** One central, organised dataset that supplies every shared screen (Dashboard, Energy Monitoring, Alerts, Reports, Panel Inspection). It is stored and read through the backend, not written inside UI components, and its values are consistent across screens.

**Demo Data Source Priority**

| # | Rule |
| --- | --- |
| 1 | Use the real data in the `Data` folder where it exists in a usable form (the photo folders; the doughnut counts come from them). Energy data was already inspected and its source stays the Demo Dataset until Session 10. |
| 2 | Create a central, clear Demo Dataset for whatever is missing, for presentation only. |
| 3 | Random values inside UI components are forbidden. |
| 4 | Logical consistency between Dashboard, Energy Monitoring, Alerts, Reports and Panel Inspection: no contradictions. |
| 5 | One dataset feeds all shared screens (single source). |
| 6 | Organise it so it is replaced later by real data without redesign or rewriting. |
| 7 | Distinguish demo data from measured readings and from model predictions (the `is_demo` flag in the data layer). |
| 8 | Readable and logical values from the design images may be used, only inside the Demo Dataset and never inside UI components. |
| 9 | Never invent readings of physical devices and never claim that a real model produced demo results. |

**What Phase 1 must guarantee**

1. The screens never read demo data directly; they ask the backend for everything.
2. The response shape is fixed: demo data arrives with exactly the same fields that real data will use (expected and actual energy, status, loss, and so on). Demo values are also stored per kWp, so changing the panel count or tariff in Settings changes the dependent numbers.
3. One switch in the config file, `data_source: demo` or `real`, so no page code changes.
4. The classifier sits behind one interface, `ImageClassifier`, which returns class and confidence. In Phase 1 it returns the class from the file name and the fixed confidence from the Demo Dataset (flagged `is_demo`). In Phase 2 it returns the real probability. The page shows the number it receives without knowing its source.
5. Pages handle missing values (N/A), because real data has gaps.

**What may change at replacement (expect it):** the numbers on the screens will change, and the status may change (Normal or Warning) because real data is not designed to look perfect; the first trial prediction error is about 15%, so the lowest alert threshold may become about 15% instead of 10%; the image-model confidence rests on 73 photos, so it is an estimate and may be exaggerated (say so in the project report).

---

## 6. Database (SQLite through SQLAlchemy)

Use the ORM and create tables on startup (migrations optional). All times UTC.

| Table | Main columns |
| --- | --- |
| users | id, email (unique, stored lower-case, compared case-insensitively), password_hash, name, phone, avatar_path, created_at |
| system_settings | user_id, panel_count, capacity_kwp, location, tariff_type, updated_at |
| energy_readings | ts_utc (unique), local_date, source_day, expected_kwh_per_kwp, actual_kwh_per_kwp, irradiance, temperature |
| daily_results | date (unique), expected_kwh_per_kwp, actual_kwh_per_kwp, drop_pct (nullable), band |
| anomaly_cases | date (unique), drop_pct, band |
| inspections | id, user_id, class, confidence, created_at |
| alerts | id (UUID), user_id, source (image or energy), dedupe_key (unique, nullable), priority, title, description, recommendation, created_at |
| report_snapshots | id (UUID), user_id, payload_json, created_at (deleted after 24 hours) |
| meta | key, value (for example `change_version`, replay state) |

Records that originate from the Demo Dataset (demo energy values, demo inspections and alerts, the fixed confidence) carry an `is_demo` flag in the data layer (§5.7), so they can be told apart from measured readings and model results.

**Seeding on first start:** demo user `admin@solarguard.com`, password `123456` (bcrypt hash), name Mohammed Ahmed, phone empty, default avatar icon, and system_settings from config defaults (16 panels = 8.8 kWp, "Amman, Jordan", Subsidized). The Demo Dataset also seeds at least one alert so that Alerts is not empty in Phase 1.

**change_version:** an integer in `meta` incremented whenever readings, alerts, inspections or settings change. It powers the polling endpoint (built in Session 1; used by the frontend polling from Session 12).

---

## 7. Backend API (all JSON under /api; everything except login needs the Bearer token)

| Method and path | Purpose |
| --- | --- |
| POST /auth/login | Verify credentials, return token (8 h) and user |
| GET /auth/me | Current user (name, email, avatar url) for the top bar |
| GET /changes | `{version}` for polling |
| GET /dashboard | All Dashboard card data in one response; each card may be null or carry an error without failing the others |
| GET /energy/last7days | Last 7 closed days: per-day expected and actual (kWh), totals, difference, status message |
| POST /inspections/analyze | Multipart image + request id; returns class, confidence, recommendation; stores the inspection and the alert |
| GET /alerts | Alerts newest first, plus the active count |
| DELETE /alerts/{id} | Delete one alert; returns the new count |
| POST /reports/generate | Body: `{period: 30 or 60 or 90}` or `{from, to}`; validates dates; returns the report and a snapshot id |
| GET /reports/{snapshot_id}/pdf | Render the PDF from the stored snapshot only (never recalculate) |
| GET and PUT /settings/system | Panel count, location, tariff type; capacity computed server-side |
| GET and PUT /settings/account | Name, phone (email is never writable) |
| POST /settings/account/avatar | Upload a profile photo |
| POST /settings/password | Current, new, confirm |

Validate everything on the server (panel count integer 5–100, location in the allowed list, tariff type in the allowed list). Return clear error messages; the frontend never trusts its own validation alone. The endpoints are delivered with their sessions (§12): account, avatar and password endpoints in Session 12; report generation with period selection and PDF in Session 11 (in Phase 1 the Reports page shows the default Last 30 Days report only).

---

## 8. Global UI and navigation

**Visual identity.** Follow the reference images: dark-navy sidebar, white cards with soft rounded corners, blue as the primary action colour, yellow accent in the logo. Keep spacing, fonts and icons consistent on every page. Desktop (16:9) first; the pages must remain usable in a phone browser (below roughly 900 px width the sidebar is hidden by default and opens as an overlay, A15).

**App start.** The app opens directly on Login. No splash screen. Any internal route without a valid session redirects to Login. A successful login goes straight to Dashboard.

**Sidebar (identical on every internal page).**

- Top: the SolarGuard logo with "Solar" in white and "Guard" in yellow. The tagline "Monitor • Detect • Protect" is not shown in the sidebar.
- Items in this order: Dashboard, Energy Monitoring, Panel Inspection, Alerts, Reports, a thin gray divider, Settings, Logout.
- Bottom: the panel photo `Sidebar_bottom`.
- Only the item of the current page is highlighted. Do not add badges or labels such as "Active".
- The sidebar can be hidden and shown again (see Top Bar). It is visible by default.

**Top Bar (identical on every internal page).**

- Left: a button that hides and shows the sidebar.
- Right: the notification bell with the number of active alerts (click opens Alerts); the profile photo; the user name ("Mohammed Ahmed" initially, from the account); a dropdown arrow.
- The email is never shown under the name.
- Clicking the name or photo opens a dropdown with two items: About and Help. Choosing either shows the message "This feature is under development." and nothing else: no navigation, no other function.
- The page title, icon and description sit below the Top Bar, never inside it.

**Logout.** Clicking Logout opens a confirmation dialog with the text "Are you sure you want to log out?" and exactly two buttons: **OK** (clear the session and go to Login) and **Cancel** (close the dialog and stay).

**Session.** The token is kept in sessionStorage and expires after 8 hours. Refreshing the page keeps the user signed in. Closing the tab or browser ends the session. A 401 response clears the session and redirects to Login. "Remember Me" is visual only.

---

## 9. Pages

### 9.1 Login

**Design.** Desktop 16:9. Left side: the solar-field photo `Login_bg`. Right side: the form panel, separated from the photo by a curved edge exactly as in the `Login` reference. The logo contains a sun, a tilted solar panel and a green arc, with "SolarGuard" and the line "Monitor • Detect • Protect" between two thin rules. Rebuild everything with real UI elements and keep colours, fonts, icons and spacing from the reference. Never use the whole reference image as a background and never redesign it.

**Form.** Email field (envelope icon, placeholder "Email Address"); Password field (lock icon, placeholder "Password", eye icon that toggles visibility, hidden by default); Remember Me checkbox (visual only); the link "Forgot Password?"; the Login button (with the login icon); a divider; "Don't have an account?" with the link "Register".

**Behaviour.**

- When the screen first opens, show no validation or error messages.
- On Login, validate and show messages directly under the relevant field: empty email → "Email is required."; empty password → "Password is required."; wrong format → "Please enter a valid email address."
- Then check the credentials against the single demo account. If they do not match, show "Invalid email or password." under the Login button.
- Correct credentials go directly to Dashboard. No loading indicator and no artificial delay (disabling the button while the request runs is allowed, without a spinner).
- Forgot Password and Register both show "This feature is under development." and do not navigate or create anything.
- Enter submits the form. Email comparison is case-insensitive.
- Demo account: `admin@solarguard.com` / `123456`. No registration. Login works through the backend from Session 1/2 on.

### 9.2 Dashboard

**Header:** blue round bolt icon, "Dashboard", "Real-Time Monitoring & Insights". Two columns as in the `Dashboard` reference; keep card order, sizes, spacing, colours and icons. Left column: System Status, Today's Production, Today's Financial Loss, Monthly Summary. Right column: Latest Alert, Panel Condition Distribution. Add no cards, charts or controls.

**System Status.** Shows Normal (green), Warning (amber) or Critical (red), taken from `overall_status` over the last 24 hours (D8). It does not depend on the number of alerts.

**Today's Production.** Expected (left) and Actual (right) in kWh with two decimals, for today so far (A1).

**Today's Financial Loss.** JOD with two decimals, with the red icon and direction shown in the design.

**Monthly Summary.** Exactly two values: "Monthly Production" (sum of actual kWh in the current calendar month, today included) and "Monthly Financial Loss" (sum of daily losses). No other statistics.

**Latest Alert.** The alert with the newest creation time: title, short description, priority, date and time (add priority and date/time inside the card without changing its size). "View Details →" goes to Alerts; there is no pop-up or detail page. With no alerts, show "No active alerts."

**Panel Condition Distribution.** A doughnut chart built from `models/dataset_stats.json`, which counts **training images only** (the photos used to train the image model; with the current set 25, 10, 10, 13, 15 = 73). Five classes with the design colours: Clean green, Dusty yellow, Bird Droppings blue, Physical Damage orange, Electrical Fault red. The legend shows the class name, the image count (whole number) and the percentage `count ÷ total × 100` with one decimal. The centre shows "Total Training Images" and the total. If the stats are missing or empty, show "No inspection data available yet." The "⋯" icon at the top right of this card only hides and shows the sidebar and offers no menu.

**Isolation.** If one card fails to load, show N/A or a short message inside that card only and keep the others working. If the backend is unreachable, show a clear error message.

**Phase 1 (Session 3):** all cards come from the Demo Dataset through the backend and are checked card by card against the reference; automatic polling starts in Session 12 (D11).

### 9.3 Energy Monitoring

**Header:** green bar-chart icon, "Energy Monitoring", "Track and compare solar energy production". The page always shows the last 7 closed days. No date picker and no period options.

**Summary cards.** Expected Energy (blue) and Actual Energy (green): totals for the 7 days in kWh with two decimals. Difference (red card as in the design): `Expected − Actual` in kWh and as a percentage of expected (one decimal), written as "X.XX kWh lower than expected (Y.Y%)" or "X.XX kWh higher than expected (Y.Y%)" with a down or up arrow.

**Chart "Last 7 Days Comparison".** A line chart with two lines, Expected (blue) and Actual (green); the horizontal axis shows the seven dates (for example "Nov 10"), the vertical axis is "Energy (kWh)"; hovering a point shows that day's value; a legend distinguishes the lines.

**Performance status banner** below the chart, using the energy status of the same 7 days (§5.6). Normal: "Performance is within normal range". Warning: "Performance is below the expected range". Critical: "Critical performance drop detected". Second line: "Actual production is X.X% lower than expected." (or "higher than expected", or "in line with expected" when the drop is 0). Keep the design position and style; use amber and red tints for Warning and Critical. Add no other elements.

The page loads its data when opened (no automatic refresh). With no data, show N/A in the cards, an empty chart and the message "No energy data available yet."

### 9.4 Panel Inspection

**Header:** blue camera icon, "Panel Inspection", "Upload a photo of your solar panel and let AI analyze its condition".

**Layout (approved revised design, `Panel_inspection`).** One content column. The upload card holds Take Photo (primary blue) and Choose from Gallery (outlined) at the top, a balanced preview area (limited height, image contained and never stretched), Replace and Delete buttons to the right of the preview, and a full-width Analyze Image button under the preview. The loading card and the result card appear below and have the **same width as the preview and the Analyze Image button**. The whole flow should fit a desktop screen without long scrolling.

**States.**

1. *Initial:* the two source buttons and an empty preview frame with the text "No image selected". No Replace, Delete or Analyze Image yet.
2. *Image selected:* preview, Replace, Delete and Analyze Image (enabled). Only one image at a time. Analysis never starts automatically.
3. *Analyzing:* after Analyze Image, disable the buttons and show the loading card: spinner, "Analyzing Image..." and "Please wait while our AI model processes the image".
4. *Result:* hide the loading card and show the result card: green check, thumbnail of the analysed image, the label "Classification", the class name (exactly one of the five), "Confidence Score" with one decimal and %, "Recommendation:" with the Panel Inspection text from §5.6, and the button **Analyze Another Image**.
5. *Analyze Another Image:* hide the previous result, clear the class, confidence and recommendation, clear the selected image and preview, and return to the initial state. A new analysis shows only its own result. Stored inspection records stay in the database (D4); there is no history section in the UI.

**Details.** Take Photo is a file input with `accept="image/*"` and `capture="environment"`; Choose from Gallery is a normal image file input; Replace opens the same chooser; Delete removes the selection without confirmation. Accept JPG, PNG and WEBP up to `upload_max_mb`; otherwise show "Please select a valid image file (JPG, PNG or WEBP, up to 10 MB)." If analysis fails, show "Analysis failed. Please try again." in the result area, keep the selected image, and store nothing.

**Phase 1 (Session 4):** the class comes from the file name with a fixed confidence from the Demo Dataset (§5.5.1, D14); a non-Clean result creates the alert of §5.6. Phase 2 (Session 8) swaps in the trained model behind the same interface.

### 9.5 Alerts

**Header:** bell icon in a rounded box, "Alerts", "Stay informed about any issues with your solar panels", and at the right a red pill "{N} Active Alerts" ("1 Active Alert" when N is 1).

**List.** Cards from newest to oldest by creation time. Each card has: a coloured left stripe and tinted background by priority (High red, Medium orange, Low blue); an icon (warning triangle, lightning bolt, info circle); a priority pill ("High Priority", "Medium Priority", "Low Priority"); the title; the description; a divider; a lightbulb with "Recommendation:" and its text; at the right a calendar icon with the date ("Nov 16, 2026") and time ("02:30 PM", Asia/Amman); and a trash icon.

**Delete.** The trash icon opens a dialog "Are you sure you want to remove this alert?" with exactly two buttons: **Yes** and **Cancel**. Yes sends the delete request; on success the card disappears and the page counter and the bell counter update; on failure the card stays and the message "Failed to remove the alert. Please try again." appears. Cancel changes nothing. Deleting one alert never affects the others.

**Rules.** Alerts are stored and survive refresh and logout. Opening or leaving the page never hides or deletes anything. The counter equals the number of stored (not deleted) alerts, never a fixed number. No Mark as Read, no Mark All as Read, no filters, no history, no charts, no detail page. Empty state: "No alerts at the moment." Load failure: "Failed to load alerts." The list and counters refresh through the polling in §10 (from Session 12).

**Phase 1 (Session 4):** the page is fully active with at least one alert, and deletion after confirmation works.

### 9.6 Reports

**Header:** document icon, "Reports", "View and analyze your solar system performance and insights"; the Download PDF button sits at the top right, as in the `Reports` reference. Add no charts, photographs, report history or print button.

**Period bar.** Calendar icon and "Report Period:", the options Last 30 Days, Last 60 Days, Last 90 Days and Custom Period, the fields From and To (visible as in the design, enabled only when Custom Period is selected) and the Generate Report button (refresh icon).

**Default behaviour.** Every time the page is opened, select Last 30 Days, fetch the latest data and generate and display the report without any click. While the user stays on the page nothing refreshes by itself.

**Changing the period.** Selecting another option or editing dates only changes the selection. The displayed report stays as it is until the user clicks Generate Report.

**Period definition.** Last N days = the N days ending today, today included (start = today minus N plus 1, 00:00). Custom = From Date 00:00 through the end of To Date, inclusive, in Asia/Amman. The line "Report Period: October 27, 2026 – November 26, 2026" (long month names) is shown above the results and always shows the exact range used.

**Custom validation** (invalid input blocks generation and shows a message): both dates required → "Please select both From Date and To Date."; From must be earlier than To → "From Date must be earlier than To Date."; any future date → "Future dates are not allowed. Please select a valid date range." These rules apply to every period.

**Generate Report.** On click: show a loading indicator, change the label to "Generating Report...", block repeated clicks, and replace the displayed report only after success. On failure show "Failed to generate the report. Please try again.", keep the previous report unchanged and show no partial results.

**The report has exactly three sections (all calculations are done in the backend):**

1. **Energy Production:** Expected Energy (prediction model results summed over the period, × current capacity), Actual Energy, and Difference = Expected − Actual in kWh, worded "lower than expected" or "higher than expected".
2. **Analysis Results:**
   - *Anomaly Detection:* Total Detected Cases (number of case days, each counted once); Average Performance Drop (mean `drop_pct` of those cases, one decimal and %, or N/A when there are none); System Status = `overall_status` of the period from the shared function (D8), never a separate calculation.
   - *Image Classification:* the number of inspections in the period for each of the five classes. All five are always shown, including zeros.
3. **Losses & Recommendations:** Financial Loss (sum of daily losses, JOD); Most Frequent Diagnosis (image classification results only, never anomaly cases; ties go to the more severe class, A7; N/A when there are no inspections); Recommendation: exactly one text, the Reports text of that class (§5.6), N/A when there is no diagnosis.

**Empty data.** If the period has no energy data and no inspections, show "No data available for the selected period", keep all three sections visible with N/A values, never show numbers from a previous report, and disable Download PDF with the explanation "No report is available to download for this period." Individual metrics without data show N/A; sections are never hidden.

**Download PDF.** Downloads exactly the report currently displayed. The frontend sends only the snapshot id; the backend renders the PDF from the stored snapshot and never retrieves or recalculates data, even if new results arrived meanwhile. A snapshot older than 24 hours answers "This report has expired. Please generate it again."

PDF content: SolarGuard logo and branding; the title "System Performance Report"; Report Period; Report Generation Date (Asia/Amman); the three sections with the same values and formats as the screen; page numbers ("Page X of Y"). Professional, clean layout in the SolarGuard colours, suitable for printing and sharing. File name `SolarGuard_Report_<from>_<to>.pdf`. On failure show "Failed to generate the PDF. Please try again.", start no download and show no success message. Only PDF export exists.

**Phase 1 (Session 5):** the page shows all three sections with all values from the Demo Dataset (default Last 30 Days). The period bar, the From and To date tool and the Download Report (PDF) button appear with their design but their functions are not active: each shows "This feature is under development." Period selection, Generate Report and the PDF are activated in Session 11.

### 9.7 Settings

**Header:** gear icon, "Settings", "Manage your account and solar system preferences". Two cards side by side as in the `Settings` reference: Solar System Settings (left) and Account Settings (right). Each card has its own Save Changes button. Add no other sections. (There is no separate Profile page: its functions are the Account Settings card.)

**Solar System Settings** ("Configure your solar system details")

- **Number of Solar Panels:** shows the saved value; an integer from 5 to 100 changed only with the up and down buttons (typing is disabled).
- **System Capacity (kWp):** read-only, `panels × 550 ÷ 1000`, shown with two decimals, updates immediately when the stepper changes (5 panels = 2.75 kWp, 100 panels = 55.00 kWp).
- **Geographic Location:** a dropdown limited to Jordan: Amman, Irbid, Zarqa, Balqa, Madaba, Karak, Tafilah, Ma'an, Aqaba, Jerash, Ajloun, Mafraq, each written "City, Jordan". Default "Amman, Jordan".
- **Electricity Tariff Type:** radio buttons Subsidized and Non-Subsidized (keep the design).
- **Save Changes:** validate, save to the database, compute the capacity on the server, show "Settings saved successfully." or "Failed to save settings. Please try again." Values persist across refresh and logout and are used by every later calculation.

**Account Settings** ("Update your personal information and password")

- **Profile picture and Change Photo:** pick an image (JPG, PNG or WEBP, up to `avatar_max_mb`) and preview it before saving. While a new photo is pending, a small Cancel button appears next to Change Photo and restores the old picture. The photo is saved with Save Changes.
- **Name:** editable, required (2 to 60 characters); message "Name is required."
- **Email:** read-only, shown but never editable.
- **Phone Number:** editable and optional; digits, spaces, "+" and "-", 7 to 15 digits; message "Please enter a valid phone number."
- **Save Changes:** saves photo, name and phone only (never email or password). Messages: "Account updated successfully." or "Failed to update account. Please try again." Afterwards the Top Bar shows the new name and photo.
- **Change Password:** fields Current Password, New Password and Confirm New Password (empty by default) and the Change Password button. The backend checks the current password; the new one must have at least 6 characters and match the confirmation. Messages: "Current password is incorrect.", "New password must be at least 6 characters.", "New passwords do not match.", success "Password changed successfully." (clear the fields), other failure "Failed to change password. Please try again." Passwords are stored only as bcrypt hashes.

**Phase 1 (Session 5):** Solar System Settings work completely. The Account Settings card appears with its design, and its buttons show "This feature is under development." The account functions (save, photo, password) are implemented in Session 12.

---

## 10. Automatic updates, errors and empty states

**Polling (D11, activated in Session 12).** Call `GET /changes` every `poll_seconds` (30). When the version differs from the last one seen, refetch the data of Dashboard (all cards), the bell counter and the Alerts list and counter. Pause while the browser tab is hidden and check immediately when it becomes visible again. Also refresh immediately after the user's own actions (analysis finished, alert deleted, settings saved). Never refresh every second. When nothing changed, keep the current values. Energy Monitoring, Panel Inspection, Reports and Settings load when opened and do not refresh automatically.

**Failures are local.** A failing card, list or page shows its own message and never breaks the others. If the backend is unreachable, show "Cannot connect to the server. Please try again." Never display invented or demo numbers outside the Demo Dataset flow; use N/A or the specified empty message.

| Place | Empty or failure text |
| --- | --- |
| Dashboard, Latest Alert | No active alerts. |
| Dashboard, doughnut | No inspection data available yet. |
| Energy Monitoring | No energy data available yet. |
| Alerts | No alerts at the moment. / Failed to load alerts. |
| Reports | No data available for the selected period |
| Panel Inspection | Analysis failed. Please try again. |

---

## 11. Number and date formatting

- Energy: kWh with two decimals and a thousands separator, for example "12,500.00 kWh".
- Financial loss: two decimals and "JOD", for example "0.35 JOD".
- Percentages and performance drop: one decimal, for example "14.3%".
- Counts (images, cases): whole numbers.
- Missing values: N/A.
- Dates "Nov 16, 2026", times 12-hour "02:30 PM", report periods with long month names. Everything in Asia/Amman.
- Use one shared formatting utility on the frontend and one on the backend (for the PDF), both unit-tested with the same cases, so the screen and the PDF always match.

---

## 12. Implementation plan: two phases, 13 sessions

Setup and Phase 0 are finished and are not counted. Sessions are numbered consecutively and each depends on the one before it. Every session ends with the tests of §16 and an update of `PROGRESS.md` before moving on. (This sequential plan replaces the original Phase 0–8 plan and its parallel-work note.) A session takes about 3–4 hours; the hour figures are estimates.

### Phase 1 – Working version for the presentation

**Goal:** the whole application runs: screens, navigation and basic functions.

- **Login:** works for real through the backend, with validation.
- **All screens:** Dashboard, Energy Monitoring, Panel Inspection, Alerts, Reports, Settings, with every element of the designs visible.
- **Navigation:** between all screens; sidebar and top bar work.
- **Data:** the central Demo Dataset gives consistent data to all screens, organised so it can be replaced by real data without redesign or rewriting (§5.7).
- **Dashboard:** all cards, indicators and charts.
- **Energy Monitoring:** energy data and the chart for the required period.
- **Panel Inspection:** choosing and showing photos, temporary classification from the file name with a fixed confidence as in the design.
- **Alerts:** an active page showing at least one alert, with deletion after confirmation (Session 4).
- **Reports:** all sections, data and indicators visible; the download button, the period bar and the date tool appear with their design but are not active ("This feature is under development.").
- **Settings:** solar system settings fully working (panels, capacity, location, tariff, save). Profile functions are postponed.

### Phase 2 – AI, analysis and reports

- Train the real image classification model on the `Raw_images` photos (and others if needed), integrate it instead of the file-name classification, and replace the fixed confidence with the real confidence.
- Prepare the energy file (no re-inspection), build the prediction model, connect its results to the screens, and replace the Demo Dataset with real data (Session 10) without changing the screens.
- Build drop and fault detection and the Decision Engine (status, alerts, losses, recommendations) and connect them to alerts and reports.
- Activate PDF creation and download, the period bar and the date tool in Reports.
- Implement the postponed profile functions and automatic updates.
- Comprehensive tests, model and application evaluation.

### Session table

| # | Phase | Session | Scope | Hours |
| --- | --- | --- | --- | --- |
| 1 | 1 | Backend foundation | Database, user, login, system settings, central Demo Dataset, `data_source` switch, `ImageClassifier` interface (plus `change_version` and the config file) | 3–5 |
| 2 | 1 | Shell and navigation | Login page, sidebar, top bar, logout, navigation, skeletons of the six pages | 3–5 |
| 3 | 1 | Dashboard and Energy Monitoring | Both pages with their design and Demo Dataset data | 4–6 |
| 4 | 1 | Panel Inspection and Alerts | Classification from the file name with a fixed confidence, the alert, the Alerts page, alert deletion after confirmation | 4–6 |
| 5 | 1 | Settings and Reports | Complete system settings; Reports with all sections visible and postponed functions displayed | 4–6 |
| 6 | 1 | Test and presentation | Full Phase 1 test, polish, demo rehearsal | 2–3 |
| 7 | 2 | Energy data and prediction model | Clean and prepare `Yulara_2025.csv` (no re-inspection), train the prediction model | 4–6 |
| 8 | 2 | Image model | Train on `Raw_images`, replace the fixed confidence with the real one | 3–5 |
| 9 | 2 | The engine | Drop detection, Decision Engine, alerts, loss, recommendations | 4–6 |
| 10 | 2 | Switch to real data | Switch `data_source` to `real` and connect all screens without changing the interfaces | 4–6 |
| 11 | 2 | Complete Reports | Period bar, date tool, PDF download | 4–6 |
| 12 | 2 | Postponed functions | Profile functions (save, photo, password) and automatic updates (polling) | 2–3 |
| 13 | 2 | Comprehensive test | Tests, model evaluation, documentation | 3–5 |

**Totals:** Phase 1 about 20–31 hours (6 sessions); Phase 2 about 24–37 hours (7 sessions); **13 sessions, 44–68 hours**, before a 30% reserve for errors and changes.

**Details of selected sessions**

- *Session 1:* `/docs` opens; login, "who am I" (`/auth/me`), default settings (16 panels, 8.8 kWp, Amman, Jordan, Subsidized); the Demo Dataset in one organised place; the `data_source` switch; the `ImageClassifier` interface returning class and confidence for a demo file name.
- *Session 4:* the alert for a non-Clean result uses the alert content of §5.6 (`alert_for_inspection`); the remaining Decision Engine functions (statuses, energy alerts, loss, report aggregation) arrive in Session 9.
- *Session 5:* the Reports page uses the default Last 30 Days data and shows N/A for missing values without removing any section.
- *Session 7:* output is the cleaned/prepared energy file (separate from the original, which stays unchanged), the trained model and `energy_metrics.json`, plus a one-command retrain; screens do not change yet.
- *Session 8:* output is `image_metrics.json`, `image_confusion_matrix.png`, `dataset_stats.json`, the trained model behind `ImageClassifier`, and a one-command retrain.
- *Session 10:* the data comparison before and after the switch is the replaceability test (§16).
- *Session 12:* includes pausing the polling while the tab is hidden.

**Acceptance of Phase 2:** switching `data_source` to `real` and running the trained image model changes the **values** on the screens and changes no layout, text or button.

---

## 13. Assumptions made by the specification author (keep and list in docs/ASSUMPTIONS.md)

| # | Assumption |
| --- | --- |
| A1 | Today's figures compare actual energy so far with expected energy for the same intervals. |
| A2 | Difference = Expected − Actual on every page, always worded "lower" or "higher" than expected. |
| A3 | Energy Monitoring uses the last 7 closed days (today excluded). |
| A4 | Daily loss is clipped at zero per day and summed; surplus days never offset shortfalls. |
| A5 | Energy alerts are created only for cases within `alert_backfill_days`; older cases are stored for Reports only. An energy alert's creation time is the end of its day. |
| A6 | Average Performance Drop is shown as a positive percentage. |
| A7 | Most Frequent Diagnosis ties go to the more severe class: Electrical Fault, Physical Damage, Bird Droppings, Dusty, Clean. |
| A8 | Upload rules: JPG, PNG, WEBP up to 10 MB (profile photo 2 MB) with the stated message. |
| A9 | Panel Inspection starts with an empty frame "No image selected"; the bell badge is hidden when the count is 0. |
| A10 | Initial panel count 16 and tariff Subsidized (values in the images are illustrative). |
| A11 | "No data" in Reports means no energy data and no inspections in the period. |
| A12 | Tariff values are placeholders, the energy feed is a replayed simulation, and expected energy uses the interval's measured weather. |
| A13 | Last N days in Reports includes today; the From and To fields are visible but enabled only for Custom Period. |
| A14 | The system has one user, so inspections and alerts are not filtered by user in any calculation. |
| A15 | Below roughly 900 px width the sidebar is hidden by default and opens as an overlay. |
| A16 | The three Energy Monitoring banner titles in §9.3 were chosen by the specification author; only the Normal wording comes from the approved design. |

---

## 14. Final acceptance checklist and deliverables

Test every item and record the result in `PROGRESS.md`:

1. Start the app: Login opens first, with no splash and no messages. Wrong, empty and malformed inputs show the exact messages; correct credentials open Dashboard.
2. Logout: OK returns to Login, Cancel stays. Closing the tab ends the session; a refresh keeps it.
3. About and Help show "This feature is under development." and nothing else.
4. Analyze a Dusty photo: the result appears, an inspection row is stored, a Medium alert appears, the bell and the Alerts counter increase, the Dashboard Latest Alert and System Status update within 30 seconds, and Analyze Another Image resets the page.
5. Analyze a Clean photo: no alert is created.
6. Delete an alert: confirmation, then the card, the page counter and the bell counter update; Cancel changes nothing; a refresh keeps the result.
7. Settings: 5 panels give 2.75 kWp and 100 panels give 55.00 kWp; every value persists across refresh and logout; the email is not editable; password change works with all error messages.
8. Reports: opening the page generates Last 30 Days; changing the period does not replace the report until Generate Report; future dates are rejected; the PDF matches the screen and is not recalculated.
9. Restarting the backend creates no duplicate readings, cases or alerts.
10. No hardcoded numbers appear in the UI code (search for the sample values from the images) and all unit tests pass.

**Deliverables:** the running application started with two documented commands; `README.md` (setup, run, train, how the replay and the `data_source` switch work); `docs/DATA_REPORT.md`, `docs/ASSUMPTIONS.md`, `docs/LIMITATIONS.md` (the simulation, the small photo set, the approximate tariff, the fallback rated capacity, and the prediction error); the `models/` folder with metrics; tests; `PROGRESS.md`.

**Human to-do before the demonstration:** verify the two tariff rates (D3) against an official source and note it in the project report; document the replay as a simulated feed; state the model metrics honestly (the image accuracy rests on 73 photos and is an estimate).

---

## 15. Addendum (clarifications that complete earlier sections)

1. **Alert deletion (extends §7 and §9.5).** Before deleting, the backend checks that the alert exists and belongs to the current user. An unknown id returns 404 with a clear message, which the frontend shows as the delete-failure message. A successful response carries the new active count, and the list and both counters update from it.
2. **Doughnut freshness (extends §9.2).** On every `GET /changes` call the backend compares the modification time of `models/dataset_stats.json` with the last seen value and increments `change_version` when it changed, so the Dashboard doughnut updates after the training-data statistics change. If the file is missing, the doughnut shows its empty message.
3. **Energy Monitoring banner wording (assumption A16).** The three banner titles in §9.3 were chosen by the specification author; only the Normal wording comes from the approved design.
4. **Decision Engine output.** The engine returns structured results (overall status, detected problem, severity, recommendation, estimated loss). Only the fields shown on the screens are required. There is no "probable cause" output (agreed decision).
5. **End-to-end flow of an image.** The user uploads a photo; the backend validates it; the classifier (file name in Phase 1, trained model in Phase 2) returns class and confidence; the Decision Engine decides the alert and the status effect; the backend stores the inspection and the alert in one transaction; `change_version` increases; the frontend shows the result immediately and the other components refresh within 30 seconds or at once after the action.
6. **End-to-end flow of energy data.** The replay service inserts readings; the prediction model computes the expected value of each reading; readings are stored per kWp; when a day closes the backend computes the daily result and the case; the Decision Engine creates the alert when the case is recent enough; `change_version` increases; the frontend sees the new version on its next poll and refetches the affected data. (In Phase 1 the same fields come from the Demo Dataset.)
7. **Reports flow.** The frontend sends the period; the backend validates it, aggregates readings, cases and inspections, calls the shared Decision Engine functions, stores a snapshot and returns the report with the snapshot id; the PDF endpoint renders only that snapshot.

---

## 16. Testing protocol after every session and phase

### 16.1 General rule (after every session)

**Do not write "continue" until all five conditions hold together:**

1. The automatic tests (`pytest` mostly) are all **passed** and none **failed**.
2. The system starts with no red error messages in the terminal.
3. Every item of the session list (§16.2, §16.3) is ticked after you tried it **yourself**.
4. `PROGRESS.md` is updated and states plainly what was not finished.
5. A Git commit was saved so you can go back.

**Routine (7 steps):**

1. Read Claude Code's report and ask it: "What did you not finish or skip?"
2. Open `PROGRESS.md`.
3. Run the automatic tests.
4. Start the system with the commands it gave in "How to test this session".
5. Go through the list item by item.
6. Stop the server and start it again; confirm that what you tried is still there (saving is real).
7. Write: "Session N passed my tests. Commit the work with the message Session N done."

**If an item fails:** do not continue. Copy the error text or take a screenshot and send it with: "This failed when I tested it. Expected: ... Please fix it and show me how to verify."

**Danger signs:** success reported without tests; a number on screen that does not change when the demo data changes (it is written in the code); data lost on restart; any change in the design of a screen.

### 16.2 Phase 1 (Sessions 1–6)

**Session 1 – Backend foundation**

- [ ] The `/docs` page opens in the browser.
- [ ] Correct login (`admin@solarguard.com` and `123456`) returns a token, and wrong login returns an error message.
- [ ] "Who am I" returns the name Mohammed Ahmed.
- [ ] Default system settings: 16 panels, 8.8 kWp, Amman, Jordan, Subsidized.
- [ ] Changing the panels to 20 gives 11 kWp; the values 3, 150 and 16.5 are rejected; a location outside Jordan is rejected.
- [ ] Restart the server: the value 20 is still saved.
- [ ] The password in the database is hashed (ask Claude Code to show you).
- [ ] The Demo Dataset is in one organised place, and requesting Dashboard data from `/docs` returns values whose source is demo with a clear flag.
- [ ] The `data_source` key exists: `demo` works, and `real` returns a "not available yet" message and returns no invented data.
- [ ] The `ImageClassifier` interface returns the class and the fixed confidence for a demo file name.
- [ ] `pytest` all passed.

**Session 2 – Shell and navigation**

- [ ] Put the Login screen next to the `Login` reference: image on the left, form on the right, the logo and the eye icon.
- [ ] No error messages when the screen opens.
- [ ] Messages are in place: "Email is required.", "Password is required.", "Please enter a valid email address.", and "Invalid email or password." (under the Login button).
- [ ] Correct login takes you to Dashboard at once with no loading indicator.
- [ ] Forgot Password and Register show "This feature is under development."
- [ ] Sidebar: correct order, "Solar" white and "Guard" yellow without the sub-line, the divider, the bottom photo, and only the current page highlighted.
- [ ] Top bar: hide button, bell, name and arrow; About and Help show the message.
- [ ] The six pages open with their titles and descriptions below the top bar.
- [ ] Logout: OK returns you to Login, and Cancel keeps you.
- [ ] F5 keeps you signed in. Closing the tab and reopening asks for login. Opening an internal address while signed out sends you to Login.

**Session 3 – Dashboard and Energy Monitoring**

- [ ] Compare Dashboard with the `Dashboard` reference card by card (order, sizes, colours, icons).
- [ ] The numbers come from the backend: change a value in the Demo Dataset and reload, and it changes on screen (if not, it is written in the code).
- [ ] Consistency: today's production, the Energy Monitoring totals and the monthly summary do not contradict one another.
- [ ] Doughnut: counts and percentages with one decimal, and the centre as defined.
- [ ] The ⋯ icon hides and restores the sidebar; View Details and the bell open Alerts.
- [ ] Energy Monitoring: three cards, the 7-day chart showing the value on hover, the legend, and the status banner.
- [ ] Formatting: kWh with two decimals, JOD with two decimals, percentages with one.

**Session 4 – Panel Inspection and Alerts**

- [ ] The page matches its revised design (equal-width column).
- [ ] Analysis does not start automatically after choosing a photo.
- [ ] Choose `Dusty_1` from `Raw_images`: a preview and the Replace, Delete and Analyze Image buttons appear.
- [ ] Analyze Image: "Analyzing Image..." then the result: Dusty, the fixed confidence (as in the design) and the recommendation.
- [ ] Analyze Another Image clears everything and returns to the initial state.
- [ ] A file whose name has no keyword shows "Analysis failed. Please try again." and nothing is stored.
- [ ] A Clean photo: no new alert. A non-Clean photo: a new alert at the top of Alerts, the bell counter rises, and Latest Alert on Dashboard changes.
- [ ] Alerts: at least one alert, newest first, and the page counter equals the bell counter.
- [ ] Deletion: "Are you sure you want to remove this alert?" with Yes and Cancel; Yes deletes and lowers both counters; Cancel changes nothing; F5 keeps the result.

**Session 5 – Settings and Reports**

- [ ] Settings: only the arrows change the number of panels (no typing), the value stops at 5 and 100, and the capacity changes at once.
- [ ] Location from a Jordan-only list, and tariff Subsidized or Non-Subsidized.
- [ ] Save Changes: "Settings saved successfully."; the values remain after F5 and after logout and login.
- [ ] Changing the panels or the tariff changes the related numbers in Dashboard (production and loss).
- [ ] The account card is visible with its design, and its buttons show "This feature is under development."
- [ ] Reports: the three sections with data consistent with Dashboard and Energy Monitoring, and the Report Period line.
- [ ] The period bar, the date tool and the Download PDF button appear as in the design, and each shows the postponed message.
- [ ] Missing values show N/A with no section removed.

**Session 6 – Phase 1 acceptance test**

- [ ] Run the presentation scenario twice: login, Dashboard, Energy Monitoring, upload `dusty_1`, the alert, bell and status, delete the alert, change the panels in Settings, Reports, logout.
- [ ] Compare every screen with its reference; no element changed.
- [ ] Check the replaceability contract (§5.7): search the code to confirm that no UI component imports demo data directly.
- [ ] All automatic tests passed.
- [ ] Start the project from a clean state (close everything) following only the README.
- [ ] Record a backup video of the presentation.

### 16.3 Phase 2 (Sessions 7–13)

**Session 7 – Energy data and prediction model**

- [ ] The prepared energy file is separate from the original, and the original did not change.
- [ ] The metrics file has R², MAE, RMSE and the daily error, and they are close to what was inspected (about 0.83 and about 15%); if they differ a lot, ask for an explanation.
- [ ] A chart compares expected with actual for one week and looks logical (a daytime peak).
- [ ] One command retrains and works.
- [ ] The screens have not changed yet.

**Session 8 – Image model**

- [ ] The metrics files contain the cross-validated accuracy (mean and standard deviation), the recall per class and the confusion matrix. An accuracy of 100% is suspicious: ask about leakage between similar photos.
- [ ] The training statistics match your photos: 25, 10, 10, 13 and 15.
- [ ] Try one photo of each class and note how many are correct.
- [ ] In Panel Inspection the **real confidence** now appears in the same place with the same design, with no element changed.
- [ ] Classifying a photo takes under two seconds.
- [ ] One command retrains.

**Session 9 – The engine**

- [ ] The drop bands (10%, 25%, 40%) pass in the automatic tests.
- [ ] Uploading Dusty makes the system status Warning; uploading Electrical Fault makes it Critical.
- [ ] Changing the tariff type changes the loss in proportion to the two rates.
- [ ] Energy alert: one alert per day, and no duplicate after restarting the server twice.
- [ ] `pytest` all passed.

**Session 10 – Switch to real data (replaceability test)**

- [ ] Take a screenshot of every page before the switch.
- [ ] Switch `data_source` to `real` and restart.
- [ ] Compare: **the values changed, but the order, texts, colours and buttons are the same**.
- [ ] Missing values show N/A and there are no red errors.
- [ ] The numbers are consistent across the five screens.
- [ ] Set the key back to `demo`: the demo data returns (proof that the contract works in both directions).
- [ ] Note any change in status (it may become Warning because the data is real).

**Session 11 – Complete Reports**

- [ ] On opening, the Last 30 Days report is generated automatically.
- [ ] Changing the period does not change the report until Generate Report is pressed, and "Generating Report..." appears while it runs.
- [ ] Custom period: no dates, From after To, a future date, with the three messages as written.
- [ ] A period with no data: "No data available for the selected period" and the PDF is disabled with its explanation.
- [ ] Download the PDF and compare every number with the screen: the logo, the title "System Performance Report", the period, the generation date, the three sections, and page numbers.
- [ ] Analyze a photo after generating the report and then download the PDF: it matches the displayed report, not the new result.

**Session 12 – Postponed functions**

- [ ] Profile: name, phone and photo are saved and appear in the top bar; an empty name is rejected; the email cannot be edited.
- [ ] Change password: the five messages; after success log out and log in with the new one, then set it back to 123456.
- [ ] Automatic update: create an alert from another tab and wait up to 30 seconds; the bell and Dashboard update without reloading.
- [ ] The polling stops when the tab is hidden (ask Claude Code to show you).

**Session 13 – Comprehensive test (final acceptance)**

- [ ] The final checklist of §14 is all ticked.
- [ ] The Phase 1 tests still pass (nothing broke).
- [ ] Restart the server twice: no duplicates in readings, cases or alerts.
- [ ] Follow the README from a clean state.
- [ ] The limitations file mentions: the simulation, the small photo set, the approximate tariff, the fallback rated capacity, and the prediction error.
- [ ] Run the presentation scenario fully twice and record a video.

**Acceptance of Phase 2:** switching `data_source` to `real` and running the trained image model changes the **values** on the screens and changes no layout, text or button.

---

## 17. Unresolved Items

These conflicts or gaps could not be settled from the two source files. Until the human decides, Claude Code should apply the stated provisional handling and record it in `docs/ASSUMPTIONS.md`. Ask the human before building anything that depends on them.

| # | Item | Why it is unresolved | Provisional handling |
| --- | --- | --- | --- |
| U1 | **System Status in Phase 1** | §9.2 and D8 compute System Status from the Decision Engine (Session 9). The Phase 1 tests (Session 4) require inspection alerts but do not say whether Dashboard's System Status should already react to inspections before Session 9. | Take System Status from the Demo Dataset in Phase 1; implement the shared status functions in Session 9. |
| U2 | **Doughnut source and label before training** | The doughnut counts "training images" (§9.2) written by the image-training step (Session 8), but Dashboard (Session 3) is built earlier; the notes say real photo-folder data should be used where usable. | Generate `dataset_stats.json` from the photo-folder counts (25, 10, 10, 13, 15 = 73) from Session 3 on, and regenerate it after training. Note: with cross-validation there are no separate validation or test sets, so "training images" means all photos used for training. |
| U3 | **Fixed Phase 1 confidence values** | The notes require a fixed confidence "as in the design" (for example 92%) but give no value per class. | One fixed value per class in the Demo Dataset taken from readable design values (for example 92% for Dusty); the human may change them. |
| U4 | **Period of the Demo Dataset** | No document says how many days of demo data are needed. | Enough days for the screens: 7 closed days plus the current month for the Monthly Summary and the Reports default of 30 days. |
| U5 | **Rated capacity of the energy dataset** | The file has no rated capacity; the notes give a fallback (`SOURCE.txt`, else the 99th percentile, about 1,106 kW). It is not known whether `SOURCE.txt` exists. | Use `SOURCE.txt` if present, otherwise the fallback, and state it in `docs/LIMITATIONS.md`. |
| U6 | **Fold count and final model for the image model** | The notes require cross-validation on a very small set (the smallest class has 10 photos) but fix no fold count or final-training rule. | Claude Code chooses a stratified fold count that fits the smallest class and records it in `docs/ASSUMPTIONS.md`. |
| U7 | **Tariff rates** | D3 values are placeholders that only the human can verify. | Keep the `TODO(verify)` comments; verify before the demonstration. |
