import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App.jsx";
import { saveSession } from "../utils/session.js";
import { fmtTempC } from "../utils/format.js";
import { SystemStatusCard } from "../components/dashboard/DashboardCards.jsx";

// Session 14/15: photo assessment on Panel Inspection (damage percentage, confidence, uncertain result, not a panel,
// Electrical Fault confirmation) and the System Status weather card.

const USER = { id: 1, name: "Mohammed Ahmed", email: "admin@solarguard.com", avatar_url: null };
const FUTURE = () => new Date(Date.now() + 8 * 3600_000).toISOString();
const json = (status, body) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

const VALID = {
  outcome: "valid", stored: true, inspection_id: 9, class_name: "Dusty", confidence: 97.3,
  recommendation: "Cleaning the panel to remove accumulated dust is recommended.", is_demo: false,
  created_at: "2026-12-20T10:00:00Z", alert: null, active_count: 3, duplicate: false, warning: null,
  affected_area: { pct: 83.4, method: "colour_dust", approximate: true, note: "Approximate estimate." },
  energy_impact: { kind: "applied", panel_loss_pct: 36.7, text: "Expected energy of this panel reduced by 36.7% from the day of this photo." },
  limitation: null, damage: { pct: 83, description: "83% of the panel surface is affected by dust." }, fault_confirmed: false,
};
const LIMITATION = "A photo shows only visible signs such as burn marks or discoloration.";
const FAULT = {
  ...VALID, class_name: "Electrical Fault", recommendation: "Electrical inspection is recommended.",
  affected_area: { pct: null, method: "not_estimated", approximate: false, note: "Not estimated." },
  energy_impact: { kind: "not_confirmed", panel_loss_pct: 0, text: "Expected energy is not reduced." },
  limitation: LIMITATION, damage: { pct: null, description: "Electrical fault detected." },
};

function backend(analyze) {
  const fn = vi.fn((url) => {
    if (url === "/api/auth/me") return json(200, USER);
    if (url === "/api/alerts") return json(200, { alerts: [], active_count: 3, error: null });
    if (url === "/api/changes") return json(200, { version: 1, poll_seconds: 30 });
    if (url === "/api/inspections/analyze") return analyze();
    if (url === "/api/inspections/9/confirm-fault") {
      return json(200, { ...FAULT, fault_confirmed: true, energy_impact: { kind: "confirmed_stopped", panel_loss_pct: 100, text: "" } });
    }
    return json(404, { detail: "Not Found" });
  });
  return fn;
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

async function analyse(fake) {
  vi.stubGlobal("fetch", fake);
  renderAt("/panel-inspection");
  await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("IMG_1.jpg"));
  await userEvent.click(screen.getByRole("button", { name: "Analyze Image" }));
}

