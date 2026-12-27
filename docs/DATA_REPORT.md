# SolarGuard – Data Report

## 1. Energy dataset: inspection results (Phase 0, finished)

These results were recorded during Phase 0 and are copied from spec §5.2.1. In Session 7 the dataset was inspected again at your request (Phase 2 instructions); the new findings, which correct two rows of this table (rated capacity, valid days), are in section 4.

| Item | Result |
| --- | --- |
| File | `Data/Dataset/Yulara_2025.csv` |
| Size and duration | 105,466 rows, every 5 minutes, from 2025-01-01 to 2026-01-01 (366 days), no duplicate timestamps |
| Production column | `3050_Total_Site_PV_Generation_Active_Power` (kilowatt; negative values at night are treated as zero) |
| Irradiance column | `3052_Environment_DG_Weather_Station_Global_Horizontal_Radiation`; fallback `3052_Environment_DG_Weather_Station_Pyranometer_1` |
| Temperature column | `3052_Environment_DG_Weather_Station_Weather_Temperature_Celsius` |
| Error code | 99999.9 in about 16% of irradiance values; any value below −20 or above 1300 is treated as missing |
| Gaps | about 12.3% of rows have no irradiance after filling from the fallback gauge |
| Valid day | evaluated if irradiance and production are available for at least 70% of the 06:00–18:00 intervals (about 320 of 366 days) |
| Rated capacity | not in the file; use `SOURCE.txt` if it exists, otherwise the 99th percentile of the cleaned production (about 1,106 kW) |
| Expected quality (first trial) | R² about 0.83, daily error about 15% |

## 2. Image dataset

The spec gives 73 photos: Clean 25, Dusty 10, Bird Droppings 10, Physical Damage 13, Electrical Fault 15. In Session 1 the test `test_every_real_photo_name_maps_to_its_folder` checked the file names in `Data/Raw images/` (73 files) and found that each one is classified by the file-name rule into the class of its folder.

Session 11 trains the image model on these photos (section 6). One pair of near-identical photos was found (Clean 6 and Clean 21); no exact duplicates.

## 3. Demo Dataset (Phase 1 only)

The Demo Dataset (`backend/app/demo/demo_dataset.json`) is presentation data, not measured data. See `docs/ASSUMPTIONS.md` C3–C7 and `docs/LIMITATIONS.md`.

## 4. Energy data preparation (Session 7, 2026-12-09)

Internal technical record. The screens never show where the measurements come from (your instruction); this section keeps the provenance accurate.

### 4.1 Provenance and units

- **Source:** `Data/Dataset/Yulara_2025.csv`, SHA-256 `2f8dd2be35d1152297238071ec2d9eb1f84c2b01c2c817f156cfb128d9cbda55` (unchanged by every step below; checked before and after each run). It is 5-minute monitoring data of a multi-site PV installation at Yulara, Northern Territory, Australia (DKA Solar Centre data), in site local time without an offset. The measurements were **not** collected in Jordan.
- **Columns used:** `3050_Total_Site_PV_Generation_Active_Power` (site AC power), `3052_..._Global_Horizontal_Radiation` (GHI), `3052_..._Pyranometer_1` (fallback irradiance), `3052_..._Weather_Temperature_Celsius`. The other 32 columns (sub-meters, wind, rain, pressure) are not used.
- **Units verified from the data:** for every meter the cumulative energy counter rises by exactly power × 5/60 per interval (median ratio 1.000), so power is **kW** and the counters are **kWh**. Irradiance is W/m², temperature °C.
- **What the production column measures:** the site total equals the sum of the seven PV meters in the file (median ratio 0.9996): Connellan Airport, Desert Gardens, Laundry, Service Station and the three Sails in the Desert roof arrays.

### 4.2 Rated capacity (corrects spec §5.2.1)

The spec's value "about 1,106 kW" is the **99th percentile of production**, a statistical fallback, not a rating. The published rating of the installation is **1,820 kW, total of all sites** (DKA Solar Centre listing). It matches the meters site by site:

| Site | Published rating | Highest value in the file | Ratio |
| --- | --- | --- | --- |
| Sails in the Desert (3 roof arrays) | 22.6 / 38.3 / 45.8 kW | 23.4 / 39.7 / 46.8 kW | ≈ 1.02 |
| Laundry | 327.6 kW | 293.7 kW | 0.90 |
| Service Station | 226.8 kW | 193.7 kW | 0.85 |
| Desert Gardens | 1,058.4 kW | 796.5 kW | 0.75 |
| Total | 1,820 kW | 1,374.7 kW | 0.76 |

**Decision (you, 2026-12-09):** normalise with the 1,820 kW nameplate rating (`energy_data.source_rated_capacity_kw` in `config/config.yaml`). Your 11 kWp system (20 × 550 W) is also a nameplate rating, so the scaling is like for like:

`kWh per kWp per interval = power_kW ÷ 1,820 × 5/60`; on screen `kWh = kWh per kWp × capacity in Settings`.

Example for 11 kWp: a reading of 800 kW becomes 800 × 11 / 1,820 = 4.84 kW, which is 0.403 kWh in that 5-minute interval. No reading exceeds the rating (the maximum is 75.5% of it). Linear scaling keeps the shape of every day; it carries over the source's own performance, including the Desert Gardens array, which never exceeds 75% of its rating. The yield is therefore lower than a typical new Amman system: about 3.55 kWh/kWp per day on average (Amman typically 4.7–5.2). Drop percentages and anomaly bands do **not** depend on the rating, because expected and actual energy are scaled by the same number.

### 4.3 Findings and cleaning rules

