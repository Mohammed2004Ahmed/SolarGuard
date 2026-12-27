import { Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./hooks/useAuth.jsx";
import { NoticeProvider } from "./hooks/useNotice.jsx";
import AppLayout from "./components/AppLayout.jsx";
import RequireAuth from "./components/RequireAuth.jsx";
import LoginPage from "./pages/LoginPage.jsx";
import DashboardPage from "./pages/DashboardPage.jsx";
import EnergyMonitoringPage from "./pages/EnergyMonitoringPage.jsx";
import PanelInspectionPage from "./pages/PanelInspectionPage.jsx";
import AlertsPage from "./pages/AlertsPage.jsx";
import ReportsPage from "./pages/ReportsPage.jsx";
import SettingsPage from "./pages/SettingsPage.jsx";
import { PAGES } from "./pages/pageMeta.js";

function LoginRoute() {
  const { isAuthenticated } = useAuth();
  // Already signed in (e.g. after F5): go straight to Dashboard.
  return isAuthenticated ? <Navigate to={PAGES.dashboard.path} replace /> : <LoginPage />;
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginRoute />} />
      <Route
        element={
          <RequireAuth>
            <AppLayout />
          </RequireAuth>
        }
      >
        <Route path={PAGES.dashboard.path} element={<DashboardPage />} />
        <Route path={PAGES.energy.path} element={<EnergyMonitoringPage />} />
        <Route path={PAGES.inspection.path} element={<PanelInspectionPage />} />
        <Route path={PAGES.alerts.path} element={<AlertsPage />} />
        <Route path={PAGES.reports.path} element={<ReportsPage />} />
        <Route path={PAGES.settings.path} element={<SettingsPage />} />
      </Route>
      {/* The app opens on Login (no splash); RequireAuth sends signed-out users there. */}
      <Route path="*" element={<Navigate to={PAGES.dashboard.path} replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <NoticeProvider>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </NoticeProvider>
  );
}
