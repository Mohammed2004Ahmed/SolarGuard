// Session 12: name editing, Change Password (spec §9.7) and the automatic refresh (spec §10, D11).
// The backend is a fetch mock with its own state, so nothing real is touched.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App.jsx";
import { saveSession } from "../utils/session.js";
import { isValidName } from "../utils/validation.js";
import { FALLBACK_POLL_SECONDS, useChangePolling } from "../hooks/useChangePolling.js";

const BASE_USER = { id: 1, name: "Mohammed Ahmed", email: "admin@solarguard.com", avatar_url: null };
const FUTURE = () => new Date(Date.now() + 8 * 3600_000).toISOString();
const json = (status, body) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
const OPTIONS = { avatar_max_mb: 2, avatar_types: ["image/jpeg", "image/png", "image/webp"], name_min: 2, name_max: 60, min_password_length: 6 };
const alert = (id, title) => ({
  id, source: "image", priority: "Medium", title, description: `${title} description`, recommendation: "Clean the panel.",
  created_at: "2026-12-10T10:00:00Z", is_demo: false,
});

/** In-memory backend: account, password, alerts, dashboard and /changes. */
function backend({ pollSeconds = 30, passwordAnswer = () => [200, { message: "Password changed successfully." }] } = {}) {
  const state = {
    name: BASE_USER.name, phone: "+962 790000000", puts: [], passwords: [], version: 1,
    alerts: [alert("a1", "Panel Dust Accumulation Detected")], changesCalls: 0, dashboardCalls: 0, alertsCalls: 0,
  };
  const account = () => ({ name: state.name, email: BASE_USER.email, phone: state.phone, avatar_url: null, options: OPTIONS });
  const fn = vi.fn((url, opts = {}) => {
    const method = opts.method ?? "GET";
    if (url === "/api/auth/me") return json(200, { ...BASE_USER, name: state.name });
    if (url === "/api/changes") {
      state.changesCalls += 1;
      return json(200, { version: state.version, poll_seconds: pollSeconds });
    }
    if (url === "/api/alerts") {
      state.alertsCalls += 1;
      return json(200, { alerts: state.alerts, active_count: state.alerts.length, error: null });
    }
    if (url === "/api/dashboard") {
      state.dashboardCalls += 1;
      const latest = state.alerts[0];
      return json(200, {
        cards: {
          latest_alert: { data: latest ? { ...latest } : null, error: null },
        },
      });
    }
    if (url === "/api/settings/system") return json(404, { detail: "Not Found" }); // not under test here
    if (url === "/api/settings/account" && method === "GET") return json(200, account());
    if (url === "/api/settings/account" && method === "PUT") {
      const body = JSON.parse(opts.body);
      state.puts.push(body);
      state.name = body.name.trim().replace(/\s+/g, " ");
      state.phone = body.phone;
      return json(200, account());
    }
    if (url === "/api/settings/password" && method === "POST") {
      const body = JSON.parse(opts.body);
      state.passwords.push(body);
      const [status, answer] = passwordAnswer(body);
      return json(status, answer);
    }
    return json(404, { detail: "Not Found" });
  });
  fn.state = state;
  return fn;
}

function renderAt(path) {
  saveSession({ token: "tok", expiresAt: FUTURE(), user: BASE_USER });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

let visibility = "visible";
beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  visibility = "visible";
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => visibility });
});
afterEach(() => {
  vi.useRealTimers();
});

const setVisibility = (v) => {
  visibility = v;
  document.dispatchEvent(new Event("visibilitychange"));
};

