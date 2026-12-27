# SolarGuard

Smart Solar Panel Monitoring and Dust & Fault Detection System (graduation project).

> Status: **complete (Phase 1: Sessions 1–6, Phase 2: Sessions 7–16)**. The application runs on a simulated live feed replayed from a real measured dataset, with a trained expected-energy model, a trained image classifier (MobileNetV2), the Decision Engine (statuses, alerts, losses, recommendations), full Reports with PDF, account settings and automatic refresh. Session 14 added the photo assessment (not-a-panel check, approximate affected area, effect on the expected energy of the inspected panel) and the weather in the Dashboard's System Status. Session 15 shows a damage percentage with fixed descriptions, applies the approved energy-loss tables and adds the confirmation of an electrical fault. Session 16 makes every inspection belong to one panel (losses add up across panels, a re-inspection replaces, Settings Save restores the baseline) and adds Physical Damage alerts per panel. The acceptance tests of Sessions 13–16 are recorded in `PROGRESS.md`; the image model is described for the supervisor in `docs/SolarGuard_AI_Model_Documentation.md`.

> **About this repository.** It contains the complete source code (backend, frontend, tests), the configuration, the trained models (`models/`), the training, evaluation and data-preparation scripts (`ml/`, `backend/app/energy_data/`, `backend/app/weather/`) and the documentation. It does **not** contain the two datasets (the energy measurements and the 73 panel photos), because their redistribution permissions are not confirmed, and it contains no database: the backend creates a fresh one on its first start. The application runs without the datasets; section 13 explains how to obtain them and section 14 how to reproduce the data preparation and the training.
>
> **Quick start without any dataset:** install (section 4), set `data_source: demo` in `config/config.yaml`, start the backend and the frontend (section 5), log in with the demo account (section 6). Every screen then shows values from the built-in Demo Dataset, and Panel Inspection classifies your own panel photos with the included trained model.

The specification is `Design and Documentation/Project Requirement/SOLARGUARD_MASTER_SPEC.md`. Progress, test results and per-session test instructions are in `PROGRESS.md`. Design decisions and known limits are in `docs/ASSUMPTIONS.md` and `docs/LIMITATIONS.md`.

## 1. Project overview

SolarGuard monitors a home solar system and detects dust and faults on the panels. It has six screens behind a login:

| Screen | What it does |
| --- | --- |
| **Dashboard** | System Status, Today's Production (expected vs actual), Today's Financial Loss, Monthly Summary, Latest Alert, Panel Condition Distribution (photos per class) |
| **Energy Monitoring** | Expected, Actual and Difference for the last 7 closed days, a comparison chart and a status banner |
| **Panel Inspection** | Take or choose a photo of a panel; the trained image model classifies it (Clean, Dusty, Bird Droppings, Physical Damage, Electrical Fault) and shows its confidence and the recommendation; a non-Clean result creates an alert |
| **Alerts** | Stored alerts (from photo analyses and from energy drops found by the Decision Engine), newest first, by priority; delete after confirmation; the bell in the top bar shows the same count |
| **Reports** | Last 30, 60 or 90 Days or a custom period: Energy Production, Analysis Results, Losses & Recommendations; PDF download |
| **Settings** | Solar system settings (panels 5–100, capacity, location, tariff), saved in the database; account: name, phone number and profile photo (name and photo shown in the top bar) and Change Password |

**Data.** All values come from the backend. By default (`data_source: real`) energy values are a **simulation of a live feed**: measured 5-minute data of a real PV installation, replayed on today's dates and scaled to the capacity in Settings (`docs/DATA_REPORT.md` section 4). Expected energy comes from the trained prediction model (section 5 of the data report), photo classes and confidences from the trained image model (section 6). Panel Condition Distribution counts the training photos. The Phase 1 Demo Dataset is still available with `data_source: demo` and `image_classifier: filename` (section 9); switching changes the values on the screens, not the layout, texts or buttons (spec §5.7).

## 2. Technologies

