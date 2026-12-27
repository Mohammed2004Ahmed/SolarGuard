# SolarGuard – Limitations

This file starts in Session 1. Later sessions extend it with the replay simulation and the source rating (Session 7, below), the prediction error (Session 10), the small photo set and image-model estimate (Session 11) and the approximate tariff, as spec §14 requires.

## Phase 1: Demo Dataset

- With `data_source: demo` (the Phase 1 data; the default until Session 7), every energy value, the System Status, the demo inspections and the demo alerts come from the central **Demo Dataset** (`backend/app/demo/demo_dataset.json`). It is presentation data. It is **not** measured and **not** produced by a model. Every row created from it is stored with `is_demo = true`, and the API responses carry `is_demo: true`.
- Demo energy is hourly and follows one fixed daily shape. Its 31-day profile repeats, so it does not follow the seasons.
- Demo readings have no irradiance or temperature values. Demo data never invents sensor readings.
- The Energy Monitoring banner status (like the Dashboard System Status) is a fixed value in the Demo Dataset until the Decision Engine computes it (Session 9). *Session 9: both are now computed by the shared status functions from the demo readings, cases and inspections (C81).*
- Editing `demo_dataset.json` rebuilds the demo energy readings from the new values. Readings older than `demo.history_days` (31 days) are not recreated.
- A photo taken with a phone camera usually has a name such as `IMG_2041.jpg`, without a class keyword, so in Phase 1 it gives "Analysis failed. Please try again.". The trained model (Session 8) removes this limitation. *Session 11: with the trained model (the new default) the name no longer matters; the content of the photo is classified.*
- In Phase 1 the panel-photo class comes from keywords in the **file name**. This is not artificial intelligence. The confidence shown for a new analysis is a **temporary demonstration value**: a random number from 88.0% to 98.0% (one decimal), drawn once per analysis and stored with it (C59). It is **not** a model output or measurement (spec §1 rule 15). The seeded demo inspections keep their Demo Dataset value (92.0%). The screen keeps its "Confidence Score" label; the real probability comes with the trained model (Session 8). *Session 11: replaced by the trained model; see the section below.*
- Financial loss is never **shown** below 0.01 JOD on Dashboard (Today, Monthly) and Reports (C60). A real loss of 0 (or below 0.01) appears as 0.01 JOD. The stored readings and the calculated values are not changed; the API returns the real value.

## Real energy data (Session 7)