describe("Account Settings: name (spec §9.7)", () => {
  it("rule: required, 2 to 60 characters after trimming", () => {
    expect(isValidName("Al")).toBe(true);
    expect(isValidName("  Sara  Haddad ")).toBe(true);
    expect(isValidName("A".repeat(60))).toBe(true);
    expect(isValidName("")).toBe(false);
    expect(isValidName("   ")).toBe(false);
    expect(isValidName("A")).toBe(false);
    expect(isValidName("A".repeat(61))).toBe(false);
  });

  it("is editable, saved with Save Changes and shown in the Top Bar", async () => {
    const user = userEvent.setup();
    const api = backend();
    globalThis.fetch = api;
    renderAt("/settings");
    const card = await screen.findByTestId("card-account");
    const nameInput = within(card).getByLabelText("Name");
    await waitFor(() => expect(nameInput).toHaveValue("Mohammed Ahmed"));
    expect(nameInput).not.toHaveAttribute("readonly");
    expect(nameInput).toHaveAttribute("maxlength", "60");
    expect(within(card).getByLabelText("Email")).toHaveAttribute("readonly");
    await user.clear(nameInput);
    await user.type(nameInput, "Sara Haddad");
    await user.click(within(card).getByRole("button", { name: "Save Changes" }));
    expect(await within(card).findByText("Account updated successfully.")).toBeInTheDocument();
    expect(api.state.puts).toEqual([{ name: "Sara Haddad", phone: "+962 790000000" }]);
    await waitFor(() => expect(screen.getByTestId("user-name")).toHaveTextContent("Sara Haddad"));
  });

  it("an empty name shows 'Name is required.' and nothing is sent", async () => {
    const user = userEvent.setup();
    const api = backend();
    globalThis.fetch = api;
    renderAt("/settings");
    const card = await screen.findByTestId("card-account");
    const nameInput = within(card).getByLabelText("Name");
    await waitFor(() => expect(nameInput).toHaveValue("Mohammed Ahmed"));
    await user.clear(nameInput);
    await user.type(nameInput, " ");
    await user.click(within(card).getByRole("button", { name: "Save Changes" }));
    expect(await within(card).findByTestId("name-error")).toHaveTextContent("Name is required.");
    expect(api.state.puts).toHaveLength(0);
    expect(screen.getByTestId("user-name")).toHaveTextContent("Mohammed Ahmed");
  });
});

describe("Account Settings: Change Password (spec §9.7)", () => {
  async function openPasswords(api) {
    globalThis.fetch = api;
    renderAt("/settings");
    const card = await screen.findByTestId("card-account");
    await waitFor(() => expect(within(card).getByLabelText("Current Password")).not.toBeDisabled());
    return {
      card,
      current: within(card).getByLabelText("Current Password"),
      next: within(card).getByLabelText("New Password"),
      confirm: within(card).getByLabelText("Confirm New Password"),
    };
  }

  it("fields start empty; success sends the three fields, shows the message and clears them", async () => {
    const user = userEvent.setup();
    const api = backend();
    const { card, current, next, confirm } = await openPasswords(api);
    for (const f of [current, next, confirm]) {
      expect(f).toHaveValue("");
      expect(f).toHaveAttribute("type", "password");
    }
    await user.type(current, "123456");
    await user.type(next, "newpass1");
    await user.type(confirm, "newpass1");
    await user.click(within(card).getByRole("button", { name: "Change Password" }));
    expect(await within(card).findByTestId("password-result")).toHaveTextContent("Password changed successfully.");
    expect(api.state.passwords).toEqual([{ current_password: "123456", new_password: "newpass1", confirm_password: "newpass1" }]);
    for (const f of [current, next, confirm]) expect(f).toHaveValue("");
    expect(api.state.puts).toHaveLength(0); // Save Changes data is not sent
    expect(sessionStorage.getItem("solarguard.session")).not.toBeNull(); // still signed in
  });

  it.each([
    "Current password is incorrect.",
    "New password must be at least 6 characters.",
    "New passwords do not match.",
  ])("shows the server's message: %s (fields kept, still signed in)", async (message) => {
    const user = userEvent.setup();
    const api = backend({ passwordAnswer: () => [422, { detail: message }] });
    const { card, current, next, confirm } = await openPasswords(api);
    await user.type(current, "wrong");
    await user.type(next, "abc");
    await user.type(confirm, "abd");
    await user.click(within(card).getByRole("button", { name: "Change Password" }));
    expect(await within(card).findByTestId("password-result")).toHaveTextContent(message);
    expect(current).toHaveValue("wrong");
    expect(screen.getByTestId("user-name")).toBeInTheDocument();
  });

  it("any other failure shows the general message", async () => {
    const user = userEvent.setup();
    const api = backend({ passwordAnswer: () => [500, { detail: "boom" }] });
    const { card, current } = await openPasswords(api);
    await user.type(current, "123456");
    await user.click(within(card).getByRole("button", { name: "Change Password" }));
    expect(await within(card).findByTestId("password-result")).toHaveTextContent("Failed to change password. Please try again.");
  });

  it("typing again clears the message; no 'under development' notice any more", async () => {
    const user = userEvent.setup();
    const api = backend({ passwordAnswer: () => [422, { detail: "New passwords do not match." }] });
    const { card, current } = await openPasswords(api);
    await user.click(within(card).getByRole("button", { name: "Change Password" }));
    expect(await within(card).findByTestId("password-result")).toBeInTheDocument();
    expect(screen.queryByText("This feature is under development.")).toBeNull();
    await user.type(current, "x");
    expect(within(card).queryByTestId("password-result")).toBeNull();
  });
});

