"use client";

import { useCallback, useEffect, useState } from "react";
import { DateTime } from "luxon";
import { api } from "@/lib/api/client";
import { APP_TIMEZONE } from "@/lib/config";
import { formatClock, formatMinutes, formatSeconds, formatTime } from "@/lib/format";
import type { ScheduleBlock, Task, TrackedSession, TrackingState } from "@/lib/api/types";
import { Modal } from "@/components/ui/Modal";
import { Dot } from "@/components/ui/Dot";
import { ErrorText, Field, ghostBtn, inputClass, primaryBtn } from "@/components/ui/form";

function msg(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

export default function TrackerPage() {
  const [state, setState] = useState<TrackingState | null>(null);
  // What the server said, and when we heard it. The timer is worked out from these two,
  // so it keeps counting after a reload or on another device, and ignores the PC's own clock.
  const [receivedAt, setReceivedAt] = useState(0);
  const [now, setNow] = useState(0); // performance.now(), refreshed twice a second while something runs
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [sessions, setSessions] = useState<TrackedSession[]>([]);
  const [open, setOpen] = useState<Task[]>([]);
  const [planned, setPlanned] = useState<ScheduleBlock[]>([]);
  const [pick, setPick] = useState("");

  const apply = useCallback((s: TrackingState) => {
    const t = performance.now();
    setReceivedAt(t);
    setNow(t);
    setState(s);
  }, []);

  const loadSide = useCallback(async (s: TrackingState) => {
    const today = DateTime.fromISO(s.server_now).setZone(APP_TIMEZONE).toISODate()!;
    try {
      const [rows, tasks, blocks] = await Promise.all([
        api<TrackedSession[]>(`/tracking/sessions?from=${today}&to=${today}`),
        api<Task[]>("/tasks?status=todo&status=in_progress&sort=due_date"),
        api<ScheduleBlock[]>(`/schedules?from=${today}&to=${today}`),
      ]);
      setSessions(rows);
      setOpen(tasks);
      setPlanned(blocks.filter((b) => b.task_status === "todo" || b.task_status === "in_progress"));
    } catch (e) {
      setError(msg(e));
    }
  }, []);

  const refresh = useCallback(async () => {
    try {
      const s = await api<TrackingState>("/tracking/active");
      apply(s);
      setError(null);
      await loadSide(s);
    } catch (e) {
      setError(msg(e));
    }
  }, [apply, loadSide]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    refresh();
    // coming back to the tab (or from another device) re-syncs with the server
    const onVisible = () => document.visibilityState === "visible" && refresh();
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [refresh]);

  useEffect(() => {
    if (!state || state.state === "idle") return;
    const id = setInterval(() => setNow(performance.now()), 500);
    return () => clearInterval(id);
  }, [state]);

  // seconds since the server answered
  const sinceReply = state ? Math.max(0, now - receivedAt) / 1000 : 0;
  const worked = state ? state.task_worked_seconds + (state.state === "working" ? sinceReply : 0) : 0;
  const todayWorked = state ? state.today_worked_seconds + (state.state === "working" ? sinceReply : 0) : 0;
  const onBreakFor =
    state?.state === "break" && state.segment_started_at
      ? (Date.parse(state.server_now) - Date.parse(state.segment_started_at)) / 1000 + sinceReply
      : 0;

  useEffect(() => {
    if (!state || state.state === "idle" || !state.task) {
      document.title = "MyProductivity";
      return;
    }
    const label = state.state === "working" ? formatClock(worked) : "Break";
    document.title = `${label} · ${state.task.title}`;
  }, [state, worked]);
  useEffect(() => () => void (document.title = "MyProductivity"), []);

  async function act(path: string, body?: unknown) {
    setBusy(true);
    setError(null);
    try {
      const s = await api<TrackingState>(`/tracking/${path}`, {
        method: "POST",
        body: body ? JSON.stringify(body) : undefined,
      });
      apply(s);
      await loadSide(s);
    } catch (e) {
      setError(msg(e));
      refresh(); // the screen may be out of date, so ask the server again
    } finally {
      setBusy(false);
    }
  }

  const start = (taskId: string) => act("start", { task_id: taskId });

  if (!state) {
    return (
      <div className="mx-auto max-w-4xl">
        <h1 className="text-3xl font-bold">Live tracker</h1>
        <div className="mt-4">
          <ErrorText message={error} />
        </div>
        {!error && <p className="mt-6 text-[#5A6280]">Loading...</p>}
      </div>
    );
  }

  const task = state.task;
  const estimateSec = task?.estimate_minutes ? task.estimate_minutes * 60 : null;
  const plannedIds = new Set(planned.map((b) => b.task_id));

  return (
    <div className="mx-auto max-w-4xl">
      <h1 className="text-3xl font-bold">Live tracker</h1>
      <div className="mt-3">
        <ErrorText message={error} />
      </div>

      <section className="mt-4 rounded-2xl bg-white p-8 text-center shadow-sm" aria-live="off">
        {state.state === "idle" && (
          <>
            <p className="text-lg font-medium">Nothing is running</p>
            <p className="mt-1 text-[#5A6280]">Pick a task and press start.</p>
            <div className="mx-auto mt-5 flex max-w-md gap-2">
              <select className={inputClass} aria-label="Task to track" value={pick} onChange={(e) => setPick(e.target.value)}>
                <option value="">Choose a task</option>
                {open.map((t) => (
                  <option key={t.id} value={t.id}>
                    {plannedIds.has(t.id) ? "★ " : ""}
                    {t.title} ({t.category_name})
                  </option>
                ))}
              </select>
              <button className={primaryBtn} disabled={!pick || busy} onClick={() => start(pick)}>
                Start
              </button>
            </div>
            {open.length === 0 && <p className="mt-3 text-sm text-[#5A6280]">No open tasks yet. Add one on the Tasks page.</p>}
          </>
        )}

        {task && state.state !== "idle" && (
          <>
            <div className="flex items-center justify-center gap-2 text-[#5A6280]">
              <Dot color={task.category_color} />
              {task.category_name}
              <span aria-hidden>·</span>
              <span className={state.state === "break" ? "font-semibold text-amber-600" : "font-semibold text-green-600"}>
                {state.state === "break" ? "On a break" : "Working"}
              </span>
            </div>
            <h2 className="mt-2 text-2xl font-bold">{task.title}</h2>
            <div className="mt-4 font-mono text-6xl font-bold tabular-nums" role="timer">
              {state.state === "working" ? formatClock(worked) : formatClock(onBreakFor)}
            </div>
            <p className="mt-1 text-sm text-[#5A6280]">
              {state.state === "working"
                ? "Time on this task, all sessions together"
                : `Break time. ${formatSeconds(worked)} worked on this task so far`}
            </p>

            {estimateSec && (
              <div className="mx-auto mt-4 max-w-sm">
                <div className="h-2 overflow-hidden rounded-full bg-[#E6E9F5]">
                  <div
                    className={`h-full ${worked > estimateSec ? "bg-red-500" : "bg-[#2F5BFF]"}`}
                    style={{ width: `${Math.min(100, (worked / estimateSec) * 100)}%` }}
                  />
                </div>
                <p className="mt-1 text-xs text-[#5A6280]">
                  {formatSeconds(worked)} of {formatMinutes(task.estimate_minutes!)} estimated
                </p>
              </div>
            )}

            <div className="mt-6 flex justify-center gap-3">
              {state.state === "working" ? (
                <button className={ghostBtn} disabled={busy} onClick={() => act("pause")}>
                  Pause (break)
                </button>
              ) : (
                <button className={primaryBtn} disabled={busy} onClick={() => act("resume")}>
                  Resume work
                </button>
              )}
              <button className={ghostBtn} disabled={busy} onClick={() => setStopping(true)}>
                Stop
              </button>
            </div>
          </>
        )}
      </section>

      {state.state === "idle" && planned.length > 0 && (
        <section className="mt-6">
          <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-[#8E98D6]">Planned for today</h2>
          <ul className="divide-y divide-[#E6E9F5] rounded-2xl bg-white shadow-sm">
            {planned.map((b) => (
              <li key={b.id} className="flex items-center gap-3 px-5 py-3">
                <Dot color={b.category_color} />
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{b.task_title}</div>
                  <div className="text-sm text-[#5A6280]">
                    {formatTime(b.start_at)} to {formatTime(b.end_at)}
                  </div>
                </div>
                <button className={ghostBtn} disabled={busy} onClick={() => start(b.task_id)}>
                  Start
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="mt-6">
        <div className="mb-2 flex items-baseline justify-between">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-[#8E98D6]">Today</h2>
          <span className="text-sm font-medium">{formatSeconds(todayWorked)} worked</span>
        </div>
        {sessions.length === 0 ? (
          <div className="rounded-2xl bg-white px-5 py-6 text-[#5A6280] shadow-sm">No time tracked yet today.</div>
        ) : (
          <ul className="divide-y divide-[#E6E9F5] rounded-2xl bg-white shadow-sm">
            {sessions.map((s) => (
              <li key={s.id} className="flex items-center gap-3 px-5 py-3">
                <Dot color={s.category_color} />
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">{s.task_title}</div>
                  <div className="text-sm text-[#5A6280]">
                    {formatTime(s.started_at)} to {s.ended_at ? formatTime(s.ended_at) : "now"}
                    {s.break_seconds > 0 && ` · ${formatSeconds(s.break_seconds)} break after`}
                  </div>
                </div>
                <span className="text-sm font-medium">{s.ended_at ? formatSeconds(s.seconds) : "running"}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <Modal open={stopping} onClose={() => setStopping(false)} title="Stop tracking">
        <StopChoice
          title={task?.title ?? ""}
          busy={busy}
          onCancel={() => setStopping(false)}
          onChoose={async (complete) => {
            await act("stop", { complete });
            setStopping(false);
          }}
        />
      </Modal>
    </div>
  );
}

function StopChoice({
  title,
  busy,
  onCancel,
  onChoose,
}: {
  title: string;
  busy: boolean;
  onCancel: () => void;
  onChoose: (complete: boolean) => void;
}) {
  return (
    <div className="space-y-4">
      <Field label="">
        <p className="text-sm">
          Stop tracking <strong>{title}</strong>. Is the task finished?
        </p>
      </Field>
      <div className="flex flex-wrap justify-end gap-2">
        <button className={ghostBtn} onClick={onCancel}>
          Keep going
        </button>
        <button className={ghostBtn} disabled={busy} onClick={() => onChoose(false)}>
          Stop, task stays open
        </button>
        <button className={primaryBtn} disabled={busy} onClick={() => onChoose(true)}>
          Stop and mark done
        </button>
      </div>
    </div>
  );
}
