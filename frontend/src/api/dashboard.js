import { apiFetch } from "./client.js";

/** GET /api/dashboard: all card data, each card as {data, error} (spec §7, §9.2). */
export const getDashboard = () => apiFetch("/dashboard");
