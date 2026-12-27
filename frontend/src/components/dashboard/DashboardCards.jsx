import { Link } from "react-router-dom";
import {
  ArrowDown, ArrowRight, ArrowUp, Calendar, ChartNoAxesColumnIncreasing, Cloud, CloudOff, CloudRain, Coins, Database,
  Moon, Sun, TrendingDown, TrendingUp, TriangleAlert, Zap,
} from "lucide-react";
import Card, { CardMessage } from "../Card.jsx";
import { differenceDirection, fmtDate, fmtKwh, fmtLossJod, fmtSignedKwh, fmtTempC, fmtTime, NA } from "../../utils/format.js";
import { DASHBOARD, PRIORITY_LABEL, WEATHER } from "../../utils/texts.js";

// Value cards show N/A and a short message when only that card failed (spec §9.2 isolation).
const errorOf = (card) => card?.error ?? null;

// Session 14: the System Status card shows the weather at the panel location with three statuses only (the energy
// status with Critical stays in the Alerts and the Reports). Same place, size and layout as before: circle icon,
// divider, title and status, decoration on the right. Colours keep dark text on light backgrounds for readability.
const WEATHER_STYLE = {
  "Normal / Clear": {
    bg: "bg-gradient-to-r from-[#fff4d4] to-[#e4f0ff]", ring: "ring-[#f3dea0]", circle: "bg-[#f0a500]",
    text: "text-[#9a5b00]", line: "text-[#f3c75a]", Icon: Sun, fx: "clear",
  },
  "Normal / Clear (night)": {
    bg: "bg-gradient-to-r from-[#e7ebf8] to-[#dbe5f7]", ring: "ring-[#c9d3ee]", circle: "bg-[#3b4f8a]",
    text: "text-[#2c3f78]", line: "text-[#9fb0dc]", Icon: Moon, fx: "night",
  },
  Cloudy: {
    bg: "bg-gradient-to-r from-[#eef2f6] to-[#dde4ec]", ring: "ring-[#cfd8e2]", circle: "bg-[#71839b]",
    text: "text-[#46566c]", line: "text-[#b3c0cf]", Icon: Cloud, fx: "cloudy",
  },
  Rainy: {
    bg: "bg-gradient-to-r from-[#e2ecf9] to-[#cddcf1]", ring: "ring-[#b7cce8]", circle: "bg-[#2f6db5]",
    text: "text-[#1d5293]", line: "text-[#93b3dd]", Icon: CloudRain, fx: "rainy",
  },
};

const RAIN_DROPS = [8, 17, 26, 35, 44, 53, 62, 71, 80, 89];

function WeatherEffects({ fx }) {
  if (fx === "rainy") {
    return (
      <span className="sg-weather-fx" aria-hidden="true" data-testid="weather-fx-rainy">
        {RAIN_DROPS.map((left, i) => (
          <span key={left} className="sg-rain-drop" style={{ left: `${left}%`, animationDelay: `${(i * 0.37) % 1.7}s` }} />
        ))}
      </span>
    );
  }
  if (fx === "cloudy") {
    return (
      <span className="sg-weather-fx" aria-hidden="true" data-testid="weather-fx-cloudy">
        <span className="sg-cloud-puff" style={{ width: 160, height: 46, top: 10, right: "18%" }} />
        <span className="sg-cloud-puff" style={{ width: 120, height: 36, bottom: 12, right: "36%", animationDelay: "-4s" }} />
      </span>
    );
  }
  if (fx === "clear") {
    return (
      <span className="sg-weather-fx" aria-hidden="true" data-testid="weather-fx-clear">
        <span className="sg-sun-glow" style={{ width: 220, height: 220, top: -110, left: -40 }} />
      </span>
    );
  }
  return null;
}

/** The short line under the status: where the weather comes from, so a saved or historical record is never
 * mistaken for the current weather. */