The command `python -m app.energy_data.prepare` (in `backend`) applies these rules. The thresholds are in the `energy_data` section of `config/config.yaml`; the exact counts are in `models/energy_data_report.json`.

| Finding | Count | Rule |
| --- | --- | --- |
| Rows, range | 105,466 rows, 2025-01-01 00:00 to 2026-01-01 23:55 (366 days) | – |
| Duplicate timestamps / duplicate rows | 0 / 0 | – |
| Rows a few seconds off the 5-minute grid | 74 (mostly empty rows at 00:00:01; a short jitter on 18 Feb) | Moved to the nearest slot; the on-grid row wins, and only its empty values are filled from the other row. Nothing is averaged. |
| Grid slots without any row | 15 | Kept empty, flagged `no_row`. |
| Production empty | 49 | Kept empty, flagged `power_missing`. |
| Small negative production at night (about −0.36 kW) | 52,560 | Set to 0 (spec §5.2.2). |
| **Frozen meter values** | 2 episodes, 477 intervals: 29 Sep 13:50 – 30 Sep 10:15 (stuck at 892.84 kW, through the night); 7 Nov 10:50 – 8 Nov 06:00 (843.23 kW, then 798.05–798.07 kW) | An (almost) unchanged non-zero value (every step within 0.05 kW) for at least 1 hour, or production between 21:00 and 04:00, is a logger fault: set empty, flagged `power_frozen`. The rest of the morning of 8 Nov (about 800 kW at dawn) is also implausible; that day is invalid (irradiance missing) and never used. |
| GHI error code 99999.9 (stored as 99999.898) or outside −20…1300 W/m² | 30,760 | Empty; the pyranometer value is used when valid (17,812 intervals, flagged `irradiance_pyranometer`). |
| Irradiance missing after the fallback | 12,948 (12.3%) | Kept empty, flagged `irradiance_missing`; the expected value of such an interval is empty too. |
| Temperature error or outside −30…70 °C | 12,932 | Empty. |
| Pyranometer vs GHI | Ratio GHI/pyranometer varies with the season from 0.91 to 1.24 (the gauge is probably tilted); Aug–Sep have almost only the pyranometer | No conversion factor is applied. The expected-energy estimate uses its own factor per gauge (4.5). |

**Valid days** (spec §5.2.1): production and irradiance both present for at least 70% of the 06:00–18:00 intervals. **318 of 366 days are valid.** Invalid: 44 days because irradiance is missing (including the outage days 5 May, 21 Jun and 22 Jun, which also have no production), and 4 days with frozen values (29–30 Sep, 7–8 Nov). Valid days per month: Jan 23, Feb 20, Mar 21, Apr 28, May 29, Jun 28, Jul 31, Aug 31, Sep 28, Oct 24, Nov 27, Dec 28.

**Genuine production drops are kept.** 4–6 October produced only 15–37% of the expected energy under good irradiance; they are valid days and remain in the data, because the anomaly logic must detect them.

### 4.4 The prepared file

`Data/Prepared/yulara_2025_prepared.csv` (not in Git; rebuilt by the command): one row per 5-minute interval (105,408 rows) with `ts_local, local_date, power_kw, actual_kwh_per_kwp, irradiance_wm2, irradiance_source, temperature_c, day_valid, quality`. An empty cell means "not measured or invalid" and is never replaced by an estimate.

### 4.5 Interim expected energy (Sessions 7–9; since Session 10 only the fallback `expected_energy.method: baseline`)

Expected energy needs a reference that is not the measured production itself. Until the trained model of Session 10, the backend uses an **irradiance baseline**: `expected kWh/kWp = irradiance ÷ 1000 × factor × 5/60` (0 below 10 W/m²; empty when irradiance is missing). The factor is calibrated on the chronologically first 70% of the valid days (the 15% validation and 15% test days are not used), with outage intervals excluded (irradiance ≥ 200 W/m² with production below 2% of the rating). One factor per gauge: GHI 0.527, pyranometer 0.507. Written to `models/energy_baseline.json`.

| Days (chronological) | R² (5-minute intervals) | Daily error (mean / median) | Note |
| --- | --- | --- | --- |
| Train, 223 days (1 Jan – 12 Sep) | 0.61 | 8.7% / 6.3% | |
| Validation, 47 days (13 Sep – 9 Nov) | 0.35 | 41.3% / 15.5% | Dominated by the real drops of 4–6 Oct; expected also runs about 14% high in this period |
| Test, 48 days (10 Nov – 30 Dec) | 0.83 | 7.5% / 5.0% | Close to the spec's first trial (R² about 0.83) |

The test daily error (7.5%) feeds `effective_low = max(10, 7.5) = 10%` (spec §5.4). The baseline cannot follow the seasonal and time-of-day geometry of tilted panels, so some normal days fall in the Low band and some days show more production than expected; see `docs/LIMITATIONS.md`.

### 4.6 Seasonal alignment for Jordan (replay)

The source is in the southern hemisphere. **Decision (you, 2026-12-09):** each calendar date uses the source day six months later in the year: December → June, January → July, February → August, and so on (`replay.season_shift_months: 6`). Jordan's winter therefore shows winter production (short days, low sun), and Jordan's summer shows summer production. A day missing in the shorter source month becomes that month's last day (31 Aug → 28 Feb). If the mapped day is not valid, the nearest valid day around it is used. The source day is stored on every reading (`energy_readings.source_day`) for traceability and is never shown on screen. Day lengths are similar: Amman 9.9–14.3 h, source 10.6–13.6 h.

