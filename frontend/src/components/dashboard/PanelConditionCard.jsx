import { useOutletContext } from "react-router-dom";
import { Cell, Pie, PieChart, ResponsiveContainer } from "recharts";
import { ChartPie, Ellipsis } from "lucide-react";
import Card, { CardMessage } from "../Card.jsx";
import { fmtCount, fmtPct } from "../../utils/format.js";
import { DASHBOARD } from "../../utils/texts.js";

// Design colours (spec §9.2): Clean green, Dusty yellow, Bird Droppings blue, Physical Damage orange, Electrical Fault red.
export const CLASS_COLOURS = {
  Clean: "#34a853",
  Dusty: "#f4c21b",
  "Bird Droppings": "#2f8fe8",
  "Physical Damage": "#f39325",
  "Electrical Fault": "#e0342b",
};

export default function PanelConditionCard({ card }) {
  // The "⋯" icon only hides and shows the sidebar; it offers no menu (spec §9.2).
  const outlet = useOutletContext() ?? {};
  const stats = card?.data ?? null;

  return (
    <Card data-testid="card-panel-condition" className="flex flex-1 flex-col overflow-hidden">
      <div className="flex items-center justify-between bg-navy-900 px-6 py-4">
        <div className="flex items-center gap-3">
          <ChartPie className="h-8 w-8 fill-[#8ab6ff] text-white" strokeWidth={1.6} aria-hidden="true" />
          <h2 className="text-[20px] font-semibold text-white">{DASHBOARD.distribution}</h2>
        </div>
        <button
          type="button"
          onClick={outlet.toggleSidebar}
          aria-label={DASHBOARD.toggleSidebar}
          title={DASHBOARD.toggleSidebar}
          className="rounded-md p-1 text-[#8ab6ff] hover:bg-white/10"
        >
          <Ellipsis className="h-7 w-7" strokeWidth={2.4} />
        </button>
      </div>

      <div className="flex flex-1 items-center px-6 py-6">
        {card?.error ? (
          <CardMessage className="w-full text-center">{card.error}</CardMessage>
        ) : !stats ? (
          <p className="w-full py-16 text-center text-[16px] text-slate-600">{DASHBOARD.noInspectionData}</p>
        ) : (
          <div className="flex w-full flex-col items-center gap-6 sm:flex-row sm:justify-between">
            <div className="relative h-[250px] w-[250px] shrink-0" data-testid="doughnut">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={stats.classes}
                    dataKey="count"
                    nameKey="class_name"
                    innerRadius="52%"
                    outerRadius="98%"
                    startAngle={90}
                    endAngle={-270}
                    stroke="#ffffff"
                    strokeWidth={2}
                    isAnimationActive={false}
                  >
                    {stats.classes.map((c) => (
                      <Cell key={c.class_name} fill={CLASS_COLOURS[c.class_name]} />
                    ))}
                  </Pie>
                </PieChart>
              </ResponsiveContainer>
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
                <span className="text-[34px] font-bold leading-none text-ink" data-testid="doughnut-total">{fmtCount(stats.total)}</span>
                <span className="mt-1 max-w-[110px] text-[13px] leading-tight text-slate-600">{DASHBOARD.totalTrainingImages}</span>
              </div>
            </div>
            <ul className="w-full max-w-[290px] space-y-3" data-testid="doughnut-legend">
              {stats.classes.map((c) => (
                <li key={c.class_name} className="grid grid-cols-[18px_1fr_auto_auto] items-center gap-x-3 text-[17px]">
                  <span className="h-4 w-4 rounded-full" style={{ background: CLASS_COLOURS[c.class_name] }} aria-hidden="true" />
                  <span className="text-ink">{c.class_name}</span>
                  <span className="text-right tabular-nums text-slate-600">{fmtCount(c.count)}</span>
                  <span className="w-[58px] text-right font-bold tabular-nums text-ink">{fmtPct(c.percent)}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Card>
  );
}
