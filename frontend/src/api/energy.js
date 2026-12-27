import { apiFetch } from "./client.js";

/** GET /api/energy/last7days: the last 7 closed days (spec §7, §9.3, A3). */
export const getLast7Days = () => apiFetch("/energy/last7days");
