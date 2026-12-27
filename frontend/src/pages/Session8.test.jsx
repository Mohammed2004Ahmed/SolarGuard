// Session 8: Reports period selection, Generate Report and Download PDF (spec §9.6).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App.jsx";
import { saveSession } from "../utils/session.js";
import { todayIso } from "../utils/reportPeriod.js";

const USER = { id: 1, name: "Mohammed Ahmed", email: "admin@solarguard.com", avatar_url: null };
const FUTURE = () => new Date(Date.now() + 8 * 3600_000).toISOString();
const json = (status, body) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

function makeReport({ kind = "last_n_days", days = 30, start = "2026-11-11", end = "2026-12-10", actual = 891.15, id = "snap-30" } = {}) {
  return {
    data_source: "real", is_demo: false, generated_at: "2026-12-10T07:30:00Z",
    period: { kind, days, start, end },
    empty: false, message: null,
    energy_production: { expected_kwh: 827.2, actual_kwh: actual, difference_kwh: 827.2 - actual, difference_pct: ((827.2 - actual) / 827.2) * 100, direction: actual > 827.2 ? "higher" : "lower" },
    analysis_results: {
      anomaly_detection: { total_detected_cases: 0, average_performance_drop_pct: null, system_status: "Critical" },
      image_classification: { counts: { Clean: 15, Dusty: 9, "Bird Droppings": 17, "Physical Damage": 12, "Electrical Fault": 7 } },
    },
    losses_and_recommendations: { financial_loss_jod: 0.1487, most_frequent_diagnosis: "Bird Droppings", recommendation: "Clean the affected panel area." },
    errors: {}, snapshot_id: id,
  };
}

/** Fake backend. `reports` maps a request body (JSON) to a response; `pdf` decides the PDF answer. */
function backend({ onReport, pdf = () => ({ status: 200 }) } = {}) {
  const state = { bodies: [], pdfCalls: [] };
  const fn = vi.fn((url, opts = {}) => {
    if (url === "/api/auth/me") return json(200, USER);
    if (url === "/api/alerts") return json(200, { alerts: [], active_count: 0, error: null });
    if (url === "/api/reports/generate" && opts.method === "POST") {
      const body = JSON.parse(opts.body);
      state.bodies.push(body);
      return onReport ? onReport(body, state.bodies.length) : json(200, makeReport());
    }
    const m = /^\/api\/reports\/([^/]+)\/pdf$/.exec(url);
    if (m) {
      state.pdfCalls.push({ id: decodeURIComponent(m[1]), auth: opts.headers?.Authorization });
      const answer = pdf(m[1]);
      if (answer.status !== 200) return json(answer.status, { detail: answer.detail ?? "boom" });
      return Promise.resolve(new Response(new Blob(["%PDF-1.4 test"], { type: "application/pdf" }), {
        status: 200,
        headers: { "Content-Type": "application/pdf", "Content-Disposition": `attachment; filename="SolarGuard_Report_${m[1]}.pdf"` },
      }));
    }
    return json(404, { detail: "Not Found" });
  });
  fn.state = state;
  return fn;
}

function renderReports() {
  saveSession({ token: "tok", expiresAt: FUTURE(), user: USER });
  return render(
    <MemoryRouter initialEntries={["/reports"]}>
      <App />
    </MemoryRouter>,
  );
}

let clicks;
beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  clicks = [];
  URL.createObjectURL = vi.fn(() => "blob:report");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click() {
    clicks.push({ href: this.href, download: this.download });
  });
});
afterEach(() => vi.restoreAllMocks());

const generateBtn = () => screen.getByRole("button", { name: /Generate Report|Generating Report/ });