- **Backend:** Python 3.11, FastAPI, SQLAlchemy 2 with SQLite, Pydantic 2, PyJWT, bcrypt, ReportLab (PDF), scikit-learn (expected-energy model, Session 10), TensorFlow (image model: MobileNetV2, run as TensorFlow Lite, Session 11), pytest. Exact versions: `backend/requirements.txt`.
- **Frontend:** React 18, React Router 6, Vite, Tailwind CSS 4, Recharts, lucide-react, Vitest with Testing Library. Exact versions: `frontend/package.json` and `frontend/package-lock.json`.
- **Configuration:** `config/config.yaml` (data source, thresholds, tariffs, upload limit, time zone Asia/Amman).

## 3. Requirements

- **Windows 10/11** with PowerShell: the commands below are PowerShell and were tested on Windows 11. **macOS / Linux:** the same steps work with the commands marked "macOS / Linux"; they were not tested by the project (see the note on TensorFlow below).
- **Python 3.11** (check with `py -3.11 --version` on Windows, `python3.11 --version` on macOS / Linux). The file `.python-version` records it.
- **Node.js 20.19 or newer** (or 22.12 or newer), with npm (check with `node -v`). The file `.nvmrc` records it.
- An internet connection for the first installation (Python and Node packages, about 1.5 GB for TensorFlow). Retraining the image model also downloads the ImageNet weights of MobileNetV2 once (Keras does this automatically).
- **Optional: the datasets** (not in this repository, section 13). The energy file is needed for the real energy data (`data_source: real`) and for retraining the energy model; the photos are needed only for retraining or evaluating the image model, and as sample photos.
- **TensorFlow note:** `tensorflow==2.22.0` is pinned and was tested with Python 3.11 on Windows only. On another operating system or Python version pip may not find a matching package; then use Python 3.11, or a TensorFlow version that supports your platform and run the backend tests again (a model trained or run with another version must be checked).

```
SolarGuard-GitHub/
├── backend/      FastAPI app (app/), tests (tests/), requirements.txt
├── frontend/     React app (src/), package.json, package-lock.json
├── config/       config.yaml (all settings, relative paths)
├── Data/         NOT included: create it yourself for the datasets (section 13)
├── docs/         assumptions, limitations, data report, AI model documentation
├── ml/           training and evaluation scripts (energy model, image model) and training-image statistics
├── models/       trained models and their metrics; dataset_stats.json (photos per class)
├── Design and Documentation/   specification and UI design screens
└── PROGRESS.md   development history and acceptance tests per session
```

## 4. Installation (once)

Open a terminal in the project root folder (PowerShell on Windows).

**Backend** (one file, `backend/requirements.txt`, installs everything: the application, the tests, and the training, evaluation and data-preparation scripts; section 14 lists which package each script uses)

Windows (PowerShell):
```powershell
cd backend
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd ..
```
macOS / Linux:
```bash
cd backend
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cd ..
```
On macOS / Linux, replace `.venv\Scripts\python` with `.venv/bin/python` (and `backend\.venv\Scripts\python` with `backend/.venv/bin/python`) in every command of this README.

**Only if you have the energy dataset** (section 13), prepare it once (in `backend`):
```powershell
.venv\Scripts\python -m app.energy_data.prepare
```
It reads `Data/Dataset/Yulara_2025.csv` without changing it and writes the cleaned file `Data/Prepared/yulara_2025_prepared.csv` (not in Git) and `models/energy_data_report.json` / `models/energy_baseline.json`. It takes a few seconds. Run it again whenever the dataset or the `energy_data` settings in `config/config.yaml` change. Without the dataset, either use `data_source: demo` (section 9), or the energy screens show "Real energy data has not been prepared yet." and no numbers.

The trained expected-energy model (`models/energy_model.joblib`, Session 10) and the trained image model (`models/image_model.tflite`, Session 11) are included, so no training is needed for installation. To retrain them, see sections 9 and 14. The requirements include TensorFlow (Session 11): a large download; the first installation takes a few minutes more (about 1.5 GB on disk).

**Frontend** (same on every system)
```powershell
cd frontend
npm install
cd ..
```

**Configuration.** All settings are in `config/config.yaml`; no environment variable is required and there is no secret to configure. Optional: `SOLARGUARD_JWT_SECRET` sets the key that signs login tokens; without it the backend creates a random key in `backend/data/.jwt_secret` on its first start (never commit that folder).

