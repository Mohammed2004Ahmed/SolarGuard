# SolarGuard – Progress

| Session | Phase | Scope | State |
| --- | --- | --- | --- |
| Setup + Phase 0 | – | Discovery (done before this file existed) | Done (per spec §0) |
| 1 | 1 | Backend foundation | Done, verified, committed (`ee5d809 Session 1 done`) |
| 2 | 1 | Shell and navigation | Done, tested, committed as "Session 2 done" (see "Session 2") |
| 3 | 1 | Dashboard and Energy Monitoring | Done, tested, committed (`c51b064 Session 3 done`), approved |
| 4 | 1 | Panel Inspection and Alerts | Done, tested, committed (`766a429 Session 4 done`), approved |
| 5 | 1 | Settings and Reports | Done, tested, committed (`a991cbc Session 5 done`), approved |
| 6 | 1 | Test and presentation | Done, tested, committed (`bb8399e Session 6 done`); accepted with Phase 1 |
| 6+ | 1 | Additional task: Account Settings (profile photo, phone number, button order) | Done, tested, committed (`f4827df`); accepted with Phase 1 |
| 6++ | 1 | Final Phase 1 changes (loss display, demo confidence) and complete Phase 1 acceptance test | Done, tested, committed (`8da131c`); **Phase 1 accepted (2026-12-08)** |
| 7 | 2 | Real Data Integration | Done, committed (`3f0e1b0`) |
| 8 | 2 | Reports and PDF (+ approved pre-Session 8 review fixes) | Done, committed (`c37efeb`) |
| 9 | 2 | Decision Engine | Done, committed (`57e9a2b`) |
| 10 | 2 | Energy Prediction Model | Done, committed (`23c39d0`) |
| 10b | 2 | Energy model for Jordan's winter (physical features) | Done, committed as "Session 10b done"; rule not passed, Session 10 model kept; awaiting your approval |
| 11–13 | 2 | – | Not started |

---

## Session 1 – Backend foundation (2026-12-07)

### Completed tasks

| Task (spec §12 Session 1) | Where | Verified by |
| --- | --- | --- |
| `config/config.yaml` with every key of §4.3 (tariffs marked `TODO(verify)`), plus `locations`, `image_classifier`, `demo.history_days`, `paths` | `config/config.yaml`, `backend/app/core/config.py` (validated at startup) | tests + manual start |
| SQLite database through SQLAlchemy 2. All tables of §6 are created on startup, with an `is_demo` flag on the data tables | `backend/app/db/` | tests |
| Seeding: demo user `admin@solarguard.com` / `123456` (bcrypt), name Mohammed Ahmed, phone empty, default avatar. Settings 16 panels / 8.8 kWp / "Amman, Jordan" / Subsidized | `backend/app/db/init_db.py` | tests + manual |
| `POST /api/auth/login` (JWT, 8 h, spec messages), `GET /api/auth/me` | `backend/app/api/auth.py` | tests + manual |
| `GET` and `PUT /api/settings/system`: server-side validation (integer 5–100, Jordan list, tariff list) and server-computed capacity | `backend/app/api/settings.py`, `backend/app/services/settings_service.py` | tests + manual |
| `change_version` in `meta` and `GET /api/changes`. It also increases when `models/dataset_stats.json` changes (§15.2) and when new demo readings arrive | `backend/app/db/meta.py`, `backend/app/services/changes.py` | tests |
| **Central Demo Dataset** in one place: one JSON file and one loader/seeder package. Values are stored per kWp, every row is flagged `is_demo` | `backend/app/demo/demo_dataset.json`, `dataset.py`, `seed.py` | tests (consistency checks) |
| **`data_source` switch** behind one interface: `DemoDataSource` / `RealDataSource`. `real` answers "Real data is not available yet. It will be connected in Session 10." and returns no numbers | `backend/app/services/data_source.py` | tests + manual run with `real` |
| `GET /api/dashboard`: all card data in one response, each card isolated (`{data, error}`), demo values flagged `is_demo: true` | `backend/app/services/dashboard.py`, `backend/app/api/data.py` | tests + manual |
| **`ImageClassifier` interface** returning class and confidence. Phase 1 `FilenameClassifier` uses keywords and the fixed confidence from the Demo Dataset (`is_demo`) | `backend/app/services/classifier.py`, CLI `backend/app/cli_classify.py` | tests (incl. all 73 real photo names) + CLI |
| Pure business functions with unit tests: capacity, drop %, daily/period loss, settings and login validation, date and one-decimal formatting | `backend/app/services/calculations.py`, `backend/app/core/formatting.py` | tests |
| Docs: assumptions (spec §13 copied, §17 handling, my decisions C1–C18), data report (§5.2.1 results), limitations (Phase 1 part), README | `docs/`, `README.md` | – |

**Test result:** `pytest`: **91 passed, 0 failed, 0 warnings** (88 at first delivery; 3 cases were added by the verification fix below).

**Manual checks run on a separate scratch database (not your real one):**
- `/docs` opens (200).
- Correct login gives a token; a wrong password gives 401 "Invalid email or password.".
- `/auth/me` returns Mohammed Ahmed.
- Defaults are 16 / 8.8 / Amman, Jordan / Subsidized.
- PUT 20 gives 11.0; 3, 150, 16.5 and "Paris, France" are rejected with clear messages.
- After restarting the server the value is still 20.
- The password column holds a `$2b$12$…` bcrypt hash.
- After the restart the row counts are unchanged (341 readings, 6 inspections, 3 alerts, all `is_demo = 1`).
- The dashboard returned flagged demo values.
- `data_source: real` returned the "not available yet" message on every data card.
- No errors appeared in the server logs.

I also started the server once with the default config (`/docs`, login and `/auth/me` OK). I then deleted the `backend/data` folder it created, so your test begins with a true first start.

### Session 1 verification (2026-12-07, after your manual checks)

**Checks you ran yourself:**
- The backend starts.
- `/docs` opens.
- Login works.
- `/auth/me` works.
- `GET /settings/system` works.
- Changing 16 to 20 panels gives 11 kWp.
- `panel_count = 3` is rejected.

**How I ran the remaining tests.** I did not stop your server (port 8000) and did not change your database or `config/config.yaml`.
- I took a snapshot of your database with SQLite's online backup, opening the source read-only.
- I ran my own servers on ports 8781–8784, pointed at scratch copies through `SOLARGUARD_CONFIG`.
- I then drove them over HTTP and recomputed every expected value directly from the copied database.

Afterwards your config SHA-256 was unchanged, and your database still had 20 / 11.0 / Amman / Subsidized with 1 user, 341 readings, 6 inspections and 3 alerts. All my servers were stopped. The driver scripts are in the session scratchpad: `verify.py` and `run.sh`.

| # | Test | Result |
| --- | --- | --- |
| 1 | Settings persist after restart: saved 25 / Ma'an / Non-Subsidized, restarted the server three more times. The values stayed, and login and `/auth/me` still worked | PASS (2/2) |
| 2 | Invalid panel counts are rejected with 422 "…whole number from 5 to 100.": 150, 16.5, 3, 4, 101, 0, −5, 16.0, "16", true, null, missing. Valid 5 → 2.75, 100 → 55.0, 16 → 8.8; a capacity sent by the client is ignored | PASS (16/16) |
| 3 | Invalid locations are rejected: "Cairo, Egypt", "Paris, France", "Amman", "amman, jordan", "", null, 7. Invalid tariffs are rejected: "Commercial", "subsidized", "Industrial", "", null. All 12 Jordan locations are accepted. Settings and `change_version` are unchanged after rejected requests | PASS (17/17) |
| 4 | Dashboard (demo): all six cards are present; five carry `is_demo: true` with no error. System Status is Normal. Today's Production, Today's Loss, Monthly Production and Monthly Loss equal independent sums from the database × capacity × tariff. Latest Alert is the newest alert in the database. The doughnut is empty with no stats file. Changing the panel count and tariff rescales the values proportionally. 401 without a token | PASS (18/18) |
| 5 | `data_source = real` (on a copy of your database and on a fresh database): the five data cards return `data: null` with "Real data is not available yet. It will be connected in Session 10." No numbers, no demo text, no rows written. A fresh database gets 0 readings, 0 inspections and 0 alerts. Changes and settings still work. Switching back to demo brings the demo values back | PASS (25/25) |
| 6 | Changes API: returns `{version}`, which equals `meta.change_version` and stays stable when nothing changes. It goes up by 1 after a settings save and not after a rejected save. It goes up by 1 when `dataset_stats.json` is created, modified or removed, and the doughnut follows the file. 401 without a token | PASS (10/10) |
| 7 | File-name classifier: the five classes give 92.0%, `is_demo=True`. Case-insensitive names and Windows paths work. `panel.jpg`, `IMG_0001.jpeg`, an empty name and the ambiguous `clean_and_dusty.jpg` give "Analysis failed. Please try again." All 73 real photo names map to their folder (25/10/10/13/15) | PASS after one fix (see below) |
| 8 | Database persistence and duplicates: four starts on the same database gave identical counts (1 user, 1 settings row, 341 readings, 6 inspections, 3 alerts). No duplicate readings `(ts_utc, is_demo)`, inspections, alert `dedupe_key`s, alerts `(title, created_at)` or users. Server logs had no errors or tracebacks | PASS (4/4) |

**Issue found and fixed (within Session 1 scope).** The keyword rule also searched the file **extension**, so `photo.dust` was classified as Dusty. It now uses only the base name without its extension (`backend/app/services/classifier.py`). Regression cases `photo.dust`, `panel.clean` and `.jpg` were added to `backend/tests/test_classifier.py`. I reran the full suite (91 passed) and the CLI: `photo.dust` now gives "Analysis failed…", and `dusty.v2.jpg` and `Dusty 1.jpeg` still give Dusty. `docs/ASSUMPTIONS.md` C10 is updated. Your running server, if started with `--reload`, has picked up the change automatically.

**Limits of this verification:**
- The live runs happened at about 03:40 Amman time, so Today's Production was correctly 0 and the daylight path could not be seen live. The unit tests cover it with a fixed clock: 10:30 values, and the hourly growth with its `change_version` bump.
- The `data_source = real` test used config copies (identical except for that one key), not an edit of your `config/config.yaml`. The code reads only that key, so the behaviour is the same.

### Files created

```
.gitignore
README.md
PROGRESS.md
config/config.yaml
docs/ASSUMPTIONS.md  docs/DATA_REPORT.md  docs/LIMITATIONS.md
backend/requirements.txt  backend/pytest.ini
backend/app/__init__.py  main.py  factory.py  cli_classify.py
backend/app/core/   __init__.py config.py clock.py security.py texts.py formatting.py
backend/app/db/     __init__.py base.py models.py meta.py init_db.py
backend/app/demo/   __init__.py demo_dataset.json dataset.py seed.py
backend/app/services/ __init__.py calculations.py classifier.py data_source.py dashboard.py settings_service.py changes.py
backend/app/api/    __init__.py deps.py auth.py settings.py data.py
backend/app/schemas/ __init__.py auth.py settings.py
backend/app/engine/ __init__.py            (empty; Decision Engine is Session 4 / 9)
backend/tests/      __init__.py conftest.py test_calculations.py test_classifier.py test_demo_dataset.py
                    test_api_auth.py test_api_settings.py test_api_dashboard.py
backend/.venv/      (local virtual environment, git-ignored)
```

No existing file was modified. `Data/` and `Design and Documentation/` were not touched.

### Not done / deliberately left for later sessions

- **No frontend** (Session 2).
- **`models/dataset_stats.json` is not generated.** The reader exists, but the file is generated in Session 3 (spec U2), so the doughnut card currently returns no data. The frontend will show "No inspection data available yet." for it.
- `GET /energy/last7days`, `/alerts`, `DELETE /alerts/{id}`, `POST /inspections/analyze` (Sessions 3–4). `alert_for_inspection` is Session 4. The demo alert texts already use the §5.6 content table.
- `daily_results` and `anomaly_cases` tables exist but are empty. Demo case data for Reports comes in Session 5; the band/engine functions come in Session 9.
- Reports, the PDF, account/avatar/password endpoints, and polling (Sessions 5, 11, 12).
- `python-multipart`, APScheduler, ReportLab and the ML packages are not installed yet. Each is added in the session that uses it.

### Issues / blockers / things you should know

1. ~~No git repository existed.~~ **Resolved:** with your approval the repository was created and Session 1 was committed as `ee5d809 Session 1 done` (see Session 2, Part 1).
2. **Folder names differ from the spec.** The root is `Solar Guard Project/`, and folders use spaces (`Data/Raw images/Bird Droppings`, `UI - UX  Screens`) instead of underscores. The original `SPEC.md` is not in `Project Requirement/`. This does not affect Session 1 (recorded as C1).
3. **Phase 0 artefacts were missing.** No `PROGRESS.md` or `docs/` existed. I created them, and copied the §5.2.1 inspection results into `docs/DATA_REPORT.md` without re-inspecting the dataset.
4. **Placeholder demo values.** The demo classifier confidence is 92.0% for all five classes (U3), and System Status is fixed at Normal (U1). You can change either in `demo_dataset.json`.
5. **Tariffs** remain `TODO(verify)` (U7).
6. **`--reload` does not watch the config file.** It only watches `backend/`. After editing `config/config.yaml`, stop the server (Ctrl+C) and start it again.

---

## How to test this session (Session 1)

All commands are for **PowerShell**. Open a terminal in the project folder.

**1. Automatic tests**

```powershell
cd "<project root>\backend"
.venv\Scripts\python -m pytest
```
Expected: `91 passed`.

**2. Start the server** (leave this terminal open)

```powershell
cd "<project root>\backend"
.venv\Scripts\python -m uvicorn app.main:app --reload
```
Expected: a line `SolarGuard started: data_source=demo, image_classifier=filename …` and no red errors.

**3. In the browser, open http://127.0.0.1:8000/docs** ✔ "/docs opens".

**4. Login:** open `POST /api/auth/login` → *Try it out* → body `{"email": "admin@solarguard.com", "password": "123456"}` → *Execute*.
- Expected: 200 with `access_token`. Copy the token.
- Try again with password `wrong`. Expected: 401 `"Invalid email or password."`.
- Also try an empty email (`"Email is required."`) and `"email": "admin"` (`"Please enter a valid email address."`).

**5. Authorize:** click the **Authorize** button (padlock) at the top right, paste the token, and click *Authorize*.

**6. Who am I:** `GET /api/auth/me` → Execute. Expected: `"name": "Mohammed Ahmed"`.

**7. Default settings:** `GET /api/settings/system`. Expected: `panel_count 16`, `capacity_kwp 8.8`, `"Amman, Jordan"`, `"Subsidized"`.

**8. Change settings:** `PUT /api/settings/system` with `{"panel_count": 20, "location": "Amman, Jordan", "tariff_type": "Subsidized"}`. Expected: `capacity_kwp 11`.
- Repeat with `panel_count` set to `3`, then `150`, then `16.5`. Each one gives 422 "Number of solar panels must be a whole number from 5 to 100.".
- Try `"location": "Cairo, Egypt"`. Expected: 422 "Location must be one of the listed locations in Jordan.".

**9. Restart:** press Ctrl+C in the server terminal and run the start command again. Log in, authorize again and run `GET /api/settings/system`. Expected: still `20` / `11`.

**10. Password is hashed** (second terminal):
```powershell
cd "<project root>\backend"
.venv\Scripts\python -c "import sqlite3; print(sqlite3.connect('data/solarguard.db').execute('select email, password_hash from users').fetchall())"
```
Expected: a value starting with `$2b$12$`, never `123456`.

**11. Demo Dataset in one place:** open `backend\app\demo\demo_dataset.json` (data), `dataset.py` (loader) and `seed.py` (writes it to the database). Then run `GET /api/dashboard` in /docs.
- Expected: `"data_source": "demo"`, `"is_demo": true`, and every card with `"is_demo": true`.
- `system_status` is `Normal`.
- `latest_alert` is "Panel Dust Accumulation Detected".
- `today_production` grows during daylight hours in Amman. Before 07:00 Amman time it is 0, which is correct.
- `panel_condition_distribution` is `null` until Session 3.

Optional check that the numbers come from the dataset: stop the server, delete the `backend\data` folder, change one `actual_kwh_per_kwp` in the JSON, start again, and compare `monthly_summary`.

**12. `data_source` switch:** stop the server and set `data_source: real` in `config\config.yaml`. Start the server, log in again and run `GET /api/dashboard`.
- Expected: `"data_source": "real"`. Every data card has `"data": null` and the error "Real data is not available yet. It will be connected in Session 10.". No numbers appear.
- Set the value back to `data_source: demo` and restart. The demo values return.

