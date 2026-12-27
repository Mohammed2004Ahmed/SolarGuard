import { describe, expect, it, vi, beforeEach } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App.jsx";
import { saveSession } from "../utils/session.js";

const USER = { id: 1, name: "Mohammed Ahmed", email: "admin@solarguard.com", avatar_url: null };
const FUTURE = () => new Date(Date.now() + 8 * 3600_000).toISOString();
const json = (status, body) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

const ALERT = (id, priority, title, created_at) => ({
  id, source: "image", priority, title, description: `${title} description.`,
  recommendation: `${title} recommendation.`, created_at, is_demo: true,
});

function makeAlerts() {
  return [
    ALERT("a3", "High", "Physical Damage Detected", "2026-11-16T11:30:00Z"),
    ALERT("a2", "Medium", "Performance Drop Alert", "2026-11-15T06:15:00Z"),
    ALERT("a1", "Low", "Minor Performance Drop", "2026-11-14T15:20:00Z"),
  ];
}

// The backend draws a new demonstration confidence (88.0-98.0) for every analysis (C59); the fake
// backend hands out these values in turn, so each analysis gets a different number.
const CONFIDENCES = [91.4, 96.2, 88, 98, 93.7];
const RECOMMENDATION = {
  Dusty: "Cleaning the panel to remove accumulated dust is recommended.",
  Clean: "The panel is in good condition and does not require any action.",
};

