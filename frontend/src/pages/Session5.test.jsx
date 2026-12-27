import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App.jsx";
import { saveSession } from "../utils/session.js";

const USER = { id: 1, name: "Mohammed Ahmed", email: "admin@solarguard.com", avatar_url: null };
const FUTURE = () => new Date(Date.now() + 8 * 3600_000).toISOString();
const json = (status, body) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

const OPTIONS = {
  panel_count_min: 5, panel_count_max: 100, panel_watts: 550,
  locations: ["Amman", "Zarqa", "Irbid"], tariff_types: ["Subsidized", "Non-Subsidized"],
};
const settingsOut = (s) => ({ ...s, capacity_kwp: (s.panel_count * 550) / 1000, updated_at: null, options: OPTIONS });

const REPORT = {
  data_source: "demo", is_demo: true, generated_at: "2026-12-07T09:00:00Z",
  period: { kind: "last_n_days", days: 30, start: "2026-11-07", end: "2026-12-06" },
  empty: false, message: null,
  energy_production: { expected_kwh: 1650.4, actual_kwh: 1500.25, difference_kwh: 150.15, difference_pct: 9.1, direction: "lower" },
  analysis_results: {
    anomaly_detection: { total_detected_cases: 2, average_performance_drop_pct: 14.5, system_status: "Warning" },
    image_classification: { counts: { Clean: 3, Dusty: 1, "Bird Droppings": 1, "Physical Damage": 0, "Electrical Fault": 0 } },
  },
  losses_and_recommendations: {
    financial_loss_jod: 10.81, most_frequent_diagnosis: "Clean",
    recommendation: "The panel is in good condition and does not require any action.",
  },
  errors: {}, snapshot_id: "snap-1",
};
const EMPTY_REPORT = {
  ...REPORT, empty: true, message: "No data available for the selected period",
  energy_production: { expected_kwh: null, actual_kwh: null, difference_kwh: null, difference_pct: null, direction: null },
  analysis_results: {
    anomaly_detection: { total_detected_cases: null, average_performance_drop_pct: null, system_status: null },
    image_classification: { counts: null },
  },
  losses_and_recommendations: { financial_loss_jod: null, most_frequent_diagnosis: null, recommendation: null },
  snapshot_id: null,
};

function backend({ report = REPORT, reportStatus = 200, saveStatus = 200, down = false } = {}) {
  const state = { settings: { panel_count: 10, location: "Amman", tariff_type: "Subsidized" }, puts: [], reportBodies: [] };
  const fn = vi.fn((url, opts = {}) => {
    if (down) return Promise.reject(new TypeError("Failed to fetch"));
    if (url === "/api/auth/me") return json(200, USER);
    if (url === "/api/alerts") return json(200, { alerts: [], active_count: 0, error: null });
    if (url === "/api/settings/system" && (!opts.method || opts.method === "GET")) return json(200, settingsOut(state.settings));
    if (url === "/api/settings/system" && opts.method === "PUT") {
      const body = JSON.parse(opts.body);
      state.puts.push(body);
      if (saveStatus !== 200) return json(saveStatus, { detail: "Invalid settings." });
      state.settings = body;
      return json(200, settingsOut(body));
    }
    if (url === "/api/reports/generate" && opts.method === "POST") {
      state.reportBodies.push(JSON.parse(opts.body));
      if (reportStatus !== 200) return json(reportStatus, { detail: "boom" });
      return json(200, report);
    }
    return json(404, { detail: "Not Found" });
  });
  fn.state = state;
  return fn;
}