describe("Reports period selection (Session 8)", () => {
  it("selecting a period changes only the selection; Generate Report replaces the report", async () => {
    const user = userEvent.setup();
    const api = backend({
      onReport: (body) => json(200, body.period === 60
        ? makeReport({ days: 60, start: "2026-10-12", actual: 1926.88, id: "snap-60" })
        : makeReport()),
    });
    globalThis.fetch = api;
    renderReports();
    expect(await screen.findByTestId("report-period-line")).toHaveTextContent("November 11, 2026 – December 10, 2026");
    expect(api.state.bodies).toEqual([{ period: 30 }]);
    expect(screen.getByRole("button", { name: "Last 30 Days" })).toHaveAttribute("aria-pressed", "true");

    await user.click(screen.getByRole("button", { name: "Last 60 Days" }));
    expect(screen.getByRole("button", { name: "Last 60 Days" })).toHaveAttribute("aria-pressed", "true");
    expect(api.state.bodies).toHaveLength(1); // nothing generated yet
    expect(screen.getByTestId("report-period-line")).toHaveTextContent("November 11, 2026");
    expect(screen.getByTestId("report-actual")).toHaveTextContent("891.15 kWh");

    await user.click(generateBtn());
    await waitFor(() => expect(screen.getByTestId("report-period-line")).toHaveTextContent("October 12, 2026 – December 10, 2026"));
    expect(api.state.bodies).toEqual([{ period: 30 }, { period: 60 }]);
    expect(screen.getByTestId("report-actual")).toHaveTextContent("1,926.88 kWh");
  });

  it("Last 90 Days sends period 90", async () => {
    const user = userEvent.setup();
    const api = backend();
    globalThis.fetch = api;
    renderReports();
    await screen.findByTestId("report-period-line");
    await user.click(screen.getByRole("button", { name: "Last 90 Days" }));
    await user.click(generateBtn());
    await waitFor(() => expect(api.state.bodies).toEqual([{ period: 30 }, { period: 90 }]));
  });

  it("shows Generating Report... while running and blocks repeated clicks", async () => {
    const user = userEvent.setup();
    let release;
    const api = backend({
      onReport: (_body, n) => (n === 1 ? json(200, makeReport()) : new Promise((resolve) => { release = () => resolve(json(200, makeReport({ id: "snap-2" }))); }).then((r) => r)),
    });
    globalThis.fetch = api;
    renderReports();
    await screen.findByTestId("report-period-line");
    await user.click(generateBtn());
    expect(await screen.findByRole("button", { name: "Generating Report..." })).toBeDisabled();
    await user.click(generateBtn());
    expect(api.state.bodies).toHaveLength(2);
    release();
    expect(await screen.findByRole("button", { name: "Generate Report" })).toBeEnabled();
  });

  it("custom dates are enabled only for Custom Period and validated with the spec messages", async () => {
    const user = userEvent.setup();
    const api = backend();
    globalThis.fetch = api;
    renderReports();
    await screen.findByTestId("report-period-line");
    const from = screen.getByLabelText("From");
    const to = screen.getByLabelText("To");
    expect(from).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Custom Period" }));
    expect(from).toBeEnabled();
    expect(from).toHaveValue("11/11/2026"); // starts from the range on screen

    await user.clear(from);
    await user.click(generateBtn());
    expect(screen.getByTestId("period-error")).toHaveTextContent("Please select both From Date and To Date.");

    await user.type(from, "05/12/2026");
    await user.clear(to);
    await user.type(to, "01/12/2026");
    await user.click(generateBtn());
    expect(screen.getByTestId("period-error")).toHaveTextContent("From Date must be earlier than To Date.");

    const [y, m, d] = todayIso().split("-").map(Number);
    const tomorrow = new Date(Date.UTC(y, m - 1, d + 1));
    const tomorrowText = `${String(tomorrow.getUTCDate()).padStart(2, "0")}/${String(tomorrow.getUTCMonth() + 1).padStart(2, "0")}/${tomorrow.getUTCFullYear()}`;
    await user.clear(to);
    await user.type(to, tomorrowText);
    await user.click(generateBtn());
    expect(screen.getByTestId("period-error")).toHaveTextContent("Future dates are not allowed. Please select a valid date range.");
    expect(api.state.bodies).toHaveLength(1); // invalid input never reaches the server

    await user.clear(from);
    await user.type(from, "01/03/2026");
    await user.clear(to);
    await user.type(to, "30/04/2026");
    await user.click(generateBtn());
    await waitFor(() => expect(api.state.bodies[1]).toEqual({ from: "2026-03-01", to: "2026-04-30" }));
    expect(screen.queryByTestId("period-error")).toBeNull();
  });

  it("a failed generation keeps the previous report and shows the failure message", async () => {
    const user = userEvent.setup();
    const api = backend({ onReport: (_b, n) => (n === 1 ? json(200, makeReport()) : json(500, { detail: "boom" })) });
    globalThis.fetch = api;
    renderReports();
    await screen.findByTestId("report-period-line");
    await user.click(screen.getByRole("button", { name: "Last 60 Days" }));
    await user.click(generateBtn());
    expect(await screen.findByText("Failed to generate the report. Please try again.")).toBeInTheDocument();
    expect(screen.getByTestId("report-actual")).toHaveTextContent("891.15 kWh");
    expect(screen.getByTestId("report-period-line")).toHaveTextContent("November 11, 2026");
  });

  it("a server validation message (422) is shown as it is", async () => {
    const user = userEvent.setup();
    globalThis.fetch = backend({ onReport: (_b, n) => (n === 1 ? json(200, makeReport()) : json(422, { detail: "Future dates are not allowed. Please select a valid date range." })) });
    renderReports();
    await screen.findByTestId("report-period-line");
    await user.click(generateBtn());
    expect(await screen.findByText("Future dates are not allowed. Please select a valid date range.")).toBeInTheDocument();
  });
});

