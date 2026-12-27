import { apiFetch } from "./client.js";

/** GET /api/changes: {version, poll_seconds} for the automatic refresh (spec §7, §10, Session 12). */
export const getChanges = () => apiFetch("/changes");