## 5. Run the application (two terminals)

**Terminal 1 – backend** (from the project root):
```powershell
cd backend
.venv\Scripts\python -m uvicorn app.main:app --reload
```
macOS / Linux: `cd backend` then `.venv/bin/python -m uvicorn app.main:app --reload`.
The API runs at http://127.0.0.1:8000/api and its interactive documentation at http://127.0.0.1:8000/docs.

**Terminal 2 – frontend** (from the project root):
```powershell
cd frontend
npm run dev
```

Open **http://127.0.0.1:5173** in the browser. The frontend forwards `/api` to the backend on port 8000, so start the backend first. Stop either server with `Ctrl+C`.

**Database initialisation** is automatic: there is no separate script and no database file in this repository. On its first start the backend creates the SQLite database `backend/data/solarguard.db` (all tables, from `backend/app/db/models.py`) and seeds:
- the demo user (below), with the phone number `+962 790000000` and the default avatar icon;
- the default system settings: 16 panels = 8.8 kWp, "Amman, Jordan", Subsidized;
- the Demo Dataset: energy readings, inspections and alerts, all flagged demo.

With `data_source: real` and the prepared energy data present, the first start also fills the last 400 days of replayed energy readings (a few seconds). Restarting the backend keeps everything you saved and creates no duplicates; a database from an older version is updated at startup by small additive steps (`backend/app/db/migrations.py`), after an automatic, verified backup in `backend/data/backups/`.

**Start from a clean state.** Stop the backend and delete the `backend/data` folder. The next start creates a fresh database. This deletes everything you saved (settings, analyses, deleted alerts, the phone number and the profile photo). Profile photos are stored in `backend/data/avatars`.

## 6. Demo login

| Email | Password |
| --- | --- |
| `admin@solarguard.com` | `123456` |

The password is stored as a bcrypt hash. Closing the browser tab ends the session; refreshing the page keeps it.

## 7. How to test the main features

This is also the presentation scenario (spec §16.2 Session 6).

1. **Login.** Wrong or empty input shows a message; the correct login opens Dashboard.
2. **Dashboard.** Six cards with values. **System Status** (Session 14) shows the weather at the panel location: **Normal / Clear**, **Cloudy** or **Rainy**, with its own colours, icon and a subtle effect, and a line saying where it comes from ("Current weather", "Last saved weather" when the weather service cannot be reached, or "Historical record … not current weather"). The bell shows the number of stored alerts; the bell shows the number of stored alerts. **Today's Production Performance** shows actual − expected for today (green ↑ for 0.00 kWh or more, red ↓ below) and "Financial Loss: X.XX JOD" (0.00 JOD when production meets or beats expectations; never negative).
3. **Energy Monitoring** (sidebar). Expected, Actual and Difference cards, the 7-day chart and the status banner.
4. **Panel Inspection.** The file names below are photos of the project's photo set, which is not included in this repository (section 13). Without it, use your own photos of solar panels; the classes, percentages and recommendations then depend on your photos.
   - Choose from Gallery → `Data/Raw images/Dusty/Dusty 1.jpeg` → **Analyze Image**.
   - Result (Session 11, trained model): **Dusty** with the model's confidence and the cleaning recommendation. The result appears in well under a second.
   - The bell rises by 1.
   - The class comes from the photo's content, not its name: a copy renamed `IMG_2041.jpeg` (or even `clean_panel.jpg`) gives the same result.
   - The photos in `Data/Raw images` were used for training, so they show about 99–100% confidence. On new photos the model is right in about 3 of 4 cases (Bird Droppings and Electrical Fault are the weakest classes; `docs/DATA_REPORT.md` section 6).
   - **Panel** (Session 16): choose the panel the photo shows (Panel 1 to N from Settings) before **Analyze Image**. Its result replaces only that panel's previous condition; other panels keep theirs.
   - **Damage Percentage** at the top of the result card, then the recommendation (only above 5 %), then the **Confidence Score**. `Physical Damage/Physical Damage 12.jpeg` on Panel 3: "61%", "61% of the panel surface is physically damaged.", "Recommendation: Technician inspection required."; Dashboard Expected drops by that one panel's share (approved table, `docs/ASSUMPTIONS.md` C117, C125) and **Alerts** shows "Physical Damage Detected on Panel 3". **Actual** does not change.
   - `Dusty/Dusty 1.jpeg` on Panel 8: "99%", "Panel needs cleaning."; Expected drops again (two panels). Energy Monitoring shows the same value under "Today so far".
   - `Clean/Clean 1.jpeg` on Panel 3: "0%", "No damage detected.", no recommendation; panel 3 is restored and its Physical Damage alert disappears from Alerts. `Bird Droppings/Bird Droppings 1.jpeg`: 3 %, no recommendation.
   - `Electrical Fault/Electrical Fault 6.jpeg`: "N/A", "Electrical fault detected." and no energy change. **Confirm Fault (Panel Stopped)** → **Yes**: that panel's expected energy becomes 0 kWh.
   - **Settings → Save Changes** (even unchanged): "Settings saved successfully. Expected energy was restored to the original baseline."; Expected returns to the original value; the analyses stay stored.
   - A screenshot or another photo without a solar panel is refused: "No solar panel could be recognised in this photo. …". A photo the model is unsure about (below 60%) is shown with a warning and is not stored; it does not replace the last valid result.