describe("Download PDF (Session 8)", () => {
  it("downloads the PDF of the displayed report's snapshot only, with its file name and no success message", async () => {
    const user = userEvent.setup();
    const api = backend();
    globalThis.fetch = api;
    renderReports();
    await screen.findByTestId("report-period-line");
    await user.click(screen.getByRole("button", { name: "Download PDF" }));
    await waitFor(() => expect(clicks).toHaveLength(1));
    expect(api.state.pdfCalls).toEqual([{ id: "snap-30", auth: "Bearer tok" }]);
    expect(clicks[0]).toEqual({ href: "blob:report", download: "SolarGuard_Report_snap-30.pdf" });
    expect(screen.queryByTestId("pdf-error")).toBeNull();
    expect(screen.queryByText(/success/i)).toBeNull();
  });

  it("after a new report, Download PDF uses the new snapshot", async () => {
    const user = userEvent.setup();
    const api = backend({ onReport: (_b, n) => json(200, makeReport({ id: `snap-${n}` })) });
    globalThis.fetch = api;
    renderReports();
    await screen.findByTestId("report-period-line");
    await user.click(generateBtn());
    await waitFor(() => expect(api.state.bodies).toHaveLength(2));
    await waitFor(() => expect(screen.getByRole("button", { name: "Download PDF" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "Download PDF" }));
    await waitFor(() => expect(api.state.pdfCalls.map((c) => c.id)).toEqual(["snap-2"]));
  });

  it("an expired snapshot shows the expired message and starts no download", async () => {
    const user = userEvent.setup();
    globalThis.fetch = backend({ pdf: () => ({ status: 410, detail: "This report has expired. Please generate it again." }) });
    renderReports();
    await screen.findByTestId("report-period-line");
    await user.click(screen.getByRole("button", { name: "Download PDF" }));
    expect(await screen.findByTestId("pdf-error")).toHaveTextContent("This report has expired. Please generate it again.");
    expect(clicks).toHaveLength(0);
  });

  it("a PDF failure shows the PDF failure message and starts no download", async () => {
    const user = userEvent.setup();
    globalThis.fetch = backend({ pdf: () => ({ status: 500 }) });
    renderReports();
    await screen.findByTestId("report-period-line");
    await user.click(screen.getByRole("button", { name: "Download PDF" }));
    expect(await screen.findByTestId("pdf-error")).toHaveTextContent("Failed to generate the PDF. Please try again.");
    expect(clicks).toHaveLength(0);
  });

  it("Download PDF is disabled for a report without a snapshot (empty period)", async () => {
    globalThis.fetch = backend({ onReport: () => json(200, { ...makeReport(), empty: true, snapshot_id: null }) });
    renderReports();
    await screen.findByTestId("report-period-line");
    expect(screen.getByRole("button", { name: "Download PDF" })).toBeDisabled();
    expect(screen.getByTestId("no-download")).toHaveTextContent("No report is available to download for this period.");
  });
});
