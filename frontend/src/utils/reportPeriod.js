// Report period selection (spec §9.6, Session 8). Pure helpers, unit-tested; the backend validates again.
import { APP_TIMEZONE } from "./format.js";
import { REPORTS } from "./texts.js";

/** Today's calendar date in Asia/Amman as "2026-12-10", whatever the browser's own time zone is. */
export function todayIso(now = new Date()) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: APP_TIMEZONE, year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
}

/** "27/10/2026" (the From and To fields) -> "2026-10-27"; null when it is not a real calendar date. */
export function parseFieldDate(text) {
  const m = /^\s*(\d{1,2})\/(\d{1,2})\/(\d{4})\s*$/.exec(text ?? "");
  if (!m) return null;
  const [d, mo, y] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const dt = new Date(Date.UTC(y, mo - 1, d));
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) return null;
  return `${String(y).padStart(4, "0")}-${String(mo).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

/**
 * The request body for a selection: {period: N} or {from, to}, or {error: message}. Custom rules, in the same
 * order as the backend: both dates required, valid dates, no future dates, From earlier than To.
 */
export function selectionBody(kind, fromText, toText, today = todayIso()) {
  if (kind !== "custom") return { body: { period: Number(kind) } };
  if (!fromText?.trim() || !toText?.trim()) return { error: REPORTS.datesRequired };
  const from = parseFieldDate(fromText);
  const to = parseFieldDate(toText);
  if (!from || !to) return { error: REPORTS.dateInvalid };
  if (from > today || to > today) return { error: REPORTS.futureDates };
  if (from >= to) return { error: REPORTS.fromBeforeTo };
  return { body: { from, to } };
}