function weatherSource(d) {
  if (!d || d.kind === "unavailable" || !d.status) return WEATHER.unavailable;
  const where = d.location ? ` · ${d.location}` : "";
  const temp = typeof d.temperature_c === "number" ? ` · ${fmtTempC(d.temperature_c)}` : "";
  if (d.kind === "current") return `${WEATHER.current}${where}${temp}`;
  if (d.kind === "saved") {
    return `${WEATHER.saved} (${fmtDate(d.fetched_at)}, ${fmtTime(d.fetched_at)})${where}${temp} · ${WEATHER.savedHint}`;
  }
  if (d.kind === "historical") {
    return `${WEATHER.historical} (${fmtDate(`${d.historical_date}T12:00:00Z`)})${where} · ${WEATHER.notCurrent}`;
  }
  return WEATHER.unavailable;
}

export function SystemStatusCard({ card }) {
  const raw = card?.data ?? null;
  // Only the three weather statuses are shown; anything else is treated as unavailable.
  const known = ["Normal / Clear", "Cloudy", "Rainy"].includes(raw?.status);
  const d = known ? raw : raw && { ...raw, kind: "unavailable", status: null };
  const status = d?.status ?? null;
  const night = status === "Normal / Clear" && d?.is_day === false;
  const s = WEATHER_STYLE[night ? "Normal / Clear (night)" : status] ?? null;
  const Icon = s?.Icon ?? CloudOff;
  return (
    <section
      data-testid="card-system-status"
      data-weather={status ?? "unavailable"}
      data-kind={d?.kind ?? "unavailable"}
      className={`relative flex items-center gap-5 overflow-hidden rounded-[22px] px-6 py-5 shadow-[0_6px_20px_rgba(20,40,75,0.08)] ring-1 sm:px-8 ${s ? `${s.bg} ${s.ring}` : "bg-white ring-slate-200/60"}`}
    >
      {s && <WeatherEffects fx={s.fx} />}
      <span className={`relative flex h-[76px] w-[76px] shrink-0 items-center justify-center rounded-full ${s ? s.circle : "bg-slate-300"}`}>
        <Icon className="h-11 w-11 text-white" strokeWidth={2.6} aria-hidden="true" data-testid="weather-icon" />
      </span>
      <span className="relative h-16 w-px bg-slate-400/50" aria-hidden="true" />
      <div className="relative min-w-0 flex-1">
        <h2 className="text-[20px] font-semibold leading-6 text-ink">{DASHBOARD.systemStatus}</h2>
        <p className={`truncate whitespace-nowrap text-[24px] font-bold leading-10 sm:text-[36px] min-[1800px]:text-[40px] ${s ? s.text : "text-slate-400"}`} data-testid="weather-status">
          {status ?? NA}
        </p>
        <p className="truncate text-[13px] font-medium leading-4 text-slate-600" data-testid="weather-source" title={weatherSource(d)}>
          {weatherSource(d)}
        </p>
        {errorOf(card) && <CardMessage>{card.error}</CardMessage>}
      </div>
      <Icon className={`relative hidden h-16 w-32 shrink-0 md:block xl:hidden min-[1800px]:block ${s ? s.line : "text-slate-300"}`} strokeWidth={1.2} aria-hidden="true" />
    </section>
  );
}

function BlueBolt() {
  return (
    <span className="flex h-[52px] w-[52px] shrink-0 items-center justify-center rounded-full bg-gradient-to-b from-[#3a86ff] to-[#1557d6]">
      <Zap className="h-7 w-7 fill-white text-white" strokeWidth={1.5} aria-hidden="true" />
    </span>
  );
}