Resulting average daily production for 11 kWp, by Jordan month: Dec 31.7, Jan 32.8, Feb 32.7, Mar 34.8, Apr 35.6, May 42.2, Jun 49.3, Jul 41.6, Aug 39.1, Sep 34.2, Oct 34.8, Nov 31.4 kWh/day.

## 5. Expected-energy prediction model (Session 10, 2026-12-10)

Command: `backend\.venv\Scripts\python ml\energy\train_energy_model.py` (from the project root; about 2 minutes). It reads the prepared file (never the original), and writes `models/energy_model.joblib` (1.34 MB) and `models/energy_metrics.json` (every number below). `random_state` 0: a rerun gives the same model.

### 5.1 Inputs, target and data
- **Features (spec §5.3):** irradiance (W/m²), air temperature (°C), sin/cos of the hour (centre of the 5-minute interval) and sin/cos of the day of the year (of the source day). Production is never an input. Target: actual kWh/kWp of the interval.
- **Prediction rules:** irradiance missing → no expected value; irradiance below 10 W/m² → 0; never negative.
- **Fitting rows:** daylight intervals of valid days, without outage intervals and without the three documented fault days 4–6 Oct (section 4.3). Fault days are also left out of every error measure and reported separately (5.5).
- **Split:** chronological by whole valid days, 70 / 15 / 15: train 223 days (1 Jan – 12 Sep), validation 47 (13 Sep – 9 Nov), test 48 (10 Nov – 30 Dec). The candidate and the sensor decision are chosen without the test days. The final model is fitted on train + validation and evaluated on the test days.

### 5.2 Candidates (validation, model fitted on the training days)

| Candidate | RMSE (kWh/kWp per interval) | R² | Daily error | Daily bias |
| --- | --- | --- | --- | --- |
| Linear regression | 0.00720 | 0.741 | 11.2% | +2.6% |
| **Random forest (selected)** | **0.00479** | **0.886** | 8.0% | −7.7% |
| Gradient boosting | 0.00517 | 0.867 | 9.2% | −7.0% |
| Random forest on the performance ratio | 0.00495 | 0.878 | 7.4% | −7.6% |
| Gradient boosting on the performance ratio | 0.00517 | 0.867 | 8.3% | −7.4% |

Selection rule: the lowest validation RMSE. The two performance-ratio candidates (which predict production ÷ sunlight) were added after the first full run, whose test result showed under-prediction on the sunniest days. They did not win on validation, so the selection is unchanged. This is recorded in the metrics file (`candidates_note`).

### 5.3 Sensor identity as a feature (your safeguard)
Which gauge measured the irradiance (GHI or the backup pyranometer) is known for **every** interval with irradiance (0 missing). With it, validation RMSE was slightly worse (0.00480 vs 0.00479) and the month-by-month error practically equal (4.121% vs 4.123%), measured without the test days. Rule: kept only if available everywhere **and** better on both. **Not used.**

### 5.4 Test result (48 days, 10 Nov – 30 Dec, used once for the final model)

| Estimator on the same test days | RMSE | R² | Daily error (mean / median) | Daily bias |
| --- | --- | --- | --- | --- |
| **Model** (fitted on train + validation) | **0.00600** | **0.870** | 11.0% / 12.7% | −10.8% |
| Model fitted on train only | 0.00660 | 0.845 | 13.5% / 14.7% | −13.8% |
| Interim baseline (section 4.5) | 0.00688 | 0.829 | 7.5% / 5.0% | +0.7% |

The model follows the 5-minute shape better (RMSE, R²), but on these test days (Jordan May–June, the sunniest part of the source year) it predicts about 11% too little per day, so its daily error is higher than the baseline's. This daily error, 11.05%, is the model's `daily_mape`: the lowest drop band now starts at `effective_low = max(10, 11.05) = 11.05%` (spec §5.4, previously 10%).

### 5.5 Month-by-month evaluation and the ±5% target
Each source month is predicted by a model fitted on the other eleven months (leave one month out), with the baseline recalibrated the same way. Daily bias (expected ÷ actual − 1) and daily error by **Jordan** month:

| Jordan month (source) | Days | Model bias | Baseline bias | Model error | Baseline error |
| --- | --- | --- | --- | --- | --- |
| **Jan** (Jul) | 31 | **+2.7%** | −6.3% | 3.4% | 7.2% |
| **Feb** (Aug) | 31 | **−1.5%** | +0.6% | 2.3% | 7.4% |
| Mar (Sep) | 28 | +0.7% | +14.5% | 3.0% | 14.9% |
| Apr (Oct) | 21 | −3.3% | −2.1% | 5.0% | 11.6% |
| May (Nov) | 27 | +1.7% | +5.0% | 3.2% | 11.4% |
| Jun (Dec) | 28 | −11.0% | −2.6% | 11.0% | 6.3% |
| Jul (Jan) | 23 | +8.3% | +8.5% | 8.8% | 9.6% |
| Aug (Feb) | 20 | +1.6% | +1.7% | 4.4% | 7.9% |
| Sep (Mar) | 21 | −0.7% | −9.8% | 4.6% | 12.8% |
| Oct (Apr) | 28 | −4.0% | +4.0% | 4.5% | 9.2% |
| Nov (May) | 29 | −1.3% | −5.6% | 4.5% | 9.2% |
| **Dec** (Jun) | 28 | **+0.3%** | −11.8% | 2.7% | 11.7% |

**Target ±5% for December, January and February: met** (+0.3%, +2.7%, −1.5%). The baseline missed it in December (−11.8%) and January (−6.3%). Ten of twelve months are within ±5%; **June (−11.0%) and July (+8.3%) are not**, and in June the baseline is better. These are honest results of one year of data: each month is predicted from only the other eleven, so a month with weather unlike the rest (the sunniest weeks of the source year) is predicted worst.

