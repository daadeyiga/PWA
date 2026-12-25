"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { DateTime } from "luxon";
import { api } from "@/lib/api/client";
import { APP_TIMEZONE } from "@/lib/config";
import { formatMinutes, formatSeconds, formatTime } from "@/lib/format";
import type { Category, Task, TrackedSession } from "@/lib/api/types";
import { Modal } from "@/components/ui/Modal";
import { Dot } from "@/components/ui/Dot";
import { ErrorText, Field, ghostBtn, inputClass, primaryBtn } from "@/components/ui/form";

type EntryTarget = { kind: "new"; start: string; end: string } | { kind: "edit"; session: TrackedSession };
type Preset = "7d" | "month" | "custom";
const filterClass =
  "rounded-lg border border-[#D5DAEC] bg-white px-3 py-2 text-sm outline-none focus:border-[#2F5BFF] focus:ring-2 focus:ring-[#2F5BFF]/20";
const INPUT_FMT = "yyyy-LL-dd'T'HH:mm";

function msg(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

function rangeFor(preset: Preset, custom: { from: string; to: string }, today: string) {
  const t = DateTime.fromISO(today, { zone: APP_TIMEZONE });
  if (preset === "7d") return { from: t.minus({ days: 6 }).toISODate()!, to: today };
  if (preset === "month") return { from: t.startOf("month").toISODate()!, to: today };
  return custom;
}

function dayLabel(iso: string) {
  return DateTime.fromISO(iso).setZone(APP_TIMEZONE).toFormat("ccc d LLL");
}

export default function HistoryPage() {
  const [today, setToday] = useState<string | null>(null);
  const [preset, setPreset] = useState<Preset>("7d");
  const [custom, setCustom] = useState({ from: "", to: "" });
  const [categoryId, setCategoryId] = useState("");
  const [taskId, setTaskId] = useState("");
  const [source, setSource] = useState("");
  const [rows, setRows] = useState<TrackedSession[] | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [taskOptions, setTaskOptions] = useState<{ id: string; title: string }[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<TrackedSession | null>(null);
  const [form, setForm] = useState<EntryTarget | null>(null);

  useEffect(() => {
    void Promise.resolve().then(() => {
      const t = DateTime.now().setZone(APP_TIMEZONE).toISODate()!;
      setToday(t);
      setCustom({ from: DateTime.fromISO(t).minus({ days: 13 }).toISODate()!, to: t });
    });
    api<Category[]>("/categories").then(setCategories).catch(() => undefined);
  }, []);

  const range = today ? rangeFor(preset, custom, today) : null;

  const load = useCallback(async () => {
    if (!range || !range.from || !range.to) return;
    const p = new URLSearchParams({ from: range.from, to: range.to });
    if (categoryId) p.set("category_id", categoryId);
    if (taskId) p.set("task_id", taskId);
    if (source) p.set("source", source);
    try {
      const data = await api<TrackedSession[]>(`/tracking/sessions?${p}`);
      setRows(data);
      setError(null);
      // The task filter lists tasks that actually have time in this range, so it never offers an empty choice.
      if (!taskId) {
        const seen = new Map(data.map((r) => [r.task_id, r.task_title]));
        setTaskOptions([...seen].map(([id, title]) => ({ id, title })).sort((a, b) => a.title.localeCompare(b.title)));
      }
    } catch (e) {
      setRows([]);
      setError(msg(e));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [range?.from, range?.to, categoryId, taskId, source]);

  useEffect(() => {
    const id = setTimeout(() => void load(), 0); // also drops a request that a newer filter change replaced
    return () => clearTimeout(id);
  }, [load]);

  const byCategory = useMemo(() => {
    const m = new Map<string, { name: string; color: string; seconds: number }>();
    for (const r of rows ?? []) {
      const cur = m.get(r.category_name) ?? { name: r.category_name, color: r.category_color, seconds: 0 };
      cur.seconds += r.seconds;
      m.set(r.category_name, cur);
    }
    return [...m.values()].sort((a, b) => b.seconds - a.seconds);
  }, [rows]);
  const totalSeconds = byCategory.reduce((a, c) => a + c.seconds, 0);

  const tag = (r: TrackedSession) =>
    r.ended_at === null ? (
      <span className="rounded-full bg-blue-50 px-2 py-0.5 text-xs font-semibold text-[#2F5BFF]">Running</span>
    ) : r.source === "manual" ? (
      <span className="rounded-full border border-dashed border-[#D9A400] bg-[#FFF8DC] px-2 py-0.5 text-xs font-semibold text-[#8A6500]">
        Manual
      </span>
    ) : (
      <span className="rounded-full bg-[#EEF0F6] px-2 py-0.5 text-xs font-semibold text-[#5A6280]">Live</span>
    );

  const pill = (p: Preset, label: string) => (
    <button key={p} onClick={() => setPreset(p)} className={preset === p ? primaryBtn : ghostBtn}>
      {label}
    </button>
  );

  return (
    <div>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-3xl font-bold">Time history</h1>
          <p className="mt-1 text-sm text-[#5A6280]">Every saved work session and break, with where the time went.</p>
        </div>
        <button className={primaryBtn} onClick={() => {
            const end = DateTime.now().setZone(APP_TIMEZONE).startOf("minute");
            setForm({ kind: "new", start: end.minus({ hours: 1 }).toFormat(INPUT_FMT), end: end.toFormat(INPUT_FMT) });
          }}>
          Add manual entry
        </button>
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-2">
        {pill("7d", "Last 7 days")}
        {pill("month", "This month")}
        {pill("custom", "Custom range")}
        {preset === "custom" && (
          <>
            <input type="date" aria-label="From" className={filterClass} value={custom.from} onChange={(e) => setCustom({ ...custom, from: e.target.value })} />
            <input type="date" aria-label="To" className={filterClass} value={custom.to} onChange={(e) => setCustom({ ...custom, to: e.target.value })} />
          </>
        )}
        <select aria-label="Category" className={filterClass} value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
          <option value="">All categories</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <select aria-label="Task" className={filterClass} value={taskId} onChange={(e) => setTaskId(e.target.value)}>
          <option value="">All tasks</option>
          {taskOptions.map((t) => (
            <option key={t.id} value={t.id}>
              {t.title}
            </option>
          ))}
        </select>
        <select aria-label="Source" className={filterClass} value={source} onChange={(e) => setSource(e.target.value)}>
          <option value="">Live and manual</option>
          <option value="live">Live only</option>
          <option value="manual">Manual only</option>
        </select>
      </div>

      <div className="mt-4">
        <ErrorText message={error} />
      </div>

      <div className="mt-4 grid gap-6 xl:grid-cols-[1fr_320px]">
        <div className="overflow-x-auto rounded-2xl border border-[#E3E7F3] bg-white">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-[#5A6280]">
              <tr>
                {["Date", "Task", "Category", "Start to end", "Working", "Break", "Source"].map((h) => (
                  <th key={h} className="px-4 py-3 font-semibold">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows === null && (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-[#5A6280]">
                    Loading...
                  </td>
                </tr>
              )}
              {rows?.length === 0 && !error && (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-[#5A6280]">
                    No time tracked in this range.
                  </td>
                </tr>
              )}
              {rows?.map((r) => (
                <tr
                  key={r.id}
                  onClick={() => setSelected(r)}
                  className={`cursor-pointer border-t border-[#EEF0F6] hover:bg-[#F9FAFD] ${selected?.id === r.id ? "bg-[#EEF2FF]" : ""}`}
                >
                  <td className="whitespace-nowrap px-4 py-3">{dayLabel(r.started_at)}</td>
                  <td className="px-4 py-3 font-medium">{r.task_title}</td>
                  <td className="px-4 py-3">
                    <span className="inline-flex items-center gap-2">
                      <Dot color={r.category_color} />
                      {r.category_name}
                    </span>
                  </td>
                  <td className="whitespace-nowrap px-4 py-3">
                    {formatTime(r.started_at)} to {r.ended_at ? formatTime(r.ended_at) : "now"}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3">{formatSeconds(r.seconds)}</td>
                  <td className="whitespace-nowrap px-4 py-3">{r.break_seconds ? formatSeconds(r.break_seconds) : "0 min"}</td>
                  <td className="px-4 py-3">{tag(r)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="space-y-4">
          {selected && (
            <section className="rounded-2xl border border-[#E3E7F3] bg-white p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#5A6280]">Selected session</p>
              <h2 className="mt-1 font-bold">{selected.task_title}</h2>
              <p className="text-sm text-[#5A6280]">{dayLabel(selected.started_at)}</p>
              <dl className="mt-3 grid grid-cols-3 gap-2 text-sm">
                <div>
                  <dt className="text-xs text-[#5A6280]">Elapsed</dt>
                  <dd className="font-semibold">{formatSeconds(selected.seconds + selected.break_seconds)}</dd>
                </div>
                <div>
                  <dt className="text-xs text-[#5A6280]">Break</dt>
                  <dd className="font-semibold">{selected.break_seconds ? formatSeconds(selected.break_seconds) : "0 min"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-[#5A6280]">Working</dt>
                  <dd className="font-semibold">{formatSeconds(selected.seconds)}</dd>
                </div>
              </dl>
              {selected.note && <p className="mt-3 text-sm">{selected.note}</p>}
              {selected.source === "manual" && (
                <button className={`${ghostBtn} mt-4`} onClick={() => setForm({ kind: "edit", session: selected })}>
                  Edit entry
                </button>
              )}
            </section>
          )}

          <section className="rounded-2xl border border-[#E3E7F3] bg-white p-5">
            <h2 className="font-bold">Time by category</h2>
            {byCategory.length === 0 ? (
              <p className="mt-2 text-sm text-[#5A6280]">Nothing yet.</p>
            ) : (
              <ul className="mt-3 space-y-2">
                {byCategory.map((c) => (
                  <li key={c.name} className="text-sm">
                    <div className="flex justify-between">
                      <span className="inline-flex items-center gap-2">
                        <Dot color={c.color} />
                        {c.name}
                      </span>
                      <span className="font-semibold">{formatMinutes(Math.round(c.seconds / 60))}</span>
                    </div>
                    <div className="mt-1 h-1.5 rounded bg-[#EEF0F6]">
                      <div className="h-1.5 rounded" style={{ width: `${(c.seconds / totalSeconds) * 100}%`, background: c.color }} />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>

      <EntryForm
        key={form === null ? "closed" : form.kind === "new" ? form.start : form.session.id}
        target={form}
        onClose={() => setForm(null)}
        onSaved={() => {
          setForm(null);
          setSelected(null);
          void load();
        }}
      />
    </div>
  );
}

function EntryForm({ target, onClose, onSaved }: { target: EntryTarget | null; onClose: () => void; onSaved: () => void }) {
  const editing = target?.kind === "edit" ? target.session : null;
  const local = (iso: string) => DateTime.fromISO(iso).setZone(APP_TIMEZONE).toFormat(INPUT_FMT);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [taskId, setTaskId] = useState(editing?.task_id ?? "");
  const [start, setStart] = useState(editing ? local(editing.started_at) : (target?.kind === "new" ? target.start : ""));
  const [end, setEnd] = useState(editing?.ended_at ? local(editing.ended_at) : (target?.kind === "new" ? target.end : ""));
  const [note, setNote] = useState(editing?.note ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!target) return;
    api<Task[]>("/tasks?status=todo&status=in_progress&status=completed&sort=title&limit=200")
      .then(setTasks)
      .catch((e) => setError(msg(e)));
  }, [target]);

  async function save() {
    setBusy(true);
    setError(null);
    const iso = (v: string) => DateTime.fromISO(v, { zone: APP_TIMEZONE }).toISO()!;
    try {
      const body = JSON.stringify({ task_id: taskId, started_at: iso(start), ended_at: iso(end), note });
      if (editing) await api(`/tracking/sessions/${editing.id}`, { method: "PATCH", body });
      else await api("/tracking/sessions", { method: "POST", body });
      onSaved();
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!editing || !confirm("Delete this entry?")) return;
    setBusy(true);
    try {
      await api(`/tracking/sessions/${editing.id}`, { method: "DELETE" });
      onSaved();
    } catch (e) {
      setError(msg(e));
      setBusy(false);
    }
  }

  const taskList = editing && !tasks.some((t) => t.id === editing.task_id) ? [{ id: editing.task_id, title: editing.task_title } as Task, ...tasks] : tasks;

  return (
    <Modal open={target !== null} onClose={onClose} title={editing ? "Edit manual entry" : "Add manual entry"}>
      <div className="space-y-4">
        <ErrorText message={error} />
        <Field label="Task">
          <select className={inputClass} value={taskId} onChange={(e) => setTaskId(e.target.value)}>
            <option value="">Pick a task</option>
            {taskList.map((t) => (
              <option key={t.id} value={t.id}>
                {t.title}
              </option>
            ))}
          </select>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Start">
            <input type="datetime-local" className={inputClass} value={start} onChange={(e) => setStart(e.target.value)} />
          </Field>
          <Field label="End">
            <input type="datetime-local" className={inputClass} value={end} onChange={(e) => setEnd(e.target.value)} />
          </Field>
        </div>
        <Field label="Note (optional)">
          <input className={inputClass} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <p className="text-xs text-[#5A6280]">It counts as work, like live time. If you took a break, add two entries.</p>
        <div className="flex gap-2">
          <button className={primaryBtn} disabled={busy || !taskId || !start || !end} onClick={save}>
            Save
          </button>
          {editing && (
            <button className={ghostBtn} disabled={busy} onClick={remove}>
              Delete
            </button>
          )}
          <button className={ghostBtn} onClick={onClose}>
            Cancel
          </button>
        </div>
      </div>
    </Modal>
  );
}