5. **Alerts.** The new Medium alert "Panel Dust Accumulation Detected" is on top, and the red pill equals the bell. **Dashboard** shows it as Latest Alert; its View Details button opens Alerts.
6. **Delete the alert.** Click the trash icon, then **Yes**: the card disappears and both counters drop by 1. **Cancel** changes nothing.
7. **Settings.**
   - Change the panel count with the arrows; the capacity changes at once (5 → 2.75 kWp, 100 → 55.00 kWp).
   - **Save Changes**: "Settings saved successfully.". The values stay after F5 and after logging in again.
   - Dashboard production and losses change with the panel count and tariff.
   - **Account Settings:**
     - The phone number starts as `+962 790000000`. It can be changed; a valid number starts with `+962` followed by 8 or 9 digits, for example `+962 77 123 4567`. A number without `+962` shows "Please enter a valid phone number.".
     - **Change Photo** chooses a JPG, PNG or WEBP of up to 2 MB. It is previewed at once, and **Cancel** restores the old picture. Other files show "Please select a valid image file (JPG, PNG or WEBP, up to 2 MB).".
     - **Name** (Session 12): 2 to 60 characters; an empty name shows "Name is required.".
     - **Save Changes** saves the photo, the name and the phone ("Account updated successfully."). The name and photo then appear in the top-right profile area. All stay after F5 and after logging out and in again.
     - The email is read-only.
     - **Change Password** (Session 12): fill Current Password, New Password and Confirm New Password, then click **Change Password**. Messages: "Current password is incorrect.", "New password must be at least 6 characters.", "New passwords do not match.", and on success "Password changed successfully." (the fields are cleared). You stay signed in; the next login needs the new password. Set it back to `123456` afterwards (same way).
8. **Reports.** The Last 30 Days report is generated on opening; the period line shows the exact dates.
   - Choose **Last 60 Days**, **Last 90 Days** or **Custom Period** (type From/To as dd/mm/yyyy or use the calendar button), then **Generate Report**. Changing the selection alone never changes the report on screen.
   - Custom rules: both dates required, From earlier than To, no future dates (each shows its message).
   - **Download PDF** saves `SolarGuard_Report_<from>_<to>.pdf` (A4, tables only) with exactly the numbers on screen. It is rendered from the stored report and expires after 24 hours ("This report has expired. Please generate it again.").
9. **Logout** (sidebar). **OK** returns to Login; **Cancel** stays.

These buttons show "This feature is under development." (spec §8, §9.1):
- Login: Forgot Password and Register;
- profile menu (top right): About and Help.

**Automatic refresh** (Session 12, spec §10): while a tab is visible, the app asks the backend every `poll_seconds` (30) whether anything changed (`GET /api/changes`). When something changed (an analysis or deletion in another tab or browser, new energy readings, a closed day), the bell, the Dashboard cards and the Alerts list are refreshed without reloading the page; otherwise nothing is fetched again. While the tab is hidden (another tab in front, window minimised) nothing is requested; when it becomes visible again the app checks at once. Your own actions update the screen immediately. Energy Monitoring, Panel Inspection, Reports and Settings load when opened.

