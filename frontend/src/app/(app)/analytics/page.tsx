"use client";

import { useCallback, useEffect, useState } from "react";
import { DateTime } from "luxon";
import { Bar, CartesianGrid, ComposedChart, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api/client";
import { APP_TIMEZONE } from "@/lib/config";
import { formatMinutes } from "@/lib/format";
import type { Summary } from "@/lib/api/types";
import { ErrorText } from "@/components/ui/form";

const RANGES = [
  { days: 7, label: "7 days" },
  { days: 30, label: "30 days" },
  { days: 90, label: "90 days" },
];

export default function OverviewPage() {
  const [days, setDays] = useState(7);
  const [data, setData] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async (n: number) => {
    setLoading(true);
    try {
      const to = DateTime.now().setZone(APP_TIMEZONE).startOf("day");
      const from = to.minus({ days: n - 1 });
      setData(await api<Summary>(`/analytics/summary?from=${from.toISODate()}&to=${to.toISODate()}`));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load(days);
  }, [days, load]);

  const t = data?.totals;
  const chart = (data?.days ?? []).map((d) => ({
    label: DateTime.fromISO(d.date).toFormat(days > 14 ? "d LLL" : "ccc d"),
    worked: Math.round((d.work_minutes / 60) * 100) / 100,
    planned: Math.round((d.planned_minutes / 60) * 100) / 100,
    score: d.score,
  }));
  const maxCat = Math.max(1, ...(data?.categories ?? []).map((c) => c.minutes));
  const hasWork = (t?.work_minutes ?? 0) > 0;

  return (
    <div className="mx-auto max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-3xl font-bold">Overview</h1>
        <div className="flex gap-1 rounded-xl bg-white p-1 shadow-sm" role="tablist">
          {RANGES.map((r) => (
            <button
              key={r.days}
              role="tab"
              aria-selected={days === r.days}
              onClick={() => setDays(r.days)}
              className={`rounded-lg px-4 py-1.5 text-sm font-medium ${days === r.days ? "bg-[#2F5BFF] text-white" : "text-[#5A6280] hover:bg-[#F4F6FB]"}`}
            >
              {r.label}
            </button>
          ))}
        </div>
      </div>
      <p className="mt-1 text-[#5A6280]">Where your time went and how the days scored.</p>

      <div className="mt-3">
        <ErrorText message={error} />
      </div>
      {loading && !data && <p className="mt-6 text-[#5A6280]">Loading...</p>}

      {data && t && (
        <div className={loading ? "opacity-60" : ""}>
          <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Kpi label="Average score" value={t.avg_score === null ? "-" : String(t.avg_score)} sub={t.best_day ? `best ${t.best_day.score} on ${DateTime.fromISO(t.best_day.date).toFormat("d LLL")}` : "no reviews yet"} />
            <Kpi label="Time worked" value={formatMinutes(t.work_minutes)} sub={`${formatMinutes(t.avg_work_minutes_per_active_day)} per active day`} />
            <Kpi label="Tasks completed" value={String(t.tasks_completed)} sub={`${t.active_days} active ${t.active_days === 1 ? "day" : "days"}`} />
            <Kpi label="Planned" value={formatMinutes(t.planned_minutes)} sub={t.planned_minutes ? `${Math.round((Math.min(t.work_minutes, t.planned_minutes) / t.planned_minutes) * 100)}% worked` : "nothing planned"} />
          </div>

          <section className="mt-4 rounded-2xl bg-white p-5 shadow-sm">
            <h2 className="text-lg font-semibold">Hours per day</h2>
            <p className="text-sm text-[#5A6280]">Worked against what you planned in the calendar.</p>
            <div className="mt-3 h-64" role="img" aria-label="Chart of hours worked and planned per day">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={chart} margin={{ top: 5, right: 10, left: -10, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E6E9F5" vertical={false} />
                  <XAxis dataKey="label" tick={{ fontSize: 12 }} interval="preserveStartEnd" />
                  <YAxis tick={{ fontSize: 12 }} unit=" h" />
                  <Tooltip formatter={(v) => `${v} h`} />
                  <Legend />
                  <Bar dataKey="planned" name="Planned" fill="#F6C873" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="worked" name="Worked" fill="#2F5BFF" radius={[4, 4, 0, 0]} />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          </section>

          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <section className="rounded-2xl bg-white p-5 shadow-sm">
              <h2 className="text-lg font-semibold">Daily score</h2>
              <p className="text-sm text-[#5A6280]">Days without a saved review have a gap.</p>
              <div className="mt-3 h-56" role="img" aria-label="Line chart of the daily score">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chart} margin={{ top: 5, right: 10, left: -20, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#E6E9F5" vertical={false} />
                    <XAxis dataKey="label" tick={{ fontSize: 12 }} interval="preserveStartEnd" />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 12 }} />
                    <Tooltip />
                    <Line dataKey="score" name="Score" stroke="#1FA67A" strokeWidth={2} dot={{ r: 3 }} connectNulls={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="rounded-2xl bg-white p-5 shadow-sm">
              <h2 className="text-lg font-semibold">Time by category</h2>
              {!hasWork ? (
                <p className="mt-3 text-sm text-[#5A6280]">No time tracked in this period.</p>
              ) : (
                <ul className="mt-4 space-y-3">
                  {data.categories.map((c) => (
                    <li key={c.name}>
                      <div className="flex justify-between text-sm">
                        <span className="flex items-center gap-2">
                          <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ backgroundColor: c.color }} aria-hidden />
                          {c.name}
                        </span>
                        <span className="font-medium">
                          {formatMinutes(c.minutes)} · {Math.round((c.minutes / t.work_minutes) * 100)}%
                        </span>
                      </div>
                      <div className="mt-1 h-2 overflow-hidden rounded-full bg-[#E6E9F5]">
                        <div className="h-full" style={{ width: `${(c.minutes / maxCat) * 100}%`, backgroundColor: c.color }} />
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        </div>
      )}
    </div>
  );
}

function Kpi({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="rounded-2xl bg-white p-4 shadow-sm">
      <div className="text-xs font-semibold uppercase tracking-wide text-[#8E98D6]">{label}</div>
      <div className="mt-1 text-2xl font-bold">{value}</div>
      <div className="text-xs text-[#5A6280]">{sub}</div>
    </div>
  );
}