export function TodayProductionCard({ card }) {
  const d = card?.data;
  return (
    <Card data-testid="card-today-production" className="px-6 py-5">
      <div className="flex items-center gap-4">
        <BlueBolt />
        <h2 className="text-[20px] font-semibold text-ink">{DASHBOARD.todayProduction}</h2>
      </div>
      <div className="mt-2 grid grid-cols-[1fr_auto_1fr] items-center">
        <div className="text-center">
          <p className="text-[30px] font-bold text-ink sm:text-[34px]" data-testid="today-expected">{fmtKwh(d?.expected_kwh)}</p>
          <p className="text-[17px] text-slate-600">{DASHBOARD.expected}</p>
        </div>
        <span className="h-14 w-px bg-slate-300" aria-hidden="true" />
        <div className="text-center">
          <p className="text-[30px] font-bold text-ink sm:text-[34px]" data-testid="today-actual">{fmtKwh(d?.actual_kwh)}</p>
          <p className="text-[17px] text-slate-600">{DASHBOARD.actual}</p>
        </div>
      </div>
      {errorOf(card) && <CardMessage className="mt-1 text-center">{card.error}</CardMessage>}
    </Card>
  );
}

/**
 * Today's Production Performance (approved change of the former Today's Financial Loss card, same place, size and
 * layout): the production difference actual - expected for today so far, with a green up arrow for 0 or more and
 * a red down arrow below 0, and today's financial loss on its own line (never negative, no minimum).
 */
export function TodayLossCard({ card }) {
  const d = card?.data;
  const hasValue = typeof d?.difference_kwh === "number";
  const up = differenceDirection(d?.difference_kwh) === "up";
  const tone = !hasValue ? "text-ink" : up ? "text-[#2b9a49]" : "text-[#d93025]";
  const Arrow = up ? ArrowUp : ArrowDown;
  const Trend = up ? TrendingUp : TrendingDown;
  return (
    <Card data-testid="card-today-loss" className="flex items-center gap-5 px-6 py-5">
      <Database className="h-14 w-14 shrink-0 fill-[#2f7df0] text-[#1557d6]" strokeWidth={1.4} aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <h2 className="text-[20px] font-semibold text-ink">{DASHBOARD.todayLoss}</h2>
        <p
          className={`flex items-center gap-1.5 text-[32px] font-bold leading-tight sm:text-[36px] ${tone}`}
          data-testid="today-difference"
          data-direction={hasValue ? (up ? "up" : "down") : "none"}
        >
          {hasValue && <Arrow className="h-8 w-8 shrink-0" strokeWidth={3} aria-label={up ? "up" : "down"} />}
          {fmtSignedKwh(d?.difference_kwh)}
        </p>
        <p className="text-[16px] text-slate-600">
          {DASHBOARD.financialLoss}:{" "}
          <span className="font-semibold text-ink" data-testid="today-loss">{fmtLossJod(d?.loss_jod)}</span>
        </p>
        {errorOf(card) && <CardMessage>{card.error}</CardMessage>}
      </div>
      <span className="h-16 w-px bg-slate-300" aria-hidden="true" />
      <Trend
        className={`h-16 w-16 shrink-0 ${!hasValue ? "text-slate-300" : up ? "text-[#2fa24f]" : "text-[#e35050]"}`}
        strokeWidth={2.2}
        aria-hidden="true"
      />
    </Card>
  );
}

export function MonthlySummaryCard({ card }) {
  const d = card?.data;
  return (
    <Card data-testid="card-monthly-summary" className="px-6 py-5">
      <div className="flex items-center gap-3">
        <ChartNoAxesColumnIncreasing className="h-8 w-8 text-[#1a6cf0]" strokeWidth={3.4} aria-hidden="true" />
        <h2 className="text-[20px] font-semibold text-ink">{DASHBOARD.monthlySummary}</h2>
      </div>
      <div className="mt-2 grid grid-cols-[1fr_auto_1fr] items-center gap-4">
        <div className="flex items-start gap-2.5">
          <Zap className="mt-0.5 h-6 w-6 shrink-0 fill-[#1a6cf0] text-[#1a6cf0]" strokeWidth={1.5} aria-hidden="true" />
          <div>
            <p className="text-[15px] text-slate-600">{DASHBOARD.monthlyProduction}</p>
            <p className="text-[24px] font-bold text-ink" data-testid="monthly-production">{fmtKwh(d?.monthly_production_kwh)}</p>
          </div>
        </div>
        <span className="h-14 w-px bg-slate-300" aria-hidden="true" />
        <div className="flex items-start gap-2.5">
          <Coins className="mt-0.5 h-6 w-6 shrink-0 fill-[#f6c21c] text-[#d49b00]" strokeWidth={1.6} aria-hidden="true" />
          <div>
            <p className="text-[15px] text-slate-600">{DASHBOARD.monthlyLoss}</p>
            <p className="text-[24px] font-bold text-ink" data-testid="monthly-loss">{fmtLossJod(d?.monthly_financial_loss_jod)}</p>
          </div>
        </div>
      </div>
      {errorOf(card) && <CardMessage className="mt-1">{card.error}</CardMessage>}
    </Card>
  );
}