### 5.6 Fault days
The documented faults are still clear drops with the model: 4 Oct −64.1%, 5 Oct −85.1%, 6 Oct −84.6% (High band). In the replay these are 4–9 April 2026 (7–9 April use 6 Oct again, because source days 7–13 Oct are not valid and the nearest valid day is used, section 4.6), all still High.

### 5.7 Recalculation of the stored history (your database, 2026-12-10)
`python -m app.energy_data.recompute` (dry run first, then `--apply`) recalculated with the model the expected value of the 115,670 real readings (of which 107,183 have irradiance) and rebuilt the 401 real daily results and the 65 real anomaly cases. Before anything changed, it made a backup (`backend/data/backups/solarguard_before_recompute_20261210T121840Z.db`), checked its integrity and that it is identical to the database, and restored it into a temporary file as a test. Measured values, demo rows, inspections, alerts, users, settings and report snapshots were fingerprinted before and after: unchanged.

| | Cases | High | Medium | Low |
| --- | --- | --- | --- | --- |
| Before (baseline) | 65 | 6 | 3 | 56 |
| After (model) | 7 | 6 (4–9 Apr) | 0 | 1 (18 Mar, 13.1%) |

**Caution when reading this comparison.** The deployed model was fitted on source days 1 Jan – 9 Nov. Of the stored history (4 Nov 2025 – 9 Dec 2026) only Jordan 10 May – 30 Jun 2026 (the source test days) is out of sample; on every other day the stored expected value is partly *fitted*, so it tends to agree with the actual production and drops look smaller than they would on new data. An example: 15 Aug 2026 (source 15 Feb) shows a 5.1% drop in the database, but a model that never saw February puts it at 15.5% (it would be a Low case). Two removed Medium cases were baseline errors also when checked this way: 28 Apr (−0.2% out of sample) and 3 May (4.4%). The honest measures of the model are the test result (5.4) and the month-by-month evaluation (5.5), not the drop in the number of stored cases.

### 5.8 Session 10b: physical features for Jordan's winter (2026-12-10) – result: the Session 10 model stays

**Why.** The Session 10 model learns each period's level through its day-of-year feature (DATA_REPORT 5.4; daily error 1.9% on fitted days vs 11.05% on new days). Session 10b tried models without any date or clock feature, chosen for Jordan's November–February (source May–August), under rules fixed before the first run. Everything is in `models/energy_metrics.json` (`session: "10b"`).

**Features.** Sun height and direction (measured from the equator, so the same meaning in both hemispheres) at the **measurement site** (config `expected_energy.site`; the data's clock is the site's local time, UTC+9:30: the sunlight-weighted centre of the day lies a median 6 minutes from the calculated solar noon), the clear-sky index (measured ÷ clear-sky irradiance, Haurwitz model) and the **estimated panel temperature** = air temperature + 0.031 × irradiance (NOCT relation; the dataset has no panel temperature: its two "Temperature Probe" columns stay about 16 °C above the air at night and never go below 30.2 °C, so they are not panel temperatures and are not used).

**Candidates (fixed, nothing searched):** physics (three numbers: conversion, temperature coefficient bounded to −0.6..0 %/°C, sun-angle term), hybrid (physics × a correction of at most ±20%), monotonic gradient boosting (expected energy never falls with more sunlight and never rises with a warmer panel; leaves of at least 150 intervals). References on the same days: the Session 10 random forest (refitted in every test like the candidates) and the interim baseline.

**Tests.** Every training excludes the tested period and **14 days on each side**. E1: each source month held out (winter first). E2: the whole Jordan winter held out at once (the model sees no winter). E3: the Session 10 chronological test.

| Daily error (mean) | Physics | Hybrid | **Monotonic GB (selected)** | Session 10 model | Baseline |
| --- | --- | --- | --- | --- | --- |
| E1 Jordan Nov | 7.64% | 4.33% | 6.21% | 4.72% | 9.49% |
| E1 Jordan Dec | 3.17% | 4.57% | 3.37% | 3.53% | 12.70% |
| E1 Jordan Jan | 8.13% | 3.18% | 3.65% | 2.37% | 8.28% |
| E1 Jordan Feb | 11.16% | 4.03% | 2.72% | 2.45% | 7.06% |
| **E1 winter mean** | 7.52% | 4.03% | **3.99%** | **3.27%** | 9.38% |
| E1 all 12 months | 10.66% | 7.84% | 7.04% | 5.81% | 10.04% |
| **E2 whole winter held out** | 7.62% | 5.63% | **4.32%** | 7.06% | 9.46% |
| **E3 chronological test** (bias) | 13.59% (−12.6) | 11.80% (−10.9) | **9.12% (−7.4)** | 11.05% (−10.8) | 7.50% (+0.7) |

E1 daily bias in the winter months (target ±5%, not forced): monotonic GB Nov +0.1%, Dec −1.3%, Jan −2.9%, Feb +1.7%; Session 10 model +0.2%, −1.5%, −0.7%, +0.3%; baseline −6.0%, −12.7%, −7.5%, −0.6%. Both models meet the target in all four months; the baseline in one.

**Decision (rule fixed before the run).** The selected candidate replaces the Session 10 model only if it is better in E1 (winter) **and** E2 **and** not worse in E3. It is better in E2 (4.32% vs 7.06%) and E3 (9.12% vs 11.05%), but **not in E1 (3.99% vs 3.27%)**. **Result: not deployed; the Session 10 model stays** (the command rewrites it byte for byte, id `trained_model:5c2855de750b`, so the stored values stay valid and nothing was recalculated). The rule was not changed after seeing the results.

