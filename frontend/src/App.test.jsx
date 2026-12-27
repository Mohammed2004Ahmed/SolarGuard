import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "./App.jsx";
import { saveSession } from "./utils/session.js";

const USER = { id: 1, name: "Mohammed Ahmed", email: "admin@solarguard.com", avatar_url: null };
const FUTURE = () => new Date(Date.now() + 8 * 3600_000).toISOString();

function json(status, body) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

/** Minimal fake of the Session 1 backend. */
function fakeBackend() {
  return vi.fn((url, opts = {}) => {
    if (url === "/api/auth/login") {
      const { email, password } = JSON.parse(opts.body);
      if (email.toLowerCase() === "admin@solarguard.com" && password === "123456") {
        return json(200, { access_token: "tok", token_type: "bearer", expires_at: FUTURE(), user: USER });
      }
      return json(401, { detail: "Invalid email or password." });
    }
    if (url === "/api/auth/me") {
      return opts.headers?.Authorization === "Bearer tok" ? json(200, USER) : json(401, { detail: "Not authenticated." });
    }
    return json(404, { detail: "Not Found" });
  });
}

function renderAt(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

function signIn() {
  saveSession({ token: "tok", expiresAt: FUTURE(), user: USER });
}

beforeEach(() => {
  vi.stubGlobal("fetch", fakeBackend());
  window.matchMedia = vi.fn().mockImplementation((q) => ({
    matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(),
  }));
});

describe("Login (spec §9.1)", () => {
  it("opens on Login with no messages", () => {
    renderAt("/");
    expect(screen.getByPlaceholderText("Email Address")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Password")).toHaveAttribute("type", "password");
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("Remember Me")).toBeInTheDocument();
    expect(screen.getByText("Forgot Password?")).toBeInTheDocument();
    expect(screen.getByText("Don't have an account?")).toBeInTheDocument();
    expect(screen.getByText("Register")).toBeInTheDocument();
  });

  it("shows the field messages under the fields", async () => {
    renderAt("/login");
    await userEvent.click(screen.getByRole("button", { name: "Login" }));
    expect(screen.getByText("Email is required.")).toBeInTheDocument();
    expect(screen.getByText("Password is required.")).toBeInTheDocument();
    await userEvent.type(screen.getByPlaceholderText("Email Address"), "admin");
    await userEvent.type(screen.getByPlaceholderText("Password"), "123456");
    await userEvent.click(screen.getByRole("button", { name: "Login" }));
    expect(screen.getByText("Please enter a valid email address.")).toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("shows Invalid email or password. for wrong credentials", async () => {
    renderAt("/login");
    await userEvent.type(screen.getByPlaceholderText("Email Address"), "admin@solarguard.com");
    await userEvent.type(screen.getByPlaceholderText("Password"), "wrong{Enter}"); // Enter submits
    expect(await screen.findByText("Invalid email or password.")).toBeInTheDocument();
  });

  it("toggles password visibility; open eye = visible, closed eye = hidden", async () => {
    renderAt("/login");
    const pw = screen.getByPlaceholderText("Password");
    // Hidden by default: closed eye.
    expect(pw).toHaveAttribute("type", "password");
    expect(screen.getByTestId("eye-closed")).toBeInTheDocument();
    expect(screen.queryByTestId("eye-open")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(pw).toHaveAttribute("type", "text");
    expect(screen.getByTestId("eye-open")).toBeInTheDocument();
    expect(screen.queryByTestId("eye-closed")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Hide password" }));
    expect(pw).toHaveAttribute("type", "password");
    expect(screen.getByTestId("eye-closed")).toBeInTheDocument();
    expect(screen.queryByTestId("eye-open")).toBeNull();
  });

  it("Forgot Password and Register only show the message", async () => {
    renderAt("/login");
    await userEvent.click(screen.getByText("Forgot Password?"));
    expect(screen.getByRole("status")).toHaveTextContent("This feature is under development.");
    await userEvent.click(screen.getByText("Register"));
    expect(screen.getByRole("status")).toHaveTextContent("This feature is under development.");
    expect(screen.getByPlaceholderText("Email Address")).toBeInTheDocument(); // still on Login
  });

  it("correct credentials (case-insensitive email) go straight to Dashboard", async () => {
    renderAt("/login");
    await userEvent.type(screen.getByPlaceholderText("Email Address"), "ADMIN@solarguard.com");
    await userEvent.type(screen.getByPlaceholderText("Password"), "123456");
    await userEvent.click(screen.getByRole("button", { name: "Login" }));
    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(screen.getByText("Real-Time Monitoring & Insights")).toBeInTheDocument();
    expect(JSON.parse(sessionStorage.getItem("solarguard.session")).token).toBe("tok");
  });
});

describe("Shell (spec §8)", () => {
  it("redirects internal routes to Login without a session", () => {
    renderAt("/settings");
    expect(screen.getByPlaceholderText("Email Address")).toBeInTheDocument();
  });

  it("sidebar has the items in order, divider, and only the current page highlighted", async () => {
    signIn();
    renderAt("/energy-monitoring");
    const nav = screen.getByRole("navigation", { name: "Main navigation" });
    const labels = within(nav).getAllByRole("link").map((a) => a.textContent);
    expect(labels).toEqual(["Dashboard", "Energy Monitoring", "Panel Inspection", "Alerts", "Reports", "Settings"]);
    expect(within(nav).getByRole("button", { name: "Logout" })).toBeInTheDocument();
    expect(within(nav).getByRole("separator")).toBeInTheDocument();
    const active = within(nav).getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page");
    expect(active.map((a) => a.textContent)).toEqual(["Energy Monitoring"]);
    expect(nav).not.toHaveTextContent("Active");
    // No tagline in the sidebar ("Monitor • Detect • Protect"; "Monitor" also occurs in "Energy Monitoring").
    expect(nav).not.toHaveTextContent("Detect");
    expect(nav).not.toHaveTextContent("Protect");
  });

  it.each([
    ["/dashboard", "Dashboard", "Real-Time Monitoring & Insights"],
    ["/energy-monitoring", "Energy Monitoring", "Track and compare solar energy production"],
    ["/panel-inspection", "Panel Inspection", "Upload a photo of your solar panel and let AI analyze its condition"],
    ["/alerts", "Alerts", "Stay informed about any issues with your solar panels"],
    ["/reports", "Reports", "View and analyze your solar system performance and insights"],
    ["/settings", "Settings", "Manage your account and solar system preferences"],
  ])("%s shows its title and description below the top bar", (path, title, description) => {
    signIn();
    renderAt(path);
    const main = screen.getByRole("main");
    expect(within(main).getByRole("heading", { name: title })).toBeInTheDocument();
    expect(within(main).getByText(description)).toBeInTheDocument();
  });

  it("navigates between pages through the sidebar", async () => {
    signIn();
    renderAt("/dashboard");
    await userEvent.click(screen.getByRole("link", { name: "Reports" }));
    expect(screen.getByRole("heading", { name: "Reports" })).toBeInTheDocument();
  });

  it("top bar: name from the backend, no email, bell opens Alerts, no badge without a count", async () => {
    signIn();
    renderAt("/dashboard");
    expect(await screen.findByTestId("user-name")).toHaveTextContent("Mohammed Ahmed");
    expect(screen.queryByText("admin@solarguard.com")).toBeNull();
    expect(screen.queryByTestId("bell-badge")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Alerts" }));
    expect(screen.getByRole("heading", { name: "Alerts" })).toBeInTheDocument();
  });

  it("About and Help only show the message", async () => {
    signIn();
    renderAt("/settings");
    for (const item of ["About", "Help"]) {
      await userEvent.click(screen.getByRole("button", { expanded: false }));
      await userEvent.click(screen.getByRole("menuitem", { name: item }));
      expect(screen.getByRole("status")).toHaveTextContent("This feature is under development.");
      expect(screen.getByRole("heading", { name: "Settings" })).toBeInTheDocument();
    }
  });

  it("the menu button hides and shows the sidebar", async () => {
    signIn();
    renderAt("/dashboard");
    const column = screen.getByTestId("sidebar-column");
    expect(column).toHaveClass("w-[250px]");
    await userEvent.click(screen.getByRole("button", { name: "Toggle sidebar" }));
    expect(column).toHaveClass("w-0");
    await userEvent.click(screen.getByRole("button", { name: "Toggle sidebar" }));
    expect(column).toHaveClass("w-[250px]");
  });

  it("Logout: Cancel stays, OK clears the session and returns to Login", async () => {
    signIn();
    renderAt("/alerts");
    await userEvent.click(screen.getByRole("button", { name: "Logout" }));
    const dialog = screen.getByRole("alertdialog");
    expect(dialog).toHaveTextContent("Are you sure you want to log out?");
    expect(within(dialog).getAllByRole("button").map((b) => b.textContent)).toEqual(["OK", "Cancel"]);
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByRole("heading", { name: "Alerts" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Logout" }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "OK" }));
    expect(screen.getByPlaceholderText("Email Address")).toBeInTheDocument();
    expect(sessionStorage.getItem("solarguard.session")).toBeNull();
  });

  it("a 401 from the backend clears the session and returns to Login", async () => {
    saveSession({ token: "stale", expiresAt: FUTURE(), user: USER });
    renderAt("/dashboard");
    await waitFor(() => expect(screen.getByPlaceholderText("Email Address")).toBeInTheDocument());
    expect(sessionStorage.getItem("solarguard.session")).toBeNull();
  });

  it("backend unreachable on login shows the connection message", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))));
    renderAt("/login");
    await userEvent.type(screen.getByPlaceholderText("Email Address"), "admin@solarguard.com");
    await userEvent.type(screen.getByPlaceholderText("Password"), "123456{Enter}");
    expect(await screen.findByText("Cannot connect to the server. Please try again.")).toBeInTheDocument();
  });
});
