import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App.jsx";
import { saveSession } from "../utils/session.js";

const USER = { id: 1, name: "Mohammed Ahmed", email: "admin@solarguard.com", avatar_url: null };
const FUTURE = () => new Date(Date.now() + 8 * 3600_000).toISOString();

const ok = (data) => ({ data, error: null });

function dashboardBody(overrides = {}) {
  return {
    data_source: "demo",
    is_demo: true,
    cards: {
      system_status: ok({ kind: "current", status: "Normal / Clear", location: "Amman, Jordan", temperature_c: 12.5, is_day: true }),
      today_production: ok({ expected_kwh: 8.7318, actual_kwh: 8.32216, is_demo: true }),
      today_financial_loss: ok({ expected_kwh: 8.7318, actual_kwh: 8.32216, difference_kwh: -0.40964, loss_jod: 0.0294940, tariff_type: "Subsidized", is_demo: true }),
      monthly_summary: ok({ month: "2026-12", monthly_production_kwh: 12500.004, monthly_financial_loss_jod: 8.5, is_demo: true }),
      latest_alert: ok({
        id: "a1", source: "energy", priority: "Medium", title: "Performance Drop Alert",
        description: "Actual energy was 26.0% lower than expected on Dec 4, 2026.",
        created_at: "2026-11-16T11:30:00Z", is_demo: true,
      }),
      panel_condition_distribution: ok({
        total: 73,
        classes: [
          { class_name: "Clean", count: 25, percent: 34.24657 },
          { class_name: "Dusty", count: 10, percent: 13.69863 },
          { class_name: "Bird Droppings", count: 10, percent: 13.69863 },
          { class_name: "Physical Damage", count: 13, percent: 17.80822 },
          { class_name: "Electrical Fault", count: 15, percent: 20.54795 },
        ],
      }),
      ...overrides,
    },
  };
}

const DATES = ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"];

function energyBody(overrides = {}) {
  return {
    data_source: "demo",
    is_demo: true,
    period: { start: DATES[0], end: DATES[6] },
    days: DATES.map((date, i) => ({ date, expected_kwh: 35 + i, actual_kwh: 33 + i })),
    summary: { expected_kwh: 266, actual_kwh: 252, difference_kwh: 14, difference_pct: 5.263157, direction: "lower" },
    status: "Normal",
    error: null,
    ...overrides,
  };
}

function json(status, body) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

function backend({ dashboard = dashboardBody(), energy = energyBody(), down = false } = {}) {
  return vi.fn((url) => {
    if (down) return Promise.reject(new TypeError("Failed to fetch"));
    if (url === "/api/auth/me") return json(200, USER);
    if (url === "/api/dashboard") return json(200, dashboard);
    if (url === "/api/energy/last7days") return json(200, energy);
    return json(404, { detail: "Not Found" });
  });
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
  window.matchMedia = vi.fn().mockImplementation((q) => ({
    matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(),
  }));
});

