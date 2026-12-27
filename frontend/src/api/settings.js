import { apiFetch } from "./client.js";

/** GET /api/settings/system: saved values plus the allowed options from config (spec §7, §9.7). */
export const getSystemSettings = () => apiFetch("/settings/system");

/** PUT /api/settings/system: the server validates and computes the capacity. */
/** GET /api/settings/account: name, email (read-only), phone, avatar_url and the photo limits. */
export const getAccount = () => apiFetch("/settings/account");

/** PUT /api/settings/account: name and phone number (the server validates both; email is never sent). */
export const saveAccount = ({ name, phone }) => apiFetch("/settings/account", { method: "PUT", body: { name, phone } });

/** POST /api/settings/password: the server checks the current password and the new one (spec §9.7). */
export const changePassword = ({ current_password, new_password, confirm_password }) =>
  apiFetch("/settings/password", { method: "POST", body: { current_password, new_password, confirm_password } });

/** POST /api/settings/account/avatar: multipart profile photo (server checks type and size). */
export function uploadAvatar(file) {
  const form = new FormData();
  form.append("file", file);
  return apiFetch("/settings/account/avatar", { method: "POST", body: form });
}

export const saveSystemSettings = ({ panel_count, location, tariff_type }) =>
  apiFetch("/settings/system", { method: "PUT", body: { panel_count, location, tariff_type } });
