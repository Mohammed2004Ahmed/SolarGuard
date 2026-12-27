import { apiFetch } from "./client.js";

/** POST /api/auth/login -> { access_token, expires_at, user } */
export function login(email, password) {
  return apiFetch("/auth/login", { method: "POST", body: { email, password }, auth: false });
}

/** GET /api/auth/me -> { id, name, email, avatar_url } */
export function fetchMe() {
  return apiFetch("/auth/me");
}