**13. ImageClassifier:**
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m app.cli_classify "Dusty 1.jpeg" "dusty_1.jpg" "Electrical Fault 2.jpeg" "panel.jpg"
```
Expected: `class=Dusty, confidence=92.0%, is_demo=True, method=filename` for the dusty names, `Electrical Fault` for the third name, and `Analysis failed. Please try again.` for `panel.jpg`.

**Reset to a clean first start at any time:** stop the server and delete the `backend\data` folder.

---

## Session 2 – Shell and navigation (2026-12-07)

### Part 1: git initialisation and the Session 1 commit

- I ran `git init -b main` in the project folder. No global git identity existed, so I set a **repository-local** one (your username as `user.name`, your account email as `user.email`). Change it with `git config user.name "…"` / `git config user.email "…"` in the project folder if you prefer another identity.
- I hardened `.gitignore`. It now excludes the databases (`backend/data/`, `*.db`, `*.sqlite*`), the virtual environments, the secrets (`.jwt_secret`, `.env*`, `*.pem`, `*.key`), caches, logs, temporary files, `node_modules/` and `frontend/dist/`.
- I kept the **raw data out of git** (`Data/Dataset/` with the 53 MB CSV, and `Data/Raw images/` with 43 MB of photos). They are inputs the code never modifies, and large binaries cannot be removed from git history later. To version them, delete the two lines in `.gitignore`.
- **Checks before committing:**
  - 62 files were listed for your review.
  - A secret scan found only code identifiers and the spec's published demo login (`admin@solarguard.com` / `123456`). There were no keys, tokens or secret values.
  - Your personal email appears in no committed file.
  - No file was larger than 500 KB.
- Commit: **`ee5d809 Session 1 done`** (62 files). The CRLF warnings at commit time are only Windows line-ending notices.

### Part 2: tariffs (unchanged)

The tariff values stay the placeholders `Subsidized 0.072` and `Non-Subsidized 0.164` JOD/kWh, each marked `TODO(verify)` in `config/config.yaml`. **They still need to be verified against the official EMRC tariff table or a real bill before the demonstration (D3, U7).** This does not block frontend work. No value was changed and no rate was invented.

### Part 3: completed tasks (spec §12 Session 2)

| Task | Where |
| --- | --- |
| React 18 + Vite + React Router + Tailwind CSS project, with pinned versions | `frontend/package.json`, `vite.config.js` |
| **Login page:** the `Login_bg` photo on the left; a curved edge with the green and blue bands; the logo (sun, tilted panel, green arc) with "SolarGuard" and "Monitor • Detect • Protect" between two rules; an email field with an envelope icon; a password field with a lock icon and an eye toggle (hidden by default); Remember Me (visual only); Forgot Password?; the Login button with its icon; a divider; "Don't have an account? Register" | `src/pages/LoginPage.jsx`, `src/components/Logo.jsx` |
| **Login behaviour:** no messages when the page opens; field messages under the fields; "Invalid email or password." under the button; Enter submits; email case-insensitive; straight to Dashboard with no spinner or delay; Forgot Password and Register show "This feature is under development."; real login through the Session 1 backend | `LoginPage.jsx`, `src/utils/validation.js`, `src/hooks/useAuth.jsx`, `src/api/` |
| **Session:** token in sessionStorage, 8 h expiry, F5 keeps you signed in, closing the tab ends the session, a 401 clears the session and goes to Login, internal routes are guarded | `src/utils/session.js`, `src/api/client.js`, `src/components/RequireAuth.jsx`, `src/App.jsx` |
| **Sidebar:** logo with "Solar" white and "Guard" yellow and no tagline; items in the spec order; thin divider; Settings; Logout; `Sidebar_bottom` photo; only the current page highlighted, with no badges | `src/components/Sidebar.jsx`, `src/pages/pageMeta.js` |
| **Top Bar:** sidebar toggle; bell that opens Alerts; default avatar; name from `GET /auth/me` (the email is never shown); dropdown with exactly About and Help, which only show "This feature is under development." | `src/components/TopBar.jsx`, `src/hooks/useNotice.jsx` |
| **Logout:** "Are you sure you want to log out?" with OK and Cancel | `src/components/ConfirmDialog.jsx`, `src/components/AppLayout.jsx` |
| **Responsive (A15):** below 900 px the sidebar is hidden by default and opens as an overlay; choosing a page closes it | `AppLayout.jsx` |
| **Six page skeletons:** each shows its icon, title and description below the Top Bar, styled per reference | `src/pages/*Page.jsx`, `src/components/PageHeader.jsx` |
| Frontend tests (Vitest + Testing Library) | `src/utils/utils.test.js`, `src/App.test.jsx` |
| Docs: README run commands for the frontend; ASSUMPTIONS C19–C29 | `README.md`, `docs/ASSUMPTIONS.md` |

The backend was **not modified** in Session 2.

### Test results

| Test | Result |
| --- | --- |
| Frontend unit and component tests: `npm test` (validation, session storage, Login messages, eye toggle, under-development notices, redirect, sidebar order/divider/highlight, six page headers, top bar name/no email/no badge, About/Help, sidebar toggle, Logout OK/Cancel, 401 → Login, server unreachable) | **27 passed, 0 failed** |
| **Live browser test** (headless Edge driven via the DevTools protocol; real Vite dev server; real backend on a *copy* of your database) | **41/41 passed**, with no errors in the backend or Vite logs |
| Backend regression (`pytest`) | **91 passed** |
| Production build (`npm run build`) | OK |
| Spec §14.10 search for sample numbers from the designs in UI code | None (the only hits were CSS shadow opacity and SVG coordinates) |
| No UI code imports demo data (§5.7) | Confirmed |

**What the live browser test covered:**
- The app opens on Login with no messages.
- Empty, malformed and wrong-password submissions show the exact messages in the right places.
- The eye toggle works.
- Forgot Password and Register show the message.
- A correct login (mixed-case email) goes to /dashboard, with the token in sessionStorage.
- The name is shown and the email never is.
- The bell has no badge.
- The sidebar order, colours, divider and photo are correct.
- All six pages show the right route, title and description below the Top Bar, with exactly one item highlighted.
- The About/Help dropdown works.
- The sidebar hides and shows.
- The bell opens Alerts.
- F5 keeps the session.
- Logout dialog: Cancel stays, OK goes to Login.
- An internal URL while signed out goes to Login.
- A new tab after closing asks for login.
- At 420 px wide the sidebar is hidden, opens as an overlay, and closes after navigation.

**Issues found by the live test and fixed:**
1. Edge showed a **second eye icon** (its built-in password reveal) in the password field. It is now hidden with CSS.
2. The envelope and padlock icons rendered as plain blocks. They are now custom SVGs that match the reference.
3. Visual alignment with the references:
   - the logo emblem was enlarged;
   - sidebar icons are now filled where the reference shows solid icons;
   - the Energy Monitoring header icon is now plain bars without axes.

Screenshots from the final run are in the session scratchpad (`e2e/shots/`).

### Final change: password visibility toggle (after your review)

You asked that the toggle icon show the **current state**. Before this change it showed the action instead (an open eye while the password was hidden).

| Password state | Icon now |
| --- | --- |
| Hidden (default, `type="password"`) | **Closed eye** (`EyeOff`) |
| Visible (`type="text"`) | **Open eye** (`Eye`) |

- **Code:** one change in `frontend/src/pages/LoginPage.jsx` swaps which icon is rendered for each state, and adds `data-testid="eye-open"` / `"eye-closed"` so tests can see which icon is shown.
- **Unchanged:** the button keeps its accessible name ("Show password" / "Hide password") and its position, size and style. No other UI element was touched.
- **Test:** `frontend/src/App.test.jsx` now checks both states and the return to hidden. In each state exactly one icon is present.

**Final test results (after the change):**

| Test | Result |
| --- | --- |
| Frontend automated tests (`npm test`) | **27 passed, 0 failed** |
| Production build (`npm run build`) | **OK** |
| Live browser test (headless Edge, real dev server and backend on a database copy). It now also checks the three toggle states: hidden = closed eye, visible = open eye, hidden again = closed eye | **43/43 passed**; no backend errors |
| Backend regression (`pytest`, backend unchanged) | 91 passed (run earlier in Session 2) |

**Note on the test harness:** in one live run, the Vite log of my *test harness* contained a "Found another Vite dev process" line. It came from a duplicate start attempt that exited at once, while the test ran on the single dev server the harness had started. I checked a clean `npm run dev` start afterwards: no errors, and no leftover processes. This is unrelated to the app.

### Files created or modified in Session 2

```
modified: README.md  docs/ASSUMPTIONS.md  PROGRESS.md   (.gitignore was hardened before, and is part of ee5d809)
created:  frontend/package.json  frontend/package-lock.json  frontend/vite.config.js  frontend/index.html
          frontend/src/main.jsx  App.jsx  index.css  setupTests.js  App.test.jsx
          frontend/src/api/client.js  auth.js
          frontend/src/hooks/useAuth.jsx  useNotice.jsx
          frontend/src/utils/texts.js  validation.js  session.js  utils.test.js
          frontend/src/components/AppLayout.jsx  Sidebar.jsx  TopBar.jsx  PageHeader.jsx  Logo.jsx
                                  ConfirmDialog.jsx  RequireAuth.jsx
          frontend/src/pages/pageMeta.js  LoginPage.jsx  DashboardPage.jsx  EnergyMonitoringPage.jsx
                             PanelInspectionPage.jsx  AlertsPage.jsx  ReportsPage.jsx  SettingsPage.jsx
          frontend/src/assets/login_bg.jpeg  sidebar_bottom.jpeg   (copies of the reference photos)
```

### Not done / left for later sessions (by design)

- **Page content:** the Dashboard and Energy Monitoring cards and charts (Session 3); Panel Inspection and Alerts (Session 4); Settings and Reports (Session 5). The pages are header-only skeletons.
- **Bell count:** the badge stays hidden until `GET /alerts` exists (Session 4). The Alerts "{N} Active Alerts" pill and the Reports "Download PDF" button come with their sessions (C20, C21).
- **Profile photo:** the default avatar icon is shown until Session 12. Polling starts in Session 12.
- **Frontend number/date formatting utility (§11):** not needed yet, because no numbers are displayed. It will be added with its unit tests in Session 3.
- **Recharts:** not installed yet (Session 3).

### Issues / blockers / things you should know

1. **Tariffs** remain placeholders marked `TODO(verify)` (see Part 2). This is not blocking.
2. **Visual fidelity limits.**
   - The Login photo, curve, bands and leaves are rebuilt in code. Proportions are close to the reference, not pixel-identical.
   - The decorative blurred leaves of the reference are simple SVG leaves.
   - Fonts use the system font (Segoe UI on Windows) rather than a downloaded web font.
3. **The profile photo** in the references is a real photo. Until Session 12 the default avatar icon is shown, as spec §6 requires.
4. **Session 2 is committed** with the message "Session 2 done" after your review (see the commit hash in the final report and `git log`).
5. **Raw data is not in git** (see Part 1). Tell me if you want it versioned.

---

## How to test this session (Session 2)

Use **two PowerShell terminals**.

**1. Automatic tests**
```powershell
cd "<project root>\frontend"
npm test
cd ..\backend
.venv\Scripts\python -m pytest
```
Expected: `27 passed` (frontend) and `91 passed` (backend).

**2. Start the backend** (terminal 1; skip this if your server is already running on port 8000)
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m uvicorn app.main:app --reload
```

**3. Start the frontend** (terminal 2)
```powershell
cd "<project root>\frontend"
npm run dev
```
Then open **http://127.0.0.1:5173**. Neither terminal should show red errors.

**4. Checklist (spec §16.2 Session 2)**
- [ ] Put the Login screen next to `Design and Documentation/UI - UX  Screens/Login.jpeg`: image on the left, form on the right, curved edge, the logo, and the eye icon.
- [ ] Eye icon: a **closed eye** while the password is hidden (default). Click it: the password becomes readable and the icon is an **open eye**. Click again: hidden, with a closed eye.
- [ ] No error messages when the screen opens.
- [ ] Press **Login** with empty fields: "Email is required." and "Password is required." appear under the fields.
- [ ] Type `admin` as the email: "Please enter a valid email address.".
- [ ] Use `admin@solarguard.com` with a wrong password: "Invalid email or password." appears under the Login button. Pressing Enter also submits.
- [ ] **Forgot Password?** and **Register** show "This feature is under development." and nothing else.
- [ ] `admin@solarguard.com` / `123456` takes you to Dashboard at once, with no loading indicator.
- [ ] **Sidebar:**
  - order Dashboard, Energy Monitoring, Panel Inspection, Alerts, Reports, divider, Settings, Logout;
  - "Solar" white and "Guard" yellow, without the tagline;
  - the panel photo at the bottom;
  - only the current page highlighted.
- [ ] **Top bar:**
  - ☰ hides and shows the sidebar;
  - the bell opens Alerts (no number yet, see C20);
  - the name shows "Mohammed Ahmed", with an arrow;
  - clicking the name, photo or arrow opens **About** and **Help**, which show the message.
- [ ] Click through all six pages. Each shows its icon, title and description **below** the top bar.
- [ ] **Logout:** "Are you sure you want to log out?". Cancel keeps you on the page; OK returns to Login.
- [ ] **F5** keeps you signed in. Close the tab, open http://127.0.0.1:5173/dashboard in a new tab, and you are asked to log in. Opening an internal address while signed out (for example http://127.0.0.1:5173/settings) sends you to Login.
- [ ] Optional: make the browser narrower than 900 px. The sidebar hides and ☰ opens it as an overlay.
- [ ] Optional: stop the backend and try to log in. "Cannot connect to the server. Please try again." appears under the Login button.

When everything passes, send: "Session 2 passed my tests. Commit the work with the message Session 2 done."

---

## Session 3 – Dashboard and Energy Monitoring (2026-12-07)

Decisions you approved before the work started:
- Data strategy option 1: keep the Demo Dataset and follow the original roadmap.
- Energy banner status option A: one Demo Dataset value (C30).
- Latest Alert tinted by priority: High red, Medium orange, Low blue (C31).
- `models/dataset_stats.json` is committed (C35).

Tariffs are unchanged (0.072 / 0.164, still `TODO(verify)`).

### Completed tasks (spec §12 Session 3, §9.2, §9.3)

| Task | Where | Verified by |
| --- | --- | --- |
| **Dashboard**, all six cards from `GET /api/dashboard`, in the reference order and layout (two columns). <br>• System Status: green, amber or red. <br>• Today's Production: Expected and Actual. <br>• Today's Financial Loss. <br>• Monthly Summary: exactly two values. <br>• Latest Alert: title, description, priority, date · time, tinted by priority, "View Details →" goes to Alerts, empty text "No active alerts.". <br>• Panel Condition Distribution: Recharts doughnut in the five design colours; legend shows name, count and % to one decimal; centre shows the total and "Total Training Images"; ⋯ hides and shows the sidebar with no menu; empty text. | `frontend/src/pages/DashboardPage.jsx`, `frontend/src/components/dashboard/` | vitest + live browser |
| Card isolation: a failing card shows N/A and its own message; the others keep working. Unreachable server: "Cannot connect to the server. Please try again." | same | vitest |
| **Energy Monitoring**: <br>• Expected (blue), Actual (green) and Difference (red, "X.XX kWh lower/higher than expected (Y.Y%)" with a down or up arrow) cards. <br>• "Last 7 Days Comparison" line chart: Expected blue, Actual green; dates such as "Nov 30"; "Energy (kWh)" axis; legend; hover shows the day's values. <br>• Status banner with the three titles and the second line (lower / higher / in line), with blue, amber or red tints. <br>• No data: N/A, empty chart, "No energy data available yet.". <br>• No date picker. | `frontend/src/pages/EnergyMonitoringPage.jsx` | vitest + live browser |
| New endpoint `GET /api/energy/last7days`: the last 7 closed days (today excluded, A3), per-day kWh, totals, difference, direction, status and `is_demo`. Same shape for demo and real; real mode returns the "not available yet" message and no numbers (C32, C33) | `backend/app/services/energy.py`, `backend/app/api/energy.py` | pytest |
| Banner status from the Demo Dataset (`energy_status_last_7_days`, C30), exposed through the `DataSource` interface (real mode: not available) | `backend/app/demo/demo_dataset.json`, `dataset.py`, `backend/app/services/data_source.py` | pytest (consistency with the data) |
| **"Change a value in the Demo Dataset and reload"** works without a restart. A changed file is detected by its fingerprint, and only the demo energy readings are rebuilt. `change_version` increases. An invalid file is logged once and the previous values stay (C34) | `backend/app/demo/seed.py`, `backend/app/services/data_source.py`, `backend/app/factory.py` | pytest + live browser |
| `models/dataset_stats.json` generated from the photo folders (U2): **25, 10, 10, 13, 15 = 73**, with the min-5 and warn-10 rules from config. One command (C35) | `ml/images/dataset_stats.py`, `backend/app/services/image_stats.py`, `config/config.yaml` (`paths.raw_images`) | pytest |
| Shared formatting (spec §11): kWh and JOD with 2 decimals and thousands separators, % with 1 decimal, whole counts, N/A, "Nov 16, 2026", "02:30 PM", all in Asia/Amman | `frontend/src/utils/format.js` | vitest |
| Docs: assumptions C30–C38, Session 3 limitations, the README command for the image statistics | `docs/`, `README.md` | – |

### Test results

| Check | Result |
| --- | --- |
| Backend `pytest` | **116 passed**, 0 failed (91 before + 25 new: energy endpoint, live reload, image statistics, dataset consistency) |
| Frontend `vitest` | **59 passed**, 0 failed, no warnings (27 before + 32 new: formatting, Dashboard, Energy Monitoring) |
| Production build `vite build` | Succeeds. One size notice: the bundle is 682 kB (Recharts). It is a warning only; code splitting can come later if wanted. |
| Hardcoded design numbers (21 kWh, 18.5, 0.35 JOD, 520, 8.50, 11.9 %, …) | None in application code; the only matches were SVG coordinates and one doc-comment example |
| Live end-to-end test in headless Edge | **33 / 33 checks passed** (details below) |

**How the live test ran.** Nothing of yours was touched.
- The test used copies of your database (taken with SQLite's online backup, read-only source), of `demo_dataset.json` and of `dataset_stats.json`.
- It ran a test backend on port 8791 and Vite on port 5173.
- Your server on port 8000 kept running.
- The SHA-256 of your database, `config/config.yaml`, `demo_dataset.json` and `models/dataset_stats.json` was identical before and after.

**What the live test checked:**
- Every Dashboard value on screen equals the backend value after formatting:
  - Today's Production, Today's Financial Loss and Monthly Summary;
  - System Status;
  - Latest Alert: title, "Medium Priority", "Dec 5, 2026 · 02:30 PM" and the orange tint.
- Doughnut:
  - legend "Clean 25 34.2%, Dusty 10 13.7%, Bird Droppings 10 13.7%, Physical Damage 13 17.8%, Electrical Fault 15 20.5%";
  - centre shows 73;
  - five sectors in the design colours.
- ⋯ changes the sidebar width 250 → 0 → 250 px and opens no menu.
- View Details and the bell both open /alerts.
- Energy Monitoring on your data copy (20 panels, 11 kWp):
  - Expected 313.28 kWh, Actual 294.69 kWh, "18.59 kWh lower than expected (5.9%)";
  - axis dates Nov 30 … Dec 6;
  - lines blue and green; legend Expected, Actual;
  - banner "Performance is within normal range / Actual production is 5.9% lower than expected.".
- Hovering the Dec 3 point shows "Dec 3, 2026 · Expected: 45.54 kWh · Actual: 43.34 kWh".
- **Consistency:**
  - Monthly Production (252.34 kWh) equals the December days of the 7-day chart plus today, exactly.
  - Both screens use the same capacity (11 kWp).
- **Demo-data proof:**
  - Every actual value in the dataset copy was set to 3.0 kWh/kWp, and the statuses to Critical and Warning.
  - After a browser reload, Actual showed **231.00 kWh** (= 7 × 3.0 × 11), the banner turned Warning and System Status turned Critical.
  - After the file was restored, 294.69 kWh came back.
- At 820 px width the cards stack with no horizontal overflow.
- The backend log showed no errors.

Note: the test ran at 05:21 Amman time. Today's Production showed 0.00 kWh, which is correct: the first demo production hour ends at 07:00 (C5).

### Problems found and fixed during this session

1. **Fingerprint never saved.** `set_meta` flushes new rows at once, so the "anything to commit?" test in `prepare` saw nothing. The fingerprint was never stored, so edits were never detected. `prepare` now always commits (a commit with nothing pending costs nothing).
2. **Duplicate readings after a rebuild.** With autoflush off, rows added by the rebuild were invisible to the next "which readings exist?" query, which caused a UNIQUE error. `ensure_demo_energy` now flushes its inserts.
3. **Invalid dataset file.** Broken JSON raised a raw `JSONDecodeError` instead of `DemoDatasetError`, so the "keep the last good values" path did not run. The loader now wraps it.
4. **Live test findings:**
   - Recharts 3 ignored the custom legend order (it showed Actual, Expected). The legend is now drawn in the card header, as in the design.
   - The tooltip listed Expected twice, because the area fill shares its data key; this also caused React's duplicate-key warning. The tooltip now reads the data point directly.
   - At the reference width (1373 px), the Latest Alert title was cut off and the Difference text wrapped onto three lines. Both were fixed.
   - The Monthly Summary icon was replaced with the rising-bars icon from the design.

### Files created or modified in Session 3

- **Backend, new:**
  - `app/services/energy.py`
  - `app/api/energy.py`
  - `app/services/image_stats.py`
  - `tests/test_api_energy.py`
  - `tests/test_image_stats.py`
- **Backend, modified:**
  - `app/demo/demo_dataset.json` (adds `energy_status_last_7_days`)
  - `app/demo/dataset.py`
  - `app/demo/seed.py`
  - `app/services/data_source.py`
  - `app/factory.py`
  - `tests/test_demo_dataset.py`
- **ML / models, new:**
  - `ml/images/dataset_stats.py`
  - `models/dataset_stats.json`
- **Config:** `config/config.yaml` adds only `paths.raw_images`; tariffs unchanged.
- **Frontend, new:**
  - `src/utils/format.js` and `format.test.js`
  - `src/api/dashboard.js` and `src/api/energy.js`
  - `src/hooks/useApiData.js`
  - `src/components/Card.jsx`
  - `src/components/dashboard/DashboardCards.jsx` and `PanelConditionCard.jsx`
  - `src/pages/Session3.test.jsx`
- **Frontend, modified:**
  - `src/pages/DashboardPage.jsx`
  - `src/pages/EnergyMonitoringPage.jsx`
  - `src/utils/texts.js`
  - `src/setupTests.js` (ResizeObserver stub for Recharts)
  - `package.json` and `package-lock.json` (recharts 3.11.3 and react-is 18.3.1, exact versions)
- **Docs:**
  - `PROGRESS.md`
  - `README.md`
  - `docs/ASSUMPTIONS.md`
  - `docs/LIMITATIONS.md`

### Not done / left for later sessions (by design)

- The bell counter and the Alerts page come in Session 4. The bell already opens Alerts; the badge stays hidden (C20).
- Automatic polling of `/changes` comes in Session 12 (D11). Both pages load when opened, and a browser reload fetches fresh data.
- The statuses are computed by the Decision Engine from Session 9 on. Until then, the System Status and the banner status come from the Demo Dataset (U1, C30).
- Real energy data arrives in Session 10.

### Issues / things you should know

- **Your running server (port 8000) still runs the Session 2 code.** Restart it to get the new endpoint and the dataset-change detection.
  - At its first start with the new code, it records the fingerprint of `demo_dataset.json`.
  - It does not rebuild anything, because your stored readings already match the file. The only change to the file is the new status field; no energy value changed.
- `models/dataset_stats.json` now exists. Your running server already reads it, so the Dashboard doughnut shows 73 images there too.
- The browser console shows two React Router "v7 future flag" notices in development (from the Session 2 router setup). They are information only and do not appear in the production build. I left them, because changing the router is outside the Session 3 scope.

---

## How to test this session (Session 3)

Use **two PowerShell terminals**.

**1. Automatic tests**
```powershell
cd "<project root>\frontend"
npm test
npm run build
cd ..\backend
.venv\Scripts\python -m pytest
```
Expected: `59 passed` (frontend), a successful build (a chunk-size notice is normal), and `116 passed` (backend).

**2. Image statistics** (from the project root)
```powershell
cd "<project root>"
backend\.venv\Scripts\python ml\images\dataset_stats.py
```
Expected: Clean 25, Dusty 10, Bird Droppings 10, Physical Damage 13, Electrical Fault 15, Total 73. The file `models/dataset_stats.json` stays unchanged (`git status` shows nothing new).

**3. Restart the backend** (terminal 1; stop the old one with Ctrl+C first, because it runs the Session 2 code)
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m uvicorn app.main:app --reload
```

**4. Start the frontend** (terminal 2)
```powershell
cd "<project root>\frontend"
npm run dev
```
Open **http://127.0.0.1:5173** and log in with `admin@solarguard.com` / `123456`.

**5. Checklist (spec §16.2 Session 3)**
- [ ] Put Dashboard next to `Design and Documentation/UI - UX  Screens/Dashboard.jpeg` and compare card by card.
  - Left column: System Status, Today's Production, Today's Financial Loss, Monthly Summary.
  - Right column: Latest Alert, Panel Condition Distribution.
- [ ] **Numbers come from the backend.**
  1. Open `backend/app/demo/demo_dataset.json`.
  2. Change `"system_status": "Normal"` to `"Warning"` and save.
  3. Reload the Dashboard (F5): System Status turns amber "Warning".
  4. Change `"energy_status_last_7_days"` to `"Critical"`, or change one `actual_kwh_per_kwp` value in `daily_profile` (for example the entry with `"day_offset": -1`), save, and reload Energy Monitoring: the banner or the numbers change.
  5. **Undo your edits afterwards** (`git checkout backend/app/demo/demo_dataset.json`) and reload: the original values return.
- [ ] **Consistency.** Monthly Production = the December days in the Energy Monitoring chart (hover each point) + Today's Actual. This exact check holds while the 7-day window still contains the 1st of the month (until Dec 8); later, earlier days of the month are also counted. Before 07:00 Amman time, Today shows 0.00 kWh.
- [ ] **Doughnut:** Clean 25 34.2%, Dusty 10 13.7%, Bird Droppings 10 13.7%, Physical Damage 13 17.8%, Electrical Fault 15 20.5%. The centre shows 73 and "Total Training Images".
- [ ] The **⋯** icon hides and restores the sidebar. **View Details →** and the **bell** open Alerts.
- [ ] The Latest Alert shows its priority and date/time, and its tint matches the priority (the demo latest alert is Medium, orange).
- [ ] **Energy Monitoring:**
  - three cards;
  - the chart shows 7 dates ending yesterday;
  - hovering a point shows that day's values;
  - the legend reads Expected (blue), Actual (green);
  - the banner sits below the chart.
- [ ] **Formatting:** kWh and JOD with two decimals, percentages with one.
- [ ] **Settings effect:** in the Settings API (`/docs`, `PUT /api/settings/system`), set 16 panels. After a reload, every kWh and JOD value is 16/20 of the value at 20 panels, and the percentages are unchanged. Set 20 again afterwards.
- [ ] Optional: stop the backend and reload Dashboard. "Cannot connect to the server. Please try again." appears, and the cards show N/A.

When everything passes, tell me whether Session 3 is approved. I will not start Session 4 until you say so.

---

## Session 4 – Panel Inspection and Alerts (2026-12-07)

### Before the work: your backend server

Your server on port 8000 was started with `uvicorn … --reload` (PIDs 23524/31732).
- It had **already reloaded the Session 3 code by itself** (new worker at 05:17). It reported version "0.3.0 (Session 3)", and `GET /api/energy/last7days` answered 200 with a valid token.
- I therefore did not kill it. Stopping a server you started in your own terminal would only have detached it from that terminal.

Your database at that point, checked read-only:
- 341 energy readings, 6 inspections, 3 alerts, 1 user, 20 panels;
- nothing deleted or recreated;
- the only new item was the `demo_dataset_sha256` meta value written by the Session 3 code. It matched the file, so nothing was rebuilt.

During Session 4 the server reloaded again with each backend edit. It now runs the Session 4 code ("0.4.0 (Session 4)").
- It applied the new additive migration to your database: a nullable column `inspections.request_id` plus its unique index.
- Your rows are unchanged: 6 inspections, 3 alerts, 341 readings, 20 panels.
- I tested the migration on a copy of your database first; every existing row was identical afterwards.

### Completed tasks (spec §12 Session 4, §5.5.1, §5.6, §9.4, §9.5, §15.1)

| Task | Where | Verified by |
| --- | --- | --- |
| `POST /api/inspections/analyze` (multipart photo + request id). <br>• Validates the photo by its content (JPG, PNG, WEBP) and by `upload_max_mb`. <br>• Classifies through the single `ImageClassifier` (Phase 1: file-name keywords + fixed Demo Dataset confidence). <br>• Stores the inspection and, for a non-Clean result, its alert in **one transaction**, then increases `change_version`. <br>• An invalid file or a failed classification stores nothing. <br>• The same request id twice stores once (C39, C41, C42). | `backend/app/services/inspections.py`, `backend/app/api/inspections.py` | pytest (all 73 real photos) + live browser |
| `alert_for_inspection`: alert content and priority of §5.6 (Dusty and Bird Droppings Medium; Physical Damage and Electrical Fault High; Clean none; confidence with one decimal) | `backend/app/engine/alerts.py` | pytest |
| `GET /api/alerts`: newest first, `active_count`. <br>`DELETE /api/alerts/{id}`: only an existing alert of the current user, otherwise 404; returns the new count (C43) | `backend/app/services/alerts_service.py`, `backend/app/api/alerts.py`, `backend/app/services/data_source.py` | pytest + live browser |
| Additive database update `inspections.request_id` (C40) | `backend/app/db/migrations.py`, `backend/app/db/models.py`, `backend/app/factory.py` | pytest + tested on a copy of your database |
| **Panel Inspection page** with all states of §9.4: <br>• initial (two sources, "No image selected"); <br>• selected (preview contained, Replace, Delete, Analyze Image; no automatic analysis); <br>• analyzing (loading card, all buttons disabled); <br>• result (check, thumbnail, Classification, class, Confidence Score with one decimal, Recommendation, Analyze Another Image); <br>• failure ("Analysis failed. Please try again.", image kept); <br>• upload message for wrong or large files. <br>The loading and result cards have exactly the width of the preview and the Analyze Image button. | `frontend/src/pages/PanelInspectionPage.jsx` | vitest + live browser |
| **Alerts page**: <br>• "{N} Active Alerts" pill ("1 Active Alert"); <br>• cards newest first with stripe, tint, icon and pill by priority, title, description, divider, lightbulb "Recommendation:", date and time (Asia/Amman), trash icon. <br>• Deletion: "Are you sure you want to remove this alert?" with Yes and Cancel. <br>• Messages: failure message, "No alerts at the moment.", "Failed to load alerts.". <br>• No Mark as Read, filters, history or detail page. | `frontend/src/pages/AlertsPage.jsx`, `frontend/src/utils/priority.js` | vitest + live browser |
| **Bell counter** with the real stored-alert count. It updates at once after an analysis and a deletion, and equals the page counter (C44). | `frontend/src/components/AppLayout.jsx` | vitest + live browser |
| `python-multipart==0.0.34` pinned (multipart uploads) | `backend/requirements.txt` | – |
| Docs: assumptions C39–C48, limitation (camera file names), README update note | `docs/`, `README.md` | – |

### Test results

| Check | Result |
| --- | --- |
| Backend `pytest` | **152 passed**, 0 failed (116 before + 36 new: alert content, analyze with all 73 real photos, invalid files, size limit, duplicate request id, single transaction, alerts list and delete, real-mode answer, migration) |
| Frontend `vitest` | **83 passed**, 0 failed, no warnings (59 before + 24 new: every Panel Inspection state, Alerts list, delete with Yes and Cancel, failures, counters) |
| Production build | Succeeds (same chunk-size notice as Session 3) |
| Design sample values in UI code (92%, "3 Active Alerts", Nov 16, 02:30 PM, …) | None. The only matches are comments and CSS percentages. |
| Live end-to-end test in headless Edge with the real photos | **27 / 27 checks passed** (details below) |

**Live test.** It ran on copies of your database and files, with a test backend on port 8791. The SHA-256 of your database, config, dataset and stats was identical before and after. It checked:
- **Bell and initial state:** the bell equals the stored alert count (3). The initial Panel Inspection state is correct.
- **Selecting and analysing `Dusty 1.jpeg`:**
  - Choosing it shows the preview (`object-fit: contain`) and the three buttons, and does **not** start an analysis (no inspection row was written).
  - Analyze Image shows the loading card with every button disabled, then the result: Dusty, 92.0%, "Cleaning the panel to remove accumulated dust is recommended.".
  - The result card, preview and Analyze button share the same left edge and width (802 px).
  - One inspection was stored; a new Medium "Panel Dust Accumulation Detected" alert is on top; the bell went 3 → 4.
- **Analyze Another Image** returns to the initial state.
- **Failures:**
  - A real photo renamed `IMG_2041.jpeg` gives "Analysis failed. Please try again.". The image is kept and nothing is stored.
  - A text file gives the upload message.
- **`Clean 1.jpeg`:** result Clean with its recommendation; the inspection is stored, no alert, and the bell is unchanged.
- **Dashboard:** Latest Alert is now the new Dusty alert (Medium Priority, Dec 7, 2026 · 05:49 AM).
- **Alerts page:** the same order as the API; pill "4 Active Alerts" equals the bell.
- **Deletion:**
  - The dialog text is correct and the buttons are exactly Yes and Cancel.
  - Cancel changes nothing.
  - Yes removes that card only, and the pill and bell both drop to 3.
  - After F5 the result is unchanged.
- At 820 px, Alerts and Panel Inspection (Bird Droppings result) have no horizontal overflow.

### Problems found and fixed during this session

- None of the new tests failed during development. The live test passed on the first run.
- One behaviour was found and documented rather than changed (C45): the Phase 1 classification answers in milliseconds, so the loading card would only flicker. It now stays visible for at least 0.6 s.

### Files created or modified in Session 4

- **Backend, new:**
  - `app/engine/__init__.py` and `app/engine/alerts.py`
  - `app/services/inspections.py`
  - `app/services/alerts_service.py`
  - `app/api/inspections.py` and `app/api/alerts.py`
  - `app/db/migrations.py`
  - tests: `test_engine_alerts.py`, `test_api_inspections.py`, `test_api_alerts.py`, `test_migrations.py`
- **Backend, modified:**
  - `app/db/models.py` (`Inspection.request_id`)
  - `app/services/data_source.py` (`list_alerts`)
  - `app/core/texts.py`
  - `app/core/config.py` (`upload_max_mb`)
  - `app/factory.py` (routers, migration)
  - `requirements.txt`
- **Frontend, new:**
  - `src/api/alerts.js` and `src/api/inspections.js`
  - `src/utils/priority.js`
  - `src/pages/Session4.test.jsx`
- **Frontend, modified:**
  - `src/pages/PanelInspectionPage.jsx` and `src/pages/AlertsPage.jsx` (header-only skeletons until now)
  - `src/components/AppLayout.jsx` (real bell count)
  - `src/api/client.js` (multipart bodies)
  - `src/utils/texts.js`
- **Docs:**
  - `PROGRESS.md`
  - `README.md`
  - `docs/ASSUMPTIONS.md`
  - `docs/LIMITATIONS.md`

Unchanged:
- Login, Sidebar, Top Bar, Dashboard and Energy Monitoring code (the Top Bar already showed the badge for a count above 0);
- `config/config.yaml`;
- the Demo Dataset;
- the tariffs.

### Not done / left for later sessions (by design)

- Automatic refresh (polling every 30 s, D11) is Session 12. Until then, the bell and the pages update when opened and right after your own actions.
- The trained image model with a real confidence is Session 8. The Dashboard System Status does not react to inspections until the Decision Engine in Session 9 (U1).
- Settings and Reports are Session 5.

### Things you should know

- **Your database contains test analyses only if you make them.** My browser test ran on a copy. The 6 inspections and 3 alerts in your real database are the original demo records.
- **Phone camera photos** are usually named like `IMG_2041.jpg`. In Phase 1 they correctly give "Analysis failed. Please try again.", because the class comes from the file name. Use the photos in `Data/Raw images` for the demonstration.
- Deleting a demo alert is permanent. Demo alerts are seeded only once (C7), so a restart does not bring them back.

---

## How to test this session (Session 4)

**1. Automatic tests**
```powershell
cd "<project root>\frontend"
npm test
npm run build
cd ..\backend
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest
```
Expected:
- `83 passed` (frontend);
- a successful build;
- "Requirement already satisfied" for every package (python-multipart is already installed);
- `152 passed` (backend).

**2. Servers.** Your backend on port 8000 already runs the Session 4 code (`--reload`). If it is not running:
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m uvicorn app.main:app --reload
```
Frontend (second terminal):
```powershell
cd "<project root>\frontend"
npm run dev
```
Open http://127.0.0.1:5173 and log in.

**3. Checklist (spec §16.2 Session 4)**
- [ ] Compare **Panel Inspection** with `Design and Documentation/UI - UX  Screens/Panel inspection.jpeg`. It should be one column, with Replace and Delete to the right of the preview, and the loading and result cards exactly as wide as the preview.
- [ ] **Choose from Gallery** → `Data/Raw images/Dusty/Dusty 1.jpeg`: the preview, Replace, Delete and Analyze Image appear. **Nothing is analysed yet.**
- [ ] **Analyze Image**:
  - "Analyzing Image..." appears briefly, and the buttons are disabled.
  - Then the result shows: **Dusty**, **92.0%**, "Recommendation: Cleaning the panel to remove accumulated dust is recommended.".
  - The bell rises by 1.
- [ ] **Analyze Another Image** clears everything ("No image selected").
- [ ] **Failure case.**
  1. Copy a photo and rename the copy to a name without a keyword, for example `IMG_2041.jpeg`.
  2. Analyse it: "Analysis failed. Please try again." appears, the image stays, and the bell does not change.
  3. Choose a non-image file (for example a `.txt`): the upload message appears.
- [ ] **Clean photo** (`Data/Raw images/Clean/Clean 1.jpeg`): result Clean, no new alert, and the bell is unchanged.
- [ ] **Dashboard:** Latest Alert is now "Panel Dust Accumulation Detected" (Medium, orange) with today's date and time.
- [ ] **Alerts:**
  - the newest alert is on top;
  - the red pill shows the same number as the bell;
  - each card has a stripe, a tint, a priority icon and pill, the title, the description, "Recommendation:", the date and time, and a trash icon.
- [ ] **Deletion:**
  - Click the trash icon: "Are you sure you want to remove this alert?" with **Yes** and **Cancel**. Cancel changes nothing.
  - Yes removes the card, and both counters drop by 1.
  - **F5** keeps the result.
- [ ] Optional: stop the backend and press Analyze Image. "Cannot connect to the server. Please try again." appears.

Note: the analyses and deletions you make here are stored in your real database. That is the intended behaviour, but demo alerts you delete do not come back.

When everything passes, tell me whether Session 4 is approved. I will not start Session 5 until you say so.

---

## Session 5 – Settings and Reports (2026-12-07)

### Incident during the live test, and recovery

On the first live run, **your own Vite dev server was already running on port 5173** (PID 44052).
- My test Vite could not start, so the browser test ran through your Vite to **your backend on port 8000 and your real database**.
- My runner only checked that the ports were open, not who owned them. At the end its cleanup stopped the process on port 5173, which was your Vite server.

Effect on your database (compared read-only with the snapshot taken at the start of the run):
- Only the `system_settings` row changed. The test saved 40 panels / "Irbid, Jordan" / Non-Subsidized.
- `meta.change_version` is 24; a settings save raises it by 1.
- Users, inspections (15), alerts (9), energy readings (341) and report snapshots were identical.

Recovery, with your approval:
1. Backup of the database as it was before the restore: `backend/data/backups/solarguard_before_settings_restore_2026-12-07.db` (integrity check "ok"; ignored by Git).
2. The row was restored exactly: 20 panels, 11.0 kWp, "Amman, Jordan", Subsidized, `updated_at` 2026-12-07 00:24:52.812579.
3. Verified read-only:
   - compared with the backup, only `system_settings` differs;
   - integrity "ok";
   - counts unchanged;
   - the dataset fingerprint in `meta` matches the file.
4. `change_version` stays at 24. It is a change counter that must never go back; a higher value only makes a page reload its data.

The harness was then fixed so this cannot happen again:
- The test Vite runs on its own port **5791** and proxies to the test backend on **8791**, which uses a config copy that points to database, dataset and stats copies in the scratchpad.
- Before starting anything, the runner **aborts** if port 8791, 5791 or 9333 is in use, or if any Vite server runs on 5173. In that case it starts and stops nothing.
- The cleanup only stops the PIDs on 9333, 5791 and 8791 and can never touch 5173 or 8000.
- The runner compares the SHA-256 of your database, config, dataset and stats before and after: **unchanged** on every run since the fix.

Your backend on port 8000 (PID 31732) was never stopped. Restart your Vite server with `npm run dev` when you need it.

### Completed tasks (spec §12 Session 5, §9.6, §9.7)

| Task | Where | Verified by |
| --- | --- | --- |
| `POST /api/reports/generate` with the default Last 30 Days (no body or `{"period": 30}`). The period is the 30 days ending today, today included (§9.6). Other periods give 422 with the Phase 1 message (C50). | `backend/app/api/reports.py`, `backend/app/services/reports.py` | pytest + live browser |
| **Report content (all calculations in the backend):** <br>• Energy Production: expected and actual per-kWp sums × current capacity; Difference = Expected − Actual with direction and %. <br>• Anomaly Detection: case days and average drop; status of the period (C49). <br>• Image Classification: inspections in the period per class, all five, zeros included. <br>• Losses & Recommendations: sum of daily losses (JOD) with the current tariff; Most Frequent Diagnosis (ties to the more severe class, A7); its Reports text. <br>• Empty period: "No data available for the selected period" and null values. | same | pytest |
| Demo Dataset fields `anomaly_cases` and `report_status_last_30_days`, validated on load, and kept consistent with the profile by tests (U1, C49) | `backend/app/demo/demo_dataset.json`, `backend/app/demo/dataset.py`, `backend/app/services/data_source.py` | pytest |
| **Settings page, Solar System Settings** (fully working): <br>• panel count with up/down arrows only (5–100, arrows disabled at the limits, no typing); <br>• capacity updated at once; <br>• location list and tariff radios from the server's options; <br>• Save Changes with "Settings saved successfully." / "Failed to save settings. Please try again.". | `frontend/src/pages/SettingsPage.jsx`, `frontend/src/api/settings.js` | vitest + live browser |
| **Settings page, Account Settings** (design only, C54): default avatar with camera badge, Change Photo, Name and Email of the signed-in user (read-only), empty Phone and password fields, Save Changes and Change Password → "This feature is under development." | same | vitest + live browser |
| **Reports page:** <br>• generated automatically on open; <br>• "Report Period: November 8, 2026 – December 7, 2026"; <br>• the three sections; <br>• Warning/Normal/Critical status pill; <br>• N/A for missing values; <br>• no-data message and disabled Download PDF with its explanation; <br>• failure message. <br>The period bar (Last 30 Days selected), From/To with calendar icons, Generate Report and Download PDF → "This feature is under development." | `frontend/src/pages/ReportsPage.jsx`, `frontend/src/api/reports.js` | vitest + live browser |
| Date helpers `fmtLongDate` ("November 8, 2026") and `fmtFieldDate` ("08/11/2026") | `frontend/src/utils/format.js` | vitest |
| Docs: assumptions C49–C55, limitations (Reports, Account Settings), README status | `docs/`, `README.md` | – |

### Test results

| Check | Result |
| --- | --- |
| Backend `pytest` | **179 passed**, 0 failed (152 before + 27 new: 21 report API tests, 6 Demo Dataset tests for the new fields) |
| Frontend `vitest` | **96 passed**, 0 failed (83 before + 13 new: stepper limits, capacity, save success and failure, account buttons, report sections, higher/lower wording, postponed buttons, empty report, failure, no connection, date helpers) |
| Production build | Succeeds (same chunk-size notice as before) |
| Design sample values in UI code (12,500 kWh, 11,230 kWh, 480 JOD, 48/27/14/7/4, 5.5 kWp, +962…, "Healthy", "Dusty Panel") | None. The only matches are format examples in comments. |
| Live end-to-end test in headless Edge, on copies | **46 / 46 checks passed** (details below). Your database, config, dataset and stats are unchanged (SHA-256). |

**Live test** (test backend 8791 on database copies, test Vite 5791). It checked:
- **Settings:**
  - The saved values (20 panels, 11.00 kWp) load; the panel field cannot be typed into; the two cards are side by side.
  - Down to the minimum 5 → 2.75 kWp with the down arrow disabled; up to the maximum 100 → 55.00 kWp with the up arrow disabled; nothing is saved before Save Changes.
  - 40 panels / Irbid / Non-Subsidized → "Settings saved successfully." and stored in the copy database. Values are kept after F5 and after logout and login.
  - Dashboard: Monthly Production doubled exactly with the doubled capacity (252.34 → 504.68 kWh) and Monthly Loss rose with capacity and the higher tariff; the card shows the new value.
  - Account fields show the user read-only; Change Photo, Save Changes and Change Password each show the "under development" message.
- **Reports:**
  - Generated on open; the period line and the From/To fields match the backend range.
  - Expected, Actual and the difference wording ("139.70 kWh lower than expected (5.4%)"), and Difference = Expected − Actual.
  - Cases 2, average drop 13.3%, status Warning.
  - Counts 6/1/5/3/0 equal an independent count of the stored inspections in the period.
  - Most Frequent Diagnosis Clean and its recommendation; Financial Loss with the saved tariff.
  - Energy Monitoring's 7 closed days lie inside the report period.
  - Period 60 is refused with the Phase 1 message.
  - Last 60, Last 90, Custom Period, the calendar icon, Generate Report and Download PDF each show the "under development" message; Last 30 Days stays selected.
- At 820 px, Settings and Reports have no horizontal overflow.

### Problems found and fixed during this session

- **The live-test incident above** (my test harness, not the app). Fixed and documented.
- **Three wrong checks in my live test script** (not app bugs):
  - one compared Energy Monitoring's end date with the report's end date, although the report includes today and Energy Monitoring does not (C51);
  - one compared the loss card text including its label;
  - one used Today's expected energy for the Dashboard, which is 0 early in the morning and so proved nothing. It now uses Monthly Production.
- **One SQL column name in the script** (`class`, not `class_name`).
- A backend test run piped through `tail` hung with buffered output. Test runs now write to a log file with a fault-handler timeout.
- Visual fix after comparing with the design: the Settings field icons are outlined. Filled icons turned Email and Lock into solid shapes.

### Files created or modified in Session 5

- **Backend, new:**
  - `app/api/reports.py` and `app/services/reports.py`
  - `tests/test_api_reports.py`
- **Backend, modified:**
  - `app/demo/demo_dataset.json` and `app/demo/dataset.py` (report fields)
  - `app/services/data_source.py` (`anomaly_cases`, `report_status_last_30_days`)
  - `app/core/texts.py`
  - `app/factory.py` (reports router, version 0.5.0)
  - `tests/test_demo_dataset.py`
- **Frontend, new:**
  - `src/api/settings.js` and `src/api/reports.js`
  - `src/pages/Session5.test.jsx`
- **Frontend, modified:**
  - `src/pages/SettingsPage.jsx` and `src/pages/ReportsPage.jsx` (header-only skeletons until now)
  - `src/utils/texts.js` and `src/utils/format.js` (+ `format.test.js`)
- **Docs:**
  - `PROGRESS.md`
  - `README.md`
  - `docs/ASSUMPTIONS.md`
  - `docs/LIMITATIONS.md`

Unchanged:
- Login, Sidebar, Top Bar, Dashboard, Energy Monitoring, Panel Inspection and Alerts code;
- `config/config.yaml`;
- the tariffs (still `TODO(verify)`).

### Not done / left for later sessions (by design)

- Period selection, Custom Period with validation, Generate Report, report snapshots and the PDF are Session 11.
- Account editing, photo upload and password change are Session 12.
- Decision Engine status and drop detection are Session 9. Until then, report cases and status come from the Demo Dataset (C49).

### Things you should know

- Your backend on port 8000 reloaded with the Session 5 code by itself (`--reload`). `demo_dataset.json` gained the report fields; its fingerprint in your database now matches the file (C34), and the energy rows are unchanged: still 341 readings.
- **The report's System Status ignores your own analyses until Session 9.** Your real database holds 3 Physical Damage analyses in the period. The image counts and the diagnosis include them, but the Phase 1 status stays "Warning" from the Demo Dataset.
- Saving Settings changes all energy and loss values on the Dashboard, Energy Monitoring and Reports at once, because energy is stored per kWp (spec §5.1).

---

## How to test this session (Session 5)

**1. Automatic tests**
```powershell
cd "<project root>\frontend"
npm test
npm run build
cd ..\backend
.venv\Scripts\python -m pytest
```
Expected: `96 passed` (frontend), a successful build, and `179 passed` (backend).

**2. Servers.** Your backend on port 8000 already runs the Session 5 code (`--reload`). If it is not running:
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m uvicorn app.main:app --reload
```
Frontend (second terminal):
```powershell
cd "<project root>\frontend"
npm run dev
```
Open http://127.0.0.1:5173 and log in.

**3. Checklist (spec §16.2 Session 5)**
- [ ] Compare **Settings** with `Design and Documentation/UI - UX  Screens/Settings.jpeg`: two cards side by side.
- [ ] **Stepper:**
  - The panel field shows 20 and 11.00 kWp. Typing does nothing.
  - Press the down arrow until it stops: 5 panels, 2.75 kWp, the down arrow is disabled.
  - Press the up arrow until 100: 55.00 kWp, the up arrow is disabled.
- [ ] **Save:**
  - Choose a panel count, a location and a tariff, then press **Save Changes**: "Settings saved successfully.".
  - The values stay after **F5**, and after **Logout** and logging in again.
  - Dashboard Today's/Monthly values and losses change with the panel count and tariff.
- [ ] **Account Settings:**
  - Name and email show your account; the fields cannot be edited.
  - Change Photo, Save Changes and Change Password each show "This feature is under development.".
- [ ] **Reports:** compare with `Reports.jpeg`.
  - Opening the page generates the report with no click: "Report Period: November 8, 2026 – December 7, 2026" (30 days ending today).
  - The three sections, the status pill, five class counts (zeros shown), Financial Loss, Most Frequent Diagnosis and Recommendation appear.
  - The inspection counts equal your stored analyses of the last 30 days.
- [ ] Last 60 Days, Last 90 Days, Custom Period, the calendar icons, Generate Report and Download PDF each show "This feature is under development.". The report does not change.
- [ ] Optional: stop the backend and open Reports: "Cannot connect to the server. Please try again.", all values N/A.
- [ ] Finally, set Settings back to your preferred values: 20 panels, "Amman, Jordan", Subsidized.

Note: the settings you save here are stored in your real database. That is the intended behaviour.

When everything passes, tell me whether Session 5 is approved. I will not start Session 6 until you say so.

---

## Session 6 – Test and presentation, Phase 1 acceptance (2026-12-07)

Session 6 is a test session. **No application code was changed**: no backend file and no frontend file. The changes are documentation (`README.md`, `PROGRESS.md`, `docs/LIMITATIONS.md`) and `.gitignore` (the presentation backup folder).

### Safety: how every test in this session was isolated

- **Your servers were never touched.** Your backend on port 8000 (PID 31732) and your Vite on port 5173 (PID 27148) ran the whole time and were never stopped.
- **The Session 5 runner refused to start** because your Vite was running on 5173 (the guard worked). The test frontend is therefore no longer a second Vite dev server:
  - it is a production build written to the scratchpad;
  - a small Node server serves it on port 5791 and forwards `/api` to the test backend on 8791;
  - the test backend uses a config copy that points to copies of the database, Demo Dataset and statistics.
- **Before starting anything, the runner aborts** if any of its ports (8791, 5791, 9333, 9444) is in use. It stops only the processes it started, found by those ports.
- **After every run it compares the SHA-256** of your database, `config.yaml`, `demo_dataset.json` and `dataset_stats.json`: **unchanged** on every run.

### Completed tasks (spec §12 Session 6, §16.2 Session 6, §14)

| Checklist item (§16.2 Session 6) | Result |
| --- | --- |
| Run the presentation scenario twice (login, Dashboard, Energy Monitoring, upload `Dusty 1.jpeg`, the alert, bell and status, delete the alert, change the panels in Settings, Reports, logout) | **PASS, both runs** (43/43 checks on copies of your data, and 43/43 again on a fresh install, below) |
| Compare every screen with its reference; no element changed | **PASS.** Login, Dashboard, Energy Monitoring, Panel Inspection, Alerts, Reports and Settings match their references. The only differences are ones approved in earlier sessions (below). No fixes were needed. |
| Replaceability contract (§5.7): no UI component imports demo data directly | **PASS** (below) |
| All automatic tests pass | **PASS:** backend 179 passed, frontend 96 passed, build succeeds |
| Start the project from a clean state following only the README | **PASS** (below) |
| Record a backup video of the presentation | **Done:** `presentation_backup/SolarGuard_Phase1_presentation.webm` (49 s, 1373 × 900, silent) |

**1. Presentation scenario, run twice** (headless Edge; run 2 starts from the state run 1 left). Each run checked:
- **Login:** opens Dashboard.
- **Dashboard:** all six cards load with no card error. Today, Monthly and loss values on screen equal the backend values. System Status equals the backend status. The bell equals the stored alert count (7).
- **Energy Monitoring** (through the sidebar): the totals equal the backend; 7 days on the chart; banner shown.
- **Panel Inspection:** `Dusty 1.jpeg` → Dusty, 92.0%, the cleaning recommendation; one inspection stored.
- **Alert, bell and status:**
  - The new Medium "Panel Dust Accumulation Detected" alert is on top, the bell rises at once (7 → 8), and the Alerts pill equals the bell.
  - The Dashboard Latest Alert shows the new alert with its time.
  - System Status equals the backend (Normal). In Phase 1 it does not react to analyses (U1/C49).
- **Delete:** the dialog has the exact text and Yes/Cancel. Yes removes the alert; list, pill and bell return to 7.
- **Settings:**
  - Run 1: 20 → 22 panels shows 12.10 kWp at once. Run 2: 22 → 20 shows 11.00 kWp.
  - Save Changes shows the success message, and the value is stored.
- **Reports:** generated on open; the period line matches the backend; the report uses the new capacity; Expected, Actual and the Dusty count equal the backend.
- **Logout:** OK returns to Login and clears the session.
- **No JavaScript exception and no console error** during the run.

**2. Reference comparison.** The new screenshots are in `presentation_backup/screenshots/` (12 images). The differences from the reference images were all decided in earlier sessions:
- Login: the password eye icon toggles visibility (Session 2 fix).
- Dashboard: the doughnut shows the training-photo counts (U2), and the Latest Alert is tinted by its priority (C31).
- Energy Monitoring: the card icon colours follow the chart legend, Expected blue and Actual green (the design contradicts itself).
- Panel Inspection: confidence has one decimal (C46).
- Alerts: no "Active" label in the sidebar (spec §8).
- Reports: the difference wording (C53).
- Settings: account fields read-only and empty phone (C54).
- Everywhere: values come from the data, not the sample numbers of the images.

**3. Replaceability contract (§5.7).**
- **Frontend:** `frontend/src` contains no import of the Demo Dataset and no data file. Every page gets its data through `src/api/*.js` → `apiFetch("/api/...")`. The only mentions of "Demo Dataset" in pages are three code comments.
- **Backend:**
  - The dataset is loaded only by the data layer (`app/services/data_source.py`), the classifier (`app/services/classifier.py`), startup and seeding (`app/factory.py`, `app/db/init_db.py`) and the developer CLI (`app/cli_classify.py`).
  - No API route reads it; all screens go through the `DataSource` selected by `data_source` in `config.yaml`.
- **Sample values from all reference images** (21 kWh, 18.5 kWh, 0.35 JOD, 520 kWh, 8.50 JOD, 12,500, 11,230, 480 JOD, −10.16%, −14.3%, +962…, 5.5 kWp, "Possible Underperformance", "Total Panels", "Healthy", "Dusty Panel", sample alert titles and dates, sample From/To dates): none in the UI code. The only matches are CSS shadows, an SVG path and format examples in comments.

**4. Automatic tests** (in the project):

| Check | Result |
| --- | --- |
| Backend `pytest` | **179 passed**, 0 failed (2 min 26 s) |
| Frontend `vitest` | **96 passed** in 6 files, 0 failed |
| Production build | **Succeeds** (built in about 3 s; the same chunk-size notice as before) |

**5. Clean setup, following only the README.**
1. The repository was cloned into a scratch folder (commit `a991cbc` plus the new README). Only the photos were copied in, as README §3 asks; there was no `backend/data` and no virtual environment.
2. README §4: `py -3.11 -m venv .venv` and `pip install -r requirements.txt` succeeded; `npm install` succeeded.
3. README §8 in the clone: frontend **96 passed**, build succeeds, backend **179 passed**. The tests did not create `backend/data`.
4. README §5, with ports 8792/5792 instead of 8000/5173 so that your servers stayed untouched:
   - The first start created a fresh database with the spec defaults: 16 panels, 8.8 kWp, "Amman, Jordan", Subsidized; 1 user and the Demo Dataset (3 alerts, 6 inspections).
   - The presentation scenario passed **43/43** on it, both runs (16 → 18 panels = 9.90 kWp, then back to 8.80 kWp).
   - The backend and Vite logs had no errors.

**6. Backup video.**
- File: `presentation_backup/SolarGuard_Phase1_presentation.webm`, 5.7 MB, 49 s, 1373 × 900, WebM/VP8.
- It is run 1 of the scenario, slowed down so each step can be followed.
- It was recorded from headless Edge (DevTools screencast) and encoded in the browser, because no screen recorder or ffmpeg is installed. It was verified by playing it back (duration and a frame checked).
- Limitations: no sound, no narration, no mouse pointer. It shows a copy of your current data, including the analyses you made while testing.
- The folder is ignored by Git (large binary files). The 12 screenshots are next to it.

### Problems found and fixed during this session

- **No application bugs were found.** Nothing in `backend/` or `frontend/` was changed.
- **Test harness:** the Session 5 runner could not run while your Vite was running (by design, it aborted without touching anything). It now serves a production build on its own port instead of starting a second Vite dev server.
- **README:** completed. It had described only the installation; it now covers the overview, technologies, requirements (including the `Data` folder, which is not in Git), installation, running, the demo login, the feature walkthrough, tests, configuration and troubleshooting.

### Files created or modified in Session 6

- `README.md` (completed)
- `PROGRESS.md`
- `docs/LIMITATIONS.md` (presentation notes, React Router advisory)
- `.gitignore` (`presentation_backup/`)
- Not in Git: `presentation_backup/` (video and screenshots)

### Remaining issues and notes (not blockers for Phase 1)

- **System Status in Phase 1** comes from the Demo Dataset (U1/C49). After analysing a High-priority photo, Latest Alert can show High Priority while System Status says Normal. Use the Dusty photo in the presentation, or mention that the Decision Engine arrives in Session 9.
- **Your real database holds your own test analyses and deletions** (7 alerts now; the Reports counts include your analyses). For a presentation from the original demo state: stop the backend, rename `backend/data` (for example to `data_before_presentation`), and start again. A fresh database is created with the defaults (16 panels). This is your decision; I did not do it.
- **`npm audit`:** 2 advisories in React Router 6.30.6 (1 high, 1 moderate). The fix is a major upgrade to React Router 7 (breaking). Low practical risk for this local app (see `docs/LIMITATIONS.md`); not changed in Session 6.
- **Tariff rates** are still placeholders marked `TODO(verify)` (U7). Verify them before the demonstration (spec §14, human to-do).

---

## How to test this session (Session 6)

**1. Automatic tests**
```powershell
cd "<project root>\frontend"
npm test
npm run build
cd ..\backend
.venv\Scripts\python -m pytest
```
Expected: `96 passed` (frontend), a successful build, `179 passed` (backend).

**2. Clean start from the README.** Close the backend and frontend terminals, then follow `README.md` sections 5 and 6: two terminals, http://127.0.0.1:5173, login `admin@solarguard.com` / `123456`. Optional: do it in a fresh copy of the project, as in §4 and §5 of the README.

**3. Presentation scenario (spec §16.2 Session 6)** – run it twice:
- [ ] Login → Dashboard: six cards with values; note the bell number.
- [ ] Energy Monitoring (sidebar): three cards, the 7-day chart, the banner.
- [ ] Panel Inspection → Choose from Gallery → `Data\Raw images\Dusty\Dusty 1.jpeg` → Analyze Image: **Dusty, 92.0%**, cleaning recommendation; the bell rises by 1.
- [ ] Alerts: the new Medium alert on top, the pill equals the bell. Dashboard: Latest Alert is the new alert. System Status stays as before (Phase 1).
- [ ] Alerts → trash icon → Yes: the card disappears, and the pill and bell drop by 1.
- [ ] Settings: change the panel count with the arrows → Save Changes → "Settings saved successfully.".
- [ ] Reports: the report appears without a click, with the new capacity in its numbers.
- [ ] Logout → OK: back on Login.
- [ ] Compare each screen with `Design and Documentation\UI - UX  Screens\` (and with `presentation_backup\screenshots\`).

**4. Backup video.** Open `presentation_backup\SolarGuard_Phase1_presentation.webm` in Edge or Chrome (drag the file into the window).

**5. Before the real presentation (your decision):**
- To start from the original demo state, stop the backend, rename `backend\data`, and start it again.
- Afterwards, set Settings to the values you want to show.
- Verify the two tariff rates.

When everything passes, tell me whether Session 6 (and Phase 1) is approved. I will not start Session 7 until you say so.

---

## Additional Phase 1 task – Account Settings: profile photo, phone number, button order (2026-12-07)

You requested this before Phase 2 as an extra Phase 1 task. It brings these Account Settings functions forward from Session 12, using the spec's own rules (§7, §9.7, A8). Session 7 and Phase 2 were not started. No model was trained, and the classifier was not changed.

### Completed tasks

| Request | Result |
| --- | --- |
| 1. Profile photo upload | **Change Photo** opens the file chooser (JPG, PNG, WEBP). The photo is previewed in the card's circle at once. While it is pending, a small **Cancel** button (spec §9.7) restores the old picture. **Save Changes** uploads it. It is checked by type and size in the browser and again on the server, which reads the file content and enforces the 2 MB limit (`avatar_max_mb`); the message is "Please select a valid image file (JPG, PNG or WEBP, up to 2 MB).". It is stored in `backend/data/avatars` (random file name; the previous file is deleted) and `users.avatar_path`. It is shown in the card and the top-right profile area, and stays after refresh, logout and login. It is served only with the login token (`Cache-Control: no-store`). |
| 2. Phone number | Editable. The initial number is **+962 790000000**: seeded for new databases, and filled in once for an existing database whose phone is empty (C57). The rule: optional; `+962` and then 8 or 9 digits, with spaces or "-" allowed; message "Please enter a valid phone number." (C56). It is checked in the browser and on the server, saved with Save Changes, and stays after refresh, logout and login. |
| 3. Button order | **Change Password** is now first and **Save Changes** second. Both buttons keep exactly the same classes, so the same design, size, colours, icon and text. |
| Email | Read-only and never written: the server ignores `email` and `name` in the request. |
| Not changed | Name stays read-only. Change Password still shows "This feature is under development." (Session 12). Solar System Settings and every other page are unchanged. |

New API (the endpoints listed in spec §7):
- `GET /api/settings/account` returns name, email, phone, avatar_url and the photo limits.
- `PUT /api/settings/account` changes the phone only.
- `POST /api/settings/account/avatar` uploads the photo (multipart).
- `GET /api/settings/account/avatar` returns the photo, with the token only.
- `/auth/login` and `/auth/me` now return the real `avatar_url` (`null` while there is no photo), keeping the same response shape.

### Test results

| Test | Result |
| --- | --- |
| Backend (`pytest`) | **219 passed**: 179 before + 40 new in `tests/test_api_account.py`. Covered: valid and invalid phones; 401 without a token; the initial phone on a new database; save, restart and new login; rejected and cleared phone; email and name never written; existing database filled once, and a set phone never overwritten; JPG, PNG and WEBP stored and served (`no-store`); the photo in login and `/me` after a restart; replacing deletes the old file; GIF, fake PNG, empty and >2 MB rejected with nothing stored; exactly 2 MB accepted; missing file; 404 with no photo; an invalid upload keeps the old photo. |
| Frontend (`npm test`) | **110 passed** (7 files): 96 before + 14 new in `src/pages/AccountSettings.test.jsx`. Covered: phone and photo rules; button order and identical classes; phone shown, edited, saved and reloaded; invalid phone not sent; server rejection; photo preview → Save → top bar (loaded with the token) → session updated; Cancel; wrong type and >2 MB; server-rejected photo; a saved photo shown at start; backend down. The Session 5 account test now checks only what is still postponed (name and email read-only, Change Password message). |
| Production build (`npm run build`) | Succeeds (only the existing chunk-size warning). |
| Live browser test on isolated copies | **35/35 checks** in headless Edge against a copy of your database, config, dataset and stats (ports 8791/5791/9333, Session 5 runner with port guards). Covered: initial phone in the copied DB; button order, position, size and computed colours; Change Password still postponed; invalid then valid phone (DB checked); text file and 2.5 MB image rejected; fake PNG rejected by the server; preview, Cancel, save; top bar and card photo; photo URL without the token returns 401; refresh; logout and login; replacement leaves one file; Solar System card intact; no overflow at phone width; no JS errors. |
| Your files | SHA-256 of your database, config, dataset and stats identical before and after every run. No `backend/data/avatars` folder was created. Your backend (port 8000) and Vite (5173) were not touched. |

One problem found and fixed in testing: the photo was first sent with `Cache-Control: private, max-age=86400`. The browser then returned it from its cache even to a request without the token, and it would have stayed in the disk cache after logout. It is now `no-store` (test added).

### Files created or modified

- Backend:
  - new: `app/services/account_service.py`, `tests/test_api_account.py`;
  - modified: `app/api/settings.py` (account endpoints), `app/api/auth.py` (real avatar_url), `app/schemas/settings.py`, `app/core/config.py` (`avatar_max_mb`), `app/core/texts.py` (phone message), `app/factory.py` (avatars folder next to the database), `app/db/init_db.py` (initial phone, once).
- Frontend:
  - new: `src/hooks/useAvatarSrc.js`, `src/pages/AccountSettings.test.jsx`;
  - modified: `src/pages/SettingsPage.jsx` (Account card), `src/components/TopBar.jsx` (photo), `src/api/settings.js`, `src/api/client.js` (`fetchProtectedImage`), `src/utils/validation.js`, `src/utils/texts.js`, `src/pages/Session5.test.jsx`.
- Docs: `README.md`, `PROGRESS.md`, `docs/ASSUMPTIONS.md` (C54 note, C56–C58).

### Things you should know

- **Restart your backend** (port 8000) to use this. On that start your real database receives the phone number `+962 790000000` once, because its phone is empty. Nothing else is changed. I did not do this for you, and your database was not modified during testing.
- Profile photos go to `backend/data/avatars`, which is excluded from Git with the rest of `backend/data`. Deleting `backend/data` for a clean start also removes the photo.
- Still in Session 12: name editing, Change Password, polling.

## How to test this task (Account Settings)

**1. Automated tests**
```powershell
cd "<project root>\frontend"
npm test
npm run build
cd ..\backend
.venv\Scripts\python -m pytest
```
Expected: `110 passed` (frontend), a successful build, `219 passed` (backend).

**2. In the app** (restart the backend first, then open http://127.0.0.1:5173 and log in):
- [ ] Settings → Account Settings: Phone Number shows `+962 790000000`; Email cannot be edited.
- [ ] The buttons at the bottom of the card: **Change Password** left, **Save Changes** right, looking as before.
- [ ] Type `0790000000` → Save Changes → "Please enter a valid phone number.".
- [ ] Type `+962 77 123 4567` → Save Changes → "Account updated successfully.".
- [ ] Change Photo → choose a `.txt` file or an image over 2 MB → the photo message; the picture does not change.
- [ ] Change Photo → choose a JPG or PNG under 2 MB → the preview appears with **Cancel**. Cancel → the old picture returns.
- [ ] Choose it again → Save Changes → the photo appears in the card and the top right.
- [ ] Press F5: the photo and phone stay. Logout → log in: the photo is in the top bar on the Dashboard, and Settings shows the saved phone.
- [ ] Change Password still shows "This feature is under development.".

When everything passes, tell me whether this task is approved. I will not start Session 7 until you say so.

---

## Final Phase 1 changes and complete Phase 1 acceptance test (2026-12-08)

You requested two small changes before Phase 2, followed by a full test of Phase 1. Phase 2 was not started, and no branch or project copy was made.

### Change 1 – Today's Financial Loss is never shown as 0.00 JOD (C60)

- A new display formatter, `fmtLossJod` (`frontend/src/utils/format.js`), shows `max(loss, 0.01)` with two decimals. A loss of 0 or below 0.01 is shown as **0.01 JOD**; from 0.01 on, the real value is shown. "N/A" stays "N/A".
- **Display only.** The backend calculation, the API values and the database are unchanged. The test checked that the API still returns 0 while the screen shows 0.01.
- **Consistency between Dashboard and Reports.** The same formatter is used for Monthly Financial Loss (Dashboard) and Financial Loss (Reports). Both totals include today, so without it they could show "0.00 JOD" below today's "0.01 JOD", for example on the 1st of a month. With real data they are far above 0.01, so only Today's value changes in practice.
- Example from the test copy at 08:00: the backend's today loss was 0.0071 JOD, and the screen showed 0.01 JOD (before this change: "0.01 JOD" by rounding; at 0.004 or 0 it was "0.00 JOD").

### Change 2 – Panel Inspection confidence is a new demonstration value per analysis (C59)

- The Phase 1 `FilenameClassifier` (`backend/app/services/classifier.py`) draws a new random value for every new successful analysis: **88.0–98.0%**, one decimal, both ends included, every value equally likely.
- The value is stored with the inspection, and the alert text uses the same number ("…with 94.7% confidence."). A refresh, or a repeated request with the same request id, shows the stored value; nothing is redrawn. A failed analysis draws nothing.
- The classification rule (file name), the recommendation, the alerts and the bell are unchanged.
- It is documented in code, README, LIMITATIONS and ASSUMPTIONS as a **temporary demonstration value, not a model measurement**, and stays flagged `is_demo`. The screen keeps its existing "Confidence Score" label (no UI change). The seeded demo inspections keep their Demo Dataset value of 92.0%.

### Fix found by the acceptance test (C61)

- **Problem:** at phone width (420 px) with 10 or more alerts, the "14 Active Alerts" pill made the Alerts page 14 px wider than the screen. It already existed and was not caused by today's changes; Session 6 had tested with 7 alerts.
- **Fix:** the shared page header got `flex-wrap`, so the pill moves under the title only when there is no room.
- **Check:** the desktop layout was compared with the previous build. Header positions and sizes are identical on all six pages.

### Test results

| Test | Result |
| --- | --- |
| Backend (`pytest`) | **225 passed** (219 before + 6 new). New: range 88.0–98.0 inclusive with one decimal; real randomness (3,000 draws); a new value for each classification; no value drawn on a failed classification; each analysis stored with its own value and the same value in the alert; a repeated request returns the stored value; alerts unchanged on reload; all five classes. The old test "confidence comes from the Demo Dataset" was replaced by "demo value 88–98 for all five classes", because the rule changed at your request. |
| Frontend (`npm test`) | **114 passed** (110 before + 4 new): `fmtLossJod` (0, 0.004, 0.0099, negative → 0.01; 0.016 → 0.02; real values unchanged; N/A); Dashboard Today/Monthly at loss 0, 0.003 and 0.0151; Reports loss 0 → 0.01 and empty report → N/A; four analyses in a row show four server values with one decimal. |
| Production build | Succeeds (only the existing chunk-size warning). |
| Complete Phase 1 browser test | **105/105 checks, run twice** on fresh isolated copies (headless Edge; test backend 8791, test frontend 5791, previous build 5792, browser 9333). Both runs passed every check; the random values were 95.1, 89.6, 92.5, 95.3, 91.1 and 88.7, 89.5, 92.8, 93.0, 89.5. |
| UI regression | Every screen (Login, Dashboard, Energy Monitoring, Panel Inspection empty and with a result, Alerts, Reports, Settings) was compared element by element, by tag, classes and test id, with a build of the previous commit `f4827df` on the same data. Identical, except the intended header `flex-wrap`, whose desktop position and size are identical. |
| Your data | SHA-256 of your database, config, dataset and stats identical before and after every run. Your backend (8000, PID 31732) and Vite (5173, PID 27148) kept running and were never touched. Only the processes on the test ports were stopped. Your own `backend/data/avatars` folder (one photo you uploaded on Dec 7) was not changed. |

### Every browser check (second run; the first run passed the same 105)

The data the test changed exists only in the copy: zero-loss day, analyses, deleted alert, settings, phone, photo.

**1. Login**

1. PASS – protected page without a session -> Login
2. PASS – login texts present
3. PASS – empty submit -> Email is required. / Password is required.
4. PASS – malformed email -> Please enter a valid email address.
5. PASS – wrong password -> Invalid email or password.
6. PASS – eye icon shows and hides the password
7. PASS – Forgot Password? -> "This feature is under development."
8. PASS – Register -> "This feature is under development."
9. PASS – correct login -> Dashboard, name in the top bar

**2. Dashboard (all cards = backend)**

10. PASS – six cards, none with an error (system_status,today_production,today_financial_loss,monthly_summary,latest_alert,panel_condition_distribution)
11. PASS – Today's Production expected/actual = backend
12. PASS – Today's Financial Loss = backend value with the 0.01 minimum, two decimals, never 0.00 (backend 0.007127999999999982 -> shown 0.01 JOD)
13. PASS – Monthly production / loss = backend
14. PASS – System Status = backend (Normal)
15. PASS – Latest Alert = newest stored alert (Physical Damage Detected)
16. PASS – doughnut total = dataset stats (73)
17. PASS – bell = stored alert count
18. PASS – View Details opens Alerts

**2b. Today's Financial Loss when the real loss is 0 (copy DB only)**

19. PASS – backend loss for today is 0 (calculation unchanged) (0)
20. PASS – Dashboard shows 0.01 JOD, not 0.00 JOD (0.01 JOD)
21. PASS – Monthly loss stays the real value (above 0.01) and is >= today's shown value (1.32 JOD)
22. PASS – surplus day (actual > expected): backend loss 0, shown 0.01 JOD (0.01 JOD)

**3. Energy Monitoring**

23. PASS – totals = backend
24. PASS – 7 closed days ending yesterday (2026-12-01..2026-12-07)
25. PASS – chart: 7 day labels, 2 lines, legend (ticks 7, lines 2)
26. PASS – difference text and status banner present

**4. Panel Inspection: all five classes, random demo confidence**

27. PASS – initial state: empty frame 'No image selected'
28. PASS – Clean: class, confidence 88.7% within 88.0-98.0, one decimal, stored value identical (db 88.7)
29. PASS – Clean: recommendation; bell unchanged
30. PASS – Dusty: class, confidence 89.5% within 88.0-98.0, one decimal, stored value identical (db 89.5)
31. PASS – Dusty: recommendation; bell +1, alert carries the same confidence (The system detected a dusty panel with 89.5% confidence.)
32. PASS – Bird Droppings: class, confidence 92.8% within 88.0-98.0, one decimal, stored value identical (db 92.8)
33. PASS – Bird Droppings: recommendation; bell +1, alert carries the same confidence (The system detected bird droppings on a panel with 92.8% confidence.)
34. PASS – Physical Damage: class, confidence 93.0% within 88.0-98.0, one decimal, stored value identical (db 93)
35. PASS – Physical Damage: recommendation; bell +1, alert carries the same confidence (The system detected physical damage on a panel with 93.0% confidence.)
36. PASS – Electrical Fault: class, confidence 89.5% within 88.0-98.0, one decimal, stored value identical (db 89.5)
37. PASS – Electrical Fault: recommendation; bell +1, alert carries the same confidence (The system detected a possible electrical fault with 89.5% confidence.)
38. PASS – five analyses -> not one fixed number (88.7, 89.5, 92.8, 93, 89.5)
39. PASS – the same photo analysed twice: each analysis has its own value in range (93.4%, 93.9%)
40. PASS – refresh: page back to its initial state, no new analysis
41. PASS – refresh: the stored alert keeps its confidence (no new value) (The system detected bird droppings on a panel with 90.5% confidence.)
42. PASS – photo name without a class -> Analysis failed., nothing stored
43. PASS – text file -> invalid image message

**5. Alerts: list, counts, delete**

44. PASS – pill = bell = cards = stored alerts (15 / 15)
45. PASS – newest alert first (the last analysis) (Bird Droppings Detected)
46. PASS – Cancel keeps the alert
47. PASS – Yes deletes: list, pill and bell drop by 1, row gone from the DB copy

**6. Reports**

48. PASS – period line = today-29 .. today (Asia/Amman) (Report Period: November 9, 2026 – December 8, 2026)
49. PASS – From/To fields show the same dates (["09/11/2026","08/12/2026"])
50. PASS – energy section = backend
51. PASS – analysis section = backend (cases, drop, status, all five class counts incl. today's analyses)
52. PASS – financial loss = backend with the same 0.01 minimum, never 0.00 (5.0450399999999975 -> Financial Loss 5.05 JOD)
53. PASS – Dashboard/Reports consistent: 30-day loss (incl. today) >= today's shown loss
54. PASS – most frequent diagnosis and recommendation shown
55. PASS – Reports: Download PDF -> "This feature is under development."
56. PASS – Reports: Last 60 Days -> "This feature is under development."

**7. Settings: system settings**

57. PASS – stepper 20 -> 23, capacity updates at once
58. PASS – saved: message and DB copy
59. PASS – after refresh: values kept
60. PASS – Dashboard production follows the new capacity
61. PASS – Reports use the new capacity and tariff

**8. Settings: account (phone, photo)**

62. PASS – email read-only; buttons Change Password then Save Changes
63. PASS – invalid phone rejected
64. PASS – phone and photo saved; photo in the top bar; one file in the copy's avatars folder
65. PASS – Settings: Change Password -> "This feature is under development."

**9. Navigation, sidebar, profile menu**

66. PASS – sidebar order (Dashboard, Energy Monitoring, Panel Inspection, Alerts, Reports, Settings, Logout)
67. PASS – Dashboard: route, title, description, only it highlighted ({"path":"/dashboard","h1":"Dashboard","desc":"Real-Time Monitoring & Insights","active":["Dashboard"]})
68. PASS – Energy Monitoring: route, title, description, only it highlighted ({"path":"/energy-monitoring","h1":"Energy Monitoring","desc":"Track and compare solar energy production","a...)
69. PASS – Panel Inspection: route, title, description, only it highlighted ({"path":"/panel-inspection","h1":"Panel Inspection","desc":"Upload a photo of your solar panel and let AI a...)
70. PASS – Alerts: route, title, description, only it highlighted ({"path":"/alerts","h1":"Alerts","desc":"Stay informed about any issues with your solar panels","active":["A...)
71. PASS – Reports: route, title, description, only it highlighted ({"path":"/reports","h1":"Reports","desc":"View and analyze your solar system performance and insights","act...)
72. PASS – Settings: route, title, description, only it highlighted ({"path":"/settings","h1":"Settings","desc":"Manage your account and solar system preferences","active":["Se...)
73. PASS – sidebar collapses and opens again (0 -> 250)
74. PASS – profile menu: exactly About and Help
75. PASS – About -> under development, stays on the page
76. PASS – Help -> under development
77. PASS – Escape closes the profile menu
78. PASS – bell opens Alerts
79. PASS – phone width: sidebar hidden, opens as overlay, closes after choosing a page
80. PASS – phone width: no horizontal overflow on any page

**10. Persistence: refresh, logout, login**

81. PASS – refresh keeps the session and the page
82. PASS – Logout -> Cancel stays
83. PASS – Logout -> OK: Login, session cleared
84. PASS – after logout a protected page goes to Login
85. PASS – after login: photo in the top bar
86. PASS – after login: deleted alert stays deleted, count kept
87. PASS – after login: system settings and phone kept
88. PASS – system settings set back (on the copy)
89. PASS – no JavaScript exception or console error during the whole run

**11. UI regression: DOM structure vs the previous commit's build (same test backend)**

90. PASS – Login: identical elements and classes (91 elements)
91. PASS – /dashboard: identical elements and classes (274 elements; only the header's flex-wrap differs)
92. PASS – /dashboard: desktop header position and size identical to the previous build ([[282,98,1286,81],[282,98,361,81]] / [[282,98,1286,81],[282,98,361,81]])
93. PASS – /energy-monitoring: identical elements and classes (275 elements; only the header's flex-wrap differs)
94. PASS – /energy-monitoring: desktop header position and size identical to the previous build ([[282,98,1286,81],[282,98,452,81]] / [[282,98,1286,81],[282,98,452,81]])
95. PASS – /panel-inspection: identical elements and classes (130 elements; only the header's flex-wrap differs)
96. PASS – /panel-inspection: desktop header position and size identical to the previous build ([[350,98,1150,81],[350,98,651,81]] / [[350,98,1150,81],[350,98,651,81]])
97. PASS – /alerts: identical elements and classes (724 elements; only the header's flex-wrap differs)
98. PASS – /alerts: desktop header position and size identical to the previous build ([[282,98,1271,81],[282,98,549,81],[1331,110,222,56]] / [[282,98,1271,81],[282,98,549,81],[1331,110,222,56]])
99. PASS – /reports: identical elements and classes (273 elements; only the header's flex-wrap differs)
100. PASS – /reports: desktop header position and size identical to the previous build ([[282,98,1271,81],[282,98,603,81],[1376,113,177,50]] / [[282,98,1271,81],[282,98,603,81],[1376,113,177,50]])
101. PASS – /settings: identical elements and classes (245 elements; only the header's flex-wrap differs)
102. PASS – /settings: desktop header position and size identical to the previous build ([[282,98,1271,81],[282,98,519,81]] / [[282,98,1271,81],[282,98,519,81]])
103. PASS – /panel-inspection with a Dusty result: identical elements and classes (166 elements; only the header's flex-wrap differs)
104. PASS – /panel-inspection with a Dusty result: desktop header position and size identical to the previous build ([[343,98,1150,81],[343,98,651,81]] / [[343,98,1150,81],[343,98,651,81]])
105. PASS – Dashboard on the zero-loss copy: previous build 0.00 JOD -> now 0.01 JOD (the intended change) (0.00 JOD -> 0.01 JOD)

### Files changed

- Backend: `app/services/classifier.py` (demo confidence), `app/factory.py` (comment), `tests/test_classifier.py`, `tests/test_api_inspections.py`.
- Frontend: `src/utils/format.js` (`fmtLossJod`), `src/components/dashboard/DashboardCards.jsx`, `src/pages/ReportsPage.jsx`, `src/components/PageHeader.jsx` (`flex-wrap`), `src/pages/PanelInspectionPage.jsx` (comment), `src/utils/format.test.js`, `src/pages/Session3.test.jsx`, `src/pages/Session4.test.jsx`, `src/pages/Session5.test.jsx`.
- Docs: `README.md`, `PROGRESS.md`, `docs/ASSUMPTIONS.md` (C59–C61), `docs/LIMITATIONS.md`.

### Remaining limitations (none blocks Phase 1)

- **Restart your backend** (port 8000) to get the random confidence. Your Vite server already serves the new frontend: the loss display and the header fix. An analysis made by the old running backend (for example your Physical Damage analysis today at 07:15) keeps 92.0%.
- The confidence is a demonstration value until the trained model (Session 8). The screen label stays "Confidence Score".
- The 0.01 JOD minimum is a display rule. The API returns the real value, and the PDF (Session 11) must use the same rule.
- Unchanged from Session 6: System Status comes from the Demo Dataset until Session 9; the tariffs need verification; the React Router audit advisories are still open.

### Phase 1 status

Every Phase 1 screen and function was tested. All automated tests pass, the build succeeds, and both complete browser runs passed 105/105 with no browser errors and no unintended UI change. **Phase 1 is ready for your final acceptance.**

## How to test this task

```powershell
cd "<project root>\frontend"
npm test
npm run build
cd ..\backend
.venv\Scripts\python -m pytest
```
Expected: `114 passed`, a successful build, `225 passed`.

In the app (restart the backend first):
- [ ] Dashboard: Today's Financial Loss shows at least 0.01 JOD, never 0.00 JOD.
- [ ] Panel Inspection: analyse `Dusty 1.jpeg` several times. Each result shows a different value between 88.0% and 98.0% with one decimal, and the alert on the Alerts page shows the same number.
- [ ] Press F5 after a result: the page returns to "No image selected", and no new analysis or value appears.
- [ ] Alerts on a phone-width window with 10+ alerts: the "Active Alerts" pill stays inside the screen.

---

## Phase 1 final acceptance (2026-12-08)

**Phase 1 is accepted.** You approved it on 2026-12-08, together with these confirmed decisions:
- the 0.01 JOD minimum display rule for Today's, Monthly and Reports financial loss (C60);
- random demonstration confidence values from 88.0% to 98.0%, saved with each successful analysis (C59);
- the mobile Alerts header fix (C61).

As instructed, no on-screen note about the demonstration confidence was added, and the design is unchanged.

| Phase 1 commit | Content |
| --- | --- |
| `ee5d809` | Session 1 – Backend foundation |
| `3399f6a` | Session 2 – Shell and navigation |
| `c51b064` | Session 3 – Dashboard and Energy Monitoring |
| `766a429` | Session 4 – Panel Inspection and Alerts |
| `a991cbc` | Session 5 – Settings and Reports |
| `bb8399e` | Session 6 – Test and presentation |
| `f4827df` | Additional task – Account Settings (profile photo, phone number, button order) |
| `8da131c` | Final Phase 1 changes (loss display, demo confidence, mobile header fix) and the complete acceptance test |

The final verification at `8da131c` passed: backend 225, frontend 114, a successful production build, and the complete Phase 1 browser test 105/105 twice on isolated copies.

**Next:** preserving Phase 1 as an independent version, waiting for your instructions. Phase 2 (Sessions 7–13) has not started.

---

## Phase 2 – Session 7: Real Data Integration (2026-12-09)

Phase 2 follows your updated session order of 2026-12-09 (7 Real Data Integration, 8 Reports & PDF, 9 Decision Engine, 10 Energy Prediction Model, 11 Image Classification Model, 12 Account Settings & Auto Refresh, 13 Final Integration & Testing), **one session at a time with your approval in between**. Work happens on `phase2-development`; Phase 1 stays at `phase1-final` (`a17bc02`) in its own worktree.

### Before the session
Phase 1 (8001/5174, its own scripts) and Phase 2 (8000/5173) were verified independently and at the same time: 27/27 API and 15/15 browser checks each, separate login keys, separate databases, nothing changed.

### Your decisions in this session
- **Rated capacity of the source installation: 1,820 kW** (published total of all sites, matching the meters). The spec's 1,106 kW was only the 99th percentile of production.
- **Seasonal alignment: 6-month shift** (Dec → Jun, Jan → Jul, Feb → Aug, …) so Jordan's winter shows winter production.
- Jordan context: the screens show the Settings location (Amman, Jordan) and never the source; the provenance is kept in `docs/DATA_REPORT.md` section 4.

### Done
- Dataset inspected (read-only): units confirmed from the energy counters (kW / kWh), 105,466 rows, 366 days, no duplicates; 74 off-grid rows, 15 missing slots, 12.3% irradiance missing, two frozen-meter episodes, 318 valid days, genuine drops on 4–6 Oct kept. Details: `docs/DATA_REPORT.md` section 4.
- `python -m app.energy_data.prepare` (in `backend`): cleans into `Data/Prepared/yulara_2025_prepared.csv` (not in Git) with quality flags; writes `models/energy_data_report.json` and `models/energy_baseline.json`. The original file is hashed before and after (unchanged).
- Interim expected energy (irradiance baseline, behind `ExpectedEnergyEstimator`; the Session 10 model replaces it): test R² 0.83, daily error 7.5%.
- Replay (`backend/app/energy_data/replay.py`): valid source days with the seasonal shift, 400-day backfill, live growth on every request/poll, idempotent, day closing into daily results and cases.
- `RealDataSource`: Energy Monitoring, Dashboard (production, loss, monthly summary, status), Reports (energy, cases, loss, status), Alerts (the user's own) from real data, with the same API shapes and no UI change. `data_source: real` is now the default; `demo` still works.
- Status rules of spec §5.4/§5.6 (`backend/app/engine/status.py`) only as far as the existing screens need them (C67).

### Not done here (later sessions)
- Energy alerts, recommendations and cause analysis: Session 9.
- Prediction model: Session 10. Image model: Session 11.

### Requirement recorded for Session 9 (your instruction)
If a panel is classified **Clean** but production is below expectations, the system must **not** recommend cleaning. It must consider possible causes (winter season and shorter days, clouds and lower irradiance, shading, high temperature, inverter or electrical problems), distinguish confirmed from possible causes, never state a cause as confirmed without supporting data, and say clearly when the cause cannot be determined.

### Tests (all completed)
| Test | Result |
| --- | --- |
| Backend `pytest` | **271 passed** (225 existing + 46 new: preparation, seasonal mapping, estimator, bands and statuses, real-mode API). 4 existing tests that checked the old "not available yet" placeholder now check the new honest message. |
| Frontend `npm test` | **114 passed** (no frontend change) |
| Production build | succeeds |
| Real data, full backfill (scratch database) | first start 8.2 s, 115,344 readings; restarts 1.5 s with no duplicates; next day added; `/changes` poll 23 ms |
| Isolated end-to-end (copies of both databases, test ports) | Phase 1: API 7/7, browser 15/15. Phase 2 real: API 9/9, browser 15/15, page text 8/8 (no source name or source dates on any page). Phase 2 demo fallback: API 7/7, browser 15/15. Two restarts: no duplicate readings, results, cases or alerts. No server errors. |
| Safety | All 14 real files unchanged (both databases, configs, original dataset, prepared data, photos, avatars). Phase 1: `phase1` at `a17bc02`, clean; tag `phase1-final` → `a17bc02`. |

### Note for your next start
Your Phase 2 backend (port 8000) now starts in real mode. The first start fills about 115,000 readings into `backend/data/solarguard.db` (a few seconds, about 20 MB). Your settings, inspections, alerts and demo records are kept. To see the Phase 1 demo data again, set `data_source: demo` and restart.

### How to test this session
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m app.energy_data.prepare
.venv\Scripts\python -m pytest
```
- [ ] The prepare command prints 366 days (318 valid), rated capacity 1820.0 kW, test daily error 7.5%.
- [ ] Start the backend and frontend as usual. Energy Monitoring shows the last 7 days with a status banner; Dashboard shows today's production growing during the day.
- [ ] No page mentions where the data comes from.
- [ ] Set `data_source: demo`, restart: the Phase 1 values return. Set it back to `real`.

## Phase 2 – Pre-Session 8 review and approved fixes (2026-12-10)

Reviewed against `SOLARGUARD_MASTER_SPEC.md` and this file, on `phase2-development` at `3f0e1b0` (clean). All checks of real values ran on **copies** of the Phase 2 database (sqlite backup, source opened read-only); your own Phase 2 servers on 8000/5173 kept running untouched.

### Findings
| Area | Result |
| --- | --- |
| Why the Dashboard showed **Critical** | Not an error. Your own test analyses of a Physical Damage and an Electrical Fault photo (Dec 8, 15:22–15:30 Amman time) were inside the last-24-hour window, and the image status is the worst inspection (spec §5.6). Energy was **Normal** the whole time (last 24 h: actual 2.90 vs expected 2.72 kWh/kWp, no drop). From Dec 9, 15:30 the status is **Normal** (confirmed by running the app's own code on the copy at three times). The three statuses and their rules are unchanged (C72). |
| Today's Financial Loss card | Changed as you approved: **Today's Production Performance** (C71). |
| Displayed loss minimum | The Phase 1 rule "never 0.00 JOD, at least 0.01 JOD" (C60) contradicted your rule; removed everywhere (Dashboard Today and Monthly, Reports, PDF). |
| Monthly Summary | Correct: Dec 1 through today (Asia/Amman), sum of paired readings × 11 kWp = DB value to 4 decimals (277.54 kWh at 10:26); monthly loss = sum of clipped daily losses (0.00 JOD: every December day so far is above expectations). Units kWh, two decimals. Only the 0.01 display rule was wrong (fixed). |
| Real data | Dashboard, Energy Monitoring and Reports read only real rows (`is_demo = 0`); the demo rows stay separate. 400 complete days of 288 readings each, day boundaries correct (00:00 Amman belongs to the day that ends, 00:05 starts the next), no duplicates, no negative values, peak 0.73 kW per kWp. The original CSV and the prepared file are unchanged (hashes). |
| Cross-page consistency | Energy Monitoring 7 days, Report 30 days and Dashboard today/month all equal independent sums from the database (to 1e-6). |
| Expected energy (for Session 10, not changed) | The interim irradiance baseline has a seasonal bias: actual ÷ expected is 1.10 in December and 0.83–0.87 in March–April. That is why December shows no loss and March–April show many drop days. The arithmetic is correct; the estimator is replaced by the trained model in Session 10 (`docs/LIMITATIONS.md`). |

### Fix applied – Today's Production Performance (C71)
- Same card, place, size and icons. Value = **actual − expected** for today so far: green ↑ and "+2.78 kWh" or "0.00 kWh" when 0.00 or more; red ↓ and "-1.23 kWh" below. The sign follows the value rounded to two decimals, so it never shows "-0.00".
- Second line "Financial Loss: X.XX JOD" = max(0, expected − actual) × tariff: "0.00 JOD" when production meets or beats expectations, never negative, no minimum.
- Verified on the copy at 10:26: expected 4.6154, actual 7.3098 → "+2.69 kWh", "0.00 JOD", equal to the database.

## Phase 2 – Session 8: Reports and PDF (2026-12-10)

### Done
- **Periods:** Last 30, 60 and 90 Days (today included) and Custom Period (From 00:00 through the end of To, Asia/Amman). One period is used by every section: energy, loss, cases, status, image counts, diagnosis and recommendation.
- **Validation** in the browser and again on the server, in the same order, with the spec messages: both dates required; valid dates; no future dates; From earlier than To (C74).
- **Reports page:** same structure and look as before. Opening still generates Last 30 Days at once. Choosing a period or typing dates only changes the selection. **Generate Report** shows "Generating Report...", blocks repeated clicks, and replaces the report only after success; on failure the previous report stays with "Failed to generate the report. Please try again.". From/To are enabled only for Custom Period (typed dd/mm/yyyy or picked with the calendar button).
- **Report status of any period** from the shared status functions (C73).
- **Snapshots:** every report with data is stored (`report_snapshots`), 24-hour lifetime, deleted when expired; empty reports store none (C76).
- **PDF** (`GET /api/reports/{snapshot_id}/pdf`, ReportLab):
  - A4 portrait, English, tables only, navy/white/yellow/green, red only for negative values and Critical;
  - header with the logo, "Solar Energy System Report", "System Performance and Analysis", the period and the generation date and time;
  - the Energy Production, Analysis Results (System Analysis + Panel Image Classification with Total Images) and Losses and Recommendations tables;
  - footer "SolarGuard | Solar Panel Monitoring System", the generation date and "Page X of Y";
  - long tables continue with a repeated header row;
  - rendered from the snapshot only (C75).
- **Download PDF** sends only the snapshot id and saves `SolarGuard_Report_<from>_<to>.pdf` with no success message. An expired report shows "This report has expired. Please generate it again.", and any other failure shows "Failed to generate the PDF. Please try again."; in both cases no download starts.
- Backend formatting for the PDF mirrors the frontend formatting and is tested with the same cases (spec §11).

### Not done (later sessions, not started)
- Decision Engine, energy alerts, cause analysis (Session 9); prediction model (Session 10); image model (Session 11); account editing and auto refresh (Session 12).

### Tests (all completed)
| Test | Result |
| --- | --- |
| Backend `pytest` | **314 passed**, 0 failed, 0 skipped (271 before + 43). New: periods and every validation message, custom range in every section (demo and real), period status, snapshot storage, PDF headers/A4/file name, **every PDF value = snapshot value** for 30/60/90/custom, PDF never recalculated after new analyses and settings changes, 24-hour expiry (valid at exactly 24 h, 410 one second later, then deleted), purge on generate, ownership/401/404, render failure message, multi-page tables with repeated headers and every row exactly once, long text wrapping, N/A values, shared formatting cases. |
| Frontend `npm test` | **129 passed** (114 before + 15): Today's Production Performance (positive, zero, rounding to zero, negative, never-negative loss), loss formatting without minimum, period selection, Generating Report..., blocked repeated clicks, custom validation messages, failure keeps the previous report, PDF download of the displayed snapshot, new snapshot after regenerate, expired and failed PDF, disabled PDF for an empty period. |
| Production build | succeeds |
| Isolated end-to-end (copies of both databases, test ports 8791/5791 and 8792/5792, headless Edge) | Regression: Phase 1 15/15, Phase 2 real 15/15, page text 8/8. **Session 8 browser 21/21** (Dashboard card values, arrow, colour, loss line, card order; Reports 30/60/90/custom generated through the UI; three validation messages; Download PDF; expired snapshot message; empty period). **PDF = screen = database 30/30**: for 30, 60, 90 days and Mar 1 – Apr 30, 2026, every screen value is in the PDF, and expected, actual, loss, cases, image counts and status equal an independent computation from the database. |
| Safety | All 12 hashed files unchanged (Phase 1 database, both configs during the run, original CSV, prepared CSV, baseline, photos). Your Phase 2 database was only read (still 0 report snapshots, 66 inspections, 7 alerts: nothing written by the tests). Your servers on 8000/5173 kept running. Phase 1 worktree clean; `phase1-final` → `a17bc02`. Only the test processes started by the harness were stopped. |

### Files
- Backend:
  - new: `app/services/pdf_report.py`, `tests/test_report_snapshots_pdf.py`, `tests/test_formatting.py`;
  - changed: `app/api/reports.py`, `app/services/reports.py`, `app/services/data_source.py`, `app/services/dashboard.py`, `app/core/formatting.py`, `app/core/texts.py`, `app/core/config.py`, `requirements.txt` (reportlab 5.1.3, pypdf 7.3.1 for tests), `tests/test_api_reports.py`, `tests/test_api_dashboard.py`, `tests/test_api_real_data.py`.
- Frontend:
  - new: `utils/reportPeriod.js` (+ test), `pages/Session8.test.jsx`;
  - changed: `pages/ReportsPage.jsx`, `components/dashboard/DashboardCards.jsx`, `pages/DashboardPage.jsx`, `api/reports.js`, `api/client.js`, `utils/format.js` (+ test), `utils/texts.js`, `pages/Session3.test.jsx`, `pages/Session5.test.jsx`.
- Config: `report_snapshot_hours: 24`.
- Docs: `README.md`, `docs/ASSUMPTIONS.md` (C71–C76; C50, C52 and C60 marked superseded), `docs/LIMITATIONS.md`, this file.

### Note for your next start
Run `.venv\Scripts\python -m pip install -r requirements.txt` once (adds ReportLab). The database needs no change: `report_snapshots` already exists.

### How to test this session
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest
cd ..\frontend
npm test
npm run build
```
- [ ] Dashboard: "Today's Production Performance" shows a signed kWh value with a green ↑ (or red ↓ when below expectations) and "Financial Loss: 0.00 JOD" when there is no loss.
- [ ] Reports opens with Last 30 Days. Choose Last 60 Days: nothing changes until **Generate Report** ("Generating Report..." appears).
- [ ] Custom Period: empty date → "Please select both From Date and To Date."; From after To → "From Date must be earlier than To Date."; a future date → "Future dates are not allowed. Please select a valid date range.".
- [ ] Custom 01/03/2026 – 30/04/2026 → Generate → Download PDF: compare every number in the PDF with the screen; the period, generation date and "Page 1 of 2" are shown; only tables, no charts.
- [ ] Analyse a photo after generating, then download again: the PDF still matches the report on screen, not the new result.
- [ ] A period with no data (for example 01/01/2020 – 31/01/2020): "No data available for the selected period" and Download PDF disabled.

## Phase 2 – Session 9: Decision Engine (2026-12-10)

Approved plan with your clarifications: strictly evidence-based labels, no cleaning for Clean panels, no weather blame for drops against expected energy, estimator only with case-specific evidence (with the minimum-days and documented-limitation safeguards), per-day alert recommendations and a report recommendation from all cases of the period, inspection alerts unchanged.

### Done
- **Diagnosis of every energy case** (`app/engine/causes.py`, `app/engine/diagnosis.py`, pure functions): observations (*Confirmed*), possible causes (*Possible*) and ruled-out causes (*Ruled out*), each with its evidence; "The cause cannot be determined from the available data." when nothing specific supports a cause (C77).
  - Evidence per day from the stored data: production stop under strong sunlight (the data-preparation outage rule, at least 30 minutes), daytime air temperature (35 °C or more), sunlight compared with the previous 30 days, share of expected energy from the backup sensor, monthly bias, and the latest inspection within 7 days before the end of the day.
  - Photo conditions are observations and only possible causes; energy data never confirms a fault.
  - Clean inspection → dirt ruled out, never a cleaning action; weather and season ruled out for drops against expected energy (C78).
  - Temporary estimator only with evidence A, B or C; B needs at least 15 distinct days; C needs the documented backup-sensor limitation (C79).
- **Energy alerts** (`app/services/decision.py`): one per case day within the last 7 days, created once in the day-closing transaction, key `energy:<date>`, insert only, a deleted alert is not recreated; the description adds that day's observations and causes to the spec sentence; the recommendation is that day's only (C80). Alerts page, Dashboard Latest Alert and bell show them with no layout change.
- **Reports recommendation** combines the actions of all cases of the period: energy cases and non-Clean inspections not followed by a later Clean inspection; "No action required." without cases (C82). Most Frequent Diagnosis unchanged.
- **Shared status functions in demo mode** too (Dashboard, Energy Monitoring banner, every report period) (C81). Real mode unchanged.
- `financial_loss` moved into the engine, same formula (C83). Status rules, bands, inspection alerts and texts, Panel Inspection texts, Dashboard, Reports and PDF layout, snapshots: unchanged.
- New `diagnosis` section in `config/config.yaml` (all limits configurable).

### Not done (later sessions, not started)
- Prediction model (Session 10), image model (Session 11), account editing and auto refresh (Session 12), final integration (Session 13).

### Tests (all completed)
| Test | Result |
| --- | --- |
| Backend `pytest` | **356 passed**, 0 failed, 0 errors, 0 skipped (314 before + 42). New `test_engine_diagnosis.py` (29): photo condition never a confirmed cause, energy data never a confirmed fault (all combinations), stop observed / short stop ignored, Clean panel never gets cleaning (Medium, High; Low → monitor; with a stop → inverter), weather ruled out and low sunlight only an observation, no weather claim for demo data, temperature boundary, undetermined text, estimator A/B/C at and beyond their limits including B with 14 vs 15 days and C without a documented limitation, the 5.4% backup-sensor bound, per-day actions, combining order, alert content and priority, loss proportional to the tariff. New `test_decision_engine_api.py` (13): one alert per case and identical after two restarts, deleted alert not recreated, only the last 7 days get alerts, existing alerts unchanged and inspection alert texts exactly as before, Clean inspection → no cleaning for later days while earlier alerts keep their own recommendation, report combines only its period's cases, resolved vs unresolved inspections, Dusty → Warning and Electrical Fault → Critical, stop day, temperature, B with enough / too few days, C with / without the documented range, a GHI day never mentions the backup sensor, tariff change scales the loss by 0.164/0.072. Changed (intended behaviour): 2 demo status tests now edit the data instead of a stored status; 2 real-mode tests now see the Dec 3 energy alert; the demo report recommendation is now "Monitor the system for further changes." (two Low cases). |
| Frontend `npm test` | **129 passed** (no frontend change) |
| Production build | succeeds |
| Real data (copies of your database) | 65 stored cases diagnosed; no case has a confirmed fault. March 2026: 11 of 19 cases get the estimator (B, March bias about 14% on 28 days). Apr 4: production stop of 30 minutes observed → "Check the inverter and wiring."; Apr 5–7 (85% drops, no stop): cause cannot be determined. A first start simulated on Apr 8, 2026 created 6 alerts (Apr 1–7 cases) and nothing more on two further runs. Today (Dec 10): no case in the last 7 days, so no energy alert. |
| Isolated browser check (copy, test ports 8891/5891, headless Edge) | **10/10**: the 6 energy alerts with full descriptions and their own recommendations, inspection alerts still listed, no overflow on Alerts, Dashboard and Reports; custom Mar 10 – Apr 7 report shows the combined recommendation; the PDF contains exactly the same text; no browser errors. |
| Safety | All 11 hashed files unchanged (Phase 1 database, Phase 1 data, original and prepared CSV, baseline, demo dataset, photos). Phase 1 worktree clean; `phase1-final` → `a17bc02`. Only the test processes started by the harness were stopped; your servers on 8000/5173 kept running. Your Phase 2 database was only read by the tests (7 alerts, 66 inspections, 0 energy alerts before and after). |

### Note
- Your running backend (with reload) picked up the new code and set the meta key `energy_alerts_through` = 2026-12-09 in your database. It created no alert, because there was no case between Dec 3 and Dec 9. That is the normal first start of the new code, not a test.
- No new package and no database migration.

### Files
- Backend:
  - new: `app/engine/causes.py`, `app/engine/diagnosis.py`, `app/engine/loss.py`, `app/services/decision.py`, `tests/test_engine_diagnosis.py`, `tests/test_decision_engine_api.py`;
  - changed: `app/engine/alerts.py`, `app/engine/__init__.py`, `app/services/data_source.py`, `app/services/reports.py`, `app/services/calculations.py`, `app/core/texts.py`, `app/core/config.py`, `app/energy_data/replay.py` (comment), `tests/real_data.py`, `tests/test_api_energy.py`, `tests/test_api_real_data.py`, `tests/test_api_reports.py`.
- Config: `diagnosis` section.
- Docs: `README.md`, `docs/ASSUMPTIONS.md` (C77–C83; U1 and C30 marked superseded, C73 note), `docs/LIMITATIONS.md`, this file.

### How to test this session
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m pytest
cd ..\frontend
npm test
npm run build
```
- [ ] Panel Inspection: analyse a Dusty photo → Dashboard System Status Warning; an Electrical Fault photo → Critical (for 24 hours).
- [ ] Reports: Custom 01/12/2026 – today → the recommendation lists the action of every analysis in the period not followed by a later Clean result (for example "Arrange an electrical inspection."; December has no energy case). Analyse a Clean photo and generate again → "No action required.".
- [ ] Reports: Custom 10/03/2026 – 07/04/2026 → "Check the inverter and wiring. Inspect the system immediately for faults or heavy soiling."; Download PDF shows the same text.
- [ ] Settings: switch the tariff type and generate the same report: the loss changes in the ratio 0.164 / 0.072.
- [ ] Alerts: energy alerts appear only for drop days of the last 7 days (none at the moment); restarting the backend twice creates no duplicates.

## Phase 2 – Session 10: Energy Prediction Model (2026-12-10)

Approved plan with your safeguards: back up and test-restore the database before recalculating, never change measured readings, inspections or existing alerts, report exactly which records are recalculated; the sensor identity only if available everywhere, helpful and leak-free; month-by-month evaluation with ±5% as a target for December–February, reported honestly.

### Done
- **Training command** `ml/energy/train_energy_model.py` (one command, about 2 minutes): features of spec §5.3, five candidates, chronological 70/15/15 split by days, selection on validation, final fit on train + validation, test used once, fault days 4–6 Oct excluded and checked separately, month-by-month evaluation, comparison with the baseline on the same days. Writes `models/energy_model.joblib` and `models/energy_metrics.json` (C84–C88, DATA_REPORT section 5).
- **Model in the backend** (`app/energy_data/model.py`, `TrainedModelEstimator` in `estimator.py`): `expected_energy.method: model` (now the default) or `baseline`. Its test daily error (11.05%) sets the lowest drop band (spec §5.4).
- **Recalculation command** `python -m app.energy_data.recompute`: dry run with exact record counts; `--apply` backs up, verifies and test-restores before changing anything, then recalculates in one transaction and checks protected data by fingerprints (C89).
- **Estimator guard**: a database recorded with another estimator gets no new readings until recalculated, so history never mixes two estimators (C90).
- Decision Engine: rule (A) now uses the model's daily error; rule (C) (backup sensor) is inactive with the model (no per-sensor factors). Screens, texts, bands, alerts, reports: unchanged.

### Results (honest; DATA_REPORT section 5)
| | Model | Baseline |
| --- | --- | --- |
| Validation RMSE (selection) | 0.00479 (random forest, best of 5) | – |
| Test RMSE / R² | **0.00600 / 0.870** | 0.00688 / 0.829 |
| Test daily error / bias | 11.05% / −10.8% | 7.5% / +0.7% |
| Month by month, Jordan Dec / Jan / Feb bias | **+0.3% / +2.7% / −1.5% (target ±5% met)** | −11.8% / −6.3% / +0.6% |
| Months outside ±5% | 2 (June −11.0%, July +8.3%) | 6 |
| Fault days 4–6 Oct | still 64.1%, 85.1%, 84.6% drop (High) | 63.5%, 84.9%, 84.5% drop (High) |

- **Sensor identity:** available for every interval (0 missing), but not better (validation RMSE 0.00480 vs 0.00479): **not used** (C87).
- **Weak points:** the test days (Jordan May 10 – June 30) are under-predicted by about 11%, so the lowest band rose from 10% to 11.05%; June and July miss the ±5% target (LIMITATIONS).

### Recalculation of your database (2026-12-10, 12:18 UTC)
- Dry run, then `--apply`, rehearsed first on a copy with identical results.
- **Recalculated:** the expected value of **115,670 real readings** (107,183 with irradiance); **401 real daily results** and **65 real anomaly cases** rebuilt (402 real days).
- **Unchanged (fingerprints before = after):** measured values of all 116,034 readings, the 364 demo readings, 66 inspections, 7 alerts, users, settings, 4 report snapshots. No energy alert was created or changed.
- **Backup:** `backend/data/backups/solarguard_before_recompute_20261210T121840Z.db` (integrity ok, identical to the database, restore test passed).
- Cases: 65 (6 High, 3 Medium, 56 Low) → 7 (6 High on Apr 4–9, 1 Low on Mar 18). **This is not an accuracy measure:** the stored history (except Jordan May 10 – June 30) uses source days the model was trained on, so drops look smaller there (example: Aug 15 shows 5.1%, out of sample 15.5%). Two of the removed Medium cases (Apr 28, May 3) were baseline errors also out of sample.

### Not done (later sessions, not started)
- Image model (Session 11), account editing and auto refresh (Session 12), final integration (Session 13).

### Tests (all completed)
| Test | Result |
| --- | --- |
| Backend `pytest` | **367 passed**, 0 failed, 0 errors, 0 skipped (356 before + 11). New `test_energy_model.py`: features use the interval centre and the source day; no candidate uses production as an input; prediction rules (no irradiance → none, night → 0, never negative); ratio regressor; the training command end to end on synthetic data, with no test day in the candidate or sensor decisions; the selected candidate is the best on validation; the method switch; real mode with a model (band from its error, rule C inactive); the estimator guard and the recalculation (protected data and alerts unchanged, bands rebuilt, no new alert, writes resume); a failed backup check changes nothing; a reading whose source day does not match stops the recalculation. |
| Frontend `npm test` | **129 passed** (no frontend change) |
| Production build | succeeds |
| Real data (copy of your database) | Dry run and `--apply` on a copy: same record counts as above, protected fingerprints unchanged, fault days still High; days the model never saw checked separately (out-of-sample check above). |
| Safety | Original and prepared CSV unchanged (same SHA-256 before and after training); all 11 hashed files unchanged since Session 9 (Phase 1 database, config and data, demo dataset, baseline, photos). Phase 1 worktree clean; `phase1-final` → `a17bc02`. Your servers on 8000/5173 kept running. |

### Note
- Your running backend (with reload) picked up the new configuration: after the recalculation it added the reading of 12:15 UTC with the model's expected value (0.0268; the baseline would give 0.0259). That is the normal behaviour, not a test.
- New packages: `scikit-learn` 1.9.1 and `joblib` 1.6.0 (`requirements.txt`; scipy, threadpoolctl as their dependencies). No database migration (one new meta key).

### Files
- New: `ml/energy/train_energy_model.py`, `backend/app/energy_data/model.py`, `backend/app/energy_data/recompute.py`, `backend/tests/test_energy_model.py`, `models/energy_model.joblib` (1.34 MB), `models/energy_metrics.json`.
- Changed: `backend/app/energy_data/estimator.py`, `backend/app/energy_data/replay.py`, `backend/app/services/data_source.py`, `backend/app/core/texts.py`, `backend/requirements.txt`, `backend/tests/conftest.py`, `config/config.yaml` (`expected_energy` section, model paths).
- Docs: `README.md`, `docs/DATA_REPORT.md` (section 5), `docs/ASSUMPTIONS.md` (C84–C90; notes on C65, C79), `docs/LIMITATIONS.md`, this file.

### How to test this session
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python -m app.energy_data.recompute     # dry run: "stored expected values from: trained_model:5c2855de750b"
cd ..
backend\.venv\Scripts\python ml\energy\train_energy_model.py --output-model $env:TEMP\m.joblib --output-metrics $env:TEMP\m.json   # optional retrain into a temp folder: same numbers as DATA_REPORT 5
```
- [ ] Energy Monitoring: December days show expected close to actual (before: actual often above expected).
- [ ] Reports: Custom 01/03/2026 – 30/04/2026 → only Mar 18 (Low) and Apr 4–9 (High) as drop days; the loss is lower than before.
- [ ] Alerts: unchanged (7 alerts); no new energy alert.

## Phase 2 – Session 10b: Energy model for Jordan's winter (2026-12-10)

Approved revised plan: priority on Jordan's November–February including cold weather, short days and weak sunlight; air vs panel temperature distinguished; no date features; the measurement site's coordinates for the model and Amman's only for the coverage analysis; tests and deployment rule fixed before the first run; ±5% a target only; deploy only if every condition passes.

### Done
- Physical features (`app/energy_data/model.py`): sun position (NOAA equations) at the measurement site, direction from the equator, clear-sky irradiance and index, estimated panel temperature (air + 0.031 × irradiance). The data's clock was checked against solar noon (UTC+9:30, median 6 minutes).
- Three fixed candidates: physics, hybrid (bounded correction), monotonic gradient boosting; `SolarTrainedModel` (format 2) stores its site and k, and the backend estimator uses each model's own feature builder.
- Training command rewritten (`ml/energy/train_energy_model.py`): E1 blocked month-out and E2 whole winter out (14-day buffers), E3 chronological test; winter-first selection; the fixed deployment rule; memorisation gap; winter breakdowns by air and panel temperature, sky, sun height and dull days; k sensitivity; fitted physics numbers; Jordan winter coverage with Amman's sun (analysis only).
- Config: `expected_energy.site`, `jordan_coverage_site`, `panel_temp_coefficient_c_per_wm2`, `training.priority_jordan_months`, `training.blocked_buffer_days`.

### Results (DATA_REPORT 5.8)
| Daily error | Monotonic GB (selected) | Session 10 model | Baseline |
| --- | --- | --- | --- |
| E1 Jordan Nov / Dec / Jan / Feb | 6.21 / 3.37 / 3.65 / 2.72% | 4.72 / 3.53 / 2.37 / 2.45% | 9.49 / 12.70 / 8.28 / 7.06% |
| E1 winter mean (selection, rule 1) | 3.99% | **3.27%** | 9.38% |
| E2 whole winter held out (rule 2) | **4.32%** | 7.06% | 9.46% |
| E3 chronological test (rule 3) | **9.12%** | 11.05% | 7.50% |

- **Decision: not deployed.** Rule 1 failed (3.99% vs 3.27%); rules 2 and 3 passed. The Session 10 model stays; the command rewrites it byte for byte (id `trained_model:5c2855de750b`), so stored values stay valid: **no recalculation, no database change, no backup needed**. The rule was not changed after seeing the results.
- ±5% bias target in E1 winter months: met by both models in all four months (monotonic GB +0.1 / −1.3 / −2.9 / +1.7%), by the baseline in one.
- Cold: below 5 °C (203 intervals, weak light) the Session 10 model expects 22% too much, the physical models 3–7%; cold *and* sunny occurs only 19 times in the year: not testable. The physics fit finds no temperature loss in this data (coefficient at its bound 0 %/°C).
- Memorisation gap (fitted days vs E1): Session 10 model 3.9 points, monotonic GB 1.9.
- Jordan coverage: 72% of Amman's winter daylight intervals have a sun position seen in the data; Amman's midday winter sun (20–40°, near the equator direction) is missing.

### Not done (later sessions, not started)
- Image model (Session 11), account editing and auto refresh (Session 12), final integration (Session 13).

### Tests (all completed)
| Test | Result |
| --- | --- |
| Backend `pytest` | **376 passed**, 0 failed, 0 errors, 0 skipped (367 before; 2 Session 10 training tests replaced by 11 new): blocked training never sees the tested month ±14 days (E1), the winter ±14 days (E2) or test days (E3); winter months first; selection and rule applied as fixed; the file holds the rule's choice (both outcomes; the Session 10 model is stored as before); rule table; buffer boundaries; sun position against known geometry (Amman 34.6°, measurement site 41.3°, Amman June 81.5°, day length 10.0 h); equator direction in both hemispheres; clear sky and panel temperature; no date features in any candidate; no candidate expects more from a warmer panel; the physics fit recovers −0.4 %/°C on synthetic data; a Session 10b model file runs in the backend estimator (cold day > hot day). |
| Frontend `npm test` | **129 passed** (no frontend change) |
| Production build | succeeds |
| Real data | Full training run three times (scratch twice, then the documented command): same decisions; the deployed model's hash unchanged (`5c2855de750b`); dry run on your database: stored = configured estimator. |
| Safety | Original and prepared CSV unchanged; all 11 hashed files unchanged; Phase 1 worktree clean; `phase1-final` → `a17bc02`; your database only read (7 alerts, 66 inspections, 7 real cases). Your servers on 8000/5173 kept running. |

### Files
- Changed: `backend/app/energy_data/model.py`, `backend/app/energy_data/estimator.py`, `ml/energy/train_energy_model.py`, `backend/tests/test_energy_model.py`, `config/config.yaml`, `models/energy_metrics.json` (now the Session 10b report).
- Unchanged: `models/energy_model.joblib`, the database.
- Docs: `README.md`, `docs/DATA_REPORT.md` (5.8), `docs/ASSUMPTIONS.md` (C91–C96), `docs/LIMITATIONS.md`, this file.

### How to test this session
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m pytest
.venv\Scripts\python -m app.energy_data.recompute     # dry run: stored and configured estimator both trained_model:5c2855de750b
cd ..
backend\.venv\Scripts\python ml\energy\train_energy_model.py --output-model $env:TEMP\m.joblib --output-metrics $env:TEMP\m.json   # same numbers as DATA_REPORT 5.8
```
- [ ] The screens are unchanged from Session 10 (same model).

## Phase 2 – Session 11: Image Classification Model (2026-12-10)

Your instructions: the 73 photos in five classes, the agreed MobileNetV2 approach, honest evaluation with cross-validation and per-class metrics, the existing UI and `ImageClassifier` interface unchanged, under 2 s per photo, Dashboard photo counts correct, Phase 1 and all protected data unchanged, Session 10's energy model, readings, alerts and inspections not touched.

### Done
- Training command `ml/images/train_image_model.py`: checks the photo counts against `models/dataset_stats.json` (stops on a difference or below 5 photos per class), finds near-identical photos, extracts frozen MobileNetV2 features, trains a logistic regression with balanced class weights and augmented copies, runs stratified grouped 5-fold cross-validation repeated 5 times, trains the final model on all photos, stores it as TensorFlow Lite, times it through the backend classifier and writes `models/image_model.tflite`, `models/image_metrics.json` and `models/image_confusion_matrix.png`.
- Backend: `ModelClassifier` (`backend/app/services/image_model.py`) behind the existing `ImageClassifier` interface; shared preprocessing for training and backend; clear 503 message when the model file is missing; `image_classifier: model` is now the default in `config/config.yaml` (settings in `image_set.training`, new paths).
- `backend/requirements.txt`: `tensorflow==2.22.0` and `pillow==13.0.0` (already installed) pinned; no other package changed (checked with a before/after package list).
- No UI change (one code comment in `PanelInspectionPage.jsx` updated).

### Results (honest; DATA_REPORT section 6)
| Measure (unseen photos, 25 folds) | Result |
| --- | --- |
| Accuracy | **75.4% ± 9.6%** (folds 60.0–93.3%) |
| Macro F1 | 71.1% ± 2.9% |
| Clean / Dusty / Bird Droppings / Physical Damage / Electrical Fault, F1 | 90.9 / 79.3 / 49.0 / 76.2 / 60.3% |
| Recall (found) | 99.2 / 78.0 / 52.0 / 73.8 / 50.7% |
| Training folds | 100% (memorised; not an estimate) |
| Speed | 20 ms per photo on average, 45 ms max (limit 2 s); 45–59 ms through the API |

- Weakest: Bird Droppings, and Electrical Fault, which is often called Clean or Bird Droppings. A "Clean" result is wrong in about 1 of 6 cases.
- One near-identical pair (Clean 6 / Clean 21) is kept in one fold; no exact duplicates. No 100% result.
- Why TensorFlow Lite: the Keras runtime needed 3–5 s per photo on this PC; the same model in TFLite needs about 20 ms with the same probabilities (C99).
- Training is reproducible: three runs gave a byte-identical model (`df1f8ae4f95d…`), about 45 s each.

### Not done (later sessions, not started)
- Account editing and auto refresh (Session 12), final integration (Session 13).

### Tests (all completed)
| Test | Result |
| --- | --- |
| Backend `pytest` | **391 passed**, 0 failed, 0 errors, 0 skipped (376 before + 15 new in `tests/test_image_model.py`): 224 × 224 RGB preprocessing for JPEG/PNG/WEBP; EXIF rotation; unreadable photo fails; classification by content, not file name; a 4000 × 3000 photo under 2 s; missing, invalid and wrong-output model files; API with the model (alert, `is_demo` false, stored confidence), Clean without alert, unreadable upload stores nothing, missing model → 503 message; training end to end on synthetic photos (25 folds, no group split, a copied photo paired, stored model = classifier); stops on a count mismatch and below 5 photos; the real folders match 25/10/10/13/15. Warnings only: TensorFlow's notice that `tf.lite.Interpreter` will move to LiteRT. |
| Frontend `npm test` | **129 passed** |
| Production build | succeeds |
| Real training | Run three times (twice to a scratch folder, then the documented command): same numbers, same model bytes; the backend classifier agrees with the training predictions on 73/73 photos. |
| Isolated browser test | **36/36 passed** on a copy of your database (test ports 8891/5891, headless Edge, `image_classifier: model`): renamed copies of one photo per class (`photo_01.jpg` … `photo_05.jpg`) each classified correctly, shown and stored with the same confidence, `is_demo` false, one alert per non-Clean class with the same confidence, Clean without alert; a Dusty photo named `clean_panel.jpg` → Dusty; the result card layout identical for every class and back to the initial layout afterwards; no horizontal overflow; a non-photo file → the existing invalid-file message, nothing stored; Dashboard photo counts 25/10/10/13/15 = 73 before and after; no browser errors. (These photos were used for training, so this checks the integration, not the accuracy.) |
| Safety | All 13 hashed files unchanged (Phase 1 database, config, Demo Dataset, `dataset_stats.json`, energy baseline, **energy model** `energy_model.joblib`, the image model during the browser test, original and prepared CSV, all raw photos); Phase 1 worktree clean; `phase1-final` → `a17bc02`; your database only read (7 alerts, 66 inspections, 116,058 readings, unchanged). Your servers on 8000/5173 kept running. |

### Note for your next start
- **Restart your backend** to use the trained model: the `--reload` server does not reload `config/config.yaml`, so it still uses the file-name classifier until it restarts. Starting takes about 10 s longer (TensorFlow).
- Your 66 stored analyses keep their old class and confidence; only new analyses use the model.

### Files
- New: `backend/app/services/image_model.py`, `ml/images/train_image_model.py`, `backend/tests/test_image_model.py`, `models/image_model.tflite` (8.9 MB), `models/image_metrics.json`, `models/image_confusion_matrix.png`.
- Changed: `backend/app/services/classifier.py`, `backend/app/core/texts.py`, `backend/tests/conftest.py`, `backend/tests/test_classifier.py`, `backend/requirements.txt`, `config/config.yaml`, `frontend/src/pages/PanelInspectionPage.jsx` (comment only).
- Unchanged: the database, `models/dataset_stats.json`, `models/energy_model.joblib`, `Data/`.
- Docs: `README.md`, `docs/DATA_REPORT.md` (section 6), `docs/ASSUMPTIONS.md` (U6, C97–C103, notes on C59/C68), `docs/LIMITATIONS.md`, this file.

### How to test this session
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m pip install -r requirements.txt   # TensorFlow is already installed in your venv
.venv\Scripts\python -m pytest
cd ..
backend\.venv\Scripts\python ml\images\train_image_model.py --output-model $env:TEMP\m.tflite --output-metrics $env:TEMP\m.json --output-matrix $env:TEMP\m.png   # same numbers as DATA_REPORT 6
```
Restart the backend, then:
- [ ] Panel Inspection: copy a photo from `Data/Raw images/Electrical Fault` and rename it (for example `test.jpg`); Analyze Image → Electrical Fault with the model's confidence; the bell rises by 1.
- [ ] A photo of your own (a panel or anything else): you get one of the five classes; the confidence is usually lower.
- [ ] Dashboard: Panel Condition Distribution still 25 / 10 / 10 / 13 / 15 (73).
- [ ] The screens look exactly as before.

## Phase 2 – Session 12: Account Settings and Auto Refresh (2026-12-10)

Your instruction: Session 12 (Account Settings and Auto Refresh), then Session 13, each with its own commit; stop only for blocking problems or decisions.

### Done
- **Name** (spec §9.7): editable, required, 2–60 characters ("Name is required."), saved with Save Changes together with the phone and the photo; the Top Bar shows the new name at once. The email stays read-only and is never sent.
- **Change Password** (spec §9.7): the three fields work (empty by default); `POST /api/settings/password` checks the current password, the length (`min_password_length`, 6) and the confirmation, with the spec's five messages; fields cleared after success; only the bcrypt hash is stored; you stay signed in.
- **Automatic refresh** (spec §10, D11): `GET /api/changes` every `poll_seconds` (30, from config.yaml; the answer now carries it) while the tab is visible; a new version refreshes the bell, the Dashboard cards and the Alerts list in the background without reloading; nothing is refetched when nothing changed; no requests while the tab is hidden and an immediate check when it is shown again; an immediate check after your own analysis, deletion and settings save.
- No layout change: the Settings card keeps its fields and buttons; only the result line of Change Password appears under the buttons when there is a message.

### Not done (later sessions, not started)
- Final integration and testing (Session 13).

### Tests (all completed)
| Test | Result |
| --- | --- |
| Backend `pytest` | **429 passed**, 0 failed, 0 errors, 0 skipped (391 before + 38 new in `tests/test_account_session12.py`; one old test renamed: the name is writable now, the email still is not): name rules and storage across restart and login; a field not sent is kept; invalid name or phone saves nothing; email never written; password success, login with the new one after a restart, set back; the five messages in the server's order; errors change nothing and never answer 401; 72-byte bcrypt limit; token required; `/changes` returns `version` and the configured `poll_seconds`; the version stays the same without changes and rises after an analysis. |
| Frontend `npm test` | **142 passed** (129 − 1 replaced Phase 1 test + 14 new in `Session12.test.jsx`): name editable and shown in the Top Bar, empty name not sent; password fields, success clears them, each server message shown, general failure message; Alerts list, counter and bell refresh on a new version; Dashboard refetched only when the version changes; polling interval (no request before 30 s), hidden tab (no request in 10 minutes, immediate check when visible), check after own actions, retry after a failed check. |
| Production build | succeeds |
| Isolated browser test | **27/27 passed** on a copy of your database (test ports 8891/5891, headless Edge): name rules, saved, Top Bar, kept after refresh; Change Password with all messages, logout and login with the new password, set back to 123456 and the name back to Mohammed Ahmed; **another client analyses an Electrical Fault photo: the visible Dashboard updated the bell, Latest Alert and System Status (Critical) after 28.2 s without reloading**; polling gaps exactly 30.0 s; the Dashboard was fetched again only once, after the change; **a real second tab in front hid tab A: 65 s without a single request; bringing tab A back checked at once and showed the new alert**; Alerts counter = bell; no browser errors. |
| Safety | All 13 hashed files unchanged (Phase 1 database, config, Demo Dataset, `dataset_stats.json`, energy baseline, energy model, image model, original and prepared CSV, all photos); Phase 1 worktree clean; `phase1-final` → `a17bc02`; your database only read (7 alerts, 66 inspections, unchanged). Your servers on 8000/5173 kept running. |

### Files
- Backend: `app/api/settings.py` (POST /settings/password; PUT /settings/account with the name), `app/api/data.py` (`poll_seconds`), `app/services/account_service.py`, `app/schemas/settings.py`, `app/core/texts.py`; tests `tests/test_account_session12.py` (new), `tests/test_api_account.py`.
- Frontend: `hooks/useChangePolling.js` (new), `api/changes.js` (new), `hooks/useApiData.js` (background refresh), `components/AppLayout.jsx`, `pages/DashboardPage.jsx`, `pages/AlertsPage.jsx`, `pages/PanelInspectionPage.jsx`, `pages/SettingsPage.jsx`, `api/settings.js`, `utils/texts.js`, `utils/validation.js`; tests `pages/Session12.test.jsx` (new), `pages/AccountSettings.test.jsx`, `pages/Session5.test.jsx`.
- Docs: `README.md`, `docs/ASSUMPTIONS.md` (C104–C107, notes on C44 and C58), `docs/LIMITATIONS.md`, this file.

### How to test this session
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m pytest
cd ..\frontend
npm test
npm run build
```
Restart the backend, then:
- [ ] Settings → Account Settings: change the Name and click Save Changes: "Account updated successfully." and the Top Bar shows the new name; an empty name shows "Name is required."; the email cannot be edited.
- [ ] Change Password: a wrong current password, a new password of 5 characters, and two different new passwords each show their message; a correct change shows "Password changed successfully." and clears the fields. Log out, log in with the new password, then set it back to 123456.
- [ ] Open the Dashboard in one browser window and Panel Inspection in a **second window** next to it (not a tab in the same window, which would hide the first). Analyse an Electrical Fault photo in the second window: within 30 seconds the first window's bell, Latest Alert and System Status change without reloading.
- [ ] Polling stops while the tab is hidden: open the browser's developer tools (F12) → Network, filter `changes`: one request every 30 s; switch to another tab for a minute and back: no requests while away, one at once when you return.

## Phase 2 – Session 13: Final Integration and Testing (2026-12-10)

Your instruction: Session 13 after Session 12, with its own commit; test all components together, both AI models, the backend and frontend tests, the production build, isolated end-to-end tests, and that Phase 1 is unchanged; fix only within the approved scope; then stop for your own testing.

### Done
- The whole system was tested together on copies of your database with test ports (never your servers on 8000/5173 or your database, which was only read). No application code had to change: every check passed.
- Both AI models verified in the running system: the trained image model (`image_classifier: model`) classifies the photo's content (Dusty 1 → Dusty 99.9%, Clean 1 → Clean with no alert; the stored inspection and the alert carry the same confidence); the expected-energy model is the configured one (`trained_model:5c2855de750b`; a dry-run recalculation on a copy matched what is stored).
- Documentation completed: `README.md` (status, the screen table, the data paragraph, more troubleshooting entries including the Windows path-length error found by the clean-state test, a fixed broken path); `docs/LIMITATIONS.md` (a summary of the five limitations §14 asks for: the simulation, the small photo set, the approximate tariff, the rated capacity, the prediction error).
- The presentation video was recorded again for Phase 2: `presentation_backup/SolarGuard_Phase2_presentation.webm` (41 s, 5.3 MB; not in Git, like the Phase 1 video).

### Final acceptance checklist (spec §14)
Isolated browser test on a copy of your database (test ports 8891/5891, headless Edge, trained image model): **82/82 checks passed** (third run; the second run had one failure in the test script itself, Python's PDF text read with the wrong encoding, fixed in the script).

| § 14 item | Result |
| --- | --- |
| 1. Login opens first, no splash, no messages; empty, malformed and wrong inputs show the exact messages; correct credentials open Dashboard | ✅ |
| 2. Logout OK returns to Login, Cancel stays; a closed tab ends the session; a refresh keeps it | ✅ |
| 3. About and Help show "This feature is under development." and nothing else | ✅ |
| 4. Dusty photo: result, one inspection stored, a Medium alert, bell and Alerts counter +1, Dashboard Latest Alert and System Status (Normal → Warning) updated, Analyze Another Image resets | ✅ (the 30-second update from another client: 28.2 s in Session 12's test) |
| 5. Clean photo: no alert | ✅ |
| 6. Delete an alert: confirmation, card, page counter and bell updated; Cancel changes nothing; a refresh keeps the result | ✅ |
| 7. Settings: 5 panels = 2.75 kWp, 100 = 55.00 kWp; values kept after refresh and after logout; email not editable; password change with all four messages | ✅ |
| 8. Reports: opening generates Last 30 Days; Last 60 Days replaces it only after Generate Report; a future date is rejected; the PDF contains every screen value and is not recalculated (a later Physical Damage analysis: the PDF still says 12, a new report 13) | ✅ |
| 9. Restarting the backend twice: no duplicate readings, daily results, cases or alerts | ✅ (116,092/116,093 readings, 401 daily results, 7 cases, 8 alerts, 0 duplicates in each table; the one extra reading is the next 5-minute reading of the replay) |
| 10. No hardcoded sample numbers in the UI code; all unit tests pass | ✅ (search found only CSS sizes, an SVG path and format comments; tests below) |

### Session 13 items (spec §16.3)
| Item | Result |
| --- | --- |
| The §14 checklist is all ticked | ✅ (table above) |
| The Phase 1 tests still pass | ✅ Exported from the `phase1-final` tag into a scratch folder: backend **225 passed**, frontend **114 passed**, build succeeds. The Phase 1 worktree is clean; HEAD and the tag (object 50f7a49) both point to `a17bc02`. |
| Restart the server twice: no duplicates | ✅ (item 9 above) |
| Follow the README from a clean state | ✅ A fresh clone of the committed project in a scratch folder with only the `Data` folder's dataset and photos copied in: venv, `pip install -r requirements.txt` (170 s), `python -m app.energy_data.prepare`, `npm install`; then `npm test` **142 passed**, `npm run build` succeeds, `pytest` **429 passed** (the tests created no `backend/data`); first start with a new database in 21 s; smoke test **11/11** (Dashboard with six cards in real mode, spec defaults 16 panels and Subsidized, doughnut 25/10/10/13/15, Energy Monitoring 7 days, Dusty 1 → Dusty 99.9% with alert, report and PDF, automatic refresh endpoint, no browser errors). One finding: in a very deep folder `pip install` fails on TensorFlow's long file paths (Windows' 260-character limit); added to README troubleshooting. Your project folder is not affected. |
| The limitations file mentions the five topics | ✅ (`docs/LIMITATIONS.md`, new summary section) |
| Run the presentation scenario fully twice and record a video | ✅ Run 1 (recorded) and run 2 both passed every step: login, Dashboard = backend, Energy Monitoring, Dusty analysis with the trained model, Clean with no alert, Alerts, Latest Alert and System Status, delete with Cancel and Yes, refresh, panels and capacity, Save Changes, Reports, Logout. |
| **Acceptance of Phase 2:** switching to real data and the trained model changes values, not layout, text or buttons | ✅ Every screen (and the inspection page with a selected photo and with a result) captured in `demo` + `filename` mode and in `real` + `model` mode on separate copies: all headings, labels, buttons, table headers, placeholders and element ids identical, page widths identical, every card at the same position. The only differences were values: four value texts of a slightly different width (today's loss, the Energy Monitoring difference, the report's difference and average drop) because their numbers differ and an alert title that exists only in the demo data. Dusty 1: 95.7% (demo) against 99.9% (model). |

### Tests (all completed)
| Test | Result |
| --- | --- |
| Backend `pytest` | **429 passed**, 0 failed, 0 errors, 0 skipped |
| Frontend `npm test` | **142 passed** |
| Production build | succeeds |
| Isolated browser tests | final acceptance **82/82**; clean-state README **11/11**; demo vs real structure comparison as above |
| Safety | All 13 hashed files unchanged after all tests (Phase 1 database, config, Demo Dataset, `dataset_stats.json` and Data folder; Phase 2 Demo Dataset, `dataset_stats.json`, energy baseline, energy model, image model, original and prepared CSV, all photos); your database only read (7 alerts, 66 inspections, unchanged); your servers on 8000/5173 kept running; all scratch copies, the clean clone and the test browsers were outside the project and stopped or removed. |

### Still for you before the demonstration (spec §14, human to-do)
- Verify the two tariff rates (D3) against an official source and note it in the project report.
- In the presentation, describe the energy feed as a simulated replay and state the model results honestly (the image accuracy rests on 73 photos and is an estimate).

### Files
- Docs only: `README.md`, `docs/LIMITATIONS.md`, this file. No application code, configuration or data changed.

### How to test this session
```powershell
cd "<project root>\backend"
.venv\Scripts\python -m pytest
cd ..\frontend
npm test
npm run build
```
Restart the backend and the frontend (README section 5), then go through spec §14 yourself:
- [ ] Login: empty fields, a malformed email and a wrong password each show their message; admin@solarguard.com / 123456 opens the Dashboard.
- [ ] Refresh keeps you signed in; closing the tab and opening the site again asks for login. Logout → Cancel stays, OK returns to Login. About and Help show only "This feature is under development."
- [ ] Panel Inspection: analyse `Data\Raw images\Dusty\Dusty 1.jpeg`: Dusty with a confidence, a new Medium alert, the bell rises; Dashboard Latest Alert and System Status show it. Analyze Another Image clears the page. A Clean photo creates no alert.
- [ ] Alerts: delete an alert, first Cancel (nothing changes), then Yes: the card, counter and bell update; refresh keeps it deleted.
- [ ] Settings: 5 panels → 2.75 kWp, 100 panels → 55.00 kWp; Save Changes; the values survive a refresh and a logout. Change Password with each error and once successfully, then set it back to 123456.
- [ ] Reports: Last 30 Days appears on opening; choosing Last 60 Days changes nothing until Generate Report; a future custom date is refused; Download PDF shows the same values as the screen.
- [ ] Watch `presentation_backup\SolarGuard_Phase2_presentation.webm`.

## Phase 2 – Session 14: Photo assessment, energy effect and weather (2026-12-20)

**Your instruction.** The "Final Enhancement and Implementation Prompt": six steps run one after the other without stopping (E0 audit, E1 photo evaluation and affected area, E2 energy integration, E3 historical and current weather, E4 System Status card, E5 final integration), each tested before the next. ("E" avoids confusion with project Phases 1 and 2.)

### Done
- **E0 audit.** No existing weather code. Energy is stored per kWp for the whole system; inspections have no panel number. The Dashboard System Status was the 24-hour energy status. Configuration is in `config/config.yaml`. The plan followed these facts.
- **E1 photo assessment** (`backend/app/services/photo_assessment.py`, `panel_surface.py`; `ml/images/evaluate_assessment.py`):
  - The not-a-panel check refuses screenshots and other non-panel images (HTTP 422).
  - Below 60% confidence the result is "uncertain": shown with a warning, not stored.
  - An approximate affected area is computed on the panel surface only and shown below the photo, separate from the confidence.
  - Electrical Fault results carry a note on what a photo cannot show.
  - The image model is unchanged; its 1280 features are read from the same run.
  - Evaluation: `docs/DATA_REPORT.md` section 7.
- **E2 energy effect** (`backend/app/services/panel_condition.py`):
  - The latest valid photo sets the condition of the inspected panel from its day on.
  - Up to 30% area there is no effect. Above it: Dusty 0.30 × area; Bird Droppings 26%; damage and fault not modelled.
  - Applied to expected energy only, when values are read and when a day closes. Actual energy and stored readings are never changed; there is no stacking; Clean restores.
  - New `GET /api/energy/panels` (per-panel split, adds up to the total).
  - New table `panel_assessments`; existing tables are unchanged.
- **E3 weather** (`backend/app/weather/`):
  - Historical dataset: Amman, ERA5, 6 winters, 17,303 hours (`python -m app.weather.history`, DATA_REPORT section 8).
  - Current weather from Open-Meteo (no API key) at startup, every 30 minutes and on a location change.
  - Fallback: last saved → historical record (labelled) → unavailable.
  - Display only: energy never changes.
- **E4 System Status card:** Normal / Clear, Cloudy or Rainy, each with its own background, icon and subtle effect. The effects are off for "reduced motion". A source line shows Current / Last saved / Historical. There is no Critical on the card; Reports and alerts are unchanged. Same place and same height: 120 px at every tested width, as before.
- **E5:**
  - Full tests, end-to-end checks on a copy of your database, and browser checks.
  - Fixes found by them:
    - "saved" weather was labelled "current" when the failure came within the same second as the success;
    - the status text did not fit on one line at some widths;
    - the first 2–3 hours of each 1 November were missing from the weather data;
    - a tab character broke a README path.
  - Docs: README, ASSUMPTIONS C108–C116, LIMITATIONS, DATA_REPORT sections 7–8.

### Tests (all completed)
| Test | Result |
| --- | --- |
| Backend, full suite | **467 passed** |
| Frontend, full suite / build | **157 passed** / OK |
| End-to-end API on a copy of your database (real image model, real-data mode, real Open-Meteo for Amman) | **28/28** |
| Browser (headless Edge, test ports 8891/5891): three statuses, outage → last saved, real weather, widths 390–1920 px, Panel Inspection area display | **14/14** |
| Your database | only read (sqlite backup API): hash unchanged |
| Phase 1 | worktree clean, `phase1-final` → a17bc02, nothing changed |
| Protected files | the 8 tracked model files unchanged; no file in `Data/Dataset`, `Data/Raw images`, `Data/Prepared` modified |

### Not possible with the available data (documented, not faked)
- **Measured affected area.** The 73 photos have no masks and are too few for segmentation. The area is a labelled colour-rule estimate. Bird Droppings is not validated; damage and fault have no area.
- **Energy loss measured on this system.** The loss values come from published studies (TODO(verify)), not from this data.
- **Per-panel actual energy.** The data has one measured total, so only expected energy can be split per panel.

### Files
- **New:**
  - backend: `app/services/photo_assessment.py`, `panel_surface.py`, `panel_condition.py`; `app/weather/` (`status.py`, `history.py`, `service.py`);
  - tests: `tests/test_photo_assessment.py`, `test_panel_condition_energy.py`, `test_weather.py`;
  - `ml/images/evaluate_assessment.py`; `models/image_reference.npz`, `image_assessment.json`, `weather_history_report.json`; `frontend/src/pages/Session14.test.jsx`.
- **Changed:**
  - backend: image model and classifier (features), inspections (service, API), `db/models.py`, data source, replay, energy service and API, dashboard, settings API (location wake), factory, texts;
  - `config/config.yaml`;
  - frontend: Panel Inspection page, Dashboard cards, `index.css`, texts, format;
  - tests updated for the new System Status;
  - `.gitignore` (`Data/Weather/`);
  - docs.
- **Removed:** nothing.

### How to test this session
1. Restart the backend (it adds the `panel_assessments` table to your database; to be extra safe, copy `backend/data/solarguard.db` first) and the frontend. In `backend`, run `.venv\Scripts\python -m app.weather.history` once.
2. **Dashboard:** System Status shows today's weather in Amman with "Current weather · Amman, Jordan · … °C". Disconnect the internet and restart the backend: within a minute it shows "Last saved weather (…) · weather service unreachable".
3. **Panel Inspection:** analyse `Data/Raw images/Dusty/Dusty 1.jpeg`. Below the photo: "Dusty: about 100% of the panel surface", the approximate note, and "Expected energy of this panel reduced by 29.7% …". Dashboard Expected drops, Actual stays the same.
4. Analyse `Clean/Clean 1.jpeg`: Expected returns. `Bird Droppings/Bird Droppings 1.jpeg`: "under 5%" or "about 5%", no energy change.
5. Analyse a screenshot: "No solar panel could be recognised in this photo. …"; nothing changes.
6. **Reports:** System Status still shows Normal / Warning / Critical for the period.


## Phase 2 – Session 15: Damage percentage, approved energy-loss tables and AI model documentation (2026-12-26)

**Your instruction.** The "Final Panel Inspection Enhancement Prompt" (upload card consistent with the result card, damage percentage first and confidence below, exact fixed descriptions, approved energy-loss tables, expected-energy integration, tests), plus "AI Model Documentation".

### Done
- **Layout:** the upload card, loading, failure, uncertain and result cards share one card style and one column width (same left edge and width at 1440, 1024 and 390 px; checked in the browser).
- **Result card:** Damage Percentage (large) → Confidence Score directly below → recommendation (existing). Exact descriptions from `texts.py` `DAMAGE_DESCRIPTIONS` (C118). Clean always 0%. Electrical Fault: N/A and "Electrical fault detected.".
- **Image assessment** (`panel_surface.py`): new crack-pattern area for Physical Damage (C119; composites MAE 5.7 points). Dust and Bird rules unchanged. The image model is unchanged; test-time augmentation was tested and not adopted (C123).
- **Approved tables** (`config.yaml` `energy_loss_tables`, `photo_assessment.interpolate_loss`, C117): linear interpolation, 0–5% → 0, cap at 100%, new = original × (1 − loss).
- **Electrical Fault** (C120): never reduces expected energy from a photo; new `POST /api/inspections/{id}/confirm-fault` and the **Confirm Fault (Panel Stopped)** button set the inspected panel to 0 kWh from the confirmation time; a later valid analysis replaces it.
- **Database:** two nullable columns on `panel_assessments`; an automatic, verified backup is made before any schema change at startup (C121). Analyses stored before keep their stored loss (C122).
- **AI model documentation:** `docs/SolarGuard_AI_Model_Documentation.md` (sections 1–11; unverifiable items marked).

### Tests (actually run)
- Backend: **508 passed**, 0 failed (41 new in `test_damage_energy_tables.py`).
- Frontend: **160 passed**; build OK.
- End to end on a copy of the real database with the real model (scratch server, clock fixed at 26 Dec 2026 10:00 UTC): **24/24** (DATA_REPORT section 7a).
- Browser (headless Edge, scratch build, test ports): **8/8**.

### Note on your database
Your backend runs with `--reload`, so it loaded the new code while I was working and ran the new migration on `backend/data/solarguard.db` (26 Dec 2026, 02:35 UTC). The automatic backup `backend/data/backups/solarguard_before_schema_update_20261226T023554Z.db` was made and verified first; only the two empty columns were added, and no record was changed or deleted.

### Files
- **Changed:**
  - backend: `panel_surface.py`, `photo_assessment.py`, `panel_condition.py`, `inspections.py` (service and API), `db/models.py`, `db/migrations.py`, `energy_data/recompute.py` (backup prefix), `factory.py`, `core/texts.py`;
  - `config/config.yaml`;
  - `ml/images/evaluate_assessment.py`, `models/image_assessment.json`;
  - frontend: Panel Inspection page, `api/inspections.js`, texts, format;
  - tests;
  - docs.
- **New:** `backend/tests/test_damage_energy_tables.py`, `docs/SolarGuard_AI_Model_Documentation.md`.
- **Removed:** nothing (the Session 14 "affected area" box was replaced by the damage block).

### How to test this session
1. Restart the backend and the frontend.
2. **Panel Inspection:** analyse `Data/Raw images/Dusty/Dusty 1.jpeg`. The card shows "99%", "99% of the panel surface is affected by dust.", then the confidence. Dashboard Expected drops, Actual stays the same.
3. `Physical Damage/Physical Damage 12.jpeg`: "53% of the panel surface is physically damaged.".
4. `Electrical Fault/Electrical Fault 6.jpeg`: "N/A", "Electrical fault detected.", no energy change. **Confirm Fault (Panel Stopped)** → **Yes**: the badge appears and Expected drops by one panel's share.
5. `Clean/Clean 1.jpeg`: "0%", "No damage detected."; Expected returns.

## Phase 2 – Session 16: Panel damage, per-panel expected energy and alerts (2026-12-26)

**Your instruction.** "Panel Damage, Energy Calculation, and Alerts Fix": every inspection must affect expected energy per panel (aggregated, replaced on re-inspection, restored by Clean, persistent), Settings Save restores the baseline, recommendations follow the damage percentage (above 5 %), Physical Damage alerts per panel with automatic resolution, and real image tests of the damage percentages.

### Done
- **Panel number** on every inspection (`inspections.panel_number`, Panel Inspection selector, 1..N). Analyses stored before count as panel 1 (C124).
- **Per-panel timeline** (`panel_condition.py`): each panel keeps its latest valid condition; losses add up across panels; re-inspection replaces; Clean restores; confirmed faults per panel (C125). `GET /api/energy/panels` lists all N panels.
- **Settings Save** stores a reset (`condition_resets`): expected energy returns to the original baseline; analyses and alerts stay stored (C126).
- **Recommendations** from the damage percentage, directly below it: "Panel needs cleaning." / "Technician inspection required." above 5 %, none at 5 % or less or for Clean (C127).
- **Physical Damage alerts** name the panel, one active per panel, resolved (kept, not listed) by a later Clean of that panel (`alerts.panel_number`, `alerts.resolved_at`) (C128).
- **Energy Monitoring** shows "Today so far", the same value as the Dashboard (C130).
- **Damage estimates checked on all 73 photos** and corrected where they were visibly wrong: Bird Droppings (frames, rails and glare no longer counted) and Physical Damage (pieces enclosed by cracks count) (C129, DATA_REPORT 7b). Dusty unchanged; its remaining over-estimates are listed in LIMITATIONS.
- **Database:** verified backup `backend/data/backups/solarguard_before_session16_20261226T125748Z.db` made before the code was applied; the automatic schema backup also runs at the next start. Only nullable columns and one new table are added; no row is changed or deleted.
- The work was done in a separate worktree outside the project folder and applied in one step, so a running `--reload` backend could not pick up half-finished code.

### Tests (actually run)
- Backend: **530 passed**, 0 failed (22 new in `test_panel_inspections_session16.py`).
- Frontend: **164 passed** (4 new in `Session16.test.jsx`); production build OK.
- Real photos: all 73 through the real model and the real assessment, each compared visually with the counted area (DATA_REPORT 7b).
- End to end on a copy of the real database (real model, scenarios A–F, Electrical Fault, not-a-panel): **45/45**; after a server restart on the same copy: **3/3**.
- Browser (headless Edge, scratch build, test ports): **12/12**.

### Files
- **Changed:** backend `models.py`, `migrations.py`, `panel_condition.py`, `panel_surface.py`, `inspections.py` (service, API), `settings_service.py`, `energy.py`, `data_source.py`, `texts.py`; `config/config.yaml` (`action_threshold_pct`); `ml/images/evaluate_assessment.py`, `models/image_assessment.json`; frontend Panel Inspection and Energy Monitoring pages, `api/inspections.js`, texts; tests; docs.
- **New:** `backend/tests/test_panel_inspections_session16.py`, `frontend/src/pages/Session16.test.jsx`.
- **Not changed:** the image model and `image_reference.npz`, the approved tables, the fixed descriptions.

### How to test this session
1. Start the backend (it backs up the database, then adds the new columns and table) and the frontend.
2. **Panel Inspection:** choose Panel 3, analyse `Physical Damage/Physical Damage 12.jpeg`: "61%", the description, "Recommendation: Technician inspection required.". Alerts shows "Physical Damage Detected on Panel 3".
3. Choose Panel 8, analyse `Dusty/Dusty 1.jpeg`: Expected on the Dashboard drops again; Energy Monitoring "Today so far" shows the same value.
4. Panel 3 again with `Clean/Clean 1.jpeg`: panel 3 is restored and its alert disappears.
5. **Settings → Save Changes** without changes: Expected returns to the original value.