describe("Panel Inspection: damage percentage and confidence (Session 15)", () => {
  it("shows Damage Percentage first, its fixed description, then the Confidence Score", async () => {
    await analyse(backend(() => json(200, VALID)));
    const card = await screen.findByTestId("result-card", {}, { timeout: 3000 });
    expect(screen.getByTestId("damage-pct")).toHaveTextContent("83%");
    expect(screen.getByTestId("damage-description").textContent).toBe("83% of the panel surface is affected by dust.");
    expect(screen.getByTestId("damage-estimate")).toHaveTextContent("Estimate");
    expect(screen.getByTestId("result-confidence")).toHaveTextContent("97.3%");   // the model confidence, separate
    // exact order: damage block, then the confidence block directly below it
    const damage = screen.getByTestId("result-damage");
    const confidence = screen.getByTestId("result-confidence-block");
    expect(damage.nextElementSibling).toBe(confidence);
    expect(damage.compareDocumentPosition(confidence) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(damage).getByText("Damage Percentage")).toBeInTheDocument();
    expect(within(confidence).getByText("Confidence Score")).toBeInTheDocument();
    // no other explanation is generated around the description
    expect(card).not.toHaveTextContent("Expected energy of this panel");
    expect(screen.queryByTestId("affected-area")).toBeNull();
  });

  it.each([
    ["Clean", { pct: 0, description: "No damage detected." }, "0%"],
    ["Bird Droppings", { pct: 6, description: "6% of the panel surface is affected by bird droppings." }, "6%"],
    ["Physical Damage", { pct: 47, description: "47% of the panel surface is physically damaged." }, "47%"],
  ])("%s uses its exact description", async (cls, damage, shown) => {
    await analyse(backend(() => json(200, { ...VALID, class_name: cls, damage })));
    expect(await screen.findByTestId("damage-pct", {}, { timeout: 3000 })).toHaveTextContent(shown);
    expect(screen.getByTestId("damage-description").textContent).toBe(damage.description);
    if (cls === "Clean") expect(screen.queryByTestId("damage-estimate")).toBeNull();
  });

  it("Electrical Fault: no percentage, the exact description, the photo limitation, and a confirmation", async () => {
    const fake = backend(() => json(200, FAULT));
    await analyse(fake);
    expect(await screen.findByTestId("damage-pct", {}, { timeout: 3000 })).toHaveTextContent("N/A");
    expect(screen.getByTestId("damage-description").textContent).toBe("Electrical fault detected.");
    expect(screen.getByTestId("fault-limitation")).toHaveTextContent(LIMITATION);
    expect(screen.queryByTestId("fault-confirmed")).toBeNull();
    await userEvent.click(screen.getByTestId("confirm-fault"));
    const dialog = screen.getByRole("alertdialog");
    expect(dialog).toHaveTextContent("verified independently");
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));  // Cancel changes nothing
    expect(fake.mock.calls.some(([u]) => u.includes("confirm-fault"))).toBe(false);
    await userEvent.click(screen.getByTestId("confirm-fault"));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Confirm" }));
    expect(await screen.findByTestId("fault-confirmed")).toHaveTextContent("Fault confirmed: panel stopped");
    const call = fake.mock.calls.find(([u]) => u === "/api/inspections/9/confirm-fault");
    expect(call[1].method).toBe("POST");
    expect(JSON.parse(call[1].body)).toEqual({ panel_stopped: true });
  });

  it("other classes cannot be confirmed as a fault", async () => {
    await analyse(backend(() => json(200, VALID)));
    await screen.findByTestId("result-card", {}, { timeout: 3000 });
    expect(screen.queryByTestId("confirm-fault")).toBeNull();
    expect(screen.queryByTestId("fault-limitation")).toBeNull();
  });

  it("the upload section and the result card share one card style and width", async () => {
    await analyse(backend(() => json(200, VALID)));
    const result = await screen.findByTestId("result-card", {}, { timeout: 3000 });
    const upload = screen.getByTestId("upload-card");
    const common = ["mt-6", "rounded-[22px]", "p-5", "sm:p-6", "ring-1", "shadow-[0_6px_20px_rgba(20,40,75,0.08)]"];
    for (const c of common) {
      expect(upload.className.split(" ")).toContain(c);
      expect(result.className.split(" ")).toContain(c);
    }
    expect(result.parentElement.className).toBe("");  // no narrower column wrapper around the result card
    expect(result.className).not.toContain("md:col-start-1");
  });

  it("an uncertain result is shown with its warning, without the green result card or a damage value", async () => {
    const warning = "The photo could not be classified with enough confidence. The result was not saved; please take a clearer, closer photo of the panel surface.";
    await analyse(backend(() => json(200, {
      ...VALID, outcome: "uncertain", stored: false, inspection_id: null, class_name: "Bird Droppings", confidence: 48.2,
      recommendation: null, warning, affected_area: null, energy_impact: null, damage: null,
    })));
    const card = await screen.findByTestId("uncertain-card", {}, { timeout: 3000 });
    expect(card).toHaveTextContent("Uncertain Result");
    expect(card).toHaveTextContent("Most likely condition: Bird Droppings");
    expect(screen.getByTestId("result-confidence")).toHaveTextContent("48.2%");
    expect(screen.getByTestId("uncertain-warning")).toHaveTextContent(warning);
    expect(screen.queryByTestId("result-card")).toBeNull();
    expect(screen.queryByTestId("damage-pct")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Analyze Another Image" }));
    expect(screen.getByText("No image selected")).toBeInTheDocument();
  });

  it("a photo without a panel shows the server's message and keeps the photo", async () => {
    const msg = "No solar panel could be recognised in this photo. Please upload a clear photo of the panel surface.";
    await analyse(backend(() => json(422, { detail: msg })));
    expect(await screen.findByTestId("failure-card", {}, { timeout: 3000 })).toHaveTextContent(msg);
    expect(screen.getByTestId("preview")).toBeInTheDocument();
  });
});

