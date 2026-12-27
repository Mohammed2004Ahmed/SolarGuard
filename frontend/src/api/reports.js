import { apiFetch, apiFetchFile } from "./client.js";

/**
 * POST /api/reports/generate (spec §7, §9.6). `selection` is {period: 30 | 60 | 90} or {from, to} (ISO dates).
 * The backend validates, builds the report, stores a snapshot and returns the report with its snapshot_id.
 */
export const generateReport = (selection = { period: 30 }) =>
  apiFetch("/reports/generate", { method: "POST", body: selection });

/** GET /api/reports/{snapshot_id}/pdf: the PDF of the stored snapshot (never recalculated). */
export const fetchReportPdf = (snapshotId) => apiFetchFile(`/reports/${encodeURIComponent(snapshotId)}/pdf`);
