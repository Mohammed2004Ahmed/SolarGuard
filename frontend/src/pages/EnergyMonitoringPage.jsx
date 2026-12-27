import {
  Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { ArrowDown, ArrowUp, ChartLine, Check, OctagonAlert, TriangleAlert, Zap } from "lucide-react";
import PageHeader from "../components/PageHeader.jsx";
import Card from "../components/Card.jsx";
import { getLast7Days } from "../api/energy.js";
import { useApiData } from "../hooks/useApiData.js";
import { fmtChartDate, fmtKwh, fmtLocalDate, fmtPct, NA } from "../utils/format.js";
import { bannerDetail, ENERGY } from "../utils/texts.js";

// Chart colours (spec §9.3): Expected blue, Actual green.
const BLUE = "#1f6fe5";
const GREEN = "#2e9e4f";

function SummaryCard({ testId, iconBg, icon, label, children }) {
  return (
    <Card data-testid={testId} className="flex items-center gap-4 px-5 py-6 xl:gap-5 xl:px-6">
      <span className={`flex h-[68px] w-[68px] shrink-0 xl:h-[76px] xl:w-[76px] items-center justify-center rounded-full ${iconBg}`}>{icon}</span>
      <div className="min-w-0">
        <p className="text-[18px] text-slate-700">{label}</p>
        {children}
      </div>
    </Card>
  );
}

function DifferenceValue({ summary }) {
  if (!summary) return <p className="text-[30px] font-bold text-[#c62a20]">{NA}</p>;
  const higher = summary.difference_kwh < 0;
  const pct = summary.difference_pct === null ? NA : fmtPct(Math.abs(summary.difference_pct));
  return (
    <p className="text-[#c62a20]" data-testid="difference-text">
      <span className="block text-[28px] font-bold leading-tight">{fmtKwh(Math.abs(summary.difference_kwh))}</span>{" "}
      <span className="block text-[15px] font-medium">
        {higher ? ENERGY.higherThanExpected : ENERGY.lowerThanExpected} ({pct})
      </span>
    </p>
  );
}

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  // Rows come from the data point itself (the decorative area fill shares the expected_kwh key).
  const point = payload[0].payload ?? {};
  const rows = [
    { key: "expected", name: ENERGY.expected, color: BLUE, value: point.expected_kwh },
    { key: "actual", name: ENERGY.actual, color: GREEN, value: point.actual_kwh },
  ];
  return (
    <div className="rounded-xl border border-slate-200 bg-white px-4 py-3 text-[14px] shadow-lg" data-testid="chart-tooltip">
      <p className="mb-1 font-semibold text-ink">{fmtLocalDate(label)}</p>
      {rows.map((r) => (
        <p key={r.key} className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-full" style={{ background: r.color }} aria-hidden="true" />
          <span className="text-slate-600">{r.name}:</span>
          <span className="font-semibold text-ink">{fmtKwh(r.value)}</span>
        </p>
      ))}
    </div>
  );
}

const BANNER_STYLE = {
  Normal: { box: "bg-[#d4e6fb]", circle: "bg-[#1f6fe5]", Icon: Check },
  Warning: { box: "bg-[#fff0d1]", circle: "bg-[#f0a20b]", Icon: TriangleAlert },
  Critical: { box: "bg-[#fde0dd]", circle: "bg-[#d93025]", Icon: OctagonAlert },
};

