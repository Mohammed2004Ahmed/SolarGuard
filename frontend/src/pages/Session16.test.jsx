import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App.jsx";
import { saveSession } from "../utils/session.js";

// Session 16: the inspected panel is chosen on Panel Inspection, the result names it, the recommendation sits directly
// below the damage percentage (only when the server gives one), and Energy Monitoring shows today so far.

const USER = { id: 1, name: "Mohammed Ahmed", email: "admin@solarguard.com", avatar_url: null };
const FUTURE = () => new Date(Date.now() + 8 * 3600_000).toISOString();
const json = (status, body) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

const RESULT = {
  outcome: "valid", stored: true, inspection_id: 12, class_name: "Physical Damage", confidence: 99.1,
  recommendation: "Technician inspection required.", panel_number: 7, is_demo: false,
  created_at: "2026-12-26T10:00:00Z", alert: null, active_count: 4, duplicate: false, warning: null,
  affected_area: { pct: 53.4, method: "pattern_cracks", approximate: true, note: "Approximate." },
  energy_impact: { kind: "applied", panel_loss_pct: 55.1, text: "" },
  limitation: null, damage: { pct: 53, description: "53% of the panel surface is physically damaged." },
  fault_confirmed: false,
};

const SETTINGS = { panel_count: 20, capacity_kwp: 11, location: "Amman, Jordan", tariff_type: "Subsidized" };

function backend(analyze, extra = {}) {
  return vi.fn((url) => {
    if (url === "/api/auth/me") return json(200, USER);
    if (url === "/api/alerts") return json(200, { alerts: [], active_count: 3, error: null });
    if (url === "/api/changes") return json(200, { version: 1, poll_seconds: 30 });
    if (url === "/api/settings/system") return json(200, SETTINGS);
    if (url === "/api/inspections/analyze") return analyze();
    if (extra[url]) return json(200, extra[url]);
    return json(404, { detail: "Not Found" });
  });
}

function renderAt(path) {
  saveSession({ token: "tok", expiresAt: FUTURE(), user: USER });
  return render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);
}

const jpeg = (name) => new File([new Uint8Array(2048)], name, { type: "image/jpeg" });

beforeEach(() => {
  window.matchMedia = vi.fn().mockImplementation((q) => ({ matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  URL.createObjectURL = vi.fn(() => "blob:preview");
  URL.revokeObjectURL = vi.fn();
});

describe("Panel Inspection: the inspected panel (Session 16)", () => {
  it("lists the panels from System Settings and sends the chosen panel number", async () => {
    const fake = backend(() => json(200, RESULT));
    vi.stubGlobal("fetch", fake);
    renderAt("/panel-inspection");
    const select = await screen.findByTestId("panel-select");
    await vi.waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(20));
    expect(select).toHaveValue("1");                                  // panel 1 until another one is chosen
    await userEvent.selectOptions(select, "7");
    await userEvent.upload(screen.getByTestId("gallery-input"), jpeg("IMG_7.jpg"));
    await userEvent.click(screen.getByRole("button", { name: "Analyze Image" }));
    expect(await screen.findByTestId("result-panel", {}, { timeout: 3000 })).toHaveTextContent("Panel 7");
    const call = fake.mock.calls.find(([u]) => u === "/api/inspections/analyze");
    expect(call[1].body.get("panel_number")).toBe("7");
  });

  it("shows the recommendation directly below the damage percentage", async () => {
    vi.stubGlobal("fetch", backend(() => json(200, RESULT)));
    renderAt("/panel-inspection");
    await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("IMG_1.jpg"));
    await userEvent.click(screen.getByRole("button", { name: "Analyze Image" }));
    const rec = await screen.findByTestId("result-recommendation", {}, { timeout: 3000 });
    expect(rec).toHaveTextContent("Recommendation: Technician inspection required.");
    expect(screen.getByTestId("damage-description").nextElementSibling).toBe(rec);   // directly below
    expect(within(screen.getByTestId("result-damage")).getByTestId("result-recommendation")).toBe(rec);
    expect(screen.getByTestId("result-damage").nextElementSibling).toBe(screen.getByTestId("result-confidence-block"));
  });

  it("shows no recommendation when the server gives none (5 % or less, Clean)", async () => {
    vi.stubGlobal("fetch", backend(() => json(200, {
      ...RESULT, class_name: "Dusty", recommendation: null,
      damage: { pct: 5, description: "5% of the panel surface is affected by dust." },
    })));
    renderAt("/panel-inspection");
    await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("IMG_1.jpg"));
    await userEvent.click(screen.getByRole("button", { name: "Analyze Image" }));
    expect(await screen.findByTestId("damage-pct", {}, { timeout: 3000 })).toHaveTextContent("5%");
    expect(screen.queryByTestId("result-recommendation")).toBeNull();
  });
});

describe("Energy Monitoring: today so far (Session 16)", () => {
  it("shows today's expected and actual energy, the same values as the Dashboard", async () => {
    const week = {
      data_source: "real", is_demo: false, generated_at: "2026-12-26T10:00:00Z",
      period: { start: "2026-12-19", end: "2026-12-25" }, settings: { panel_count: 20, capacity_kwp: 11 },
      days: [{ date: "2026-12-25", expected_kwh: 40.0, actual_kwh: 39.0 }],
      summary: { expected_kwh: 40.0, actual_kwh: 39.0, difference_kwh: 1.0, difference_pct: 2.5, direction: "lower" },
      status: "Normal", error: null,
      today: { date: "2026-12-26", expected_kwh: 16.5910, actual_kwh: 17.4795 },
    };
    vi.stubGlobal("fetch", backend(() => json(500, {}), { "/api/energy/last7days": week }));
    renderAt("/energy-monitoring");
    expect(await screen.findByTestId("expected-today")).toHaveTextContent("Today so far: 16.59 kWh");
    expect(screen.getByTestId("actual-today")).toHaveTextContent("Today so far: 17.48 kWh");
    expect(screen.getByTestId("expected-total")).toHaveTextContent("40.00 kWh");    // the 7 closed days, unchanged
  });
});
