"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/client";
import { formatLongDate, weekdayLetter } from "@/lib/format";
import type { Category, DayState, Habit, HeatDay } from "@/lib/api/types";
import { Modal } from "@/components/ui/Modal";
import { Dot } from "@/components/ui/Dot";
import { ErrorText, Field, ghostBtn, inputClass, primaryBtn } from "@/components/ui/form";

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const RAMP = ["#EEF0F6", "#C9D6FF", "#8FA8FF", "#4F72F5", "#2340C8"];

function msg(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

const CELL: Record<DayState, { cls: string; mark: string; label: string }> = {
  done: { cls: "bg-[#1FA67A] text-white", mark: "✓", label: "Done" },
  skipped: { cls: "bg-[#E6E9F5] text-[#5A6280]", mark: "–", label: "Skipped" },
  missed: { cls: "border border-red-200 bg-red-50 text-red-400", mark: "", label: "Missed" },
  pending: { cls: "border-2 border-[#2F5BFF] bg-white", mark: "", label: "Due today" },
  not_scheduled: { cls: "bg-transparent text-[#C3C8DE]", mark: "·", label: "Not scheduled" },
  before_start: { cls: "bg-transparent", mark: "", label: "Before this habit started" },
  future: { cls: "bg-transparent", mark: "", label: "Later" },
};

export default function HabitsPage() {
  const [habits, setHabits] = useState<Habit[] | null>(null);
  const [archived, setArchived] = useState<Habit[]>([]);
  const [showArchived, setShowArchived] = useState(false);
  const [heat, setHeat] = useState<HeatDay[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<Habit | "new" | null>(null);

  const load = useCallback(async () => {
    try {
      const [list, map] = await Promise.all([
        api<Habit[]>(`/habits?include_archived=${showArchived}`),
        api<HeatDay[]>("/habits/heatmap?weeks=12"),
      ]);
      setHabits(list.filter((h) => !h.archived_at));
      setArchived(list.filter((h) => h.archived_at));
      setHeat(map);
      setError(null);
    } catch (e) {
      setError(msg(e));
    }
  }, [showArchived]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load();
  }, [load]);

  useEffect(() => {
    api<Category[]>("/categories").then(setCategories).catch(() => undefined);
  }, []);

  async function log(h: Habit, date: string, state: DayState) {
    // done -> skipped -> cleared -> done ...
    try {
      const path = `/habits/${h.id}/logs/${date}`;
      if (state === "done") await api(path, { method: "PUT", body: JSON.stringify({ status: "skipped" }) });
      else if (state === "skipped") await api(path, { method: "DELETE" });
      else await api(path, { method: "PUT", body: JSON.stringify({ status: "done" }) });
      await load();
    } catch (e) {
      setError(msg(e));
    }
  }

  async function restore(h: Habit) {
    try {
      await api(`/habits/${h.id}/restore`, { method: "POST" });
      await load();
    } catch (e) {
      setError(msg(e));
    }
  }

  const today = heat.at(-1)?.date ?? ""; // the server decides what today is
  const dueToday = (habits ?? []).filter((h) => h.today !== "not_scheduled" && h.today !== "skipped");
  const doneToday = dueToday.filter((h) => h.today === "done").length;
  const rates = (habits ?? []).map((h) => h.rate_30).filter((r): r is number => r !== null);
  const overall = rates.length ? Math.round((rates.reduce((a, b) => a + b, 0) / rates.length) * 100) : null;

  return (
    <div className="mx-auto max-w-5xl">
      <div className="flex items-center justify-between">
        <h1 className="text-3xl font-bold">Habits</h1>
        <button className={primaryBtn} onClick={() => setEditing("new")}>
          New habit
        </button>
      </div>
      <p className="mt-1 text-[#5A6280]">Tick things off each day. Click a day to cycle: done, skipped, cleared.</p>

      <div className="mt-3">
        <ErrorText message={error} />
      </div>

      {habits === null && !error && <p className="mt-6 text-[#5A6280]">Loading...</p>}

      {habits && (
        <>
          <div className="mt-4 rounded-2xl bg-white p-5 shadow-sm">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-lg font-semibold">Today{today && `, ${formatLongDate(today)}`}</h2>
              <span className="text-sm text-[#5A6280]">
                {dueToday.length === 0 ? "Nothing due today" : `${doneToday} of ${dueToday.length} done so far`}
              </span>
            </div>

            {habits.length === 0 ? (
              <p className="mt-6 text-[#5A6280]">No habits yet. Add one to start a streak.</p>
            ) : (
              <table className="mt-4 w-full text-sm">
                <thead>
                  <tr className="text-left text-xs font-semibold uppercase tracking-wide text-[#8E98D6]">
                    <th className="pb-2">Habit</th>
                    {habits[0].week.map((d) => (
                      <th key={d.date} className="pb-2 text-center" title={d.date}>
                        {weekdayLetter(d.date)}
                      </th>
                    ))}
                    <th className="pb-2 pl-3">Streak</th>
                    <th className="pb-2" />
                  </tr>
                </thead>
                <tbody>
                  {habits.map((h) => (
                    <tr key={h.id} className="border-t border-[#E6E9F5]">
                      <td className="py-3 pr-3">
                        <div className="flex items-center gap-2 font-medium">
                          {h.category_color && <Dot color={h.category_color} />}
                          {h.name}
                        </div>
                        <div className="text-xs text-[#5A6280]">
                          {h.schedule_days.length === 7 ? "Every day" : h.schedule_days.map((d) => DAY_NAMES[d - 1]).join(", ")}
                        </div>
                      </td>
                      {h.week.map((d) => {
                        const c = CELL[d.state];
                        const clickable = d.state !== "future" && d.state !== "before_start";
                        return (
                          <td key={d.date} className="px-0.5 py-3 text-center">
                            <button
                              disabled={!clickable}
                              onClick={() => log(h, d.date, d.state)}
                              title={`${d.date}: ${c.label}`}
                              aria-label={`${h.name}, ${d.date}: ${c.label}`}
                              className={`mx-auto flex h-8 w-8 items-center justify-center rounded-lg text-sm font-bold ${c.cls} ${clickable ? "hover:opacity-80" : "cursor-default"}`}
                            >
                              {c.mark}
                            </button>
                          </td>
                        );
                      })}
                      <td className="py-3 pl-3 whitespace-nowrap">
                        <span className="font-semibold">{h.streak}</span> {h.streak === 1 ? "day" : "days"}
                        <div className="text-xs text-[#5A6280]">best {h.best_streak}</div>
                      </td>
                      <td className="py-3 pl-2 text-right whitespace-nowrap">
                        <button className="text-xs font-semibold text-[#2F5BFF] hover:underline" onClick={() => setEditing(h)}>
                          Edit
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <div className="mt-3 flex flex-wrap gap-4 text-xs text-[#5A6280]">
              {(["done", "skipped", "missed", "pending", "not_scheduled"] as DayState[]).map((s) => (
                <span key={s} className="flex items-center gap-1.5">
                  <span className={`inline-flex h-4 w-4 items-center justify-center rounded text-[10px] ${CELL[s].cls}`}>{CELL[s].mark}</span>
                  {CELL[s].label}
                </span>
              ))}
            </div>
          </div>

          <div className="mt-6 grid gap-6 md:grid-cols-2">
            <div className="rounded-2xl bg-white p-5 shadow-sm">
              <h2 className="text-lg font-semibold">Last 12 weeks</h2>
              <p className="text-sm text-[#5A6280]">Share of due habits completed each day. Darker is more.</p>
              <Heatmap days={heat} />
              <div className="mt-3 flex items-center gap-1.5 text-xs text-[#5A6280]">
                Less
                {RAMP.map((c) => (
                  <span key={c} className="inline-block h-3 w-3 rounded-sm" style={{ backgroundColor: c }} />
                ))}
                More
              </div>
            </div>

            <div className="rounded-2xl bg-white p-5 shadow-sm">
              <h2 className="text-lg font-semibold">Completion rate, 30 days</h2>
              <p className="text-sm text-[#5A6280]">{overall === null ? "No data yet" : `${overall}% on average`}</p>
              <ul className="mt-3 space-y-3">
                {habits.map((h) => (
                  <li key={h.id}>
                    <div className="flex justify-between text-sm">
                      <span>{h.name}</span>
                      <span className="font-medium">{h.rate_30 === null ? "no data" : `${Math.round(h.rate_30 * 100)}%`}</span>
                    </div>
                    <div className="mt-1 h-2 overflow-hidden rounded-full bg-[#E6E9F5]">
                      <div className="h-full bg-[#2F5BFF]" style={{ width: `${(h.rate_30 ?? 0) * 100}%` }} />
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <label className="mt-6 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
            Show archived habits
          </label>
          {showArchived && archived.length > 0 && (
            <ul className="mt-3 divide-y divide-[#E6E9F5] rounded-2xl bg-white/60 shadow-sm">
              {archived.map((h) => (
                <li key={h.id} className="flex items-center gap-3 px-5 py-3 text-[#5A6280]">
                  <span className="flex-1">{h.name}</span>
                  <button className={ghostBtn} onClick={() => restore(h)}>
                    Restore
                  </button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      <Modal open={editing !== null} onClose={() => setEditing(null)} title={editing === "new" ? "New habit" : "Edit habit"}>
        {editing !== null && (
          <HabitForm
            key={editing === "new" ? "new" : editing.id}
            habit={editing === "new" ? null : editing}
            categories={categories}
            onClose={() => setEditing(null)}
            onSaved={() => {
              setEditing(null);
              load();
            }}
          />
        )}
      </Modal>
    </div>
  );
}

function Heatmap({ days }: { days: HeatDay[] }) {
  if (days.length === 0) return null;
  // columns are weeks starting Monday: pad the first column so each row is one weekday
  const [y, m, d] = days[0].date.split("-").map(Number);
  const lead = (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
  const cells: (HeatDay | null)[] = [...Array(lead).fill(null), ...days];
  return (
    <div
      className="mt-3 grid gap-1"
      style={{ gridAutoFlow: "column", gridTemplateRows: "repeat(7, 1fr)", gridAutoColumns: "1fr" }}
      role="img"
      aria-label="Heatmap of habit completion over the last 12 weeks"
    >
      {cells.map((c, i) => {
        if (!c) return <span key={`pad${i}`} />;
        const share = c.due === 0 ? null : c.done / c.due;
        const level = share === null ? 0 : share === 0 ? 1 : Math.min(4, 1 + Math.ceil(share * 3));
        return (
          <span
            key={c.date}
            title={c.due === 0 ? `${c.date}: nothing due` : `${c.date}: ${c.done} of ${c.due} done`}
            className="aspect-square rounded-sm"
            style={{ backgroundColor: RAMP[level] }}
          />
        );
      })}
    </div>
  );
}

function HabitForm({
  habit,
  categories,
  onClose,
  onSaved,
}: {
  habit: Habit | null;
  categories: Category[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState(habit?.name ?? "");
  const [categoryId, setCategoryId] = useState(habit?.category_id ?? "");
  const [days, setDays] = useState<number[]>(habit?.schedule_days ?? [1, 2, 3, 4, 5, 6, 7]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const toggle = (d: number) => setDays((cur) => (cur.includes(d) ? cur.filter((x) => x !== d) : [...cur, d].sort()));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(habit ? `/habits/${habit.id}` : "/habits", {
        method: habit ? "PATCH" : "POST",
        body: JSON.stringify({ name, category_id: categoryId || null, schedule_days: days }),
      });
      onSaved();
    } catch (err) {
      setError(msg(err));
      setBusy(false);
    }
  }

  async function archive() {
    if (!habit || !confirm("Archive this habit? Its history is kept and you can restore it later.")) return;
    try {
      await api(`/habits/${habit.id}/archive`, { method: "POST" });
      onSaved();
    } catch (err) {
      setError(msg(err));
    }
  }

  const options =
    habit?.category_id && !categories.some((c) => c.id === habit.category_id)
      ? [{ id: habit.category_id, name: `${habit.category_name} (archived)` }, ...categories]
      : categories;

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Name">
        <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} maxLength={80} required autoFocus />
      </Field>
      <Field label="Category (optional)">
        <select className={inputClass} value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
          <option value="">None</option>
          {options.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </Field>
      <div>
        <span className="mb-1 block text-sm font-medium">Days</span>
        <div className="flex gap-1.5">
          {DAY_NAMES.map((n, i) => (
            <button
              type="button"
              key={n}
              aria-pressed={days.includes(i + 1)}
              onClick={() => toggle(i + 1)}
              className={`h-9 w-11 rounded-lg text-sm font-medium ${
                days.includes(i + 1) ? "bg-[#2F5BFF] text-white" : "border border-[#D5DAEC] bg-white"
              }`}
            >
              {n}
            </button>
          ))}
        </div>
      </div>
      <ErrorText message={error} />
      <div className="flex items-center justify-between gap-2">
        {habit ? (
          <button type="button" className={`${ghostBtn} text-red-700`} onClick={archive}>
            Archive
          </button>
        ) : (
          <span />
        )}
        <div className="flex gap-2">
          <button type="button" className={ghostBtn} onClick={onClose}>
            Cancel
          </button>
          <button className={primaryBtn} disabled={busy || days.length === 0}>
            {busy ? "Saving..." : "Save"}
          </button>
        </div>
      </div>
    </form>
  );
}