// Session 14: the Dashboard System Status card shows the weather (three statuses, never Critical).
describe("System Status weather card", () => {
  const show = (data) => render(<SystemStatusCard card={{ data, error: null }} />);
  const base = { location: "Amman, Jordan", temperature_c: 12.5, is_day: true, fetched_at: "2026-12-20T08:00:00Z" };

  it.each([
    ["Normal / Clear", "from-[#fff4d4]", "weather-fx-clear"],
    ["Cloudy", "from-[#eef2f6]", "weather-fx-cloudy"],
    ["Rainy", "from-[#e2ecf9]", "weather-fx-rainy"],
  ])("%s has its own background, icon and effect", (status, bg, fx) => {
    show({ ...base, kind: "current", status });
    const card = screen.getByTestId("card-system-status");
    expect(screen.getByTestId("weather-status")).toHaveTextContent(status);
    expect(card.className).toContain(bg);
    expect(card.dataset.weather).toBe(status);
    expect(screen.getByTestId(fx)).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByTestId("weather-source")).toHaveTextContent("Current weather · Amman, Jordan · 12.5 °C");
    expect(within(card).getByText("System Status")).toBeInTheDocument();
  });

  it("a clear night shows the moon style", () => {
    show({ ...base, kind: "current", status: "Normal / Clear", is_day: false });
    expect(screen.getByTestId("card-system-status").className).toContain("from-[#e7ebf8]");
    expect(screen.queryByTestId("weather-fx-clear")).toBeNull();
  });

  it("a saved result is labelled as last saved, with its time", () => {
    show({ ...base, kind: "saved", status: "Cloudy" });
    const src = screen.getByTestId("weather-source");
    expect(src).toHaveTextContent("Last saved weather (Dec 20, 2026, 11:00 AM)");
    expect(src).toHaveTextContent("weather service unreachable");
    expect(src).not.toHaveTextContent("Current weather");
  });

  it("a historical record is never presented as current weather", () => {
    show({ kind: "historical", status: "Rainy", location: "Amman, Jordan", historical_date: "2025-12-20", temperature_c: 9 });
    const src = screen.getByTestId("weather-source");
    expect(src).toHaveTextContent("Historical record (Dec 20, 2025) · Amman, Jordan · not current weather");
    expect(src).not.toHaveTextContent("Current weather");
  });

  it("unavailable weather shows N/A and a plain message", () => {
    show({ kind: "unavailable", status: null, location: "Amman, Jordan" });
    expect(screen.getByTestId("weather-status")).toHaveTextContent("N/A");
    expect(screen.getByTestId("weather-source")).toHaveTextContent("Weather information unavailable");
    expect(screen.getByTestId("card-system-status").className).toContain("bg-white");
  });

  it("an unknown status (such as the old Critical) is never styled or shown as a weather status", () => {
    show({ kind: "current", status: "Critical", location: "Amman, Jordan" });
    expect(screen.getByTestId("card-system-status").className).not.toContain("#fde2e0");
    expect(screen.getByTestId("card-system-status").className).toContain("bg-white");
    expect(screen.queryByText("Critical")).toBeNull();
    expect(screen.getByTestId("weather-status")).toHaveTextContent("N/A");
  });

  it("formats temperatures with one decimal", () => {
    expect(fmtTempC(9)).toBe("9.0 °C");
    expect(fmtTempC(-0.04)).toBe("0.0 °C");
    expect(fmtTempC(null)).toBe("N/A");
  });
});