**What the results show.**
- **Memorisation:** error on fitted days vs E1, all months: Session 10 model 1.9% → 5.8% (gap 3.9 points); monotonic GB 5.2% → 7.0% (1.9); hybrid 6.0% → 7.8% (1.9); physics 9.8% → 10.7% (0.9). The Session 10 model memorises the most, but even with a 14-day gap it still profits from the neighbouring weeks (E1). When no winter is seen at all (E2), or the last weeks of the year are new (E3), the physical model is better.
- **Cold weather (E1, winter, out of fold; bias / interval error as % of production):**

| Air temperature | Intervals (days) | Monotonic GB | Session 10 model | Hybrid | Baseline |
| --- | --- | --- | --- | --- | --- |
| below 5 °C | 203 (28) | +6.9 / 15.5 | **+22.0 / 29.3** | −2.6 / 15.9 | −42.0 / 43.5 |
| 5–10 °C | 1,166 (88) | −4.0 / 13.0 | −1.3 / 14.2 | −8.2 / 11.7 | −45.9 / 46.0 |
| 10–15 °C | 2,933 (115) | −5.1 / 10.5 | −3.6 / 10.0 | −7.0 / 10.4 | −21.9 / 28.3 |
| 15–20 °C | 5,068 (116) | +0.5 / 7.9 | +0.0 / 7.8 | +0.4 / 8.1 | +0.7 / 20.4 |
| 20 °C and above | 5,399 (79) | +1.3 / 7.3 | +1.0 / 6.8 | +0.0 / 7.8 | +0.0 / 22.0 |

  Below 0 °C there are only 3 daylight intervals (not judged). The coldest intervals are all in weak morning light, so they carry little energy and hardly change daily totals; there the Session 10 model is 22% too high, the physical models 3–7%. Only **19** intervals in the whole year are below 10 °C with sunlight of 500 W/m² or more: cold *and* sunny cannot be tested with this data.
- **Other winter conditions:** overcast intervals (clear-sky index below 0.3, 448 intervals): Session 10 model −6.7 / 27.7, monotonic GB +16.6 / 39.0 (worse); low sun (below 15°): hybrid 16.3, monotonic GB 19.6, Session 10 model 21.9 (% interval error). Days within ±5%: Session 10 model 88%, monotonic GB 84%, hybrid 71%, baseline 30%. Dullest quarter of winter days (30 days), daily error: Session 10 model 5.4%, monotonic GB 6.6%, hybrid 6.9%, baseline 17.4%.
- **Temperature coefficient:** the physics model's fitted coefficient lands on its bound **0 %/°C** (and its sun-angle term on its bound): in this data, after the other terms, no temperature loss is visible, unlike the about −0.4 %/°C of crystalline panels (a synthetic test confirms the fit recovers −0.4 when it is in the data). Likely reasons: temperature is tied to season, sensor changes and soiling in a single year, and the panels' tilt is unknown. The monotonic model only guarantees that a warmer panel never gets *more* expected energy.
- **Panel temperature coefficient k:** E1 winter error 3.93% / 3.99% / 4.17% with k × 0.7 / 1.0 / 1.3: little effect.

**Jordan winter coverage (Amman's sun, analysis only, never a model input).** Amman, 1 Nov – 28 Feb: noon sun 34.6–49.8°, day length 10.06–11.44 h; the replayed source days: noon sun 41.3–54.6°, 10.56–11.49 h. **72%** of Amman's winter daylight intervals (65% of the clear-sky energy) have a sun position (5° height × 15° direction) that occurs at least 50 times in the training data. The missing part is Amman's **midday winter sun between 20° and 40° high, close to the equator direction** (60% of Amman's 30–40° intervals are uncovered): the measurement site never has a noon sun that low. Morning and evening low sun is covered (95–97%). Jordan's temperatures and cloudiness cannot be compared: the dataset has no Jordanian weather.

## 6. Image classification model (Session 11, 2026-12-10)

Command: `backend\.venv\Scripts\python ml\images	rain_image_model.py` (about 45 seconds on the development PC). It reads `Data/Raw images` without changing it and writes `models/image_model.tflite`, `models/image_metrics.json` (every number below) and `models/image_confusion_matrix.png`. Settings: `image_set.training` in `config/config.yaml`, all fixed before the first run; nothing was tuned on the folds. Three runs (two to a scratch folder, one with the documented command) gave byte-identical models (SHA-256 `df1f8ae4f95d…`).

### 6.1 Photos

73 photos, the same counts as `models/dataset_stats.json`: Clean 25, Dusty 10, Bird Droppings 10, Physical Damage 13, Electrical Fault 15. The script checks this before training and stops without writing anything if a count differs or a class has fewer than 5 photos (warning below 10: none). All photos come from one collection.

**Near-identical photos.** Two photos count as near-identical when their MobileNetV2 features have a cosine similarity of 0.95 or more, or their difference hashes (64 bits) differ in 6 bits or fewer. Exactly one pair qualifies: **Clean 6.jpeg and Clean 21.jpeg** (similarity 0.988, identical hash). The next most similar pair is 0.863, so the threshold is not borderline. The pair is kept together in every fold, so one cannot be tested against the other. It stays in the photo folder and in the Dashboard count (25 Clean): the data is not changed. Highest similarity between different classes: 0.761. There are no byte-identical files.

### 6.2 Method (spec §5.5.2)

