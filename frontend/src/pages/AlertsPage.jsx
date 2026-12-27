import { useEffect, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { CalendarDays, CircleAlert, Info, Lightbulb, Trash2, TriangleAlert, Zap } from "lucide-react";
import PageHeader from "../components/PageHeader.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import { deleteAlert, getAlerts } from "../api/alerts.js";
import { useApiData } from "../hooks/useApiData.js";
import { fmtDate, fmtTime } from "../utils/format.js";
import { PRIORITY_TINT } from "../utils/priority.js";
import { ALERTS, PRIORITY_LABEL } from "../utils/texts.js";

// Icons by priority (spec §9.5): warning triangle, lightning bolt, info circle.
function PriorityIcon({ priority }) {
  if (priority === "High") {
    return <TriangleAlert className="h-16 w-16 fill-[#e0342b] text-white" strokeWidth={1.8} aria-hidden="true" />;
  }
  if (priority === "Medium") {
    return <Zap className="h-14 w-14 fill-[#f5b324] text-[#f5b324]" strokeWidth={1.2} aria-hidden="true" />;
  }
  return <Info className="h-16 w-16 fill-[#1f6fe5] text-white" strokeWidth={1.8} aria-hidden="true" />;
}

function ActivePill({ count }) {
  if (!Number.isInteger(count)) return null;
  return (
    <span
      data-testid="active-alerts-pill"
      className="flex shrink-0 items-center gap-2.5 rounded-full bg-[#fde2e2] px-5 py-3 text-[18px] font-semibold text-[#d32f2f] ring-1 ring-[#f8c9c9] sm:text-[20px]"
    >
      <CircleAlert className="h-8 w-8 fill-[#e0342b] text-white" strokeWidth={2.2} aria-hidden="true" />
      {ALERTS.activeAlerts(count)}
    </span>
  );
}

function AlertCard({ alert, onDelete, disabled }) {
  const tint = PRIORITY_TINT[alert.priority] ?? PRIORITY_TINT.Low;
  return (
    <li
      data-testid="alert-card"
      data-priority={alert.priority}
      className={`relative overflow-hidden rounded-[20px] ring-1 ${tint.bg} ${tint.ring} shadow-[0_6px_18px_rgba(20,40,75,0.06)]`}
    >
      <span className={`absolute inset-y-0 left-0 w-[6px] ${tint.stripe}`} aria-hidden="true" />
      <div className="flex flex-col gap-4 py-5 pl-6 pr-4 sm:flex-row sm:items-stretch sm:pl-8">
        <div className="min-w-0 flex-1">
          <div className="flex gap-5">
            <div className="hidden w-[72px] shrink-0 items-start justify-center pt-3 sm:flex">
              <PriorityIcon priority={alert.priority} />
            </div>
            <div className="min-w-0">
              <span className={`inline-block rounded-full px-3.5 py-1 text-[14px] font-semibold ${tint.pill}`}>
                {PRIORITY_LABEL[alert.priority] ?? alert.priority}
              </span>
              <h2 className="mt-2 text-[20px] font-semibold text-ink">{alert.title}</h2>
              <p className="mt-0.5 text-[16px] text-slate-700">{alert.description}</p>
            </div>
          </div>
          <div className="mt-3 border-t border-slate-400/30 pt-3">
            <p className="flex items-start gap-2.5 text-[15px] text-slate-700">
              <Lightbulb className="mt-0.5 h-5 w-5 shrink-0 fill-[#f6c21c] text-[#b58300]" strokeWidth={1.6} aria-hidden="true" />
              <span>
                <span className="font-semibold text-ink">{ALERTS.recommendation}</span> {alert.recommendation}
              </span>
            </p>
          </div>
        </div>

        <div className="flex items-start gap-3 sm:w-[300px] sm:shrink-0 sm:border-l sm:border-slate-400/30 sm:pl-5">
          <CalendarDays className="mt-1 h-6 w-6 shrink-0 text-slate-600" strokeWidth={1.8} aria-hidden="true" />
          <div className="flex-1 text-[16px] text-slate-700" data-testid="alert-datetime">
            <p>{fmtDate(alert.created_at)}</p>
            <p>{fmtTime(alert.created_at)}</p>
          </div>
          <div className="self-stretch border-l border-slate-400/30 pl-3">
            <button
              type="button"
              onClick={() => onDelete(alert)}
              disabled={disabled}
              aria-label={ALERTS.deleteLabel}
              title={ALERTS.deleteLabel}
              className="rounded-lg p-1.5 text-[#e0342b] hover:bg-white/60 disabled:opacity-50"
            >
              <Trash2 className="h-7 w-7" strokeWidth={2} />
            </button>
          </div>
        </div>
      </div>
    </li>
  );
}

/**
 * Alerts (spec §9.5): stored alerts newest first, "{N} Active Alerts", delete after confirmation.
 * No Mark as Read, filters, history, charts or detail page.
 */
export default function AlertsPage() {
  const outlet = useOutletContext() ?? {};
  const setBellCount = outlet.setAlertCount;
  // Refreshed in the background when GET /changes reports a new version (Session 12, spec §10).
  const { data, error, loading } = useApiData(getAlerts, outlet.dataVersion ?? 0);
  const [alerts, setAlerts] = useState(null);
  const [count, setCount] = useState(null);
  const [pending, setPending] = useState(null); // alert waiting for confirmation
  const [busy, setBusy] = useState(false);
  const [deleteError, setDeleteError] = useState(null);

  useEffect(() => {
    if (!data) return;
    setAlerts(data.alerts ?? []);
    setCount(Number.isInteger(data.active_count) ? data.active_count : null);
    if (Number.isInteger(data.active_count)) setBellCount?.(data.active_count); // page and bell agree
  }, [data, setBellCount]);

  const confirmDelete = async () => {
    const target = pending;
    setPending(null);
    setBusy(true);
    setDeleteError(null);
    try {
      const res = await deleteAlert(target.id);
      setAlerts((list) => list.filter((a) => a.id !== target.id));
      if (Number.isInteger(res?.active_count)) {
        setCount(res.active_count);
        setBellCount?.(res.active_count);
      }
      outlet.checkChanges?.(); // refresh at once after the user's own action (spec §10)
    } catch {
      setDeleteError(ALERTS.deleteFailed); // the card stays
    } finally {
      setBusy(false);
    }
  };

  const loadMessage = error
    ? error.kind === "network" ? error.message : ALERTS.loadFailed
    : data?.error ?? null;

  return (
    <div className="mx-auto w-full max-w-[1400px]">
      <PageHeader page="alerts" right={<ActivePill count={loadMessage ? null : count} />} />

      {deleteError && (
        <p role="alert" className="mt-5 rounded-xl bg-[#fde2e0] px-5 py-3 text-[15px] font-medium text-danger">
          {deleteError}
        </p>
      )}

      <div className="mt-6">
        {loadMessage ? (
          <p role="alert" className="rounded-2xl bg-white px-6 py-5 text-[16px] text-slate-700 ring-1 ring-slate-200/60">
            {loadMessage}
          </p>
        ) : !loading && alerts && alerts.length === 0 ? (
          <p className="rounded-2xl bg-white px-6 py-8 text-center text-[17px] text-slate-600 ring-1 ring-slate-200/60">
            {ALERTS.empty}
          </p>
        ) : (
          <ul className="flex flex-col gap-5" data-testid="alert-list">
            {(alerts ?? []).map((a) => (
              <AlertCard key={a.id} alert={a} onDelete={setPending} disabled={busy} />
            ))}
          </ul>
        )}
      </div>

      <ConfirmDialog
        open={!!pending}
        message={ALERTS.confirmDelete}
        confirmLabel={ALERTS.yes}
        cancelLabel={ALERTS.cancel}
        onConfirm={confirmDelete}
        onCancel={() => setPending(null)}
      />
    </div>
  );
}
