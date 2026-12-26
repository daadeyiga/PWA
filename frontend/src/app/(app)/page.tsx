"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { DateTime } from "luxon";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api/client";
import { APP_TIMEZONE } from "@/lib/config";
import { formatClock, formatLongDate, formatMinutes, formatTime } from "@/lib/format";
import type { Activity, Goal, Habit, Review, ScheduleBlock, Settings, Summary, Task, TrackingState } from "@/lib/api/types";
import { Dot } from "@/components/ui/Dot";
import { ErrorText, ghostBtn, primaryBtn } from "@/components/ui/form";

const EVENTS: Record<string, string> = {
  created: "Created",
  completed: "Marked as done",
  cancelled: "Cancelled",
  reopened: "Reopened",
  started: "Started tracking",
  paused: "Paused for a break",
  resumed: "Resumed",
  stopped: "Stopped tracking",
  scheduled: "Planned in the calendar",
  rescheduled: "Plan moved",
  unscheduled: "Removed from the calendar",
  updated: "Edited",
};

const TREND = [
  { days: 7, label: "1W" },
  { days: 30, label: "1M" },
  { days: 90, label: "3M" },
];

type Data = {
  today: string;
  greeting: string;
  name: string | null;
  review: Review | null;
  yesterday: Review | null;
  overdue: number;
  blocks: ScheduleBlock[];
  trend: Summary | null;
  todayCats: Summary["categories"];
  habits: Habit[];
  goals: Goal[];
  activity: Activity[];
};

