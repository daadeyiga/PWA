"use client";

import { useEffect, useMemo, useState } from "react";
import { DateTime } from "luxon";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api/client";
import { APP_TIMEZONE } from "@/lib/config";
import { formatMinutes } from "@/lib/format";
import type { Settings, Summary } from "@/lib/api/types";
import { Dot } from "@/components/ui/Dot";
import { ErrorText, ghostBtn, primaryBtn } from "@/components/ui/form";

type Mode = "week" | "month";

function msg(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

// The period that contains `anchor`. Weeks follow the "week starts on" setting.
function period(mode: Mode, anchor: DateTime, weekStartsOn: 0 | 1) {
  if (mode === "month") return { start: anchor.startOf("month"), end: anchor.endOf("month").startOf("day") };
  const back = (anchor.weekday % 7 - weekStartsOn + 7) % 7; // luxon: Monday 1 ... Sunday 7
  const start = anchor.startOf("day").minus({ days: back });
  return { start, end: start.plus({ days: 6 }) };
}

export default function ReportsPage() {
  const [mode, setMode] = useState<Mode>("week");
  const [anchor, setAnchor] = useState<DateTime | null>(null);
  const [today, setToday] = useState<DateTime | null>(null);
  const [weekStartsOn, setWeekStartsOn] = useState<0 | 1>(1);
  const [data, setData] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void Promise.resolve().then(() => {
      const t = DateTime.now().setZone(APP_TIMEZONE).startOf("day");
      setToday(t);
      setAnchor(t);
    });
    api<Settings>("/settings")
      .then((s) => setWeekStartsOn(s.week_starts_on))
      .catch(() => undefined);
  }, []);

  const range = useMemo(() => (anchor && today ? period(mode, anchor, weekStartsOn) : null), [mode, anchor, today, weekStartsOn]);
  // the period may reach into the future; only ask for days up to today
  const to = range && today ? (range.end > today ? today : range.end) : null;
  const key = range && to ? `${range.start.toISODate()}|${to.toISODate()}` : null;

  useEffect(() => {
    if (!key) return;
    const [from, until] = key.split("|");
    let stale = false;
    api<Summary>(`/analytics/summary?from=${from}&to=${until}`)
      .then((s) => {
        if (stale) return;
        setData(s);
        setError(null);
      })
      .catch((e) => !stale && setError(msg(e)));
    return () => {
      stale = true;
    };
  }, [key]);

  if (!range || !today || !anchor) return <p className="text-sm text-[#5A6280]">Loading...</p>;

  const title =
    mode === "month"
      ? range.start.toFormat("LLLL yyyy")
      : `${range.start.toFormat("d")} - ${range.end.toFormat("d LLL yyyy")}`.replace(/^(\d+) - /, (_, d) =>
          range.start.month === range.end.month ? `${d} - ` : `${range.start.toFormat("d LLL")} - `,
        );
  const atPresent = range.end >= today;
  const step = (dir: 1 | -1) => setAnchor(anchor.plus(mode === "week" ? { weeks: dir } : { months: dir }));
  const switchMode = (m: Mode) => {
    setMode(m);
    setData(null);
  };

  const days = data?.days ?? [];
  const t = data?.totals;
  const chart = days.map((d) => ({ label: DateTime.fromISO(d.date).toFormat(mode === "month" ? "d" : "ccc d"), score: d.score }));
  const maxCat = Math.max(1, ...(data?.categories ?? []).map((c) => c.minutes));
  const tasksTotal = days.reduce((a, d) => a + (d.tasks_total ?? 0), 0);
  const allKnown = days.length > 0 && days.every((d) => d.tasks_total !== null);
  const top = data?.categories[0];
  const accuracy = t && t.planned_minutes > 0 ? Math.round((t.work_minutes / t.planned_minutes) * 100) : null;

  const card = "rounded-2xl border border-[#E3E7F3] bg-white p-5";

  return (
    <div className="mx-auto max-w-5xl">
      <h1 className="text-3xl font-bold">Reports</h1>
      <p className="mt-1 text-sm text-[#5A6280]">Worked out live from your saved sessions, so they are always current.</p>

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <div className="flex gap-1 rounded-xl bg-white p-1 shadow-sm" role="tablist">
          {(["week", "month"] as const).map((m) => (
            <button
              key={m}
              role="tab"
              aria-selected={mode === m}
              onClick={() => switchMode(m)}
              className={`rounded-lg px-4 py-1.5 text-sm font-semibold ${mode === m ? "bg-[#2F5BFF] text-white" : "text-[#5A6280]"}`}
            >
              {m === "week" ? "Weekly" : "Monthly"}
            </button>
          ))}
        </div>
        <button className={ghostBtn} aria-label="Previous period" onClick={() => step(-1)}>
          &larr;
        </button>
        <h2 className="min-w-44 text-center text-lg font-bold">{title}</h2>
        <button className={ghostBtn} aria-label="Next period" disabled={atPresent} onClick={() => step(1)}>
          &rarr;
        </button>
        {!atPresent && (
          <button className={primaryBtn} onClick={() => setAnchor(today)}>
            Today
          </button>
        )}
      </div>

      <div className="mt-4">
        <ErrorText message={error} />
      </div>

      <div className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          ["Worked", formatMinutes(t?.work_minutes ?? 0)],
          ["Planned", formatMinutes(t?.planned_minutes ?? 0)],
          ["Tasks done", String(t?.tasks_completed ?? 0)],
          ["Average score", t?.avg_score != null ? String(Math.round(t.avg_score)) : "-"],
        ].map(([label, value]) => (
          <section key={label} className={card}>
            <p className="text-xs font-semibold uppercase tracking-wide text-[#5A6280]">{label}</p>
            <p className="mt-2 text-3xl font-bold">{value}</p>
          </section>
        ))}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <section className={`${card} lg:col-span-2`}>
          <h2 className="font-bold">Score by day</h2>
          {chart.some((d) => d.score !== null) ? (
            <div className="mt-3 h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chart}>
                  <CartesianGrid stroke="#EEF0F6" vertical={false} />
                  <XAxis dataKey="label" tick={{ fontSize: 12 }} interval={mode === "month" ? 1 : 0} />
                  <YAxis domain={[0, 100]} width={32} tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Bar dataKey="score" name="Score" fill="#2F5BFF" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="mt-3 text-sm text-[#5A6280]">No scores in this period yet. They appear once a daily review is saved.</p>
          )}
        </section>

        <section className={card}>
          <h2 className="font-bold">Hours by category</h2>
          {(data?.categories ?? []).length === 0 ? (
            <p className="mt-3 text-sm text-[#5A6280]">No time tracked in this period.</p>
          ) : (
            <ul className="mt-3 space-y-2">
              {data!.categories.map((c) => (
                <li key={c.name} className="text-sm">
                  <div className="flex justify-between">
                    <span className="inline-flex items-center gap-2">
                      <Dot color={c.color} />
                      {c.name}
                    </span>
                    <span className="font-semibold">{formatMinutes(c.minutes)}</span>
                  </div>
                  <div className="mt-1 h-1.5 rounded bg-[#EEF0F6]">
                    <div className="h-1.5 rounded" style={{ width: `${(c.minutes / maxCat) * 100}%`, background: c.color }} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section className={`${card} mt-4 overflow-x-auto`}>
        <h2 className="font-bold">Day by day</h2>
        <table className="mt-3 w-full text-sm">
          <thead className="text-left text-xs uppercase tracking-wide text-[#5A6280]">
            <tr>
              {["Day", "Tasks done", "Planned time", "Actual time", "Score"].map((h) => (
                <th key={h} className="py-2 pr-4 font-semibold">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {days.map((d) => (
              <tr key={d.date} className="border-t border-[#EEF0F6]">
                <td className="py-2 pr-4">{DateTime.fromISO(d.date).toFormat("ccc d LLL")}</td>
                <td className="py-2 pr-4">{d.tasks_total !== null ? `${d.tasks_completed} of ${d.tasks_total}` : d.tasks_completed}</td>
                <td className="py-2 pr-4">{formatMinutes(d.planned_minutes)}</td>
                <td className="py-2 pr-4">{formatMinutes(d.work_minutes)}</td>
                <td className="py-2 pr-4 font-semibold">{d.score !== null ? Math.round(d.score) : "-"}</td>
              </tr>
            ))}
            {days.length > 0 && t && (
              <tr className="border-t-2 border-[#D5DAEC] font-bold">
                <td className="py-2 pr-4">{mode === "week" ? "Week" : "Month"}</td>
                <td className="py-2 pr-4">{allKnown ? `${t.tasks_completed} of ${tasksTotal}` : t.tasks_completed}</td>
                <td className="py-2 pr-4">{formatMinutes(t.planned_minutes)}</td>
                <td className="py-2 pr-4">{formatMinutes(t.work_minutes)}</td>
                <td className="py-2 pr-4">{t.avg_score != null ? Math.round(t.avg_score) : "-"}</td>
              </tr>
            )}
          </tbody>
        </table>
        <p className="mt-2 text-xs text-[#5A6280]">&quot;Of&quot; shows once a day&apos;s review is saved. The score row is the average of scored days.</p>
      </section>

      <section className={`${card} mt-4`}>
        <h2 className="font-bold">Highlights</h2>
        {t && t.work_minutes > 0 ? (
          <ul className="mt-3 list-disc space-y-2 pl-5 text-sm">
            {t.best_day && (
              <li>
                Best day: {DateTime.fromISO(t.best_day.date).toFormat("cccc d LLL")} with a score of {Math.round(t.best_day.score ?? 0)}.
              </li>
            )}
            <li>
              You worked on {t.active_days} {t.active_days === 1 ? "day" : "days"}, {formatMinutes(t.avg_work_minutes_per_active_day)} on average.
            </li>
            {top && <li>Most time went to {top.name} ({formatMinutes(top.minutes)}).</li>}
            {accuracy !== null && <li>You worked {accuracy}% of the time you planned.</li>}
          </ul>
        ) : (
          <p className="mt-3 text-sm text-[#5A6280]">Nothing to highlight yet for this period.</p>
        )}
      </section>
    </div>
  );
}