function StatusBanner({ status, summary }) {
  const s = BANNER_STYLE[status];
  if (!s) return null;
  const pct = summary?.difference_pct === null || summary?.difference_pct === undefined
    ? NA : fmtPct(Math.abs(summary.difference_pct));
  return (
    <div data-testid="status-banner" data-status={status} className={`flex items-center gap-4 rounded-2xl px-6 py-4 ${s.box}`}>
      <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-full ${s.circle}`}>
        <s.Icon className="h-6 w-6 text-white" strokeWidth={3} aria-hidden="true" />
      </span>
      <div>
        <p className="text-[18px] font-semibold text-ink">{ENERGY.bannerTitle[status]}</p>
        <p className="text-[15px] text-slate-700">{bannerDetail(summary?.direction, pct)}</p>
      </div>
    </div>
  );
}

/**
 * Energy Monitoring (spec §9.3): always the last 7 closed days (A3). Loads when opened, no auto refresh.
 * Data from GET /api/energy/last7days (Demo Dataset in Phase 1).
 */
export default function EnergyMonitoringPage() {
  const { data, error, loading } = useApiData(getLast7Days);
  const summary = data?.summary ?? null;
  const days = data?.days ?? [];
  // Session 16: today so far - the same values as the Dashboard's Today's Production (panel conditions included)
  const today = data?.today ?? null;
  const message = error?.message ?? data?.error ?? (!loading && !summary ? ENERGY.noData : null);

  return (
    <div className="mx-auto w-full max-w-[1400px]">
      <PageHeader page="energy" />

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
        <SummaryCard
          testId="card-expected"
          iconBg="bg-[#dbe8fc]"
          icon={<Zap className="h-10 w-10 fill-[#1f6fe5] text-[#1f6fe5]" strokeWidth={1.5} aria-hidden="true" />}
          label={ENERGY.expectedEnergy}
        >
          <p className="text-[30px] font-bold text-ink" data-testid="expected-total">{fmtKwh(summary?.expected_kwh)}</p>
          {today && (
            <p className="text-[14px] text-slate-600" data-testid="expected-today">{ENERGY.todaySoFar}: {fmtKwh(today.expected_kwh)}</p>
          )}
        </SummaryCard>
        <SummaryCard
          testId="card-actual"
          iconBg="bg-[#d9f1df]"
          icon={<Zap className="h-10 w-10 fill-[#2e9e4f] text-[#2e9e4f]" strokeWidth={1.5} aria-hidden="true" />}
          label={ENERGY.actualEnergy}
        >
          <p className="text-[30px] font-bold text-ink" data-testid="actual-total">{fmtKwh(summary?.actual_kwh)}</p>
          {today && (
            <p className="text-[14px] text-slate-600" data-testid="actual-today">{ENERGY.todaySoFar}: {fmtKwh(today.actual_kwh)}</p>
          )}
        </SummaryCard>
        <SummaryCard
          testId="card-difference"
          iconBg="bg-[#f9d7d4]"
          icon={summary && summary.difference_kwh < 0
            ? <ArrowUp className="h-10 w-10 text-[#d93025]" strokeWidth={3} aria-label="up" />
            : <ArrowDown className="h-10 w-10 text-[#d93025]" strokeWidth={3} aria-label="down" />}
          label={ENERGY.difference}
        >
          <DifferenceValue summary={summary} />
        </SummaryCard>
      </div>

      <Card className="mt-6 px-5 py-5 sm:px-7" data-testid="chart-card">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <ChartLine className="h-8 w-8 text-ink" strokeWidth={2} aria-hidden="true" />
            <h2 className="text-[22px] font-semibold text-ink">{ENERGY.chartTitle}</h2>
          </div>
          {/* Legend as in the design: top right, Expected then Actual. */}
          <ul className="flex items-center gap-6 text-[16px] text-slate-700" data-testid="chart-legend">
            <li className="flex items-center gap-2"><span className="h-3.5 w-3.5 rounded-full" style={{ background: BLUE }} aria-hidden="true" />{ENERGY.expected}</li>
            <li className="flex items-center gap-2"><span className="h-3.5 w-3.5 rounded-full" style={{ background: GREEN }} aria-hidden="true" />{ENERGY.actual}</li>
          </ul>
        </div>
        <div className="mt-3 h-[330px] w-full" data-testid="energy-chart">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={days} margin={{ top: 4, right: 18, bottom: 6, left: 6 }}>
              <defs>
                <linearGradient id="expectedFill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={BLUE} stopOpacity={0.14} />
                  <stop offset="100%" stopColor={BLUE} stopOpacity={0.01} />
                </linearGradient>
              </defs>
              <CartesianGrid vertical={false} stroke="#e3e9f2" />
              <XAxis dataKey="date" tickFormatter={fmtChartDate} tick={{ fill: "#334155", fontSize: 14 }} tickMargin={10} axisLine={{ stroke: "#94a3b8" }} tickLine={false} />
              <YAxis
                tick={{ fill: "#334155", fontSize: 14 }}
                axisLine={{ stroke: "#94a3b8" }}
                tickLine={false}
                width={64}
                label={{ value: ENERGY.axisLabel, angle: -90, position: "insideLeft", offset: 4, style: { fill: "#334155", fontSize: 15, textAnchor: "middle" } }}
              />
              <Tooltip content={<ChartTooltip />} />
              <Area type="monotone" dataKey="expected_kwh" name="expected-fill" stroke="none" activeDot={false} fill="url(#expectedFill)" legendType="none" tooltipType="none" isAnimationActive={false} connectNulls={false} />
              <Line type="monotone" dataKey="expected_kwh" name={ENERGY.expected} stroke={BLUE} strokeWidth={2.5} dot={{ r: 4.5, fill: BLUE, strokeWidth: 0 }} activeDot={{ r: 6 }} isAnimationActive={false} connectNulls={false} />
              <Line type="monotone" dataKey="actual_kwh" name={ENERGY.actual} stroke={GREEN} strokeWidth={2.5} dot={{ r: 4.5, fill: GREEN, strokeWidth: 0 }} activeDot={{ r: 6 }} isAnimationActive={false} connectNulls={false} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>

        <div className="mt-4">
          {message ? (
            <p role={error ? "alert" : "status"} className="rounded-2xl bg-slate-100 px-6 py-4 text-[16px] text-slate-700" data-testid="energy-message">
              {message}
            </p>
          ) : (
            summary && <StatusBanner status={data.status} summary={summary} />
          )}
        </div>
      </Card>
    </div>
  );
}