function msg(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

const ok = <T,>(r: PromiseSettledResult<T>): T | null => (r.status === "fulfilled" ? r.value : null);

export default function DashboardPage() {
  const [data, setData] = useState<Data | null>(null);
  const [state, setState] = useState<TrackingState | null>(null);
  const [receivedAt, setReceivedAt] = useState(0);
  const [now, setNow] = useState(0);
  const [trendDays, setTrendDays] = useState(30);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const apply = useCallback((s: TrackingState) => {
    const t = performance.now();
    setReceivedAt(t);
    setNow(t);
    setState(s);
  }, []);

  const load = useCallback(async () => {
    const local = DateTime.now().setZone(APP_TIMEZONE);
    const today = local.toISODate()!;
    const yesterday = local.minus({ days: 1 }).toISODate()!;
    const from90 = local.minus({ days: 89 }).toISODate()!;
    const [review, prev, overdue, blocks, trend, cats, habits, goals, activity, settings, tracking] = await Promise.allSettled([
      api<Review>(`/reviews/${today}/live`),
      api<Review>(`/reviews/${yesterday}/live`),
      api<Task[]>("/tasks?overdue=true&limit=100"),
      api<ScheduleBlock[]>(`/schedules?from=${today}&to=${today}`),
      api<Summary>(`/analytics/summary?from=${from90}&to=${today}`),
      api<Summary>(`/analytics/summary?from=${today}&to=${today}`),
      api<Habit[]>("/habits"),
      api<Goal[]>("/goals?status=in_progress"),
      api<Activity[]>("/activity?limit=8"),
      api<Settings>("/settings"),
      api<TrackingState>("/tracking/active"),
    ]);
    const t = ok(tracking);
    if (t) apply(t);
    if (review.status === "rejected") setError(msg(review.reason));
    const h = local.hour;
    setData({
      today,
      greeting: h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening",
      name: ok(settings)?.display_name ?? null,
      review: ok(review),
      yesterday: ok(prev),
      overdue: ok(overdue)?.length ?? 0,
      blocks: ok(blocks) ?? [],
      trend: ok(trend),
      todayCats: ok(cats)?.categories ?? [],
      habits: ok(habits) ?? [],
      goals: ok(goals) ?? [],
      activity: ok(activity) ?? [],
    });
  }, [apply]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
    const id = setInterval(() => void load(), 60_000); // keeps the numbers fresh without a reload
    return () => clearInterval(id);
  }, [load]);

  const running = state !== null && state.state !== "idle";
  useEffect(() => {
    if (!running) return;
    const id = setInterval(() => setNow(performance.now()), 500);
    return () => clearInterval(id);
  }, [running]);

  async function act(path: string, body?: object) {
    setBusy(true);
    setError(null);
    try {
      apply(await api<TrackingState>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined }));
      await load();
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  }

  if (!data) return error ? <ErrorText message={error} /> : <p className="text-sm text-[#5A6280]">Loading...</p>;

  const r = data.review;
  const delta = r?.score != null && data.yesterday?.score != null ? Math.round(r.score) - Math.round(data.yesterday.score) : null;
  const remaining = r ? r.tasks_total - r.tasks_completed : 0;
  const pct = r && r.tasks_total ? Math.round((r.tasks_completed / r.tasks_total) * 100) : 0;
  const dueHabits = data.habits.filter((h) => h.today === "done" || h.today === "pending");
  const doneHabits = dueHabits.filter((h) => h.today === "done").length;

  const elapsedSinceReceive = running ? Math.max(0, (now - receivedAt) / 1000) : 0;
  const worked = (state?.task_worked_seconds ?? 0) + (state?.state === "working" ? elapsedSinceReceive : 0);
  const breakSeconds =
    state?.state === "break" && state.segment_started_at
      ? (new Date(state.server_now).getTime() - new Date(state.segment_started_at).getTime()) / 1000 + elapsedSinceReceive
      : 0;

  const trendRows = (data.trend?.days ?? []).slice(-trendDays).map((d) => ({
    label: DateTime.fromISO(d.date).toFormat(trendDays > 14 ? "d LLL" : "ccc d"),
    score: d.score,
  }));
  const catTotal = data.todayCats.reduce((a, c) => a + c.minutes, 0);

  const card = "rounded-2xl border border-[#E3E7F3] bg-white p-5";
  const label = "text-xs font-semibold uppercase tracking-wide text-[#5A6280]";

  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="text-3xl font-bold">
        {data.greeting}
        {data.name ? `, ${data.name}` : ""}
      </h1>
      <p className="mt-1 text-sm text-[#5A6280]">Plan. Track. Improve. &middot; {formatLongDate(data.today)}</p>
      <div className="mt-4">
        <ErrorText message={error} />
      </div>

      <div className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <section className={card}>
          <p className={label}>Productivity score</p>
          <p className="mt-2 text-4xl font-bold">
            {r?.score != null ? Math.round(r.score) : "-"}
            <span className="text-base font-medium text-[#5A6280]"> / 100</span>
          </p>
          <p className="mt-1 text-sm text-[#5A6280]">
            {delta === null ? "Nothing to compare yet" : `${delta > 0 ? "+" : ""}${delta} vs yesterday`}
          </p>
          <Link href="/analytics/review" className="mt-2 inline-block text-sm font-semibold text-[#2F5BFF]">
            See how it is calculated
          </Link>
        </section>
        <section className={card}>
          <p className={label}>Tasks completed</p>
          <p className="mt-2 text-4xl font-bold">
            {r?.tasks_completed ?? 0}
            <span className="text-base font-medium text-[#5A6280]"> / {r?.tasks_total ?? 0}</span>
          </p>
          <p className="mt-1 text-sm text-[#5A6280]">
            {pct}% &middot; {remaining} remaining{data.overdue > 0 && `, ${data.overdue} overdue`}
          </p>
        </section>
        <section className={card}>
          <p className={label}>Working time</p>
          <p className="mt-2 text-4xl font-bold">{formatMinutes(r?.work_minutes ?? 0)}</p>
          <p className="mt-1 text-sm text-[#5A6280]">{r && r.planned_minutes ? `of ${formatMinutes(r.planned_minutes)} planned` : "Nothing planned today"}</p>
        </section>
        <section className={card}>
          <p className={label}>Break time</p>
          <p className="mt-2 text-4xl font-bold">{formatMinutes(r?.break_minutes ?? 0)}</p>
          <p className="mt-1 text-sm text-[#5A6280]">Today so far</p>
        </section>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <section className={`${card} lg:col-span-2`}>
          <p className={label}>Active task</p>
          {state && state.state !== "idle" && state.task ? (
            <div className="mt-2">
              <p className="text-lg font-bold">{state.task.title}</p>
              <p className="inline-flex items-center gap-2 text-sm text-[#5A6280]">
                <Dot color={state.task.category_color} />
                {state.task.category_name} &middot; {state.state === "working" ? "In progress" : "On a break"}
              </p>
              <p className="mt-3 text-5xl font-bold tabular-nums" aria-live="off">
                {formatClock(state.state === "working" ? worked : breakSeconds)}
              </p>
              <p className="mt-1 text-sm text-[#5A6280]">
                {state.state === "working" ? "Time on this task" : "Break time"}. Counted from server timestamps, so a refresh never loses it.
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                {state.state === "working" ? (
                  <button className={ghostBtn} disabled={busy} onClick={() => act("/tracking/pause")}>
                    Take a break
                  </button>
                ) : (
                  <button className={primaryBtn} disabled={busy} onClick={() => act("/tracking/resume")}>
                    Resume
                  </button>
                )}
                <button className={primaryBtn} disabled={busy} onClick={() => act("/tracking/stop", { complete: true })}>
                  Stop and complete
                </button>
              </div>
            </div>
          ) : (
            <div className="mt-2">
              <p className="text-[#5A6280]">Nothing is being tracked.</p>
              <Link href="/tracker" className={`${primaryBtn} mt-3 inline-block`}>
                Start tracking
              </Link>
            </div>
          )}
        </section>

        <section className={card}>
          <div className="flex items-center justify-between">
            <p className={label}>Today&apos;s schedule</p>
            <Link href="/planner" className="text-sm font-semibold text-[#2F5BFF]">
              View planner
            </Link>
          </div>
          {data.blocks.length === 0 ? (
            <p className="mt-3 text-sm text-[#5A6280]">Nothing planned for today.</p>
          ) : (
            <ul className="mt-3 space-y-2">
              {data.blocks.map((b) => (
                <li key={b.id} className="flex items-center gap-3 text-sm">
                  <span className="w-28 shrink-0 whitespace-nowrap tabular-nums text-[#5A6280]">
                    {formatTime(b.start_at)} - {formatTime(b.end_at)}
                  </span>
                  <Dot color={b.category_color} />
                  <span className={b.task_status === "completed" ? "text-[#5A6280] line-through" : "font-medium"}>{b.task_title}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <section className={`${card} lg:col-span-2`}>
          <div className="flex items-center justify-between">
            <p className={label}>Productivity trend</p>
            <div className="flex gap-1 rounded-lg bg-[#F4F6FB] p-1" role="tablist">
              {TREND.map((t) => (
                <button
                  key={t.days}
                  role="tab"
                  aria-selected={trendDays === t.days}
                  onClick={() => setTrendDays(t.days)}
                  className={`rounded-md px-3 py-1 text-sm font-semibold ${trendDays === t.days ? "bg-white shadow-sm" : "text-[#5A6280]"}`}
                >
                  {t.label}
                </button>
              ))}
            </div>
          </div>
          {trendRows.some((d) => d.score !== null) ? (
            <div className="mt-3 h-56">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={trendRows}>
                  <CartesianGrid stroke="#EEF0F6" vertical={false} />
                  <XAxis dataKey="label" tick={{ fontSize: 12 }} interval="preserveStartEnd" />
                  <YAxis domain={[0, 100]} width={32} tick={{ fontSize: 12 }} />
                  <Tooltip />
                  <Line type="monotone" dataKey="score" name="Score" stroke="#2F5BFF" strokeWidth={2} dot={false} connectNulls />
                </LineChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="mt-3 text-sm text-[#5A6280]">Scores appear here once your daily reviews are saved.</p>
          )}
        </section>

        <section className={card}>
          <p className={label}>Time by category</p>
          {data.todayCats.length === 0 ? (
            <p className="mt-3 text-sm text-[#5A6280]">No time tracked yet today.</p>
          ) : (
            <>
              <p className="mt-2 text-2xl font-bold">{formatMinutes(catTotal)} <span className="text-sm font-medium text-[#5A6280]">tracked</span></p>
              <ul className="mt-3 space-y-2">
                {data.todayCats.map((c) => (
                  <li key={c.name} className="text-sm">
                    <div className="flex justify-between">
                      <span className="inline-flex items-center gap-2">
                        <Dot color={c.color} />
                        {c.name}
                      </span>
                      <span className="font-semibold">{formatMinutes(c.minutes)}</span>
                    </div>
                    <div className="mt-1 h-1.5 rounded bg-[#EEF0F6]">
                      <div className="h-1.5 rounded" style={{ width: `${(c.minutes / catTotal) * 100}%`, background: c.color }} />
                    </div>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <section className={card}>
          <p className={label}>Quick actions</p>
          <div className="mt-3 grid grid-cols-2 gap-2 text-center text-sm font-semibold">
            {[
              ["/tasks", "Create task"],
              ["/tracker", "Start tracking"],
              ["/habits", "Add habit"],
              ["/goals", "Create goal"],
              ["/journal", "Record journal entry"],
            ].map(([href, text]) => (
              <Link key={href} href={href} className="rounded-xl border border-[#D5DAEC] px-3 py-3 hover:bg-[#F4F6FB]">
                {text}
              </Link>
            ))}
          </div>
        </section>

        <section className={card}>
          <p className={label}>Daily progress</p>
          <div className="mt-3 space-y-3 text-sm">
            <div>
              <div className="flex justify-between">
                <span>Habits</span>
                <span className="font-semibold">
                  {doneHabits} of {dueHabits.length}
                </span>
              </div>
              <div className="mt-1 h-1.5 rounded bg-[#EEF0F6]">
                <div className="h-1.5 rounded bg-[#1FA67A]" style={{ width: `${dueHabits.length ? (doneHabits / dueHabits.length) * 100 : 0}%` }} />
              </div>
            </div>
            {data.goals.slice(0, 3).map((g) => (
              <div key={g.id}>
                <div className="flex justify-between gap-2">
                  <span className="truncate">{g.title}</span>
                  <span className="font-semibold">{Math.round(g.percent)}%</span>
                </div>
                <div className="mt-1 h-1.5 rounded bg-[#EEF0F6]">
                  <div className="h-1.5 rounded bg-[#2F5BFF]" style={{ width: `${Math.min(100, g.percent)}%` }} />
                </div>
              </div>
            ))}
            {data.goals.length === 0 && <p className="text-[#5A6280]">No goals in progress.</p>}
          </div>
        </section>

        <section className={card}>
          <p className={label}>Key insights</p>
          {r && r.observations.length > 0 ? (
            <ul className="mt-3 list-disc space-y-2 pl-5 text-sm">
              {r.observations.map((o) => (
                <li key={o}>{o}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-3 text-sm text-[#5A6280]">Insights show up once there is something to look at today.</p>
          )}
        </section>
      </div>

      <section className={`${card} mt-4`}>
        <p className={label}>Recent activity</p>
        {data.activity.length === 0 ? (
          <p className="mt-3 text-sm text-[#5A6280]">Nothing yet.</p>
        ) : (
          <ul className="mt-3 divide-y divide-[#EEF0F6] text-sm">
            {data.activity.map((a) => (
              <li key={a.id} className="flex justify-between gap-4 py-2">
                <span>
                  <span className="font-semibold">{a.task_title}</span>
                  <span className="text-[#5A6280]"> &middot; {EVENTS[a.event_type] ?? a.event_type}</span>
                </span>
                <span className="shrink-0 text-[#9AA2C0]">{DateTime.fromISO(a.created_at).setZone(APP_TIMEZONE).toFormat("ccc HH:mm")}</span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
