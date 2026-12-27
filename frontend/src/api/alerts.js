import { apiFetch } from "./client.js";

/** GET /api/alerts: {alerts (newest first), active_count, error} (spec §7, §9.5). */
export const getAlerts = () => apiFetch("/alerts");

/** DELETE /api/alerts/{id}: {deleted, active_count} (spec §15.1). */
export const deleteAlert = (id) => apiFetch(`/alerts/${encodeURIComponent(id)}`, { method: "DELETE" });