/** A small fake backend with state: alerts can be deleted, analyses add alerts. */
function backend({ alerts = makeAlerts(), alertsStatus = 200, deleteStatus = 200, down = false } = {}) {
  const state = { alerts: [...alerts], analyzeCalls: [], confidences: [...CONFIDENCES] };
  const fn = vi.fn((url, opts = {}) => {
    if (down) return Promise.reject(new TypeError("Failed to fetch"));
    if (url === "/api/auth/me") return json(200, USER);
    if (url === "/api/alerts" && (!opts.method || opts.method === "GET")) {
      if (alertsStatus !== 200) return json(alertsStatus, { detail: "boom" });
      return json(200, { alerts: state.alerts, active_count: state.alerts.length, error: null });
    }
    if (url.startsWith("/api/alerts/") && opts.method === "DELETE") {
      if (deleteStatus !== 200) return json(deleteStatus, { detail: "Alert not found." });
      const id = decodeURIComponent(url.split("/").pop());
      state.alerts = state.alerts.filter((a) => a.id !== id);
      return json(200, { deleted: id, active_count: state.alerts.length });
    }
    if (url === "/api/inspections/analyze") {
      const file = opts.body.get("file");
      state.analyzeCalls.push({ name: file.name, requestId: opts.body.get("request_id"), contentType: opts.headers["Content-Type"] });
      const lower = file.name.toLowerCase();
      const cls = lower.includes("dust") ? "Dusty" : lower.includes("clean") ? "Clean" : null;
      if (!cls) return json(422, { detail: "Analysis failed. Please try again." });
      let alert = null;
      if (cls !== "Clean") {
        alert = ALERT(`n${state.alerts.length}`, "Medium", "Panel Dust Accumulation Detected", new Date().toISOString());
        state.alerts = [alert, ...state.alerts];
      }
      return json(200, {
        inspection_id: 7, class_name: cls, confidence: state.confidences.shift(), recommendation: RECOMMENDATION[cls],
        is_demo: true, alert, active_count: state.alerts.length, duplicate: false,
      });
    }
    if (url === "/api/dashboard") return json(200, { cards: {} });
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

const jpeg = (name, size = 2048) => new File([new Uint8Array(size)], name, { type: "image/jpeg" });

beforeEach(() => {
  window.matchMedia = vi.fn().mockImplementation((q) => ({
    matches: false, media: q, addEventListener: vi.fn(), removeEventListener: vi.fn(),
  }));
  URL.createObjectURL = vi.fn(() => "blob:preview");
  URL.revokeObjectURL = vi.fn();
});

const bell = () => screen.queryByTestId("bell-badge");

describe("Panel Inspection (spec §9.4)", () => {
  it("initial state: two source buttons and the empty frame only", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/panel-inspection");
    expect(await screen.findByRole("button", { name: "Take Photo" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Choose from Gallery" })).toBeInTheDocument();
    expect(screen.getByText("No image selected")).toBeInTheDocument();
    for (const name of ["Replace", "Delete", "Analyze Image"]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.getByTestId("camera-input")).toHaveAttribute("capture", "environment");
    expect(screen.getByTestId("camera-input")).toHaveAttribute("accept", "image/*");
  });

  it("choosing a photo shows the preview and buttons, and does not analyze by itself", async () => {
    const fake = backend();
    vi.stubGlobal("fetch", fake);
    renderAt("/panel-inspection");
    await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("Dusty 1.jpeg"));
    expect(screen.getByTestId("preview")).toHaveAttribute("src", "blob:preview");
    for (const name of ["Replace", "Delete", "Analyze Image"]) expect(screen.getByRole("button", { name })).toBeEnabled();
    await new Promise((r) => setTimeout(r, 50));
    expect(fake.state.analyzeCalls).toHaveLength(0);
  });

  it("analyze: loading card with disabled buttons, then the Dusty result; the bell rises", async () => {
    const fake = backend();
    vi.stubGlobal("fetch", fake);
    renderAt("/panel-inspection");
    await waitFor(() => expect(bell()).toHaveTextContent("3"));
    await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("Dusty 1.jpeg"));
    await userEvent.click(screen.getByRole("button", { name: "Analyze Image" }));
    const loading = screen.getByTestId("loading-card");
    expect(loading).toHaveTextContent("Analyzing Image...");
    expect(loading).toHaveTextContent("Please wait while our AI model processes the image");
    for (const name of ["Take Photo", "Choose from Gallery", "Replace", "Delete", "Analyze Image"]) {
      expect(screen.getByRole("button", { name })).toBeDisabled();
    }
    const card = await screen.findByTestId("result-card", {}, { timeout: 3000 });
    expect(screen.queryByTestId("loading-card")).toBeNull();
    expect(within(card).getByText("Classification")).toBeInTheDocument();
    expect(screen.getByTestId("result-class")).toHaveTextContent("Dusty");
    expect(within(card).getByText("Confidence Score")).toBeInTheDocument();
    expect(screen.getByTestId("result-confidence")).toHaveTextContent("91.4%");
    expect(screen.getByTestId("result-recommendation")).toHaveTextContent("Recommendation: Cleaning the panel to remove accumulated dust is recommended.");
    expect(screen.getByTestId("result-thumbnail")).toHaveAttribute("src", "blob:preview");
    expect(bell()).toHaveTextContent("4");
    const call = fake.state.analyzeCalls[0];
    expect(call.name).toBe("Dusty 1.jpeg");
    expect(call.requestId).toMatch(/^[A-Za-z0-9-]{8,64}$/);
    expect(call.contentType).toBeUndefined(); // multipart boundary is set by the browser
  });

  it("Analyze Another Image returns to the initial state", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/panel-inspection");
    await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("clean_1.jpg"));
    await userEvent.click(screen.getByRole("button", { name: "Analyze Image" }));
    await screen.findByTestId("result-card", {}, { timeout: 3000 });
    expect(screen.getByTestId("result-class")).toHaveTextContent("Clean");
    await userEvent.click(screen.getByRole("button", { name: "Analyze Another Image" }));
    expect(screen.queryByTestId("result-card")).toBeNull();
    expect(screen.queryByTestId("preview")).toBeNull();
    expect(screen.getByText("No image selected")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Analyze Image" })).toBeNull();
  });

  it("every new analysis shows the new confidence from the server, with one decimal (C59)", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/panel-inspection");
    const shown = [];
    for (const name of ["Dusty 1.jpeg", "clean_2.jpg", "Dusty 3.jpeg", "clean_4.jpg"]) {
      await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg(name));
      await userEvent.click(screen.getByRole("button", { name: "Analyze Image" }));
      await screen.findByTestId("result-card", {}, { timeout: 3000 });
      shown.push(screen.getByTestId("result-confidence").textContent);
      await userEvent.click(screen.getByRole("button", { name: "Analyze Another Image" }));
    }
    expect(shown).toEqual(["91.4%", "96.2%", "88.0%", "98.0%"]);
  });

  it("a clean photo does not raise the bell", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/panel-inspection");
    await waitFor(() => expect(bell()).toHaveTextContent("3"));
    await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("Clean 4.jpeg"));
    await userEvent.click(screen.getByRole("button", { name: "Analyze Image" }));
    await screen.findByTestId("result-card", {}, { timeout: 3000 });
    expect(bell()).toHaveTextContent("3");
  });

  it("a name without a keyword: Analysis failed, image kept, buttons usable again", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/panel-inspection");
    await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("IMG_2041.jpg"));
    await userEvent.click(screen.getByRole("button", { name: "Analyze Image" }));
    expect(await screen.findByTestId("failure-card", {}, { timeout: 3000 })).toHaveTextContent("Analysis failed. Please try again.");
    expect(screen.queryByTestId("result-card")).toBeNull();
    expect(screen.getByTestId("preview")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Analyze Image" })).toBeEnabled();
  });

  it.each([
    ["a GIF", new File([new Uint8Array(10)], "dusty.gif", { type: "image/gif" })],
    ["a text file", new File(["hello"], "dusty.txt", { type: "text/plain" })],
    ["a file over 10 MB", jpeg("dusty_big.jpg", 10 * 1024 * 1024 + 1)],
  ])("rejects %s with the upload message", async (_label, file) => {
    vi.stubGlobal("fetch", backend());
    renderAt("/panel-inspection");
    fireEvent.change(await screen.findByTestId("gallery-input"), { target: { files: [file] } });
    expect(screen.getByRole("alert")).toHaveTextContent("Please select a valid image file (JPG, PNG or WEBP, up to 10 MB).");
    expect(screen.queryByTestId("preview")).toBeNull();
  });

  it("accepts PNG and WEBP", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/panel-inspection");
    for (const type of ["image/png", "image/webp"]) {
      fireEvent.change(await screen.findByTestId("gallery-input"), { target: { files: [new File([new Uint8Array(8)], "x", { type })] } });
      expect(screen.getByTestId("preview")).toBeInTheDocument();
      expect(screen.queryByRole("alert")).toBeNull();
    }
  });

  it("Delete removes the selection without confirmation", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/panel-inspection");
    await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("Dusty 1.jpeg"));
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByText("No image selected")).toBeInTheDocument();
  });

  it("Replace swaps the image", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/panel-inspection");
    const input = await screen.findByTestId("gallery-input");
    await userEvent.upload(input, jpeg("Dusty 1.jpeg"));
    const clickSpy = vi.spyOn(input, "click");
    await userEvent.click(screen.getByRole("button", { name: "Replace" }));
    expect(clickSpy).toHaveBeenCalled();
    await userEvent.upload(input, jpeg("Clean 1.jpeg"));
    expect(URL.createObjectURL).toHaveBeenCalledTimes(2);
  });

  it("a double click sends one request", async () => {
    const fake = backend();
    vi.stubGlobal("fetch", fake);
    renderAt("/panel-inspection");
    await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("Dusty 1.jpeg"));
    const btn = screen.getByRole("button", { name: "Analyze Image" });
    await userEvent.dblClick(btn);
    await screen.findByTestId("result-card", {}, { timeout: 3000 });
    expect(fake.state.analyzeCalls).toHaveLength(1);
  });

  it("unreachable server: the connection message", async () => {
    const fake = backend();
    vi.stubGlobal("fetch", fake);
    renderAt("/panel-inspection");
    await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("Dusty 1.jpeg"));
    vi.stubGlobal("fetch", backend({ down: true }));
    await userEvent.click(screen.getByRole("button", { name: "Analyze Image" }));
    expect(await screen.findByTestId("failure-card", {}, { timeout: 3000 })).toHaveTextContent("Cannot connect to the server. Please try again.");
  });
});