// Latest Alert tint by priority (approved: High red, Medium orange, Low blue; same colours as the Alerts list).
const PRIORITY_STYLE = {
  High: { bg: "bg-[#fde3e1]", ring: "ring-[#f6c6c2]", icon: "fill-[#e0342b]", pill: "bg-[#e0342b]", button: "bg-[#e0342b] hover:bg-[#c42a22]" },
  Medium: { bg: "bg-[#ffe6cf]", ring: "ring-[#f9d3ad]", icon: "fill-[#f28c1b]", pill: "bg-[#f28c1b]", button: "bg-[#f5a01f] hover:bg-[#e08d10]" },
  Low: { bg: "bg-[#dfeafc]", ring: "ring-[#c3d7f7]", icon: "fill-[#2f7df0]", pill: "bg-[#2f7df0]", button: "bg-[#2f7df0] hover:bg-[#1f69d8]" },
};

export function LatestAlertCard({ card }) {
  const a = card?.data ?? null;
  const s = (a && PRIORITY_STYLE[a.priority]) || null;
  return (
    <section
      data-testid="card-latest-alert"
      data-priority={a?.priority ?? "none"}
      className={`flex items-center gap-4 rounded-[22px] px-5 py-5 shadow-[0_6px_20px_rgba(20,40,75,0.08)] ring-1 ${s ? `${s.bg} ${s.ring}` : "bg-white ring-slate-200/60"}`}
    >
      <TriangleAlert
        className={`h-[60px] w-[60px] shrink-0 text-white ${s ? s.icon : "fill-slate-300"}`}
        strokeWidth={1.8}
        aria-hidden="true"
      />
      <span className="h-16 w-px bg-slate-400/50" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <h2 className="text-[20px] font-semibold text-ink">{DASHBOARD.latestAlert}</h2>
        {card?.error ? (
          <CardMessage>{card.error}</CardMessage>
        ) : !a ? (
          <p className="text-[16px] text-slate-600">{DASHBOARD.noAlerts}</p>
        ) : (
          <>
            <p className="line-clamp-2 text-[18px] font-semibold leading-snug text-ink" title={a.title}>{a.title}</p>
            <p className="line-clamp-2 text-[14px] text-slate-700" title={a.description}>{a.description}</p>
            <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-slate-600">
              <span className={`rounded-full px-2.5 py-0.5 text-[12px] font-semibold text-white ${s?.pill ?? "bg-slate-500"}`}>
                {PRIORITY_LABEL[a.priority] ?? a.priority}
              </span>
              <span className="inline-flex items-center gap-1" data-testid="alert-datetime">
                <Calendar className="h-3.5 w-3.5" aria-hidden="true" />
                {fmtDate(a.created_at)} · {fmtTime(a.created_at)}
              </span>
            </div>
          </>
        )}
      </div>
      <Link
        to="/alerts"
        className={`shrink-0 self-center rounded-lg px-3.5 py-2 text-[14px] font-medium text-white shadow-sm ${s ? s.button : "bg-[#f5a01f] hover:bg-[#e08d10]"}`}
      >
        {DASHBOARD.viewDetails} <ArrowRight className="inline h-4 w-4 align-[-3px]" aria-hidden="true" />
      </Link>
    </section>
  );
}