function renderAt(path) {
  saveSession({ token: "tok", expiresAt: FUTURE(), user: USER });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe("Settings: Solar System Settings (spec §9.7)", () => {
  it("loads the saved values and shows the capacity", async () => {
    globalThis.fetch = backend();
    renderAt("/settings");
    const panels = await screen.findByLabelText("Number of Solar Panels");
    await waitFor(() => expect(panels).toHaveValue("10"));
    expect(panels).toHaveAttribute("readonly");
    expect(screen.getByTestId("capacity")).toHaveValue("5.50 kWp");
    expect(screen.getByLabelText("Geographic Location")).toHaveValue("Amman");
    expect(screen.getByRole("radio", { name: "Subsidized" })).toBeChecked();
  });

  it("the arrows change panels and capacity at once and stop at the limits", async () => {
    const user = userEvent.setup();
    const api = backend();
    api.state.settings.panel_count = 6;
    globalThis.fetch = api;
    renderAt("/settings");
    const panels = await screen.findByLabelText("Number of Solar Panels");
    await waitFor(() => expect(panels).toHaveValue("6"));
    const down = screen.getByRole("button", { name: /decrease/i });
    await user.click(down);
    expect(panels).toHaveValue("5");
    expect(screen.getByTestId("capacity")).toHaveValue("2.75 kWp");
    expect(down).toBeDisabled();
    await user.click(screen.getByRole("button", { name: /increase/i }));
    expect(panels).toHaveValue("6");
    expect(screen.getByTestId("capacity")).toHaveValue("3.30 kWp");
    expect(api.state.puts).toHaveLength(0); // nothing is saved before Save Changes
  });

  it("disables the up arrow at the maximum", async () => {
    const api = backend();
    api.state.settings.panel_count = 100;
    globalThis.fetch = api;
    renderAt("/settings");
    const panels = await screen.findByLabelText("Number of Solar Panels");
    await waitFor(() => expect(panels).toHaveValue("100"));
    expect(screen.getByTestId("capacity")).toHaveValue("55.00 kWp");
    expect(screen.getByRole("button", { name: /increase/i })).toBeDisabled();
  });

  it("Save Changes sends the values and shows the success message", async () => {
    const user = userEvent.setup();
    const api = backend();
    globalThis.fetch = api;
    renderAt("/settings");
    const panels = await screen.findByLabelText("Number of Solar Panels");
    await waitFor(() => expect(panels).toHaveValue("10"));
    await user.click(screen.getByRole("button", { name: /increase/i }));
    await user.selectOptions(screen.getByLabelText("Geographic Location"), "Irbid");
    await user.click(screen.getByRole("radio", { name: "Non-Subsidized" }));
    const card = screen.getByTestId("card-solar-system");
    await user.click(within(card).getByRole("button", { name: "Save Changes" }));
    expect(await screen.findByText("Settings saved successfully. Expected energy was restored to the original baseline.")).toBeInTheDocument();
    expect(api.state.puts).toEqual([{ panel_count: 11, location: "Irbid", tariff_type: "Non-Subsidized" }]);
  });

  it("a rejected save shows the failure message", async () => {
    const user = userEvent.setup();
    globalThis.fetch = backend({ saveStatus: 422 });
    renderAt("/settings");
    const panels = await screen.findByLabelText("Number of Solar Panels");
    await waitFor(() => expect(panels).toHaveValue("10"));
    await user.click(within(screen.getByTestId("card-solar-system")).getByRole("button", { name: "Save Changes" }));
    expect(await screen.findByText("Failed to save settings. Please try again.")).toBeInTheDocument();
  });
});

// Profile photo, phone number and Save Changes became functional in the additional Phase 1 task
// (C56-C58; AccountSettings.test.jsx). Name editing and Change Password, postponed here in Phase 1,
// work since Session 12 and are tested in Session12.test.jsx.

describe("Reports: default Last 30 Days report (spec §9.6)", () => {
  it("generates the report on open and shows the three sections", async () => {
    const api = backend();
    globalThis.fetch = api;
    renderAt("/reports");
    expect(await screen.findByTestId("report-period-line")).toHaveTextContent("Report Period: November 7, 2026 – December 6, 2026");
    expect(api.state.reportBodies).toEqual([{ period: 30 }]);
    expect(screen.getByTestId("report-expected")).toHaveTextContent("1,650.40 kWh");
    expect(screen.getByTestId("report-actual")).toHaveTextContent("1,500.25 kWh");
    expect(screen.getByTestId("report-difference")).toHaveTextContent("150.15 kWh");
    expect(screen.getByTestId("report-difference")).toHaveTextContent("lower than expected (9.1%)");
    expect(screen.getByTestId("report-cases")).toHaveTextContent("2");
    expect(screen.getByTestId("report-average-drop")).toHaveTextContent("14.5%");
    expect(screen.getByTestId("report-status")).toHaveTextContent("Warning");
    expect(screen.getByTestId("count-Clean")).toHaveTextContent("3");
    expect(screen.getByTestId("count-Physical Damage")).toHaveTextContent("0");
    expect(screen.getByTestId("report-loss")).toHaveTextContent("10.81 JOD");
    expect(screen.getByTestId("report-diagnosis")).toHaveTextContent("Clean");
    expect(screen.getByTestId("report-recommendation")).toHaveTextContent("does not require any action");
    expect(screen.getByLabelText("From")).toHaveValue("07/11/2026");
    expect(screen.getByLabelText("To")).toHaveValue("06/12/2026");
    expect(screen.getByLabelText("From")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Download PDF" })).toBeEnabled();
  });

  it("higher production is shown with an up arrow", async () => {
    const report = { ...REPORT, energy_production: { expected_kwh: 100, actual_kwh: 102, difference_kwh: -2, difference_pct: -2, direction: "higher" } };
    globalThis.fetch = backend({ report });
    renderAt("/reports");
    expect(await screen.findByTestId("report-difference")).toHaveTextContent("2.00 kWh");
    expect(screen.getByTestId("report-difference")).toHaveTextContent("higher than expected (2.0%)");
    expect(screen.getByLabelText("up")).toBeInTheDocument();
  });

  it("a report without loss shows 0.00 JOD (no forced minimum, C71)", async () => {
    globalThis.fetch = backend({ report: { ...REPORT, losses_and_recommendations: { ...REPORT.losses_and_recommendations, financial_loss_jod: 0 } } });
    renderAt("/reports");
    expect(await screen.findByTestId("report-loss")).toHaveTextContent("0.00 JOD");
  });

  it("an empty period shows the no-data message, N/A and a disabled Download PDF", async () => {
    globalThis.fetch = backend({ report: EMPTY_REPORT });
    renderAt("/reports");
    expect(await screen.findByTestId("report-empty")).toHaveTextContent("No data available for the selected period");
    expect(screen.getByTestId("report-expected")).toHaveTextContent("N/A");
    expect(screen.getByTestId("count-Clean")).toHaveTextContent("N/A");
    expect(screen.getByTestId("report-diagnosis")).toHaveTextContent("N/A");
    expect(screen.getByTestId("report-loss")).toHaveTextContent("N/A"); // no data stays N/A, not 0.00
    expect(screen.getByRole("button", { name: "Download PDF" })).toBeDisabled();
    expect(screen.getByTestId("no-download")).toHaveTextContent("No report is available to download for this period.");
  });

  it("a failed generation shows the failure message and no numbers", async () => {
    globalThis.fetch = backend({ reportStatus: 500 });
    renderAt("/reports");
    expect(await screen.findByText("Failed to generate the report. Please try again.")).toBeInTheDocument();
    expect(screen.getByTestId("report-expected")).toHaveTextContent("N/A");
    expect(screen.queryByTestId("report-period-line")).not.toBeInTheDocument();
  });

  it("an unreachable server shows the connection message", async () => {
    globalThis.fetch = backend({ down: true });
    renderAt("/reports");
    expect(await screen.findAllByText(/Cannot connect to the server/i)).not.toHaveLength(0);
  });
});
