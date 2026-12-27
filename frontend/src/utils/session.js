// Session storage (spec §8 "Session", D6): the token lives in sessionStorage, so a refresh keeps the
// user signed in and closing the tab or browser ends the session. It expires after 8 hours (the
// backend sets expires_at; the backend also rejects expired tokens with 401).

const KEY = "solarguard.session";

export function saveSession({ token, expiresAt, user }) {
  sessionStorage.setItem(KEY, JSON.stringify({ token, expiresAt, user }));
}

export function loadSession(now = Date.now()) {
  const raw = sessionStorage.getItem(KEY);
  if (!raw) return null;
  try {
    const s = JSON.parse(raw);
    if (!s?.token || !s?.expiresAt || Date.parse(s.expiresAt) <= now) {
      clearSession();
      return null;
    }
    return s;
  } catch {
    clearSession();
    return null;
  }
}

export function updateSessionUser(user) {
  const s = loadSession();
  if (s) saveSession({ ...s, user });
}

export function clearSession() {
  sessionStorage.removeItem(KEY);
}
