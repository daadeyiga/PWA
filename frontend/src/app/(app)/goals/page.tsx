"use client";

import { useCallback, useEffect, useState } from "react";
import { DateTime } from "luxon";
import { api } from "@/lib/api/client";
import { APP_TIMEZONE } from "@/lib/config";
import { formatDate, formatHours, formatMinutes } from "@/lib/format";
import type { Category, Goal, GoalDetail, Habit, MetricType, Task } from "@/lib/api/types";
import { Modal } from "@/components/ui/Modal";
import { Dot } from "@/components/ui/Dot";
import { ErrorText, Field, ghostBtn, inputClass, primaryBtn } from "@/components/ui/form";

type StatusTab = "in_progress" | "completed" | "overdue" | "all";
type PeriodTab = "all" | Goal["period"];

const PERIODS: { key: PeriodTab; label: string }[] = [
  { key: "all", label: "All" },
  { key: "daily", label: "Daily" },
  { key: "weekly", label: "Weekly" },
  { key: "monthly", label: "Monthly" },
  { key: "long_term", label: "Long-term" },
];

const STATUS_STYLE = {
  in_progress: { chip: "bg-[#E6ECFF] text-[#2340C8]", bar: "bg-[#2F5BFF]", label: "In progress" },
  completed: { chip: "bg-green-50 text-green-700", bar: "bg-[#1FA67A]", label: "Completed" },
  overdue: { chip: "bg-red-50 text-red-700", bar: "bg-red-500", label: "Overdue" },
} as const;

