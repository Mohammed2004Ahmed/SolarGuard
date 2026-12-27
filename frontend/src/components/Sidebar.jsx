import { NavLink } from "react-router-dom";
import { Bell, ChartNoAxesColumnIncreasing, FileText, House, LogOut, Settings, Wrench } from "lucide-react";
import sidebarPhoto from "../assets/sidebar_bottom.jpeg";
import { SidebarLogo } from "./Logo.jsx";
import { MAIN_NAV, PAGES, SECONDARY_NAV } from "../pages/pageMeta.js";

// Icon style per item, following the reference: solid house, wrench and bell; heavier bars.
const NAV_ICONS = {
  dashboard: { Icon: House, filled: true },
  energy: { Icon: ChartNoAxesColumnIncreasing, stroke: 3.2 },
  inspection: { Icon: Wrench, filled: true },
  alerts: { Icon: Bell, filled: true },
  reports: { Icon: FileText },
  settings: { Icon: Settings, stroke: 2.4 },
};

const itemBase =
  "flex w-full items-center gap-4 rounded-xl px-4 py-3 text-[17px] transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-white/60";

function NavItem({ id, onNavigate }) {
  const { Icon, filled = false, stroke = 2.2 } = NAV_ICONS[id];
  const page = PAGES[id];
  return (
    <NavLink
      to={page.path}
      onClick={onNavigate}
      // Only the current page is highlighted; no badges or "Active" labels (spec §8).
      className={({ isActive }) =>
        `${itemBase} ${isActive ? "bg-primary font-medium text-white shadow-[0_6px_16px_rgba(26,108,240,0.35)]" : "text-slate-200 hover:bg-white/10"}`
      }
    >
      <Icon
        className={`h-[26px] w-[26px] shrink-0 ${filled ? "fill-current" : ""}`}
        strokeWidth={stroke}
        aria-hidden="true"
      />
      <span>{page.label}</span>
    </NavLink>
  );
}

/**
 * Identical on every internal page (spec §8): logo, items in the fixed order, a thin gray divider,
 * Settings, Logout, and the Sidebar_bottom photo.
 */
export default function Sidebar({ onLogout, onNavigate }) {
  return (
    <nav
      aria-label="Main navigation"
      className="relative flex h-full w-[250px] flex-col overflow-hidden bg-gradient-to-b from-navy-900 via-navy-900 to-navy-800"
    >
      <div className="px-5 pb-8 pt-6">
        <SidebarLogo />
      </div>

      <div className="relative z-10 flex flex-col gap-1.5 px-3">
        {MAIN_NAV.map((id) => (
          <NavItem key={id} id={id} onNavigate={onNavigate} />
        ))}
        <hr className="mx-3 my-2.5 border-0 border-t border-slate-400/40" />
        {SECONDARY_NAV.map((id) => (
          <NavItem key={id} id={id} onNavigate={onNavigate} />
        ))}
        <button type="button" onClick={onLogout} className={`${itemBase} text-slate-200 hover:bg-white/10`}>
          <LogOut className="h-[26px] w-[26px] shrink-0" strokeWidth={2.2} aria-hidden="true" />
          <span>Logout</span>
        </button>
      </div>

      {/* Bottom panel photo, fading into the navy background as in the reference. */}
      <div className="pointer-events-none relative mt-auto h-[300px] shrink-0">
        <img src={sidebarPhoto} alt="" className="absolute inset-0 h-full w-full object-cover object-[35%_center]" />
        <div className="absolute inset-0 bg-gradient-to-b from-navy-900 via-navy-900/30 to-transparent" />
      </div>
    </nav>
  );
}
