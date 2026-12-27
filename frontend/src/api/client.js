// The single HTTP client. Pages never read data from anywhere else (spec §5.7 guarantee 1).
import { CANNOT_CONNECT } from "../utils/texts.js";
import { clearSession, loadSession } from "../utils/session.js";

export class ApiError extends Error {
  constructor(message, { status = 0, kind = "http" } = {}) {
    super(message);
    this.status = status;
    this.kind = kind; // "network" | "http"
  }
}

let unauthorizedHandler = () => {};

/** Registered by the auth provider: a 401 on an authenticated call clears the session and goes to Login. */
export function onUnauthorized(handler) {
  unauthorizedHandler = handler;
}

/**
 * Loads a protected image (the profile photo) with the Bearer token and returns it as a Blob, or null
 * when it cannot be loaded (the caller then shows the default avatar icon). `url` is the avatar_url
 * from the backend, which already starts with /api.
 */
export async function fetchProtectedImage(url) {
  const session = loadSession();
  if (!session || typeof url !== "string" || !url.startsWith("/api/")) return null;
  try {
    const response = await fetch(url, { headers: { Authorization: `Bearer ${session.token}` } });
    return response.ok ? await response.blob() : null;
  } catch {
    return null;
  }
}

export async function apiFetch(path, { method = "GET", body, auth = true } = {}) {
  const headers = { Accept: "application/json" };
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;
  // JSON bodies are serialised; a FormData body (file upload) is sent as multipart by the browser.
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (auth) {
    const session = loadSession();
    if (session) headers.Authorization = `Bearer ${session.token}`;
  }

  let response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(CANNOT_CONNECT, { kind: "network" });
  }

  let data = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    // The dev proxy answers 502/504 when the backend is down.
    if ([502, 503, 504].includes(response.status) && !data?.detail) {
      throw new ApiError(CANNOT_CONNECT, { status: response.status, kind: "network" });
    }
    if (response.status === 401 && auth) {
      clearSession();
      unauthorizedHandler();
    }
    const detail = typeof data?.detail === "string" ? data.detail : `Request failed (${response.status}).`;
    throw new ApiError(detail, { status: response.status });
  }
  return data;
}

/**
 * Authenticated file download (the report PDF). Resolves to {blob, filename}; errors are ApiError with the
 * backend's user-facing detail (e.g. 410 "This report has expired. Please generate it again.").
 */
export async function apiFetchFile(path) {
  const session = loadSession();
  const headers = { Accept: "application/pdf, application/json" };
  if (session) headers.Authorization = `Bearer ${session.token}`;
  let response;
  try {
    response = await fetch(`/api${path}`, { method: "GET", headers });
  } catch {
    throw new ApiError(CANNOT_CONNECT, { kind: "network" });
  }
  if (!response.ok) {
    let detail = null;
    try {
      detail = (await response.json())?.detail ?? null;
    } catch {
      detail = null;
    }
    if ([502, 503, 504].includes(response.status) && !detail) {
      throw new ApiError(CANNOT_CONNECT, { status: response.status, kind: "network" });
    }
    if (response.status === 401) {
      clearSession();
      unauthorizedHandler();
    }
    throw new ApiError(typeof detail === "string" ? detail : `Request failed (${response.status}).`, { status: response.status });
  }
  const disposition = response.headers.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(disposition);
  return { blob: await response.blob(), filename: match ? match[1] : null };
}