**System Status.** On the Dashboard (Session 14) it shows the weather only (above): it is fetched at startup and every 30 minutes from Open-Meteo for the location in Settings (Amman if the location has no coordinates; no API key is needed). If the service cannot be reached, the last saved result is shown and labelled; without one, the same hour and day of the most recent winter in the historical dataset, labelled as a historical record; otherwise "Weather information unavailable". The weather never changes any energy value. The energy status (Normal, Warning, Critical) is unchanged in **Reports** and in the alerts: the worse of the energy status and the worst photo analysed in the report period.

**Decision Engine** (Session 9): when a day closes with a production drop (Low 10%, Medium 25%, High 40% below expected), one energy alert is created for that day if it is within the last 7 days, once only (a deleted alert is not created again). Its description states what the data shows (for example a production stop while sunlight was measured, or the latest inspection), the possible causes and what was ruled out; a cause is never stated as confirmed. A panel inspected as Clean never gets a cleaning recommendation. The Reports recommendation combines the actions of all cases in the selected period. Settings: `diagnosis` in `config/config.yaml`; rules: `docs/ASSUMPTIONS.md` C77–C83.

## 8. Automated tests

```powershell
cd frontend
npm test
npm run build
cd ..\backend
.venv\Scripts\python -m pytest
```
macOS / Linux: `.venv/bin/python -m pytest` in `backend`.

Expected with the project's photo set in `Data/Raw images`: **164 passed** (frontend), a successful build, **530 passed** (backend, about 13 minutes because some tests train the energy model). **Without the photo set** (a fresh clone of this repository), the backend tests that read the real photos are reported as **skipped** ("photo folder not present") instead of passed; all other tests must pass. The backend tests use temporary databases, synthetic energy files and synthetic photos, and never touch `backend/data` or `models/`. None of them needs the energy dataset.

## 9. Configuration and the `data_source` switch

All tunable values are in `config/config.yaml`. Restart the backend after changing it.