describe("Automatic refresh (spec §10, D11)", () => {
  it("a new version refreshes the Alerts list, its counter and the bell without reloading", async () => {
    const api = backend({ pollSeconds: 0.05 });
    globalThis.fetch = api;
    renderAt("/alerts");
    expect(await screen.findByText("Panel Dust Accumulation Detected")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId("bell-badge")).toHaveTextContent("1"));
    // another tab analyses a photo: new alert, new version
    api.state.alerts = [alert("a2", "Electrical Fault Detected"), ...api.state.alerts];
    api.state.version += 1;
    expect(await screen.findByText("Electrical Fault Detected")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId("bell-badge")).toHaveTextContent("2"));
    expect(screen.getByText(/2 Active Alerts/)).toBeInTheDocument();
  });

  it("the Dashboard refetches only when the version changes and keeps its values meanwhile", async () => {
    const api = backend({ pollSeconds: 0.05 });
    globalThis.fetch = api;
    renderAt("/dashboard");
    expect(await screen.findByText("Panel Dust Accumulation Detected")).toBeInTheDocument();
    await waitFor(() => expect(api.state.changesCalls).toBeGreaterThanOrEqual(4)); // several unchanged polls
    expect(api.state.dashboardCalls).toBe(1); // nothing changed: no refetch
    api.state.alerts = [alert("a3", "Physical Damage Detected"), ...api.state.alerts];
    api.state.version += 1;
    expect(await screen.findByText("Physical Damage Detected")).toBeInTheDocument();
    expect(api.state.dashboardCalls).toBe(2);
  });
});

describe("useChangePolling: interval and hidden tab (spec §10, Session 12)", () => {
  function changesApi(seconds = 30) {
    const calls = [];
    let version = 1;
    globalThis.fetch = vi.fn((url) => {
      calls.push(url);
      return json(200, { version, poll_seconds: seconds });
    });
    return { calls, bump: () => (version += 1) };
  }

  it("asks once at start, then every poll_seconds, and calls onChange only for a new version", async () => {
    vi.useFakeTimers();
    saveSession({ token: "tok", expiresAt: FUTURE(), user: BASE_USER });
    const api = changesApi(30);
    const onChange = vi.fn();
    renderHook(() => useChangePolling(onChange));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(api.calls).toEqual(["/api/changes"]);
    await act(() => vi.advanceTimersByTimeAsync(29_000));
    expect(api.calls).toHaveLength(1); // never every second
    await act(() => vi.advanceTimersByTimeAsync(1_000));
    expect(api.calls).toHaveLength(2);
    expect(onChange).not.toHaveBeenCalled(); // same version: values kept
    api.bump();
    await act(() => vi.advanceTimersByTimeAsync(30_000));
    expect(onChange).toHaveBeenCalledTimes(1);
  });

  it("stops while the tab is hidden and checks at once when it is visible again", async () => {
    vi.useFakeTimers();
    saveSession({ token: "tok", expiresAt: FUTURE(), user: BASE_USER });
    const api = changesApi(30);
    const onChange = vi.fn();
    renderHook(() => useChangePolling(onChange));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(api.calls).toHaveLength(1);
    act(() => setVisibility("hidden"));
    api.bump();
    await act(() => vi.advanceTimersByTimeAsync(10 * 60_000)); // ten minutes hidden
    expect(api.calls).toHaveLength(1); // no request while hidden
    act(() => setVisibility("visible"));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(api.calls).toHaveLength(2); // at once
    expect(onChange).toHaveBeenCalledTimes(1); // and the change is picked up
    await act(() => vi.advanceTimersByTimeAsync(30_000));
    expect(api.calls).toHaveLength(3); // polling resumed
  });

  it("checkNow asks at once (after the user's own action); failures keep polling", async () => {
    vi.useFakeTimers();
    saveSession({ token: "tok", expiresAt: FUTURE(), user: BASE_USER });
    let fail = true;
    const calls = [];
    globalThis.fetch = vi.fn((url) => {
      calls.push(url);
      return fail ? Promise.reject(new TypeError("Failed to fetch")) : json(200, { version: 7, poll_seconds: 30 });
    });
    const { result } = renderHook(() => useChangePolling(() => {}));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(calls).toHaveLength(1);
    await act(() => vi.advanceTimersByTimeAsync(FALLBACK_POLL_SECONDS * 1000)); // unknown interval: fallback
    expect(calls).toHaveLength(2);
    fail = false;
    await act(async () => {
      result.current();
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(calls).toHaveLength(3);
  });
});