- **Preprocessing (training and backend identical, one shared function):** EXIF rotation applied, RGB, whole photo resized to 224 × 224 (bilinear, no crop), MobileNetV2 scaling to −1..1 inside the model.
- **Features:** MobileNetV2 with ImageNet weights, frozen, global average pooling: 1,280 numbers per photo.
- **Classifier:** logistic regression (scikit-learn), balanced class weights (the classes have 10 to 25 photos), C = 1.0 fixed.
- **Augmentation (training photos only):** 4 copies per photo with a horizontal flip (50%), a rotation of up to ±10° and a brightness of 0.8–1.2×. Test photos are always unchanged originals.
- **Stored model:** MobileNetV2 plus the classifier as one final softmax layer, converted to TensorFlow Lite (float32, 8.9 MB). Its probabilities equal the classifier's within 1.2 × 10⁻⁷.

### 6.3 Cross-validation (U6)

Stratified grouped 5-fold cross-validation, repeated 5 times with different shuffles (25 folds). Stratified: every fold has 2 photos of the smallest classes. Grouped: near-identical photos stay in the same fold. A test checks that no group is ever split between training and test.

| Measure (unseen photos) | Result |
| --- | --- |
| Accuracy, mean ± std over 25 folds | **75.4% ± 9.6%** (lowest fold 60.0%, highest 93.3%) |
| Accuracy per repeat (all 73 photos once) | 72.6%, 79.5%, 74.0%, 76.7%, 74.0% |
| Macro F1 | 71.1% ± 2.9% |
| Accuracy on the training photos of each fold | 100% (memorised; not an estimate) |
| Mean confidence when correct / when wrong | 88.4% / 68.2% |

| Class (photos) | Precision | Recall | F1 |
| --- | --- | --- | --- |
| Clean (25) | 83.9% ± 2.7 | **99.2%** ± 1.6 | 90.9% ± 1.0 |
| Dusty (10) | 81.3% ± 3.6 | 78.0% ± 9.8 | 79.3% ± 5.4 |
| Bird Droppings (10) | 46.8% ± 8.8 | 52.0% ± 4.0 | 49.0% ± 6.4 |
| Physical Damage (13) | 78.8% ± 3.2 | 73.8% ± 3.8 | 76.2% ± 2.6 |
| Electrical Fault (15) | 74.7% ± 9.1 | **50.7%** ± 6.8 | 60.3% ± 7.4 |

(± is the standard deviation over the 5 repeats.)

Confusion matrix, all 5 repeats added (each photo predicted 5 times by models that never saw it; rows: true class; columns: predicted, in the order Clean, Dusty, Bird Droppings, Physical Damage, Electrical Fault):

| True \ Predicted | Clean | Dusty | Bird Dr. | Phys. Dmg. | Electr. Fault |
| --- | --- | --- | --- | --- | --- |
| Clean | **124** | 0 | 1 | 0 | 0 |
| Dusty | 0 | **39** | 6 | 4 | 1 |
| Bird Droppings | 10 | 7 | **26** | 2 | 5 |
| Physical Damage | 0 | 2 | 8 | **48** | 7 |
| Electrical Fault | 14 | 0 | 16 | 7 | **38** |

`models/image_confusion_matrix.png` shows repeat 1.

**Reading the result honestly.**
- About **3 in 4** unseen photos are classified correctly. With about 15 test photos per fold, one photo moves a fold's accuracy by about 7 points; the true accuracy is uncertain by several points.
- **Clean is almost never missed** (recall 99%), but a "Clean" result is wrong in about 1 of 6 cases. Most of these are **Electrical Fault photos (14 of 75 predictions) and Bird Droppings photos (10 of 50) predicted as Clean**. These faults are small (a hot spot, a few droppings) on an otherwise normal panel.
- **Bird Droppings** is the weakest class (F1 49%); it is confused with every other class.
- **Electrical Fault** is found in only about half the cases.
- 100% accuracy did not occur (it would have been suspicious). The training folds reach 100%, so the model memorises its training photos; the cross-validated figures above are the estimate to use.
- Confidence is informative but not reliable: wrong answers average 68%, yet some wrong answers have high confidence.

### 6.4 Final model and speed

The stored model is trained on all 73 photos plus 292 augmented copies. On its own training photos it is 100% correct; this is **not** an accuracy estimate. Photos analysed in the app that were part of the training set therefore show a confidence of about 99–100%.

**Speed (requirement: under 2 s per photo).** TensorFlow's Keras runtime needed 3–5 s per photo on the development PC (its Windows build runs these convolutions slowly). The same model in TensorFlow Lite needs **20 ms on average, at most 45 ms** (all 73 photos, measured by the training command through the backend classifier, which agreed with the training predictions on 73 of 73). Through the API in the browser test: 45–59 ms. Loading the model takes under 0.1 s; starting the backend takes about 10 s longer because TensorFlow is imported.

## 7. Photo assessment: not-a-panel check, affected area and energy effect (Session 14, 2026-12-20)