- `data_source: real` (default since Session 7) replays the prepared real energy data as a simulated live feed (`docs/DATA_REPORT.md` section 4). The first start fills the last 400 days (about 115,000 readings, a few seconds); after that, every poll adds the 5-minute intervals that have ended. Values are stored per kWp and multiplied by the capacity in Settings. If the prepared files are missing, the energy screens show "Real energy data has not been prepared yet. Run: python -m app.energy_data.prepare" and no numbers.
- `expected_energy.method: model` (default since Session 10) computes expected energy with the trained prediction model; `baseline` uses the interim irradiance baseline of Session 7. Results and limits: `docs/DATA_REPORT.md` section 5 (5.8: the Session 10b comparison with physical, date-free models for Jordan's winter, which did not pass the agreed rule). To retrain (from the project root, about 2–3 minutes; it never changes the data files; it runs the Session 10b tests, applies the fixed deployment rule and writes the chosen model, today the Session 10 model byte for byte, so no recalculation is needed):
  ```powershell
  backend\.venv\Scripts\python ml\energy\train_energy_model.py
  ```
  **After retraining or changing the method,** recalculate the stored expected values; until then the backend adds no new readings and logs a warning (so the history never mixes two estimators). In `backend`, with the backend stopped:
  ```powershell
  .venv\Scripts\python -m app.energy_data.recompute           # dry run: shows exactly which records would change
  .venv\Scripts\python -m app.energy_data.recompute --apply   # backs up the database first, then recalculates
  ```
  The backup goes to `backend/data/backups/` and is checked (integrity, identical content, test restore) before anything changes. Measured values, inspections and alerts are never changed. To undo: stop the backend and copy the backup over `backend/data/solarguard.db`.
- `data_source: demo` uses the central Demo Dataset (the Phase 1 data). Every record created from it is flagged `is_demo`. Switching back and forth keeps both kinds of data; nothing is deleted.
- `image_classifier: model` (default since Session 11) classifies panel photos with the trained image model (`models/image_model.tflite`: MobileNetV2 features and a logistic regression, run with TensorFlow Lite). Results and limits: `docs/DATA_REPORT.md` section 6. `filename` gives the Phase 1 file-name classification with the demonstration confidence. To retrain (from the project root, about 1 minute; it never changes the photos; it checks the counts against `models/dataset_stats.json`, runs the cross-validation and writes the model, `models/image_metrics.json` and `models/image_confusion_matrix.png`), then restart the backend:
  ```powershell
  backend\.venv\Scripts\python ml\images\train_image_model.py
  ```
  **Google Colab** (optional, not tested): copy the project folder with `Data/Raw images` to Google Drive, mount it in a notebook, then run `!pip install -r backend/requirements.txt` and `!python ml/images/train_image_model.py` from the project folder; download the three files from `models/`. The pins were tested with Python 3.11 on Windows only; Colab may need other versions, and a model trained with another TensorFlow version must be checked again with the backend tests.
- The tariff rates (Subsidized 0.072 and Non-Subsidized 0.164 JOD/kWh) are placeholders marked `TODO(verify)`. Verify them against an official source before the demonstration.

A change to `demo_dataset.json` needs no restart: the next request rebuilds the demo energy readings from the edited values (see `docs/ASSUMPTIONS.md` C34).

- `photo_assessment` (Session 14): the not-a-panel check, the 60% confidence limit, the approved energy-loss tables `energy_loss_tables` / `energy_loss_table_of` (Session 15) and `action_threshold_pct` (Session 16, 5 %: recommendations and Physical Damage alerts) (`docs/ASSUMPTIONS.md` C108–C112, C117–C130). The reference file for the not-a-panel check and the evaluation are written by (from the project root, about 1–2 minutes; it never changes the photos or the image model):
  ```powershell
  backend\.venv\Scripts\python ml\images\evaluate_assessment.py
  ```
  Run it again after retraining the image model.
- `weather` (Session 14): the Open-Meteo addresses, the 30-minute refresh and the status rules (C113–C116). The historical dataset (Amman, November–February of the winters 2020/21 to 2025/26) is downloaded and cleaned with (in `backend`, needs the internet once; the files go to `Data/Weather/`, which is not in Git):
  ```powershell
  .venv\Scripts\python -m app.weather.history
  ```
  Without it everything works; only the historical fallback of the System Status is missing. Set `enabled: false` to never contact the weather service.

## 10. Training-image statistics (Dashboard doughnut)

`models/dataset_stats.json` counts the photos per class in `Data/Raw images` (currently 25, 10, 10, 13, 15 = 73). It is included, so the Dashboard doughnut works without the photos. Regenerate it after adding or removing photos (from the project root):

```powershell
backend\.venv\Scripts\python ml\images\dataset_stats.py
```

It prints the counts and stops without writing if a class has fewer than 5 photos. After changing the photos, also retrain the image model (section 9); the training stops if the folder no longer matches `dataset_stats.json`.

## 11. Updating an existing installation

After pulling a new session, run `pip install -r requirements.txt` (backend) and `npm install` (frontend) again. From Session 7 on, also run `.venv\Scripts\python -m app.energy_data.prepare` once (in `backend`). From Session 10 on, run `.venv\Scripts\python -m app.energy_data.recompute --apply` once with the backend stopped (section 9); a new database needs nothing. Session 11 adds TensorFlow to the requirements (a large download) and switches `image_classifier` to `model`: restart the backend afterwards; your stored analyses are not changed. An existing database is updated at startup by small additive steps (`backend/app/db/migrations.py`); your data is kept. Session 14 adds one new table (`panel_assessments`) at startup and changes no existing table; to be extra safe, copy `backend/data/solarguard.db` before the first start. Run `python -m app.weather.history` once (section 9). Session 15 adds two columns to `panel_assessments` at startup; the database is first copied to `backend/data/backups/solarguard_before_schema_update_<time>.db` and checked automatically. Session 16 adds `inspections.panel_number`, `alerts.panel_number`, `alerts.resolved_at` and the table `condition_resets` in the same way; no row is changed.

## 12. Troubleshooting

- **"Cannot connect to the server. Please try again."** The backend is not running, or not on port 8000. Start it (section 5).
- **Port 8000 or 5173 already in use.** Another copy is still running. Close it, or stop it with `Ctrl+C` in its terminal.
- **`py -3.11` not found.** Install Python 3.11 from python.org and tick "Add python.exe to PATH".
- **`pip install` fails with "Could not install packages due to an OSError … No such file or directory … tensorflow\include\…".** The project folder is too deep: some TensorFlow files then pass Windows' 260-character path limit. Move the project to a shorter path (for example `C:\SolarGuard`), or enable Windows long path support, then delete `backend\.venv` and repeat section 4.
- **Panel Inspection says "Please select a valid image file …" or "Analysis failed."** The file is not a readable JPG, PNG or WEBP photo of at most 10 MB. (Only with `image_classifier: filename`, the Phase 1 mode, must the file name contain the class.)
- **Panel Inspection says "The trained image model is not available. …"** `models/image_model.tflite` is missing or damaged: run the training command (section 9) and restart the backend.
- **The backend takes 10–20 seconds to start.** It loads TensorFlow for the image model; this is normal. The first start of a new database also fills 400 days of energy readings.
- **Energy screens say "Real energy data has not been prepared yet. …"** Run `.venv\Scripts\python -m app.energy_data.prepare` in `backend` (section 4).
- **A changed password is forgotten.** There is no reset (Forgot Password is not part of the project). Stop the backend and delete `backend/data` to start from a fresh database with `123456` (this deletes everything saved).

## 13. Datasets (not included in this repository)

Two datasets were used to build SolarGuard. Neither is included, because their redistribution permissions are not confirmed. Obtain them yourself and check their terms of use before using or sharing them. Nothing in the application or the tests requires them; the included trained models are used as they are.

### 13.1 Energy dataset (DKA Solar Centre, Yulara)

| Item | Requirement |
| --- | --- |
| What it is | 5-minute monitoring data of the multi-site PV installation at Yulara, Northern Territory, Australia, for the year 2025, published by the DKA Solar Centre (Desert Knowledge Australia), https://dkasolarcentre.com.au. The exact export steps used by the project are not recorded; download the Yulara data for 1 Jan 2025 – 1 Jan 2026 at 5-minute resolution from that website, and check its terms of use. |
| Place it at | `Data/Dataset/Yulara_2025.csv` (path set by `paths.energy_dataset` in `config/config.yaml`) |
| Format | CSV with a header row. Required columns (the others are ignored): `timestamp` (site local time, no offset), `3050_Total_Site_PV_Generation_Active_Power` (kW), `3052_Environment_DG_Weather_Station_Global_Horizontal_Radiation` (W/m²), `3052_Environment_DG_Weather_Station_Pyranometer_1` (W/m², fallback), `3052_Environment_DG_Weather_Station_Weather_Temperature_Celsius` (°C). A missing column stops the preparation with a clear message. |
| The project's copy | 105,466 rows, 2025-01-01 to 2026-01-01, about 53 MB, SHA-256 `2f8dd2be35d1152297238071ec2d9eb1f84c2b01c2c817f156cfb128d9cbda55`. A file downloaded again may differ (other columns, later corrections); then the prepared data and a retrained model differ slightly from the included ones. |
| Optional | `Data/Dataset/SOURCE.txt` (rated capacity of the source plant). Not needed: `energy_data.source_rated_capacity_kw: 1820` in `config/config.yaml` is used. |
| Used by | `python -m app.energy_data.prepare` (writes `Data/Prepared/yulara_2025_prepared.csv`), then the real energy replay (`data_source: real`) and the energy-model training. |

Details: `docs/DATA_REPORT.md` sections 1, 4 and 5.

### 13.2 Panel photo set (73 photos)

| Item | Requirement |
| --- | --- |
| What it is | Photos of solar panels in five classes, used to train and evaluate the image model. Their origin and licence are not recorded in the project, so they are not distributed. Use your own photos, or a photo set whose licence you have checked. |
| Place it at | `Data/Raw images/<class>/`, one folder per class, named exactly `Clean`, `Dusty`, `Bird Droppings`, `Physical Damage`, `Electrical Fault` (path set by `paths.raw_images`) |
| Files | `.jpg`, `.jpeg`, `.png` or `.webp`. At least 5 photos per class (training stops otherwise), 10 or more recommended (`image_set` in `config/config.yaml`). |
| The project's copy | Clean 25, Dusty 10, Bird Droppings 10, Physical Damage 13, Electrical Fault 15 = 73 photos, about 43 MB (`models/dataset_stats.json`). |
| Used by | `ml/images/dataset_stats.py`, `ml/images/train_image_model.py`, `ml/images/evaluate_assessment.py`, and the backend tests that check the real photos (skipped without them). |

Details: `docs/DATA_REPORT.md` sections 2, 6 and 7, and `docs/SolarGuard_AI_Model_Documentation.md`.

### 13.3 Historical weather (Open-Meteo, downloaded by a script)

Not a dataset to obtain by hand: `python -m app.weather.history` (in `backend`) downloads the Amman winters 2020/21–2025/26 from the Open-Meteo archive (ERA5 reanalysis, no API key) into `Data/Weather/`. It is optional (only the historical fallback of the System Status uses it). Check Open-Meteo's terms of use (attribution) before redistributing the downloaded files.

## 14. Reproducing data preparation and model training

All commands run from the project root unless stated otherwise; on macOS / Linux use `backend/.venv/bin/python` instead of `backend\.venv\Scripts\python` and `/` instead of `\`. Every package is already pinned in `backend/requirements.txt`; no other requirements file is needed:

| Step | Command | Packages used (all in `backend/requirements.txt`) | Needs |
| --- | --- | --- | --- |
| 1. Prepare the energy data | `cd backend` then `.venv\Scripts\python -m app.energy_data.prepare` | pandas, numpy, PyYAML | `Data/Dataset/Yulara_2025.csv` (13.1) |
| 2. Retrain the expected-energy model | `backend\.venv\Scripts\python ml\energy\train_energy_model.py` (about 2–3 minutes) | scikit-learn (installs SciPy), pandas, numpy, joblib | Step 1 |
| 3. Recalculate stored expected values (only for an existing database) | `cd backend` then `.venv\Scripts\python -m app.energy_data.recompute`, then with `--apply` (backend stopped) | SQLAlchemy, the above | Step 2 |
| 4. Count the training photos | `backend\.venv\Scripts\python ml\images\dataset_stats.py` | Pillow | Photo set (13.2) |
| 5. Retrain the image model | `backend\.venv\Scripts\python ml\images\train_image_model.py` (about 1 minute) | TensorFlow (with Keras), scikit-learn, Pillow, numpy | Step 4; internet once (MobileNetV2 ImageNet weights) |
| 6. Rebuild the not-a-panel reference and the evaluation | `backend\.venv\Scripts\python ml\images\evaluate_assessment.py` (about 1–2 minutes) | TensorFlow, numpy, Pillow | Step 5 |
| 7. Download the historical weather (optional) | `cd backend` then `.venv\Scripts\python -m app.weather.history` | Python standard library | Internet |

What each step writes:
- Step 1: `Data/Prepared/yulara_2025_prepared.csv`, `models/energy_data_report.json`, `models/energy_baseline.json`.
- Step 2: `models/energy_model.joblib`, `models/energy_metrics.json`. The training applies a fixed deployment rule and runs its own checks; see section 9 and `docs/DATA_REPORT.md` section 5.
- Step 4: `models/dataset_stats.json` (the Dashboard doughnut).
- Step 5: `models/image_model.tflite`, `models/image_metrics.json`, `models/image_confusion_matrix.png` (repeated stratified cross-validation, 5 folds × 5 repeats; settings in `image_set.training`).
- Step 6: `models/image_reference.npz`, `models/image_assessment.json`. The script also scores non-panel images as negatives: the UI design screens in `Design and Documentation/UI - UX  Screens`, crops of `frontend/src/assets/`, and, if present, app screenshots in `presentation_backup/screenshots` (not included in this repository; the folder is skipped when missing, so the number of negatives in the report can differ from the included file).
- Restart the backend after steps 2, 5 and 6.

The included model files were produced exactly by these scripts with the project's datasets. Retraining with a different copy of a dataset, another TensorFlow or scikit-learn version, or another operating system can give slightly different models; run the backend tests afterwards (section 8). Training on Google Colab is described in section 9 (optional, not tested).
