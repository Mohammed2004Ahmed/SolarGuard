import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, ChevronDown, CircleHelp, Info, Menu, UserRound } from "lucide-react";
import { useAvatarSrc } from "../hooks/useAvatarSrc.js";
import { useNotice } from "../hooks/useNotice.jsx";
import { TOP_BAR, UNDER_DEVELOPMENT } from "../utils/texts.js";

function Avatar({ url }) {
  // The saved profile photo (Account Settings), loaded with the session token.
  const src = useAvatarSrc(url);
  if (src) return <img src={src} alt="" className="h-12 w-12 rounded-full object-cover" data-testid="topbar-avatar-photo" />;
  // Default avatar icon while there is no profile photo (spec §6 seeding) or it is still loading.
  return (
    <span className="flex h-12 w-12 items-center justify-center rounded-full bg-slate-200 text-slate-500" data-testid="default-avatar">
      <UserRound className="h-7 w-7" strokeWidth={2} aria-hidden="true" />
    </span>
  );
}

/**
 * Identical on every internal page (spec §8). Left: sidebar toggle. Right: bell with the active-alert
 * count (badge hidden when the count is 0 or not known yet, A9), photo, name, dropdown arrow.
 * The email is never shown.
 */
export default function TopBar({ user, alertCount = null, onToggleSidebar }) {
  const navigate = useNavigate();
  const notify = useNotice();
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef(null);

  useEffect(() => {
    if (!menuOpen) return undefined;
    const close = (e) => {
      if (menuRef.current && !menuRef.current.contains(e.target)) setMenuOpen(false);
    };
    const esc = (e) => e.key === "Escape" && setMenuOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [menuOpen]);

  // About and Help only show the message: no navigation, no other function.
  const choose = () => {
    setMenuOpen(false);
    notify(UNDER_DEVELOPMENT);
  };

  const showBadge = Number.isInteger(alertCount) && alertCount > 0;

  return (
    <div className="flex h-[70px] shrink-0 items-center justify-between border-b border-slate-200/80 bg-white px-4 sm:px-7">
      <button
        type="button"
        onClick={onToggleSidebar}
        aria-label="Toggle sidebar"
        className="rounded-lg p-1.5 text-[#1f5fd6] hover:bg-slate-100"
      >
        <Menu className="h-8 w-8" strokeWidth={2.4} />
      </button>

      <div className="flex items-center gap-4 sm:gap-6">
        <button
          type="button"
          onClick={() => navigate("/alerts")}
          aria-label={showBadge ? `Alerts (${alertCount} active)` : "Alerts"}
          className="relative rounded-lg p-1 hover:bg-slate-100"
        >
          <Bell className="h-8 w-8 fill-[#1f6fe5] text-[#1f6fe5]" strokeWidth={1.6} />
          {showBadge && (
            <span
              data-testid="bell-badge"
              className="absolute -right-1 -top-1 flex h-[22px] min-w-[22px] items-center justify-center rounded-full bg-danger px-1 text-[12px] font-semibold text-white ring-2 ring-white"
            >
              {alertCount}
            </span>
          )}
        </button>

        <span className="h-10 w-px bg-slate-300" aria-hidden="true" />

        <div className="relative" ref={menuRef}>
          <button
            type="button"
            onClick={() => setMenuOpen((o) => !o)}
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            className="flex items-center gap-3 rounded-xl py-1 pl-1 pr-2 hover:bg-slate-50"
          >
            <Avatar url={user?.avatar_url} />
            <span className="hidden text-[17px] font-medium text-ink sm:inline" data-testid="user-name">
              {user?.name ?? ""}
            </span>
            <ChevronDown className="h-5 w-5 text-ink" strokeWidth={2.4} />
          </button>

          {menuOpen && (
            <div
              role="menu"
              className="absolute right-0 top-[calc(100%+10px)] z-50 w-[220px] rounded-2xl border border-slate-100 bg-white py-2 shadow-[0_12px_30px_rgba(20,40,75,0.16)]"
            >
              <button type="button" role="menuitem" onClick={choose} className="flex w-full items-center gap-3.5 px-5 py-3 text-[18px] text-ink hover:bg-slate-50">
                <Info className="h-7 w-7 fill-slate-500 text-white" strokeWidth={2} aria-hidden="true" />
                {TOP_BAR.about}
              </button>
              <button type="button" role="menuitem" onClick={choose} className="flex w-full items-center gap-3.5 px-5 py-3 text-[18px] text-ink hover:bg-slate-50">
                <CircleHelp className="h-7 w-7 fill-slate-500 text-white" strokeWidth={2} aria-hidden="true" />
                {TOP_BAR.help}
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
