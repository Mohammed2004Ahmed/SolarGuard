import { useCallback, useEffect, useState } from "react";
import { Outlet } from "react-router-dom";
import Sidebar from "./Sidebar.jsx";
import TopBar from "./TopBar.jsx";
import ConfirmDialog from "./ConfirmDialog.jsx";
import { useAuth } from "../hooks/useAuth.jsx";
import { LOGOUT } from "../utils/texts.js";
import { getAlerts } from "../api/alerts.js";
import { useChangePolling } from "../hooks/useChangePolling.js";

const NARROW_QUERY = "(max-width: 899px)"; // A15: below ~900 px the sidebar is an overlay, hidden by default

function useIsNarrow() {
  const get = () => typeof window !== "undefined" && !!window.matchMedia?.(NARROW_QUERY).matches;
  const [narrow, setNarrow] = useState(get);
  useEffect(() => {
    const mq = window.matchMedia?.(NARROW_QUERY);
    if (!mq) return undefined;
    const onChange = () => setNarrow(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  return narrow;
}

/** Shell of every internal page: Sidebar + Top Bar + page content (spec §8). */
export default function AppLayout() {
  const { user, logout, refreshUser } = useAuth();
  const narrow = useIsNarrow();
  const [sidebarOpen, setSidebarOpen] = useState(!narrow); // visible by default on desktop
  const [confirmLogout, setConfirmLogout] = useState(false);

  useEffect(() => {
    setSidebarOpen(!narrow);
  }, [narrow]);

  // "Who am I" for the Top Bar name. A 401 is handled by the API client (back to Login);
  // other failures keep the name stored at login.
  useEffect(() => {
    refreshUser().catch(() => {});
  }, [refreshUser]);

  const toggleSidebar = useCallback(() => setSidebarOpen((o) => !o), []);
  const closeOverlay = useCallback(() => narrow && setSidebarOpen(false), [narrow]);
  const askLogout = useCallback(() => setConfirmLogout(true), []);
  const cancelLogout = useCallback(() => setConfirmLogout(false), []);

  // Bell counter = number of stored alerts (GET /alerts). Loaded when the app opens, updated at once from
  // the user's own actions (analysis, deletion) and by the automatic refresh below.
  // Unknown (failed request) = null, which hides the badge like a count of 0 (A9).
  const [alertCount, setAlertCount] = useState(null);
  const refreshAlertCount = useCallback(() => {
    getAlerts()
      .then((r) => setAlertCount(Number.isInteger(r?.active_count) ? r.active_count : null))
      .catch(() => setAlertCount(null));
  }, []);
  useEffect(() => {
    refreshAlertCount();
  }, [refreshAlertCount]);

  // Automatic refresh (spec §10, D11, Session 12): GET /changes every poll_seconds while the tab is visible.
  // A new version refreshes the bell, and dataVersion tells Dashboard and Alerts to fetch again.
  // checkChanges() checks at once after the user's own actions.
  const [dataVersion, setDataVersion] = useState(0);
  const onDataChanged = useCallback(() => {
    setDataVersion((v) => v + 1);
    refreshAlertCount();
  }, [refreshAlertCount]);
  const checkChanges = useChangePolling(onDataChanged);

  return (
    <div className="flex h-full min-h-screen bg-page">
      {narrow ? (
        sidebarOpen && (
          <div className="fixed inset-0 z-40 flex">
            <div className="h-full shadow-2xl">
              <Sidebar onLogout={askLogout} onNavigate={closeOverlay} />
            </div>
            <button type="button" aria-label="Close sidebar" className="flex-1 bg-navy-950/40" onClick={closeOverlay} />
          </div>
        )
      ) : (
        <aside
          data-testid="sidebar-column"
          className={`h-screen shrink-0 overflow-hidden transition-[width] duration-200 ${sidebarOpen ? "w-[250px]" : "w-0"}`}
          aria-hidden={!sidebarOpen}
        >
          <div className="sticky top-0 h-screen">
            <Sidebar onLogout={askLogout} />
          </div>
        </aside>
      )}

      <div className="flex h-screen min-w-0 flex-1 flex-col">
        <TopBar user={user} alertCount={alertCount} onToggleSidebar={toggleSidebar} />
        <main className="flex-1 overflow-y-auto px-4 py-6 sm:px-8 sm:py-7">
          <Outlet context={{ toggleSidebar, sidebarOpen, alertCount, setAlertCount, refreshAlertCount, dataVersion, checkChanges }} />
        </main>
      </div>

      <ConfirmDialog
        open={confirmLogout}
        message={LOGOUT.question}
        confirmLabel={LOGOUT.ok}
        cancelLabel={LOGOUT.cancel}
        onConfirm={() => {
          setConfirmLogout(false);
          logout();
        }}
        onCancel={cancelLogout}
      />
    </div>
  );
}