- **A simulation of a live feed, not a sensor in Jordan.** The energy values replay measured 5-minute data of a PV installation in another country (provenance: `docs/DATA_REPORT.md` section 4). Each date uses the source day six months later in the year, so Jordan's seasons get matching production (winter → winter). The weather, cloud and outage history of the source site is replayed as it happened there; it is not the weather in Amman. The screens show the location from Settings and do not name the source.
- **Scaling.** Production is divided by the source's published rating (1,820 kW) and multiplied by the capacity in Settings. Linear scaling keeps the source's own performance: one of its arrays never exceeds 75% of its rating, so the average yield (about 3.55 kWh/kWp per day, about 39 kWh/day for 11 kWp) is lower than a typical new Amman system (4.7–5.2 kWh/kWp per day).
- **Interim expected energy.** Until the prediction model (Session 10), expected energy is an irradiance baseline (DATA_REPORT 4.5): test daily error 7.5%, but it does not follow the seasonal and time-of-day geometry of tilted panels. Some normal days fall in the Low band (56 of 400 replayed days), and on some days (for example Jordan's December, from source June) production is shown as higher than expected. A surplus never creates a negative loss (A4). *Replaced by the trained model in Session 10 (section "Expected-energy prediction model"); the baseline remains as `expected_energy.method: baseline`.*
- **Gaps.** 12.3% of the intervals have no irradiance. Their expected value is empty, and daily totals use only intervals where both expected and actual exist, so on such days the totals cover less than 24 hours (at least 70% of the 06:00–18:00 intervals on every replayed day). Today's Production covers the intervals that have ended so far.
- **Energy alerts, causes and recommendations** for energy drops are created by the Decision Engine from Session 9 (section below).
- **First start in real mode** fills the last 400 days (about 115,000 readings, a few seconds) and adds about 20 MB to the database.
- **Panel analyses** are still the Phase 1 file-name classification with a demonstration confidence until the trained image model (Session 11). *Session 11: now the trained image model (section below).*

## Settings

- Energy is stored per kWp and multiplied by the current capacity when it is read, so changing the panel count rescales the whole history (spec §5.1).
- The location is stored and displayed only. It does not change any data (D9).

## Tariffs

- The JOD/kWh rates in `config/config.yaml` (Subsidized 0.072, Non-Subsidized 0.164) are placeholders marked `TODO(verify)`. They must be checked against the EMRC tariff table or a real bill before the demonstration (D3, U7).

## Panel Condition Distribution

- Until the image model is trained (Session 8), the doughnut counts the photos in the class folders (`Data/Raw images`): 25, 10, 10, 13, 15 = 73. These are real counts, not demo data. Run `ml/images/dataset_stats.py` again after adding or removing photos. *Session 11: unchanged after training: the doughnut still shows the training photos per class (C102), not the analyses.*

## Reports (Phase 1, replaced in Session 8)

- Only the default Last 30 Days report exists. Period selection, Custom Period, Generate Report and the PDF arrive in Session 11.
- Total Detected Cases, Average Performance Drop and System Status come from fields of the Demo Dataset until the Decision Engine (Session 9). If you edit the energy profile of `demo_dataset.json`, update `anomaly_cases` and `report_status_last_30_days` to match; the tests check that they agree.
- The report's System Status does not react to analyses you make yourself (for example a Physical Damage result) until Session 9. The inspection counts and the Most Frequent Diagnosis do include them.
- The report is generated each time the page opens and is not stored.

## Reports and PDF (Session 8)

- The Phase 1 notes above are replaced: all periods (Last 30/60/90 Days, Custom Period), Generate Report and the PDF work, and the System Status reacts to your own analyses in the period.
- A one-day report is not possible: the spec rule "From Date must be earlier than To Date" rejects From = To (C74).
- 60- and 90-day reports in **demo** mode contain only the 31 days of demo history (U4); in real mode the 400-day replay covers them.
- A report's System Status also counts the photos analysed in the period. In real mode these are your own test analyses, so a period with Physical Damage or Electrical Fault analyses is Critical even when energy is above expectations (C72).
- The PDF is rendered from the stored snapshot only. A snapshot expires after 24 hours; after that, generate the report again.

## Decision Engine (Session 9)

- **Causes are never proven by the data.** The system confirms only observations: the measured drop, a production stop while sunlight was measured, and what an inspection photo was classified as. Every cause of a drop is at most *possible*, including the condition seen in a photo. Energy data alone never confirms a physical or electrical fault.
- **Shading cannot be measured** (no sensor on the panels). It is listed as possible whenever production was reduced without stopping, and it is never confirmed or ruled out.
- **Temperature** is the air temperature of the weather station, not the panel temperature, and the temporary estimate ignores it. High temperature (daytime average of 35 °C or more) is therefore only a possible cause.
- **The Clean rule depends on the classification.** "Dust or dirt ruled out" relies on the latest inspection within 7 days before the day ended. Until the trained image model (Session 11) the class comes from the file name, so a wrongly named photo leads to a wrong conclusion. One photo stands for the whole system. *Session 11: the class now comes from the trained model, which can also be wrong: a "Clean" result is wrong in about 1 of 6 cases, mostly an electrical fault or bird droppings it did not see (section below).*
- **The temporary estimate is named only with evidence.** (A) the drop is within its known daily error (7.5%) plus 5%; (B) days of the same month are typically below the estimate, measured on at least 15 distinct source days, and the drop is within that bias plus 5%; (C) most of the day's expected energy came from the backup sensor *and* the documented seasonal deviation of that sensor (DATA_REPORT section 4: ratio 0.91–1.24) allows the drop. With the documented range, (C) allows at most a 5.4% apparent drop (10.4% with the margin), so it rarely applies. The monthly bias is measured on the replayed data itself. On your data, 11 of the 19 March 2026 cases met (B) with the baseline; a drop that is far larger than the bias never mentions the estimate. *Session 10:* with the trained model (A) uses its daily error (11.05%) and (C) is inactive (the model has no per-sensor calibration factors, so no documented limitation applies); (B) works unchanged.
- **An alert describes its own day.** It is written once, when the day closes, from the data and the inspections up to the end of that day. A later inspection does not change an older alert; Reports use the inspections of the selected period.
- **Alerts only for the last 7 days.** Older cases appear in Reports only (spec §5.6). After the upgrade, the first start created the alerts of the case days in the last 7 days once; on your database there were none (no drop between Dec 3 and Dec 9, 2026).
- **Longer alert texts.** The Dashboard's Latest Alert shows the first two lines of the description (the full text is on the Alerts page and in the tooltip). The Reports recommendation may contain several actions when the period has several kinds of case.
- **Seasonal false drops (section below).** With the baseline, March–April alerts could come from the estimator's seasonal bias rather than a real problem. *Session 10:* the model removes most of them (section below).

## Expected energy before the prediction model (found in the Session 8 review, for Session 10)

- The interim irradiance baseline (C65) has a seasonal bias. Over the replayed year, actual ÷ expected by Jordan month: Jan 1.05, Feb 1.00, Mar 0.87, Apr 0.83, May 0.94, Jun 1.01, Jul 0.91, Aug 0.98, Sep 1.06, Oct 0.95, Nov 1.04, Dec 1.10. So in December actual production is usually above expected (no loss, Normal), and in March–April it is usually 13–17% below, which creates Low/Medium/High drop bands without a real fault (for example 30 case days in March–April 2026). The calculations are correct for the estimator used; the estimator itself is replaced by the trained prediction model in Session 10 (season and temperature features), which is not started here. *Resolved in Session 10 for most months (next section); stays true for `expected_energy.method: baseline`.*

## Expected-energy prediction model (Session 10)

- **One year of data.** The model is trained on a single source year. Each month is therefore learned from one occurrence only; an unusual month cannot be compared with another year of the same month.
- **Jordan June and July miss the ±5% target.** Month by month (DATA_REPORT 5.5), June is predicted 11.0% too low and July 8.3% too high; the other ten months are within ±5% (December +0.3%, January +2.7%, February −1.5%). In June expected energy is too low, so a real drop in June of up to about 11% may stay hidden; in July a normal day may show a small drop.
- **On the test days the model under-predicts.** For the last 48 source days (Jordan May 10 – June 30) the daily bias is −10.8% and the daily error 11.05%, higher than the baseline's 7.5% on the same days (the baseline had large errors in other months instead). This error sets the lowest drop band to **11.05%** (previously 10%): smaller drops are Normal.
- **The stored history is partly in-sample.** The model was fitted on the source days that are replayed as most of the stored history (all days except Jordan May 10 – June 30, 2026). On those days the stored expected value tends to agree with the actual value, so drops look smaller than they would on new data (example: Aug 15, 2026 shows 5.1%, out of sample it is 15.5%). The number of stored cases (65 → 7) is therefore not a measure of accuracy; the measures are in DATA_REPORT 5.4 and 5.5.
- **Session 10b did not replace the model.** Models without date features, built for Jordan's winter, were better when a whole winter or the last weeks of the year were unseen (E2 4.3% vs 7.1%, E3 9.1% vs 11.05%), but not in the main test fixed beforehand (E1 winter months 4.0% vs 3.3%), so the Session 10 model stays (DATA_REPORT 5.8). It still learns each period's level from the date.
- **Cold weather can only be judged in weak light.** Below 10 °C the data has almost only morning intervals (19 intervals in the year are below 10 °C with 500 W/m² or more; below 0 °C only 3 daylight intervals). In the coldest winter intervals (below 5 °C) the Session 10 model expects about 22% too much, but these intervals carry little energy. A cold, clear Jordanian winter day is outside the data.
- **No measured panel temperature; no visible temperature loss.** The data has only air temperature; panel temperature is estimated. A physics fit finds no temperature loss in this data (coefficient at 0 %/°C, physically about −0.4 %/°C), so no model here can be shown to handle the panel temperature correctly.
- **Jordan's midday winter sun is not in the data.** Amman's noon sun in winter is 34.6–49.8° high; the measurement site's is never below 41.3°. About 28% of Amman's winter daylight intervals (35% of the clear-sky energy) have a sun position the model has not seen (DATA_REPORT 5.8). Jordanian winter temperatures and clouds cannot be compared at all.
- **The sensor identity is not used** as a feature: it did not improve the prediction (DATA_REPORT 5.3). The rule (C) of the Decision Engine (backup sensor) is inactive with the model.
- **Air temperature, not panel temperature,** and no shading, soiling or inverter information: the model only knows sunlight, air temperature and time.
- **Changing the model needs a recalculation.** After retraining or switching `expected_energy.method`, the backend adds no new readings until `python -m app.energy_data.recompute --apply` has recalculated the stored values (README section 9). The model file must match `scikit-learn` 1.9.1 (pinned in `requirements.txt`).

## Image classification model (Session 11)

- **About 3 in 4 photos are classified correctly** (cross-validated 75.4% ± 9.6% on unseen photos; DATA_REPORT section 6). The result is a suggestion for a person to check, not a diagnosis.
- **Small, one-source photo set.** 73 photos (10–25 per class), all from one collection. On photos from other cameras, panel types, distances or lighting the accuracy may be lower, and this cannot be measured with the current photos.
- **Weak classes.** Bird Droppings is right in about half the cases (F1 49%). Electrical Fault is found in about half the cases (recall 51%); when it is missed it is often called **Clean** (about 1 in 5 Electrical Fault photos) or Bird Droppings. A missed fault gives no alert. Clean photos are almost always recognised (99%).
- **Confidence is the model's probability, not a guarantee.** Correct answers average 88%, wrong ones 68%, but a wrong answer can have a high confidence. Photos that were used for training show about 99–100%, because the model has seen them.
- **No "not a panel" answer.** Every photo gets one of the five classes, including a photo without a solar panel (C101).
- **One photo stands for the whole system** (as before): one Clean photo does not show that every panel is clean.
- **Earlier analyses are not re-classified.** The analyses stored before Session 11 keep their file-name class and demonstration confidence.
- **TensorFlow.** The backend needs TensorFlow 2.22.0 (about 1.5 GB in the virtual environment) and starts about 10 s slower. TensorFlow warns that its TFLite interpreter will move to the separate LiteRT package; a future TensorFlow upgrade must switch to it (C99).
- **Retraining** must be repeated after adding or removing photos (also run `ml/images/dataset_stats.py`). The training command has been run on Windows only, not in Google Colab.

## Summary of the limitations spec §14 asks for (Session 13)

- **The simulation.** The energy feed is a replay of one measured year of another site's data on today's dates, shifted by six months for Jordan's seasons (section "Real energy data" above; DATA_REPORT section 4). It is not a sensor in Jordan.
- **The small photo set.** 73 photos from one collection; the image model's accuracy (75.4% ± 9.6% cross-validated) is an estimate with a wide uncertainty (section "Image classification model" below; DATA_REPORT section 6).
- **The approximate tariff.** The two JOD/kWh rates are placeholders marked `TODO(verify)` and must be checked before the demonstration (section "Tariffs").
- **The rated capacity.** The spec's fallback (the 99th percentile of production, about 1,106 kW) is **not** used: production is scaled by the source's published rating of 1,820 kW (your decision, ASSUMPTIONS C63). The rating is a published figure, not a measurement; if it were wrong, every scaled production value would be off by the same factor.
- **The prediction error.** Expected energy has a daily error of about 4% month by month, but 11% on the last 48 test days, and June and July miss the ±5% target (section "Expected-energy prediction model" below; DATA_REPORT section 5).

## Account Settings (Phase 1)

- Name, email, phone, photo and password cannot be changed yet (Session 12). The fields are shown read-only. *Session 12: name, phone, photo and password can be changed; the email stays read-only (section below).*

## Account Settings and automatic refresh (Session 12)

- **One demo account.** There is no registration and no password reset (Forgot Password stays "under development"). If you forget a changed password, the only way back is a fresh database (README section 5), which deletes everything saved.
- **Changing the password does not sign out other tabs or browsers.** Their sessions stay valid until they expire (8 hours) or are logged out; only new logins need the new password.
- **Passwords longer than 72 bytes** (for example 72 Latin letters, or fewer with accented letters) are refused with "Failed to change password. Please try again.", because bcrypt uses only the first 72 bytes (C105). The spec has no own message for this case.
- **The name rule has one message.** An empty name, a one-letter name and a name over 60 characters all show "Name is required." (the only message the spec gives); the field accepts at most 60 characters.
- **Refresh delay.** Changes made elsewhere appear within `poll_seconds` (30 s) on a visible tab. A hidden tab is not refreshed until it is shown again. If the backend cannot be reached, the screen keeps its last values silently until the next successful check (the page's own load error messages are unchanged).
- **Only Dashboard, the bell and Alerts refresh automatically** (spec §10). Energy Monitoring, Reports and Settings show the data from when they were opened; open them again to see newer values.

## Presentation (Phase 1)

- System Status on Dashboard and Reports comes from the Demo Dataset until the Decision Engine (Session 9). After analysing a High-priority photo (Physical Damage, Electrical Fault), the Latest Alert can show High Priority while System Status still says Normal. Say so during the presentation, or use the Dusty photo as in the scenario.
- Analyses and deletions made while rehearsing are stored in the database. To present from the original demo state, stop the backend, rename or delete `backend/data`, and start again (this deletes everything saved).
- The backup video `presentation_backup/SolarGuard_Phase1_presentation.webm` is a silent screen recording of the scenario made in a headless browser (no narration, no mouse pointer). It is not in Git.

## Photo assessment and its energy effect (Session 14)

- **Only the project's 73 photos were used** (no outside images). They are too few, and have no drawn masks, for a trained segmentation model. The affected area therefore comes from colour rules and is an **approximate estimate**, labelled as such:
  - Dusty: about ±12 points on average on composites made from the project's own photos; small areas are over-estimated.
  - Bird Droppings: not validated at all.
  - Physical Damage and Electrical Fault: no area.
- **Thresholds are tuned on small sets.** The not-a-panel limits, the 60% confidence limit and the 30% deadband were chosen and checked on the same small sets (73 photos, 34 non-panel images), so they are not independently validated. A photo with a large share of a panel-like surface (glass façade, dark roof) may still pass. An odd photo of a real panel (very close, unusual angle or light) may be refused or marked uncertain.
- **Electrical faults.** A normal photo cannot show invisible electrical faults (bypass diodes, connections, inverter): the result says so. The image model can only recognise visible signs it learned from 15 photos.
- **The energy effect is a documented assumption, not a measurement on this system.**
  - Dusty: 0.30 × area. Bird Droppings: 26%.
  - Both are taken from published studies, not from this data, and are marked TODO(verify).
  - Damage and fault photos do not reduce the expected energy: their real effect shows in the measured production.
- **There is no per-panel data.** The dataset has one measured total and the photos have no panel number, so the inspected panel is "one of the N panels". Actual energy can only be shown for the whole system.
- **Changes in history.** Changing the panel count in Settings changes the share one inspected panel has in the total (1/N), also for earlier days that are shown again. Days already closed keep the values they were closed with.

## Damage percentage and approved tables (Session 15)

- **The crack estimate is approximate.** It was checked on 150 composites built from only two Physical Damage photos (cracked regions pasted on Clean photos): mean absolute error 5.7 points, 85% within 10 points. Real photos can be harder: Physical Damage 7 and 10 look clearly damaged but read only 9% and 28%. Damage that is not a line pattern (a dent, a scratch, broken glass without lines) can be missed; regular reflections can be counted.
- **Small dust areas are over-estimated** (25% read as about 37% on composites, C110). Through the table this can overstate the loss of a lightly dusty panel by a few points (37% → 13.5% instead of 25% → 7.5%).
- **Bird Droppings area is still not validated** (no ground truth); its table loss inherits that uncertainty.
- **The tables are approved values, not measured on this system.** They are applied as given.
- **Confirmation of an electrical fault is the user's statement.** The application cannot check that the panel really stopped; it records who confirmed and when.
- **Fixed descriptions vs. existing notes.** The descriptions are exactly the approved sentences. The card still shows the existing recommendation and, for Electrical Fault, the note that a photo cannot show invisible faults; these belong to earlier features and were not removed.

## Panels, damage estimates and alerts (Session 16)

- **The panel number is the user's choice.** The photo cannot show which panel it is; a wrong selection puts the condition on the wrong panel. The default is Panel 1.
- **All panels are treated as equal.** Settings has one rating (550 W) for every panel and there is no per-panel measurement, so each panel's original contribution is total / N and Actual Energy is only known for the whole system.
- **Dusty still over-estimates some photos.** Clean glass that reflects a grey sky and aluminium frames or rails look like dust to the colour rule: Dusty 10 reads 54 % where the dust visibly covers about 5–10 %, Dusty 5 reads 72 % (visibly about 25–40 %), Dusty 7 reads 29 % (visibly about 10–25 %). A shape rule for frames was tried and not adopted (it removed real dust on Dusty 3).
- **Bird Droppings now tends to under-estimate** small or greyish droppings and thin streaks (all 10 photos are within about 3 points of a visual reading; 8 of 10 read 5 % or less and so give no recommendation and no energy loss).
- **Physical Damage under-estimates glass broken into large pieces** with thick cracks or strong reflections: Physical Damage 7 reads 15 % (visibly about 60–80 %), 10 reads 49 % (about 85–100 %), 11 reads 50 % (about 65–85 %), 13 reads 68 % (about 85–100 %). The worst Clean photo reads 23.6 % cracks (median 0 %), which matters only if a clean panel is classified as Physical Damage.
- **The visual readings above are estimates by eye**, not measurements; no hand-drawn masks exist. The checks were made on the 73 training photos (the model is about 99 % confident on them); on new photos the classification itself is right in about 3 of 4 cases.
- **Settings Save always restores the baseline**, also when only the location or tariff changed, because it is one Save button.
- **Only Clean resolves a Physical Damage alert.** A later Dusty result or a Settings Save leaves it active (the user can still delete it).

## Weather (Session 14)

- **Display only.** Current weather is used for the Dashboard System Status only and never changes energy values. The replayed energy history is from another place and year, so today's Amman weather does not describe it.
- **Model data, not a station.**
  - Current values come from Open-Meteo's model analysis (updated every 15 minutes), not from a sensor at the panels.
  - The historical dataset is the ERA5 reanalysis for one grid cell near Amman (about 25 km resolution), not measurements.
  - Rain is decided on the hour's model precipitation, so a short shower can be missed and a light model drizzle may read as Rainy.
- **Fallback.** The historical fallback covers November–February only. In other months, without a saved result, the card shows "Weather information unavailable".
- **Internet.** The weather needs internet access from the backend. Without it the card shows the last saved result, labelled with its time.
- **Dashboard energy status.** The energy status (Normal/Warning/Critical) is no longer on the Dashboard. It remains in Reports and in the alerts. The backend function that computed it for the Dashboard is kept, but is no longer used there.

## Dependencies

- `npm audit` reports advisories for `react-router` / `react-router-dom` 6.30.6 (1 high, 1 moderate): open redirects with crafted link paths, an SSR hydration issue and a ReDoS in route matching. The app links only to fixed internal routes and renders in the browser only (no SSR), so the practical risk for this local application is low. The fix is a major upgrade to React Router 7 (a breaking change); it was not done in Session 6 to keep the approved screens unchanged. Decide before deployment whether to upgrade.