describe("Dashboard (spec §9.2)", () => {
  it("Today's Production Performance: signed difference, arrow and colour, and the loss line (no minimum)", async () => {
    for (const [diff, loss, monthly, shownDiff, dir, shownLoss, shownMonthly] of [
      [2.6432, 0, 0, "+2.64 kWh", "up", "0.00 JOD", "0.00 JOD"],        // more than expected: no loss
      [0, 0, 4.2, "0.00 kWh", "up", "0.00 JOD", "4.20 JOD"],             // exactly as expected: green up, 0.00
      [-0.004, 0.0003, 4.2, "0.00 kWh", "up", "0.00 JOD", "4.20 JOD"],   // rounds to 0.00: no "-0.00", arrow agrees
      [-1.2345, 0.0889, 4.2, "-1.23 kWh", "down", "0.09 JOD", "4.20 JOD"],
      [-0.1, -0.5, 4.2, "-0.10 kWh", "down", "0.00 JOD", "4.20 JOD"],    // a negative loss is never shown
    ]) {
      vi.stubGlobal("fetch", backend({
        dashboard: dashboardBody({
          today_financial_loss: ok({ expected_kwh: 10, actual_kwh: 10 + diff, difference_kwh: diff, loss_jod: loss, tariff_type: "Subsidized", is_demo: true }),
          monthly_summary: ok({ month: "2026-12", monthly_production_kwh: 100, monthly_financial_loss_jod: monthly, is_demo: true }),
        }),
      }));
      const view = renderAt("/dashboard");
      const value = await screen.findByTestId("today-difference");
      expect(value).toHaveTextContent(shownDiff);
      expect(value.dataset.direction).toBe(dir);
      expect(value.className).toContain(dir === "up" ? "text-[#2b9a49]" : "text-[#d93025]");
      expect(within(value).getByLabelText(dir)).toBeInTheDocument();
      expect(screen.getByTestId("today-loss")).toHaveTextContent(shownLoss);
      expect(screen.getByTestId("monthly-loss")).toHaveTextContent(shownMonthly);
      expect(screen.getByText("Today's Production Performance")).toBeInTheDocument();
      expect(screen.queryByText("Today's Financial Loss")).toBeNull();
      view.unmount();
      sessionStorage.clear();
    }
  });

  it("shows every card with backend values, formatted", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/dashboard");
    expect(await screen.findByTestId("today-expected")).toHaveTextContent("8.73 kWh");
    expect(screen.getByTestId("today-actual")).toHaveTextContent("8.32 kWh");
    expect(screen.getByTestId("today-difference")).toHaveTextContent("-0.41 kWh");
    expect(screen.getByTestId("today-loss")).toHaveTextContent("0.03 JOD");
    expect(screen.getByTestId("monthly-production")).toHaveTextContent("12,500.00 kWh");
    expect(screen.getByTestId("monthly-loss")).toHaveTextContent("8.50 JOD");
    expect(within(screen.getByTestId("card-system-status")).getByText("Normal / Clear")).toBeInTheDocument();
    expect(screen.getByText("Monthly Production")).toBeInTheDocument();
    expect(screen.getByText("Monthly Financial Loss")).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/api/dashboard", expect.anything());
  });

  it("keeps the reference card order in two columns", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/dashboard");
    await screen.findByTestId("today-expected");
    const order = ["card-system-status", "card-today-production", "card-today-loss", "card-monthly-summary", "card-latest-alert", "card-panel-condition"];
    const els = order.map((id) => screen.getByTestId(id));
    for (let i = 1; i < els.length; i++) {
      expect(els[i - 1].compareDocumentPosition(els[i]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }
    expect(els[0].parentElement).toBe(els[3].parentElement);
    expect(els[4].parentElement).toBe(els[5].parentElement);
    expect(els[0].parentElement).not.toBe(els[4].parentElement);
  });

  it("latest alert: title, description, priority, Amman date/time, tint, View Details", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/dashboard");
    const card = await screen.findByTestId("card-latest-alert");
    expect(await within(card).findByText("Performance Drop Alert")).toBeInTheDocument();
    expect(within(card).getByText(/26\.0% lower than expected/)).toBeInTheDocument();
    expect(within(card).getByText("Medium Priority")).toBeInTheDocument();
    expect(within(card).getByTestId("alert-datetime")).toHaveTextContent("Nov 16, 2026 · 02:30 PM");
    expect(card).toHaveAttribute("data-priority", "Medium");
    expect(card.className).toContain("bg-[#ffe6cf]");
    await userEvent.click(within(card).getByRole("link", { name: /View Details/ }));
    expect(await screen.findByRole("heading", { name: "Alerts" })).toBeInTheDocument();
  });

  it.each([["High", "bg-[#fde3e1]"], ["Low", "bg-[#dfeafc]"]])("latest alert tint for %s", async (priority, cls) => {
    const body = dashboardBody();
    body.cards.latest_alert.data.priority = priority;
    vi.stubGlobal("fetch", backend({ dashboard: body }));
    renderAt("/dashboard");
    const card = await screen.findByTestId("card-latest-alert");
    await within(card).findByText(`${priority} Priority`);
    expect(card.className).toContain(cls);
  });

  it("no alert: No active alerts.", async () => {
    vi.stubGlobal("fetch", backend({ dashboard: dashboardBody({ latest_alert: ok(null) }) }));
    renderAt("/dashboard");
    expect(await screen.findByText("No active alerts.")).toBeInTheDocument();
  });

  it("doughnut: counts, one-decimal percentages and the centre total", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/dashboard");
    const legend = await screen.findByTestId("doughnut-legend");
    const rows = within(legend).getAllByRole("listitem").map((li) => li.textContent);
    expect(rows).toEqual([
      "Clean2534.2%", "Dusty1013.7%", "Bird Droppings1013.7%", "Physical Damage1317.8%", "Electrical Fault1520.5%",
    ]);
    expect(screen.getByTestId("doughnut-total")).toHaveTextContent("73");
    expect(screen.getByText("Total Training Images")).toBeInTheDocument();
  });

  it("doughnut empty: No inspection data available yet.", async () => {
    vi.stubGlobal("fetch", backend({ dashboard: dashboardBody({ panel_condition_distribution: ok(null) }) }));
    renderAt("/dashboard");
    expect(await screen.findByText("No inspection data available yet.")).toBeInTheDocument();
  });

  it("the ⋯ icon hides and restores the sidebar", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/dashboard");
    const btn = await screen.findByRole("button", { name: "Hide or show the sidebar" });
    const column = screen.getByTestId("sidebar-column");
    expect(column.className).toContain("w-[250px]");
    await userEvent.click(btn);
    expect(column.className).toContain("w-0");
    await userEvent.click(btn);
    expect(column.className).toContain("w-[250px]");
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("one failing card does not break the others", async () => {
    const body = dashboardBody({ today_production: { data: null, error: "Data could not be loaded." } });
    vi.stubGlobal("fetch", backend({ dashboard: body }));
    renderAt("/dashboard");
    const card = await screen.findByTestId("card-today-production");
    expect(await within(card).findByText("Data could not be loaded.")).toBeInTheDocument();
    expect(within(card).getAllByText("N/A")).toHaveLength(2);
    expect(screen.getByTestId("today-loss")).toHaveTextContent("0.03 JOD");
    expect(screen.getByTestId("doughnut-total")).toHaveTextContent("73");
  });

  it("unreachable backend: clear message, N/A values", async () => {
    vi.stubGlobal("fetch", backend({ down: true }));
    renderAt("/dashboard");
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot connect to the server. Please try again.");
    expect(screen.getByTestId("today-expected")).toHaveTextContent("N/A");
  });

  it("the status colour follows the weather (Session 14: no Critical in the System Status)", async () => {
    vi.stubGlobal("fetch", backend({ dashboard: dashboardBody({ system_status: ok({ kind: "current", status: "Rainy", location: "Amman, Jordan" }) }) }));
    renderAt("/dashboard");
    const card = await screen.findByTestId("card-system-status");
    expect(await within(card).findByText("Rainy")).toBeInTheDocument();
    expect(card.className).toContain("from-[#e2ecf9]");
    expect(within(card).queryByText("Critical")).toBeNull();
  });
});

