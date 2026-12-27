// Number and date formatting (spec §11). The backend sends raw numbers; every screen formats here.
// Everything is shown in Asia/Amman, whatever the browser's own time zone is.

export const APP_TIMEZONE = "Asia/Amman";
export const NA = "N/A";

const isNumber = (v) => typeof v === "number" && Number.isFinite(v);

function fixed(value, digits) {
  // Avoid "-0.00" for tiny negative values.
  const v = Math.abs(value) < 0.5 * 10 ** -digits ? 0 : value;
  return v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** "12,500.00" (no unit). */
export const fmtNumber2 = (v) => (isNumber(v) ? fixed(v, 2) : NA);

/** Energy: "12,500.00 kWh". */
export const fmtKwh = (v) => (isNumber(v) ? `${fixed(v, 2)} kWh` : NA);

/** Financial loss: "0.35 JOD". */
export const fmtJod = (v) => (isNumber(v) ? `${fixed(v, 2)} JOD` : NA);

/**
 * Financial loss as shown on Dashboard (Today, Monthly), Reports and the PDF: two decimals, never negative,
 * no forced minimum (Session 8 review: "0.00 JOD" when there is no loss; supersedes the Phase 1 0.01 JOD
 * minimum, docs/ASSUMPTIONS.md C60 -> C71). Missing values stay "N/A".
 */
export const fmtLossJod = (v) => (isNumber(v) ? fmtJod(Math.max(v, 0)) : NA);

/**
 * Signed production difference (actual - expected): "+2.64 kWh", "0.00 kWh", "-1.20 kWh".
 * A value that rounds to 0.00 counts as zero (no sign), so the arrow and the number always agree.
 */
// Rounded to two decimals exactly as the display rounds (toFixed, not Math.round: Math.round(-0.5) is -0).
const rounded2 = (v) => Number(v.toFixed(2));

export function fmtSignedKwh(v) {
  if (!isNumber(v)) return NA;
  const r = rounded2(v);
  if (r === 0) return `${fixed(0, 2)} kWh`;
  return `${r > 0 ? "+" : "-"}${fixed(Math.abs(v), 2)} kWh`;
}

/** Direction of a production difference after rounding to two decimals: "up" (>= 0.00) or "down". */
export const differenceDirection = (v) => (isNumber(v) && rounded2(v) < 0 ? "down" : "up");

/** Percentages and performance drop: "14.3%". */
export const fmtPct = (v) => (isNumber(v) ? `${fixed(v, 1)}%` : NA);

/** Counts (images, cases): whole numbers, "1,234". */
export const fmtCount = (v) => (isNumber(v) ? Math.round(v).toLocaleString("en-US") : NA);

function toDate(value) {
  if (value === null || value === undefined || value === "") return null;
  const d = value instanceof Date ? value : new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** "Nov 16, 2026" for a timestamp, in Asia/Amman. */
export function fmtDate(value) {
  const d = toDate(value);
  if (!d) return NA;
  return d.toLocaleDateString("en-US", { timeZone: APP_TIMEZONE, month: "short", day: "numeric", year: "numeric" });
}

/** "02:30 PM" for a timestamp, in Asia/Amman. */
export function fmtTime(value) {
  const d = toDate(value);
  if (!d) return NA;
  return d.toLocaleTimeString("en-US", { timeZone: APP_TIMEZONE, hour: "2-digit", minute: "2-digit", hour12: true });
}

/** Local calendar date "2026-11-10" (already an Asia/Amman date) as "Nov 10" for chart axes. */
export function fmtChartDate(isoDate) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate ?? "");
  if (!m) return NA;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return d.toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric" });
}

/** Local calendar date "2026-11-10" as "Nov 10, 2026". */
export function fmtLocalDate(isoDate) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate ?? "");
  if (!m) return NA;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return d.toLocaleDateString("en-US", { timeZone: "UTC", month: "short", day: "numeric", year: "numeric" });
}

const isoParts = (isoDate) => /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate ?? "");

/** Local calendar date as "October 27, 2026" (report periods use long month names, spec §11). */
export function fmtLongDate(isoDate) {
  const m = isoParts(isoDate);
  if (!m) return NA;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return d.toLocaleDateString("en-US", { timeZone: "UTC", month: "long", day: "numeric", year: "numeric" });
}

/** Local calendar date as "27/10/2026" (the From and To fields, as in the Reports design). */
export function fmtFieldDate(isoDate) {
  const m = isoParts(isoDate);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : "";
}

/** Temperature from the weather service, "12.5 °C" (one decimal, original unit), or N/A. */
export function fmtTempC(value) {
  return isNumber(value) ? `${fixed(value, 1)} °C` : NA;
}