function msg(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function amount(g: Goal, value: number): string {
  if (g.metric_type === "hours_logged") return formatHours(value);
  const noun = g.metric_type === "tasks_completed" ? ["task", "tasks"] : ["check-in", "check-ins"];
  return plural(Math.round(value * 100) / 100, noun[0], noun[1]);
}

function scopeText(g: GoalDetail | Goal): string {
  const linked = "linked_tasks" in g ? g.linked_tasks.length : 0;
  const range = `${formatDate(g.start_date)} to ${formatDate(g.end_date)}`;
  if (g.metric_type === "habit_completions") {
    const what = g.habit_name ?? (g.category_name ? `habits in ${g.category_name}` : "all habits");
    return `Counts check-ins for ${what}, ${range}.`;
  }
  const verb = g.metric_type === "hours_logged" ? "hours logged" : "tasks completed";
  const parts: string[] = [];
  if (g.category_name) parts.push(`in ${g.category_name}`);
  if (linked) parts.push(g.category_name ? "plus the linked tasks" : "on the linked tasks");
  return `Counts ${verb} ${parts.length ? parts.join(" ") : "on everything"}, ${range}.`;
}

function pace(g: Goal): string {
  if (g.status === "completed") return "Target reached.";
  if (g.status === "overdue") return `Ended with ${amount(g, g.remaining)} to go.`;
  const left = `${amount(g, g.remaining)} left over ${plural(g.days_left, "day", "days")}.`;
  if (g.per_day_needed === null) return left;
  const per =
    g.metric_type === "hours_logged"
      ? formatMinutes(Math.round(g.per_day_needed * 60))
      : `${Math.round(g.per_day_needed * 10) / 10} ${g.metric_type === "tasks_completed" ? "tasks" : "check-ins"}`;
  return `${left} That is about ${per} a day.`;
}

export default function GoalsPage() {
  const [goals, setGoals] = useState<Goal[] | null>(null);
  const [status, setStatus] = useState<StatusTab>("in_progress");
  const [period, setPeriod] = useState<PeriodTab>("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<GoalDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState<GoalDetail | "new" | null>(null);
  const [linking, setLinking] = useState(false);

  const load = useCallback(async () => {
    try {
      setGoals(await api<Goal[]>("/goals"));
      setError(null);
    } catch (e) {
      setError(msg(e));
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load();
  }, [load]);

  const loadDetail = useCallback(async (id: string) => {
    try {
      setDetail(await api<GoalDetail>(`/goals/${id}`));
    } catch (e) {
      setError(msg(e));
    }
  }, []);

  const shown = (goals ?? []).filter((g) => (status === "all" || g.status === status) && (period === "all" || g.period === period));
  const count = (s: Goal["status"]) => (goals ?? []).filter((g) => g.status === s).length;
  // keep a selection that is still in the list, otherwise the first one
  const activeId = shown.some((g) => g.id === selectedId) ? selectedId : (shown[0]?.id ?? null);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (activeId) loadDetail(activeId);
  }, [activeId, loadDetail, goals]);

  async function changed() {
    await load();
    if (activeId) await loadDetail(activeId);
  }

  async function unlink(taskId: string) {
    try {
      setDetail(await api<GoalDetail>(`/goals/${activeId}/tasks/${taskId}`, { method: "DELETE" }));
      await load();
    } catch (e) {
      setError(msg(e));
    }
  }

  async function archive() {
    if (!detail || !confirm("Archive this goal? You can restore it from the API later, but it disappears from this list.")) return;
    try {
      await api(`/goals/${detail.id}/archive`, { method: "POST" });
      setDetail(null);
      await load();
    } catch (e) {
      setError(msg(e));
    }
  }

  const tabs: { key: StatusTab; label: string; n: number }[] = [
    { key: "in_progress", label: "In progress", n: count("in_progress") },
    { key: "completed", label: "Completed", n: count("completed") },
    { key: "overdue", label: "Overdue", n: count("overdue") },
    { key: "all", label: "All", n: goals?.length ?? 0 },
  ];
  const sel = detail && detail.id === activeId ? detail : null;

  return (
    <div className="mx-auto max-w-5xl">
      <div className="flex items-center justify-between">
        <h1 className="text-3xl font-bold">Goals</h1>
        <button className={primaryBtn} onClick={() => setForm("new")}>
          New goal
        </button>
      </div>
      <p className="mt-1 text-[#5A6280]">Every goal has a number to hit, so progress is measured, not guessed.</p>

      <div className="mt-4 flex flex-wrap items-center gap-2" role="tablist">
        {tabs.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={status === t.key}
            onClick={() => setStatus(t.key)}
            className={`rounded-full px-4 py-1.5 text-sm font-medium ${
              status === t.key ? "bg-[#2F5BFF] text-white" : "bg-white text-[#5A6280] hover:bg-[#EEF0F6]"
            }`}
          >
            {t.label} <span className="opacity-70">{t.n}</span>
          </button>
        ))}
        <span className="mx-2 h-5 w-px bg-[#D5DAEC]" aria-hidden />
        {PERIODS.map((p) => (
          <button
            key={p.key}
            onClick={() => setPeriod(p.key)}
            aria-pressed={period === p.key}
            className={`rounded-full px-3 py-1.5 text-sm ${period === p.key ? "bg-[#151A3A] text-white" : "text-[#5A6280] hover:bg-white"}`}
          >
            {p.label}
          </button>
        ))}
      </div>

      <div className="mt-3">
        <ErrorText message={error} />
      </div>

      {goals === null && !error && <p className="mt-6 text-[#5A6280]">Loading...</p>}
      {goals && shown.length === 0 && (
        <div className="mt-4 rounded-2xl bg-white px-5 py-10 text-center text-[#5A6280] shadow-sm">
          {goals.length === 0 ? "No goals yet. Set one with a number to hit." : "No goals match these filters."}
        </div>
      )}

      {shown.length > 0 && (
        <div className="mt-4 grid gap-4 lg:grid-cols-[1fr_1.2fr]">
          <ul className="space-y-3">
            {shown.map((g) => {
              const st = STATUS_STYLE[g.status];
              return (
                <li key={g.id}>
                  <button
                    onClick={() => setSelectedId(g.id)}
                    aria-current={g.id === activeId}
                    className={`w-full rounded-2xl bg-white p-4 text-left shadow-sm ring-2 ${g.id === activeId ? "ring-[#2F5BFF]" : "ring-transparent"}`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-medium">{g.title}</span>
                      <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium ${st.chip}`}>{st.label}</span>
                    </div>
                    <div className="mt-3 h-2 overflow-hidden rounded-full bg-[#E6E9F5]">
                      <div className={`h-full ${st.bar}`} style={{ width: `${Math.min(100, g.percent)}%` }} />
                    </div>
                    <div className="mt-1.5 text-sm text-[#5A6280]">
                      {amount(g, g.current_value)} of {amount(g, g.target_value)}
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>

          {sel && (
            <section className="h-fit rounded-2xl bg-white p-6 shadow-sm">
              <div className="text-xs font-semibold uppercase tracking-wide text-[#8E98D6]">Selected goal</div>
              <h2 className="mt-1 text-xl font-bold">{sel.title}</h2>
              <p className="mt-1 text-sm text-[#5A6280]">{scopeText(sel)}</p>

              <div className="mt-5 text-2xl font-bold">
                {amount(sel, sel.current_value)} <span className="text-base font-medium text-[#5A6280]">of {amount(sel, sel.target_value)}</span>
              </div>
              <div className="mt-2 h-3 overflow-hidden rounded-full bg-[#E6E9F5]">
                <div className={`h-full ${STATUS_STYLE[sel.status].bar}`} style={{ width: `${Math.min(100, sel.percent)}%` }} />
              </div>
              <p className="mt-2 text-sm">{pace(sel)}</p>

              {sel.metric_type !== "habit_completions" && (
                <div className="mt-6">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold uppercase tracking-wide text-[#8E98D6]">Linked tasks</h3>
                    <button className="text-sm font-semibold text-[#2F5BFF] hover:underline" onClick={() => setLinking(true)}>
                      Link a task
                    </button>
                  </div>
                  {sel.linked_tasks.length === 0 ? (
                    <p className="mt-2 text-sm text-[#5A6280]">None linked, so the goal counts {sel.category_name ? `everything in ${sel.category_name}` : "everything"}.</p>
                  ) : (
                    <ul className="mt-2 divide-y divide-[#E6E9F5]">
                      {sel.linked_tasks.map((t) => (
                        <li key={t.id} className="flex items-center gap-2 py-2 text-sm">
                          <Dot color={t.category_color} />
                          <span className={`flex-1 ${t.status === "completed" ? "text-[#8A92B2] line-through" : ""}`}>{t.title}</span>
                          <button className="text-xs font-semibold text-red-700 hover:underline" onClick={() => unlink(t.id)}>
                            Unlink
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              <div className="mt-6 flex gap-2 border-t border-[#E6E9F5] pt-4">
                <button className={ghostBtn} onClick={() => setForm(sel)}>
                  Edit
                </button>
                <button className={`${ghostBtn} text-red-700`} onClick={archive}>
                  Archive
                </button>
              </div>
            </section>
          )}
        </div>
      )}

      <Modal open={form !== null} onClose={() => setForm(null)} title={form === "new" ? "New goal" : "Edit goal"}>
        {form !== null && (
          <GoalForm
            key={form === "new" ? "new" : form.id}
            goal={form === "new" ? null : form}
            onClose={() => setForm(null)}
            onSaved={(g) => {
              setForm(null);
              setStatus("all");
              setPeriod("all");
              setSelectedId(g.id);
              changed();
            }}
          />
        )}
      </Modal>

      <Modal open={linking} onClose={() => setLinking(false)} title="Link a task">
        {linking && sel && (
          <LinkForm
            goal={sel}
            onClose={() => setLinking(false)}
            onLinked={(g) => {
              setLinking(false);
              setDetail(g);
              load();
            }}
          />
        )}
      </Modal>
    </div>
  );
}

function GoalForm({ goal, onClose, onSaved }: { goal: GoalDetail | null; onClose: () => void; onSaved: (g: GoalDetail) => void }) {
  const today = DateTime.now().setZone(APP_TIMEZONE);
  const [title, setTitle] = useState(goal?.title ?? "");
  const [metric, setMetric] = useState<MetricType>(goal?.metric_type ?? "tasks_completed");
  const [target, setTarget] = useState(goal ? String(goal.target_value) : "");
  const [start, setStart] = useState(goal?.start_date ?? today.toISODate()!);
  const [end, setEnd] = useState(goal?.end_date ?? today.plus({ days: 6 }).toISODate()!);
  const [categoryId, setCategoryId] = useState(goal?.category_id ?? "");
  const [habitId, setHabitId] = useState(goal?.habit_id ?? "");
  const [categories, setCategories] = useState<Category[]>([]);
  const [habits, setHabits] = useState<Habit[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Category[]>("/categories").then(setCategories).catch(() => undefined);
    api<Habit[]>("/habits").then(setHabits).catch(() => undefined);
  }, []);

  const unit = metric === "hours_logged" ? "hours" : metric === "tasks_completed" ? "tasks" : "check-ins";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body = {
      title,
      target_value: Number(target),
      start_date: start,
      end_date: end,
      category_id: categoryId || null,
      habit_id: metric === "habit_completions" ? habitId || null : null,
      ...(goal ? {} : { metric_type: metric }),
    };
    try {
      const saved = await api<GoalDetail>(goal ? `/goals/${goal.id}` : "/goals", {
        method: goal ? "PATCH" : "POST",
        body: JSON.stringify(body),
      });
      onSaved(saved);
    } catch (err) {
      setError(msg(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Title">
        <input className={inputClass} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} required autoFocus />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="What to measure">
          <select className={inputClass} value={metric} onChange={(e) => setMetric(e.target.value as MetricType)} disabled={goal !== null}>
            <option value="tasks_completed">Tasks completed</option>
            <option value="hours_logged">Hours logged</option>
            <option value="habit_completions">Habit check-ins</option>
          </select>
        </Field>
        <Field label={`Target (${unit})`}>
          <input
            type="number"
            min={metric === "hours_logged" ? 0.25 : 1}
            step={metric === "hours_logged" ? 0.25 : 1}
            className={inputClass}
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            required
          />
        </Field>
        <Field label="From">
          <input type="date" className={inputClass} value={start} onChange={(e) => setStart(e.target.value)} required />
        </Field>
        <Field label="To">
          <input type="date" className={inputClass} value={end} min={start} onChange={(e) => setEnd(e.target.value)} required />
        </Field>
      </div>
      <Field label="Only count this category (optional)">
        <select className={inputClass} value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
          <option value="">Everything</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </Field>
      {metric === "habit_completions" && (
        <Field label="Only count this habit (optional)">
          <select className={inputClass} value={habitId} onChange={(e) => setHabitId(e.target.value)}>
            <option value="">Any habit</option>
            {habits.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
          </select>
        </Field>
      )}
      <ErrorText message={error} />
      <div className="flex justify-end gap-2">
        <button type="button" className={ghostBtn} onClick={onClose}>
          Cancel
        </button>
        <button className={primaryBtn} disabled={busy}>
          {busy ? "Saving..." : "Save goal"}
        </button>
      </div>
    </form>
  );
}

function LinkForm({ goal, onClose, onLinked }: { goal: GoalDetail; onClose: () => void; onLinked: (g: GoalDetail) => void }) {
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [pick, setPick] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Task[]>("/tasks?status=todo&status=in_progress&status=completed&sort=title")
      .then(setTasks)
      .catch((e) => setError(msg(e)));
  }, []);

  const linkedIds = new Set(goal.linked_tasks.map((t) => t.id));
  const choices = (tasks ?? []).filter((t) => !linkedIds.has(t.id));

  async function link() {
    try {
      onLinked(await api<GoalDetail>(`/goals/${goal.id}/tasks/${pick}`, { method: "PUT" }));
    } catch (e) {
      setError(msg(e));
    }
  }

  return (
    <div className="space-y-4">
      <Field label="Task">
        <select className={inputClass} value={pick} onChange={(e) => setPick(e.target.value)}>
          <option value="">{tasks === null ? "Loading..." : "Choose a task"}</option>
          {choices.map((t) => (
            <option key={t.id} value={t.id}>
              {t.title} ({t.category_name})
            </option>
          ))}
        </select>
      </Field>
      <ErrorText message={error} />
      <div className="flex justify-end gap-2">
        <button className={ghostBtn} onClick={onClose}>
          Cancel
        </button>
        <button className={primaryBtn} disabled={!pick} onClick={link}>
          Link task
        </button>
      </div>
    </div>
  );
}