describe("Energy Monitoring (spec §9.3)", () => {
  it("cards with totals and the difference wording", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/energy-monitoring");
    expect(await screen.findByTestId("expected-total")).toHaveTextContent("266.00 kWh");
    expect(screen.getByTestId("actual-total")).toHaveTextContent("252.00 kWh");
    expect(screen.getByTestId("difference-text")).toHaveTextContent("14.00 kWh lower than expected (5.3%)");
    expect(screen.getByLabelText("down")).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/api/energy/last7days", expect.anything());
  });

  it("higher than expected uses the up arrow", async () => {
    const summary = { expected_kwh: 100, actual_kwh: 102.5, difference_kwh: -2.5, difference_pct: -2.5, direction: "higher" };
    vi.stubGlobal("fetch", backend({ energy: energyBody({ summary }) }));
    renderAt("/energy-monitoring");
    expect(await screen.findByTestId("difference-text")).toHaveTextContent("2.50 kWh higher than expected (2.5%)");
    expect(screen.getByLabelText("up")).toBeInTheDocument();
    expect(screen.getByText("Actual production is 2.5% higher than expected.")).toBeInTheDocument();
  });

  it("chart: title, seven dates, axis label and legend", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/energy-monitoring");
    await screen.findByTestId("expected-total");
    const chart = screen.getByTestId("chart-card");
    expect(within(chart).getByText("Last 7 Days Comparison")).toBeInTheDocument();
    for (const label of ["Nov 30", "Dec 1", "Dec 2", "Dec 3", "Dec 4", "Dec 5", "Dec 6"]) {
      expect(within(chart).getByText(label)).toBeInTheDocument();
    }
    expect(within(chart).getByText("Energy (kWh)")).toBeInTheDocument();
    expect(within(chart).getByText("Expected")).toBeInTheDocument();
    expect(within(chart).getByText("Actual")).toBeInTheDocument();
  });

  it.each([
    ["Normal", "Performance is within normal range", "bg-[#d4e6fb]"],
    ["Warning", "Performance is below the expected range", "bg-[#fff0d1]"],
    ["Critical", "Critical performance drop detected", "bg-[#fde0dd]"],
  ])("banner for %s", async (status, title, cls) => {
    vi.stubGlobal("fetch", backend({ energy: energyBody({ status }) }));
    renderAt("/energy-monitoring");
    const banner = await screen.findByTestId("status-banner");
    expect(banner).toHaveTextContent(title);
    expect(banner).toHaveTextContent("Actual production is 5.3% lower than expected.");
    expect(banner.className).toContain(cls);
  });

  it("in line with expected", async () => {
    const summary = { expected_kwh: 100, actual_kwh: 100, difference_kwh: 0, difference_pct: 0, direction: "in_line" };
    vi.stubGlobal("fetch", backend({ energy: energyBody({ summary }) }));
    renderAt("/energy-monitoring");
    expect(await screen.findByText("Actual production is in line with expected.")).toBeInTheDocument();
  });

  it("no data: N/A cards, empty chart and the message", async () => {
    const energy = energyBody({ summary: null, status: null, days: DATES.map((date) => ({ date, expected_kwh: null, actual_kwh: null })) });
    vi.stubGlobal("fetch", backend({ energy }));
    renderAt("/energy-monitoring");
    expect(await screen.findByText("No energy data available yet.")).toBeInTheDocument();
    expect(screen.getByTestId("expected-total")).toHaveTextContent("N/A");
    expect(screen.getByTestId("actual-total")).toHaveTextContent("N/A");
    expect(screen.queryByTestId("status-banner")).toBeNull();
  });

  it("real data not available: shows the backend message, no numbers", async () => {
    const msg = "Real data is not available yet. It will be connected in Session 10.";
    vi.stubGlobal("fetch", backend({ energy: energyBody({ summary: null, status: null, error: msg, data_source: "real" }) }));
    renderAt("/energy-monitoring");
    expect(await screen.findByText(msg)).toBeInTheDocument();
    expect(screen.getByTestId("expected-total")).toHaveTextContent("N/A");
  });

  it("unreachable backend: clear message", async () => {
    vi.stubGlobal("fetch", backend({ down: true }));
    renderAt("/energy-monitoring");
    expect(await screen.findByRole("alert")).toHaveTextContent("Cannot connect to the server. Please try again.");
  });

  it("has no date picker or period options", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/energy-monitoring");
    await screen.findByTestId("expected-total");
    expect(document.querySelector("input, select")).toBeNull();
  });
});
