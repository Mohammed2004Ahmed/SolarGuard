import { useOutletContext } from "react-router-dom";
import PageHeader from "../components/PageHeader.jsx";
import {
  LatestAlertCard, MonthlySummaryCard, SystemStatusCard, TodayLossCard, TodayProductionCard,
} from "../components/dashboard/DashboardCards.jsx";
import PanelConditionCard from "../components/dashboard/PanelConditionCard.jsx";
import { getDashboard } from "../api/dashboard.js";
import { useApiData } from "../hooks/useApiData.js";

/**
 * Dashboard (spec §9.2). Every value comes from GET /api/dashboard (Demo Dataset in Phase 1).
 * Two columns as in the reference: left System Status, Today's Production, Today's Production Performance,
 * Monthly Summary; right Latest Alert, Panel Condition Distribution. Cards are isolated: a card with an
 * error shows it inside itself only. If the server is unreachable, one clear message is shown.
 * Refreshed in the background when GET /changes reports a new version (Session 12, spec §10).
 */
export default function DashboardPage() {
  const { dataVersion = 0 } = useOutletContext() ?? {};
  const { data, error } = useApiData(getDashboard, dataVersion);
  const cards = data?.cards ?? {};

  return (
    <div className="mx-auto w-full max-w-[1400px]">
      <PageHeader page="dashboard" />

      {error && (
        <p role="alert" className="mt-5 rounded-xl bg-[#fde2e0] px-5 py-3 text-[15px] font-medium text-danger">
          {error.message}
        </p>
      )}

      <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-2">
        <div className="flex flex-col gap-6">
          <SystemStatusCard card={cards.system_status} />
          <TodayProductionCard card={cards.today_production} />
          <TodayLossCard card={cards.today_financial_loss} />
          <MonthlySummaryCard card={cards.monthly_summary} />
        </div>
        <div className="flex flex-col gap-6">
          <LatestAlertCard card={cards.latest_alert} />
          <PanelConditionCard card={cards.panel_condition_distribution} />
        </div>
      </div>
    </div>
  );
}
