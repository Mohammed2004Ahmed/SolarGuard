import {
  ArrowDown, ArrowUp, CalendarDays, Check, CircleCheck, Database, Download, Lightbulb, LoaderCircle, OctagonAlert,
  RefreshCw, TriangleAlert, Zap,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import PageHeader from "../components/PageHeader.jsx";
import Card from "../components/Card.jsx";
import { fetchReportPdf, generateReport } from "../api/reports.js";
import { fmtCount, fmtFieldDate, fmtKwh, fmtLossJod, fmtLongDate, fmtPct, NA } from "../utils/format.js";
import { parseFieldDate, selectionBody, todayIso } from "../utils/reportPeriod.js";
import { CANNOT_CONNECT, REPORTS } from "../utils/texts.js";

const CLASSES = ["Clean", "Dusty", "Bird Droppings", "Physical Damage", "Electrical Fault"];

const STATUS_PILL = {
  Normal: { cls: "bg-[#d9f2e0] text-[#1e7a3c]", Icon: Check },
  Warning: { cls: "bg-[#fff0d1] text-[#9a6100]", Icon: TriangleAlert },
  Critical: { cls: "bg-[#fde0dd] text-[#b3261e]", Icon: OctagonAlert },
};

function SectionTitle({ icon, children }) {
  return (
    <div className="flex items-center gap-3">
      {icon}
      <h2 className="text-[22px] font-semibold text-ink">{children}</h2>
    </div>
  );
}

function Stat({ label, children, testId }) {
  return (
    <div className="px-4 py-4 text-center" data-testid={testId}>
      <p className="text-[17px] text-slate-600">{label}</p>
      <div className="mt-1 text-[28px] font-bold text-ink">{children}</div>
    </div>
  );
}

function Difference({ e }) {
  if (e?.difference_kwh === null || e?.difference_kwh === undefined) return <span>{NA}</span>;
  const higher = e.difference_kwh < 0;
  const colour = e.direction === "in_line" ? "text-slate-700" : higher ? "text-[#2b9a49]" : "text-[#c62a20]";
  const Arrow = higher ? ArrowUp : ArrowDown;
  const pct = e.difference_pct === null ? NA : fmtPct(Math.abs(e.difference_pct));
  return (
    <span className={`inline-flex flex-col items-center ${colour}`} data-testid="report-difference">
      <span className="inline-flex items-center gap-1.5">
        {fmtKwh(Math.abs(e.difference_kwh))}
        <Arrow className="h-6 w-6" strokeWidth={3} aria-label={higher ? "up" : "down"} />
      </span>{" "}
      <span className="text-[15px] font-medium">{higher ? "higher than expected" : "lower than expected"} ({pct})</span>
    </span>
  );
}

function StatusPill({ status }) {
  const s = STATUS_PILL[status];
  if (!s) return <span className="text-[17px] font-semibold text-ink">{NA}</span>;
  return (
    <span className={`inline-flex items-center gap-2 rounded-full px-4 py-1 text-[16px] font-semibold ${s.cls}`} data-testid="report-status">
      <s.Icon className="h-4 w-4" strokeWidth={3} aria-hidden="true" />
      {status}
    </span>
  );
}

/** Save a downloaded file with the browser (no success message, spec §9.6). */
function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

/**
 * Reports (spec §9.6, Session 8). Opening the page selects Last 30 Days and generates the report without a click.
 * Changing the period or the dates only changes the selection; the displayed report is replaced only after a
 * successful Generate Report. Download PDF sends only the snapshot id of the displayed report.
 */
export default function ReportsPage() {
  const [report, setReport] = useState(null);
  const [failure, setFailure] = useState(null);
  const [generating, setGenerating] = useState(true);
  const [kind, setKind] = useState("30");
  const [fromText, setFromText] = useState("");
  const [toText, setToText] = useState("");
  const [validation, setValidation] = useState(null);
  const [downloading, setDownloading] = useState(false);
  const [pdfError, setPdfError] = useState(null);
  const busy = useRef(false);
  const alive = useRef(true);

  const run = useCallback(async (body) => {
    if (busy.current) return; // repeated clicks are blocked while a report is generated
    busy.current = true;
    setGenerating(true);
    setFailure(null);
    setPdfError(null);
    try {
      const next = await generateReport(body);
      if (alive.current) setReport(next);
    } catch (error) {
      // The previous report stays; no partial results. A 422 carries the validation message.
      if (alive.current) setFailure(error.kind === "network" ? CANNOT_CONNECT : error.status === 422 ? error.message : REPORTS.failed);
    } finally {
      busy.current = false;
      if (alive.current) setGenerating(false);
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    run({ period: 30 });
    return () => {
      alive.current = false;
    };
  }, [run]);

  const onGenerate = () => {
    if (busy.current) return;
    const { body, error } = selectionBody(kind, fromText, toText);
    setValidation(error ?? null);
    if (error) return;
    run(body);
  };

  const choose = (next) => {
    setValidation(null);
    if (next === "custom" && kind !== "custom") {
      // Start from the range on screen; the user edits it before generating.
      setFromText(fmtFieldDate(report?.period?.start));
      setToText(fmtFieldDate(report?.period?.end));
    }
    setKind(next);
  };

  const onDownload = async () => {
    if (!report?.snapshot_id || downloading) return;
    setDownloading(true);
    setPdfError(null);
    try {
      const { blob, filename } = await fetchReportPdf(report.snapshot_id);
      saveBlob(blob, filename ?? `SolarGuard_Report_${report.period.start}_${report.period.end}.pdf`);
    } catch (error) {
      setPdfError(error.kind === "network" ? CANNOT_CONNECT : [404, 410].includes(error.status) ? error.message : REPORTS.pdfFailed);
    } finally {
      setDownloading(false);
    }
  };

  const loading = generating;
  const e = report?.energy_production;
  const a = report?.analysis_results?.anomaly_detection;
  const counts = report?.analysis_results?.image_classification?.counts;
  const l = report?.losses_and_recommendations;
  const noReport = !report || report.empty;
  const errorText = report && Object.values(report.errors ?? {})[0];
  const custom = kind === "custom";

  const periodBtn = (value, label) => (
    <button
      type="button"
      onClick={() => choose(value)}
      aria-pressed={kind === value}
      className={`h-[44px] rounded-xl px-4 text-[15px] font-medium ${kind === value ? "bg-primary text-white" : "border border-slate-300 bg-white text-ink hover:bg-slate-50"}`}
    >
      {label}
    </button>
  );
  const pickerRefs = { "report-from": useRef(null), "report-to": useRef(null) };
  const dateField = (label, text, setText, iso, id) => (
    <div className="flex flex-col">
      <label htmlFor={id} className="text-[13px] text-slate-600">{label}</label>
      <div className="relative">
        {/* Enabled only for Custom Period (A13); otherwise it shows the displayed report's range. */}
        <input
          id={id}
          value={custom ? text : fmtFieldDate(iso)}
          onChange={(ev) => setText(ev.target.value)}
          disabled={!custom}
          readOnly={!custom}
          placeholder="dd/mm/yyyy"
          inputMode="numeric"
          className={`h-[40px] w-[150px] rounded-lg border pl-3 pr-9 text-[15px] text-ink ${custom ? "border-slate-300 bg-white" : "border-slate-200 bg-slate-50"}`}
        />
        <input
          ref={pickerRefs[id]}
          type="date"
          tabIndex={-1}
          aria-hidden="true"
          className="pointer-events-none absolute bottom-0 left-0 h-0 w-0 opacity-0"
          max={todayIso()}
          value={parseFieldDate(text) ?? ""}
          onChange={(ev) => setText(fmtFieldDate(ev.target.value))}
        />
        <button
          type="button"
          disabled={!custom}
          onClick={() => {
            const el = pickerRefs[id].current;
            if (el?.showPicker) {
              try {
                el.showPicker();
              } catch {
                document.getElementById(id)?.focus();
              }
            } else {
              document.getElementById(id)?.focus();
            }
          }}
          aria-label={`${REPORTS.openCalendar}: ${label}`}
          className="absolute inset-y-0 right-1.5 flex items-center px-1 text-slate-600 disabled:opacity-60"
        >
          <CalendarDays className="h-5 w-5" strokeWidth={1.8} />
        </button>
      </div>
    </div>
  );

  const pdfButton = (
    <div className="flex flex-col items-end gap-1">
      <button
        type="button"
        onClick={onDownload}
        disabled={loading || noReport || !report?.snapshot_id || downloading}
        className="flex h-[50px] items-center gap-2.5 rounded-xl bg-primary px-5 text-[16px] font-medium text-white shadow-[0_6px_14px_rgba(26,108,240,0.3)] hover:bg-[#155bd0] disabled:opacity-50 disabled:shadow-none"
      >
        {downloading ? <LoaderCircle className="h-5 w-5 animate-spin" strokeWidth={2.4} aria-hidden="true" /> : <Download className="h-5 w-5" strokeWidth={2.4} aria-hidden="true" />}
        {REPORTS.downloadPdf}
      </button>
      {!loading && noReport && <p className="max-w-[260px] text-right text-[13px] text-slate-600" data-testid="no-download">{REPORTS.noDownload}</p>}
      {pdfError && <p role="alert" className="max-w-[280px] text-right text-[13px] font-medium text-danger" data-testid="pdf-error">{pdfError}</p>}
    </div>
  );

  return (
    <div className="mx-auto w-full max-w-[1400px]">
      <PageHeader page="reports" right={pdfButton} />

      {/* Period bar: selecting only changes the selection; Generate Report replaces the report. */}
      <Card className="mt-6 flex flex-wrap items-center gap-x-4 gap-y-3 px-5 py-4" data-testid="period-bar">
        <span className="flex items-center gap-2.5 text-[17px] font-semibold text-ink">
          <CalendarDays className="h-6 w-6 text-ink" strokeWidth={1.8} aria-hidden="true" />
          {REPORTS.reportPeriod}
        </span>
        <div className="flex flex-wrap gap-2">
          {periodBtn("30", REPORTS.last30)}
          {periodBtn("60", REPORTS.last60)}
          {periodBtn("90", REPORTS.last90)}
        </div>
        <span className="hidden h-10 w-px bg-slate-300 lg:block" aria-hidden="true" />
        <button
          type="button"
          onClick={() => choose("custom")}
          aria-pressed={custom}
          className={`flex h-[44px] items-center gap-2 rounded-xl px-4 text-[15px] font-medium ${custom ? "bg-primary text-white" : "border border-slate-300 bg-white text-ink hover:bg-slate-50"}`}
        >
          <CalendarDays className="h-5 w-5" strokeWidth={1.8} aria-hidden="true" />
          {REPORTS.custom}
        </button>
        <div className="flex gap-3">
          {dateField(REPORTS.from, fromText, setFromText, report?.period?.start, "report-from")}
          {dateField(REPORTS.to, toText, setToText, report?.period?.end, "report-to")}
        </div>
        <button
          type="button"
          onClick={onGenerate}
          disabled={loading}
          aria-busy={loading}
          className="ml-auto flex h-[50px] items-center gap-2.5 rounded-xl bg-primary px-5 text-[16px] font-medium text-white hover:bg-[#155bd0] disabled:opacity-70"
        >
          {loading ? <LoaderCircle className="h-5 w-5 animate-spin" strokeWidth={2.4} aria-hidden="true" /> : <RefreshCw className="h-5 w-5" strokeWidth={2.4} aria-hidden="true" />}
          {loading ? REPORTS.generating : REPORTS.generate}
        </button>
      </Card>

      {validation && <p role="alert" className="mt-5 rounded-xl bg-[#fff1d6] px-5 py-3 text-[15px] font-medium text-[#8a5700]" data-testid="period-error">{validation}</p>}
      {failure && <p role="alert" className="mt-5 rounded-xl bg-[#fde2e0] px-5 py-3 text-[15px] font-medium text-danger">{failure}</p>}

      {report && (
        <p className="mt-5 text-[17px] text-ink" data-testid="report-period-line">
          <span className="font-semibold">{REPORTS.reportPeriod}</span> {fmtLongDate(report.period.start)} – {fmtLongDate(report.period.end)}
        </p>
      )}
      {report?.empty && (
        <p role="status" className="mt-3 rounded-xl bg-slate-100 px-5 py-3 text-[16px] text-slate-700" data-testid="report-empty">
          {REPORTS.noData}
        </p>
      )}
      {errorText && !report?.empty && <p className="mt-3 text-[15px] text-slate-600">{errorText}</p>}

      {/* The three sections are always visible; missing values show N/A. */}
      <Card className="mt-5 px-5 py-5" data-testid="section-energy">
        <SectionTitle icon={<Zap className="h-8 w-8 fill-[#1a6cf0] text-[#1a6cf0]" strokeWidth={1.4} aria-hidden="true" />}>{REPORTS.energyTitle}</SectionTitle>
        <div className="mt-3 grid grid-cols-1 divide-y divide-slate-200 rounded-2xl bg-[#f3f6fb] sm:grid-cols-3 sm:divide-x sm:divide-y-0">
          <Stat label={REPORTS.expected} testId="report-expected">{fmtKwh(e?.expected_kwh)}</Stat>
          <Stat label={REPORTS.actual} testId="report-actual">{fmtKwh(e?.actual_kwh)}</Stat>
          <Stat label={REPORTS.difference}><Difference e={e} /></Stat>
        </div>
      </Card>

      <Card className="mt-5 px-5 py-5" data-testid="section-analysis">
        <SectionTitle icon={<CircleCheck className="h-8 w-8 fill-[#2fa24f] text-white" strokeWidth={2.2} aria-hidden="true" />}>{REPORTS.analysisTitle}</SectionTitle>
        <div className="mt-3 grid grid-cols-1 gap-5 lg:grid-cols-[2fr_3fr]">
          <div className="overflow-hidden rounded-2xl bg-[#f3f6fb]" data-testid="anomaly-detection">
            <h3 className="bg-[#e6edf8] px-5 py-3 text-[18px] font-semibold text-ink">{REPORTS.anomalyTitle}</h3>
            <dl className="divide-y divide-slate-200 px-5">
              <div className="flex items-center justify-between py-3">
                <dt className="text-[17px] text-ink">{REPORTS.totalCases}</dt>
                <dd className="text-[18px] font-semibold text-ink" data-testid="report-cases">{fmtCount(a?.total_detected_cases)}</dd>
              </div>
              <div className="flex items-center justify-between py-3">
                <dt className="text-[17px] text-ink">{REPORTS.averageDrop}</dt>
                <dd className="text-[18px] font-semibold text-ink" data-testid="report-average-drop">{fmtPct(a?.average_performance_drop_pct)}</dd>
              </div>
              <div className="flex items-center justify-between py-3">
                <dt className="text-[17px] text-ink">{REPORTS.systemStatus}</dt>
                <dd><StatusPill status={a?.system_status} /></dd>
              </div>
            </dl>
          </div>
          <div className="overflow-hidden rounded-2xl bg-[#f3f6fb]" data-testid="image-classification">
            <h3 className="bg-[#e6edf8] px-5 py-3 text-[18px] font-semibold text-ink">{REPORTS.imageTitle}</h3>
            <ul className="grid grid-cols-2 divide-slate-200 sm:grid-cols-5 sm:divide-x">
              {CLASSES.map((c) => (
                <li key={c} className="px-2 py-4 text-center">
                  <p className="text-[15px] text-slate-700">{c}</p>
                  <p className="mt-1 text-[24px] font-bold text-ink" data-testid={`count-${c}`}>{fmtCount(counts?.[c])}</p>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </Card>

      <Card className="mt-5 overflow-hidden" data-testid="section-losses">
        <div className="bg-[#eef1fb] px-5 py-4">
          <SectionTitle icon={<Database className="h-8 w-8 fill-[#5b6ee8] text-[#3f51c9]" strokeWidth={1.4} aria-hidden="true" />}>{REPORTS.lossesTitle}</SectionTitle>
        </div>
        <div className="grid grid-cols-1 divide-y divide-slate-200 sm:grid-cols-3 sm:divide-x sm:divide-y-0">
          <Stat label={REPORTS.financialLoss} testId="report-loss">{fmtLossJod(l?.financial_loss_jod)}</Stat>
          <Stat label={REPORTS.diagnosis} testId="report-diagnosis">{l?.most_frequent_diagnosis ?? NA}</Stat>
          <div className="flex items-center justify-center gap-4 px-4 py-4" data-testid="report-recommendation">
            <Lightbulb className="h-12 w-12 shrink-0 text-[#1a6cf0]" strokeWidth={1.6} aria-hidden="true" />
            <div>
              <p className="text-[17px] text-slate-600">{REPORTS.recommendation}</p>
              <p className="text-[20px] font-semibold text-ink">{l?.recommendation ?? NA}</p>
            </div>
          </div>
        </div>
      </Card>
    </div>
  );
}