Script: `python ml/images/evaluate_assessment.py` (project root). It writes `models/image_reference.npz` (the 73 photos' 1280 features, normalised) and `models/image_assessment.json` (every number below). Only the project's own images were used: the 73 training photos, 2 other panel photos of the project (login and sidebar pictures), and 34 images without a panel (12 application screenshots, 7 design screens, 1 chart, 14 crops of photo backgrounds checked by eye to contain no panel). No external images, no drawn masks.

### 7.1 Not a panel, uncertain

| Check | Result |
| --- | --- |
| Project photos, leave-one-out similarity | min 0.458, median 0.662; 73/73 above the 0.45 limit |
| Project photos, panel-surface share | min 0.745, median 0.997; limit 0.35 |
| 34 images without a panel | 32 refused, 2 uncertain ("Clean" 53.0%, "Electrical Fault" 50.7%), 0 accepted |
| 2 other panel photos | both accepted (login picture: Clean, 92.4%) |

Confidence (365 held-out predictions of the training script's grouped cross-validation, accuracy 75.3%):

| Limit | Results kept | Accuracy of kept | Accuracy below |
| --- | --- | --- | --- |
| 50% | 92.6% | 78.7% | 33.3% |
| **60% (chosen)** | **81.1%** | **83.4%** | **40.6%** |
| 70% | 74.2% | 84.5% | 48.9% |
| 80% | 65.8% | 88.8% | 49.6% |

60% removes the results that are wrong more often than right while keeping 4 in 5 results. None of the 73 training photos falls below 60% with the final model (expected: it has seen them).

### 7.2 Affected area

Tile classification (the image model on parts of the photo) was tried first and rejected. Under cross-validation it called about half of the tiles of Clean photos "not clean", and 25% composites came out at 69%. The colour rules of C110 are used instead, and only for the class the model decided.

- **Noise floor on the 25 Clean photos** (what the rules read where there is nothing):
  - dust rule: median 16.3%, 75th percentile 30.1%, 90th percentile 48.0%, max 72.8%;
  - deposit rule: median 7.1%, 75th percentile 18.7%, 90th percentile 25.8%.
  - Hence the **30% deadband** (C111).
- **Dust composites:** 300 composites, with dust regions from Dusty 2, 4, 8 and 9 pasted on Clean photos.

| Nominal dusty share | Mean estimate | Mean absolute error | 90% of errors below |
| --- | --- | --- | --- |
| 25% | 37.3% | 14.0 | 38.8 |
| 50% | 52.9% | 10.3 | 22.2 |
| 75% | 68.9% | 10.9 | 24.0 |
| all | | **11.7** (55.7% within 10 points, 82% within 20) | |

- **The class photos:**
  - Dusty photos read 29–100% (median about 74%).
  - Bird Droppings photos read 4–36%; 6 of 10 are under 10%.
  - Bird Droppings has no ground truth, so its numbers are **not validated**.

### 7.3 Energy effect (end to end, copy of the real database, real model)

| Photo | Confidence | Area | Effect on the inspected panel |
| --- | --- | --- | --- |
| Dusty 1 | 99.9% | 98.9% | −29.7% (system total 16.25 → 15.77 kWh so far today, 10 panels) |
| Dusty 1 again | | | unchanged (no stacking) |
| Dashboard screenshot | | | refused (422); condition unchanged |
| Bird Droppings 1 | | 5.0% | none (below the deadband); total back to 16.25 |
| Dusty 2, then Clean 1 | | 99.6%, then 0% | Clean restores 16.25 kWh |

Actual energy stayed 16.34 kWh during all uploads, and the stored readings and closed days were unchanged. The per-panel split always added up to the Dashboard total.

## 7a. Physical Damage area and approved tables (Session 15, 2026-12-26)

Re-run of `ml/images/evaluate_assessment.py`; results in `models/image_assessment.json`. Only the project's photos were used; the image model and `image_reference.npz` are unchanged.

- **Crack rule on the 13 Physical Damage photos** (whole photo): 13.8, 93.1, 90.6, 23.3, 12.5, 84.4, 8.8, 65.1, 13.8, 28.0, 36.9, 53.4, 35.0%.
- **Noise on the 25 Clean photos:** median 0%, 75th percentile 0.4%, 90th percentile 1.8%, max 11.4% (below 5% gives no energy loss).
- **Crack composites:** 150 composites, cracked regions from Physical Damage 2 and 6 pasted on Clean photos.

| Nominal damaged share | Mean estimate | Mean absolute error |
| --- | --- | --- |
| 25% | 24.1% | 4.0 |
| 50% | 47.4% | 5.0 |
| 75% | 67.0% | 8.1 |
| all | | **5.7** (85.3% within 10 points, 99.3% within 20) |

- **Synthetic check:** a regular grid (panel lines only) reads 0%; adding cracks to 0 / 25 / 50 / 100% of the cells reads 0 / 22.5 / 43.8 / 85.6%.
- **Test-time augmentation (not adopted):** cross-validated accuracy 75.34% (1 view, same as section 6), 75.89% (2 views), 76.16% (4 views).

**End to end** (copy of the real database, real model, clock fixed at 26 Dec 2026 10:00 UTC, 20 panels, baseline expected 17.0610 kWh so far today, actual 17.4795 kWh throughout):

| Photo | Damage | Table loss | System expected |
| --- | --- | --- | --- |
| Dusty 1 | 99% | 44.5% | 16.6819 kWh |
| Bird Droppings 2 | 36% | 12.8% | 16.9518 kWh |
| Physical Damage 12 | 53% | 55.1% | 16.5910 kWh |
| Electrical Fault 6 | N/A | none (not confirmed) | 17.0610 kWh |
| … confirmed, panel stopped | N/A | panel = 0 kWh | 16.2080 kWh |
| Clean 1 | 0% | 0% | 17.0610 kWh |

Repeated uploads did not stack, a screenshot was refused with the condition kept, and the stored readings and closed days were unchanged.

---

## 7b. Damage estimates checked against the photos; per-panel energy (Session 16, 2026-12-26)

Every project photo was run through the real model and the real assessment, and each photo was compared with a picture of the area the rule counted. The visual readings are estimates by eye, not measurements.

| Photo | Before | After | Visual reading |
| --- | --- | --- | --- |
| Bird Droppings 2 | 36 % | 3 % | about 2–5 % |
| Bird Droppings 4 | 26 % | 5 % | about 5–10 % |
| Bird Droppings 5 | 28 % | 0 % | about 2–4 % |
| Bird Droppings 7 | 17 % | 10 % | about 8–14 % |
| Physical Damage 4 | 23 % | 41 % | about 30–60 % |
| Physical Damage 8 | 65 % | 81 % | about 80–95 % |
| Physical Damage 10 | 28 % | 49 % | about 85–100 % |
| Physical Damage 13 | 35 % | 68 % | about 85–100 % |
| Physical Damage 7 | 9 % | 15 % | about 60–80 % (still too low) |
| Dusty 10 | 54 % | 54 % | about 5–10 % (unchanged rule, too high) |

All 10 Bird Droppings photos are now within about 3 points of the visual reading (errors of up to 32 points before). 8 of 13 Physical Damage photos are in the visual range (6 before).

Independent checks (`ml/images/evaluate_assessment.py`, `models/image_assessment.json`, session 16):
- Crack composites (150, known share): mean absolute error **4.2 points** (5.7 before), 93 % within 10 points (85 % before); 25 % → 27.3, 50 % → 53.3, 75 % → 75.6.
- Clean photos, deposit rule: median 0.75 %, max 4.7 % (median 7.1 % before). Crack rule: median 0 %, 90th percentile 1.8 %, max 23.6 % (11.4 % before).
- Dust composites unchanged (MAE 11.7). The image model and `image_reference.npz` are unchanged.

**Per-panel end to end** (copy of the real database, 50 panels, 27.5 kWp, real model, clock fixed at 26 Dec 2026 12:00 Amman; 45/45 checks):

| Step | Panel losses | System expected (kWh so far) |
| --- | --- | --- |
| Start (analyses before Session 16 = panel 1) | 1: 44.45 % | 42.2734 |
| Save unchanged settings | none | 42.6526 (original) |
| A: Physical Damage 12 on panel 3 (61 %) | 3: 67.1 % | 42.0802 |
| B: Dusty 1 on panel 8 (99 %) | 3: 67.1, 8: 44.45 | 41.7010 |
| C: Physical Damage 2 on panel 3 (96 %), twice | 3: 100, 8: 44.45 | 41.4204 (no stacking) |
| D: Clean 1 on panel 3 | 8: 44.45 | 42.2734 (alert of panel 3 resolved) |
| F: Bird Droppings 1 / 4 / 7 on panels 11 / 12 / 13 (3 / 5 / 10 %) | + 12: 0.16, 13: 2.15 | 42.2537 |
| Electrical Fault 6 on panel 15, then confirmed | + 15: 100 | 41.4007 |
| E: Save unchanged settings | none | 42.6526 (original) |
| Dusty 2 on panel 5 | 5: 44.8 | 42.2704 |

Actual energy stayed 43.6988 kWh throughout; the stored readings, closed days and the 7 closed days of Energy Monitoring were unchanged; Dashboard, Energy Monitoring "Today so far" and the sum of the panels were equal at every step. After a restart of the server on the same database the panel conditions and alerts were the same.

---

## 8. Historical weather (Session 14, 2026-12-20)

**Source.**
- Open-Meteo Historical Weather API (`archive-api.open-meteo.com`), ERA5 reanalysis (ECMWF / Copernicus), hourly.
- Location: Amman. Requested 31.95 N, 35.93 E; grid cell 31.951 N, 35.892 E, 811 m.
- Period: November–February of the winters 2020/21 to 2025/26.
- Command (in `backend`): `python -m app.weather.history` (`--force` downloads again).

**Files.**
- Raw answers: `Data/Weather/raw/*.json`, one per winter, in UTC, unchanged. Each request starts on 31 October so that 1 November starts at 00:00 Amman time.
- Cleaned: `Data/Weather/amman_winter_hourly.csv`, 17,303 rows.
- Report: `models/weather_history_report.json`.
- `Data/Weather/` is not in Git (rebuilt by the command).

**Cleaning.**
- Each hour gets UTC and Asia/Amman time. Amman was UTC+2 with summer time until October 2022, and has been UTC+3 since; the 2021 clock change removes one February hour.
- Only local November–February hours are kept.
- Units are the provider's: °C, %, mm (sum of the preceding hour), km/h, W/m² (mean of the preceding hour), WMO code. Nothing is converted.
- Missing values would stay empty and be listed in the `missing` column. There were none.

| Month | Hours | Mean temp. | Mean cloud | Mean humidity | Mean wind | Mean daily rain | Days with rain | Mean daily sunlight | Hours Clear / Cloudy / Rainy |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| November | 4,320 | 15.8 °C | 32.7% | 62.9% | 10.9 km/h | 1.23 mm | 32.2% | 3.66 kWh/m² | 3,089 / 821 / 410 |
| December | 4,464 | 11.0 °C | 40.5% | 72.0% | 11.6 km/h | 1.07 mm | 31.7% | 3.11 kWh/m² | 2,844 / 1,122 / 498 |
| January | 4,464 | 9.0 °C | 43.3% | 73.0% | 12.4 km/h | 1.88 mm | 36.6% | 3.26 kWh/m² | 2,711 / 1,095 / 658 |
| February | 4,055 | 9.3 °C | 40.6% | 71.5% | 12.6 km/h | 1.99 mm | 42.6% | 4.15 kWh/m² | 2,537 / 887 / 631 |

**Use.** The dataset is used only as the System Status fallback: the same date and hour of the most recent winter, always labelled "Historical record … not current weather". It does not change any energy value (C116). It describes Amman's winter for the documentation and a possible later model; it was not used to train or adjust the energy model.

