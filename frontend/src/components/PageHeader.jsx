import { Bell, Camera, ChartNoAxesColumnIncreasing, FileText, Settings, Zap } from "lucide-react";
import { PAGES } from "../pages/pageMeta.js";

// Header icons styled as in each reference screen (spec §9.2–§9.7).
const ICONS = {
  // Dashboard: blue round bolt icon.
  dashboard: () => (
    <span className="flex h-[68px] w-[68px] items-center justify-center rounded-full bg-gradient-to-b from-[#3a86ff] to-[#1557d6] shadow-[0_6px_14px_rgba(26,108,240,0.35)]">
      <Zap className="h-9 w-9 fill-white text-white" strokeWidth={1.5} />
    </span>
  ),
  // Energy Monitoring: green bar-chart icon.
  energy: () => (
    <span className="flex h-[68px] w-[68px] items-center justify-center">
      <ChartNoAxesColumnIncreasing className="h-[60px] w-[60px] text-[#1f9d4c]" strokeWidth={3.4} />
    </span>
  ),
  // Panel Inspection: blue camera in a light rounded box.
  inspection: () => (
    <span className="flex h-[76px] w-[76px] items-center justify-center rounded-2xl bg-[#e4eefc]">
      <Camera className="h-10 w-10 text-primary" strokeWidth={2.25} />
    </span>
  ),
  // Alerts: bell icon in a rounded box.
  alerts: () => (
    <span className="flex h-[80px] w-[80px] items-center justify-center rounded-2xl bg-[#dbe8fb]">
      <Bell className="h-11 w-11 fill-primary text-primary" strokeWidth={1.75} />
    </span>
  ),
  // Reports: navy document icon.
  reports: () => (
    <span className="flex h-[68px] w-[68px] items-center justify-center">
      <FileText className="h-[58px] w-[58px] fill-navy-900 text-white" strokeWidth={1.6} />
    </span>
  ),
  // Settings: navy gear icon.
  settings: () => (
    <span className="flex h-[68px] w-[68px] items-center justify-center">
      <Settings className="h-[58px] w-[58px] fill-navy-900 text-white" strokeWidth={1.4} />
    </span>
  ),
};

/** Page title, icon and description: below the Top Bar, never inside it (spec §8). */
export default function PageHeader({ page, right = null }) {
  const meta = PAGES[page];
  const Icon = ICONS[page];
  return (
    // flex-wrap: on a narrow phone screen a wide right-hand element (e.g. "14 Active Alerts") moves under
    // the title instead of overflowing the page; on desktop everything stays on one row as before.
    <header className="flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-center gap-5">
        <Icon />
        <div>
          <h1 className="text-[34px] font-bold leading-tight text-ink sm:text-[40px]">{meta.title}</h1>
          <p className="mt-0.5 text-[16px] text-slate-600 sm:text-[19px]">{meta.description}</p>
        </div>
      </div>
      {right}
    </header>
  );
}