describe("Alerts (spec §9.5)", () => {
  it("lists alerts newest first with all card parts; page counter = bell counter", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/alerts");
    const cards = await screen.findAllByTestId("alert-card");
    expect(cards.map((c) => c.dataset.priority)).toEqual(["High", "Medium", "Low"]);
    const first = cards[0];
    expect(within(first).getByText("High Priority")).toBeInTheDocument();
    expect(within(first).getByText("Physical Damage Detected")).toBeInTheDocument();
    expect(within(first).getByText("Physical Damage Detected description.")).toBeInTheDocument();
    expect(within(first).getByText("Recommendation:")).toBeInTheDocument();
    expect(within(first).getByTestId("alert-datetime")).toHaveTextContent("Nov 16, 202602:30 PM");
    expect(within(cards[1]).getByTestId("alert-datetime")).toHaveTextContent("Nov 15, 202609:15 AM");
    expect(screen.getByTestId("active-alerts-pill")).toHaveTextContent("3 Active Alerts");
    await waitFor(() => expect(bell()).toHaveTextContent("3"));
    expect(first.className).toContain("bg-[#fde3e1]");
    expect(cards[1].className).toContain("bg-[#ffe6cf]");
    expect(cards[2].className).toContain("bg-[#dfeafc]");
  });

  it("only the trash button on each card (no Mark as Read, filters or details)", async () => {
    vi.stubGlobal("fetch", backend());
    renderAt("/alerts");
    const cards = await screen.findAllByTestId("alert-card");
    for (const c of cards) expect(within(c).getAllByRole("button").map((b) => b.getAttribute("aria-label"))).toEqual(["Remove alert"]);
    expect(screen.queryByText(/mark/i)).toBeNull();
  });

  it("singular pill for one alert", async () => {
    vi.stubGlobal("fetch", backend({ alerts: [ALERT("x", "Low", "Minor Performance Drop", "2026-11-14T15:20:00Z")] }));
    renderAt("/alerts");
    expect(await screen.findByTestId("active-alerts-pill")).toHaveTextContent("1 Active Alert");
    expect(screen.getByTestId("active-alerts-pill")).not.toHaveTextContent("Alerts");
  });

  it("Cancel changes nothing; Yes deletes and lowers both counters", async () => {
    const fake = backend();
    vi.stubGlobal("fetch", fake);
    renderAt("/alerts");
    const cards = await screen.findAllByTestId("alert-card");
    await userEvent.click(within(cards[1]).getByRole("button", { name: "Remove alert" }));
    const dialog = screen.getByRole("alertdialog");
    expect(dialog).toHaveTextContent("Are you sure you want to remove this alert?");
    expect(within(dialog).getAllByRole("button").map((b) => b.textContent)).toEqual(["Yes", "Cancel"]);
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getAllByTestId("alert-card")).toHaveLength(3);
    expect(fake.mock.calls.some(([, o]) => o?.method === "DELETE")).toBe(false);

    await userEvent.click(within(cards[1]).getByRole("button", { name: "Remove alert" }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Yes" }));
    await waitFor(() => expect(screen.getAllByTestId("alert-card")).toHaveLength(2));
    expect(screen.queryByText("Performance Drop Alert")).toBeNull();
    expect(screen.getByText("Physical Damage Detected")).toBeInTheDocument();
    expect(screen.getByTestId("active-alerts-pill")).toHaveTextContent("2 Active Alerts");
    expect(bell()).toHaveTextContent("2");
  });

  it("failed delete keeps the card and shows the message", async () => {
    vi.stubGlobal("fetch", backend({ deleteStatus: 404 }));
    renderAt("/alerts");
    const cards = await screen.findAllByTestId("alert-card");
    await userEvent.click(within(cards[0]).getByRole("button", { name: "Remove alert" }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Yes" }));
    expect(await screen.findByText("Failed to remove the alert. Please try again.")).toBeInTheDocument();
    expect(screen.getAllByTestId("alert-card")).toHaveLength(3);
    expect(screen.getByTestId("active-alerts-pill")).toHaveTextContent("3 Active Alerts");
  });

  it("deleting the last alert shows the empty state and hides the bell badge", async () => {
    vi.stubGlobal("fetch", backend({ alerts: [ALERT("x", "Low", "Minor Performance Drop", "2026-11-14T15:20:00Z")] }));
    renderAt("/alerts");
    const [card] = await screen.findAllByTestId("alert-card");
    await userEvent.click(within(card).getByRole("button", { name: "Remove alert" }));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Yes" }));
    expect(await screen.findByText("No alerts at the moment.")).toBeInTheDocument();
    expect(screen.getByTestId("active-alerts-pill")).toHaveTextContent("0 Active Alerts");
    expect(bell()).toBeNull();
  });

  it("empty list", async () => {
    vi.stubGlobal("fetch", backend({ alerts: [] }));
    renderAt("/alerts");
    expect(await screen.findByText("No alerts at the moment.")).toBeInTheDocument();
  });

  it("load failure: Failed to load alerts.", async () => {
    vi.stubGlobal("fetch", backend({ alertsStatus: 500 }));
    renderAt("/alerts");
    expect(await screen.findByText("Failed to load alerts.")).toBeInTheDocument();
    expect(screen.queryByTestId("active-alerts-pill")).toBeNull();
  });

  it("unreachable server: the connection message", async () => {
    vi.stubGlobal("fetch", backend({ down: true }));
    renderAt("/alerts");
    expect(await screen.findByText("Cannot connect to the server. Please try again.")).toBeInTheDocument();
  });

  it("an analysis followed by Alerts shows the new alert on top", async () => {
    const fake = backend();
    vi.stubGlobal("fetch", fake);
    renderAt("/panel-inspection");
    await userEvent.upload(await screen.findByTestId("gallery-input"), jpeg("Dusty 1.jpeg"));
    await userEvent.click(screen.getByRole("button", { name: "Analyze Image" }));
    await screen.findByTestId("result-card", {}, { timeout: 3000 });
    await userEvent.click(screen.getByRole("link", { name: /Alerts/ }));
    const cards = await screen.findAllByTestId("alert-card");
    expect(within(cards[0]).getByText("Panel Dust Accumulation Detected")).toBeInTheDocument();
    expect(screen.getByTestId("active-alerts-pill")).toHaveTextContent("4 Active Alerts");
    expect(bell()).toHaveTextContent("4");
  });
});
