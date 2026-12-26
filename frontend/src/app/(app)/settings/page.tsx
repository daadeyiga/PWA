"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api/client";
import { setAppTimezone } from "@/lib/config";
import type { Settings } from "@/lib/api/types";
import { ErrorText, Field, FieldGroup, ghostBtn, inputClass, primaryBtn } from "@/components/ui/form";

type Tab = "profile" | "preferences" | "notifications";

const PARTS: [string, string][] = [
  ["task_completion", "Tasks completed"],
  ["time_utilisation", "Working time vs daily goal"],
  ["planned_vs_actual", "Planned vs actual time"],
  ["habit_completion", "Habits done"],
  ["goal_progress", "Goal progress"],
];

const KINDS: [string, string, string][] = [
  ["review_ready", "Daily review ready", "When your day has been scored."],
  ["overdue_tasks", "Overdue tasks", "A reminder when tasks are past their due date."],
  ["habit_reminder", "Habit reminder", "When a habit due today is still open late in the day."],
  ["long_timer", "Timer running long", "When a timer has been running for hours."],
  ["block_starting", "Planned block starting", "A few minutes before a planned block."],
];

function msg(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

export default function SettingsPage() {
  const [tab, setTab] = useState<Tab>("preferences");
  const [saved, setSaved] = useState<Settings | null>(null);
  const [form, setForm] = useState<Settings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const zones = useMemo(() => {
    try {
      return (Intl as unknown as { supportedValuesOf: (k: string) => string[] }).supportedValuesOf("timeZone");
    } catch {
      return [];
    }
  }, []);

  useEffect(() => {
    api<Settings>("/settings")
      .then((s) => {
        setSaved(s);
        setForm(s);
      })
      .catch((e) => setError(msg(e)));
  }, []);

  if (!form || !saved) return error ? <ErrorText message={error} /> : <p className="text-sm text-[#5A6280]">Loading...</p>;

  const total = Object.values(form.score_weights).reduce((a, b) => a + (Number(b) || 0), 0);
  const weightsOk = Math.abs(total - 100) < 0.001;

  async function save(patch: Partial<Settings>, done: string): Promise<boolean> {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const s = await api<Settings>("/settings", { method: "PATCH", body: JSON.stringify(patch) });
      setSaved(s);
      setForm(s);
      setAppTimezone(s.timezone);
      setNote(done);
      return true;
    } catch (e) {
      setError(msg(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function reset() {
    if (!confirm("Put timezone, week start, end of day, goal, theme and score weights back to the defaults?")) return;
    setBusy(true);
    setError(null);
    try {
      const s = await api<Settings>("/settings/reset", { method: "POST" });
      setSaved(s);
      setForm(s);
      setAppTimezone(s.timezone);
      setNote("Back to the defaults.");
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  }

  const set = <K extends keyof Settings>(k: K, v: Settings[K]) => setForm({ ...form, [k]: v });
  const tabBtn = (t: Tab, label: string) => (
    <button
      key={t}
      onClick={() => {
        setTab(t);
        setError(null);
        setNote(null);
      }}
      className={`border-b-2 px-4 py-2 text-sm font-semibold ${tab === t ? "border-[#2F5BFF] text-[#2F5BFF]" : "border-transparent text-[#5A6280]"}`}
    >
      {label}
    </button>
  );

  return (
    <div className="max-w-2xl">
      <h1 className="text-3xl font-bold">Settings</h1>
      <div className="mt-4 flex border-b border-[#E3E7F3]">
        {tabBtn("profile", "Profile")}
        {tabBtn("preferences", "Preferences")}
        {tabBtn("notifications", "Notifications")}
      </div>

      <div className="mt-6 space-y-5">
        <ErrorText message={error} />
        {note && <p className="rounded-lg bg-green-50 px-3 py-2 text-sm text-green-700">{note}</p>}

        {tab === "profile" && (
          <>
            <Field label="Name">
              <input
                className={inputClass}
                maxLength={80}
                value={form.display_name ?? ""}
                onChange={(e) => set("display_name", e.target.value)}
              />
            </Field>
            <button className={primaryBtn} disabled={busy} onClick={() => save({ display_name: form.display_name ?? "" }, "Name saved.")}>
              Save name
            </button>
          </>
        )}

        {tab === "preferences" && (
          <>
            <Field label="Timezone">
              <input
                className={inputClass}
                list="zones"
                value={form.timezone}
                onChange={(e) => set("timezone", e.target.value)}
              />
              <datalist id="zones">
                {zones.map((z) => (
                  <option key={z} value={z} />
                ))}
              </datalist>
              <span className="mt-1 block text-xs text-[#5A6280]">Decides where one day ends and the next begins.</span>
            </Field>

            <FieldGroup label="Week starts on">
              <div className="flex gap-2">
                {([1, 0] as const).map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => set("week_starts_on", d)}
                    className={form.week_starts_on === d ? primaryBtn : ghostBtn}
                  >
                    {d === 1 ? "Monday" : "Sunday"}
                  </button>
                ))}
              </div>
            </FieldGroup>

            <div className="grid grid-cols-2 gap-4">
              <Field label="End of day">
                <input
                  type="time"
                  className={inputClass}
                  value={form.end_of_day_time.slice(0, 5)}
                  onChange={(e) => set("end_of_day_time", e.target.value)}
                />
                <span className="mt-1 block text-xs text-[#5A6280]">The daily review is created at this time.</span>
              </Field>
              <Field label="Daily working goal (hours)">
                <input
                  type="number"
                  min={0.25}
                  max={24}
                  step={0.25}
                  className={inputClass}
                  value={form.daily_work_goal_minutes / 60}
                  onChange={(e) => set("daily_work_goal_minutes", Math.round(Number(e.target.value) * 60))}
                />
              </Field>
            </div>

            <FieldGroup label="Theme">
              <div className="flex gap-2">
                {(["light", "dark"] as const).map((t) => (
                  <button key={t} type="button" onClick={() => set("theme", t)} className={form.theme === t ? primaryBtn : ghostBtn}>
                    {t === "light" ? "Light" : "Dark"}
                  </button>
                ))}
              </div>
              <span className="mt-1 block text-xs text-[#5A6280]">Saved now. The dark look itself comes in a later polish pass.</span>
            </FieldGroup>

            <div>
              <h2 className="text-sm font-medium">Score weights</h2>
              <p className="mb-2 text-xs text-[#5A6280]">
                How the 100 point score is made up. Changes apply from today. Past scores keep the weights they were calculated with.
              </p>
              <div className="space-y-2">
                {PARTS.map(([key, label]) => (
                  <div key={key} className="flex items-center justify-between gap-4">
                    <span className="text-sm">{label}</span>
                    <span className="flex items-center gap-1">
                      <input
                        type="number"
                        min={0}
                        max={100}
                        aria-label={label}
                        className={`${inputClass} w-20 text-right`}
                        value={form.score_weights[key] ?? 0}
                        onChange={(e) => set("score_weights", { ...form.score_weights, [key]: Number(e.target.value) })}
                      />
                      <span className="text-sm text-[#5A6280]">%</span>
                    </span>
                  </div>
                ))}
              </div>
              <p className={`mt-2 text-sm font-semibold ${weightsOk ? "text-[#1FA67A]" : "text-red-600"}`}>
                Total {total}%{!weightsOk && " - must add up to 100 before you can save"}
              </p>
            </div>

            <div className="flex gap-2">
              <button
                className={primaryBtn}
                disabled={busy || !weightsOk}
                onClick={() =>
                  save(
                    {
                      timezone: form.timezone,
                      week_starts_on: form.week_starts_on,
                      end_of_day_time: form.end_of_day_time.slice(0, 5),
                      daily_work_goal_minutes: form.daily_work_goal_minutes,
                      theme: form.theme,
                      score_weights: form.score_weights,
                    },
                    "Preferences saved.",
                  )
                }
              >
                Save preferences
              </button>
              <button className={ghostBtn} disabled={busy} onClick={reset}>
                Reset to default
              </button>
            </div>
          </>
        )}

        {tab === "notifications" && (
          <>
            <p className="text-sm text-[#5A6280]">Each one can be switched off. They show in the bell at the top.</p>
            <ul className="divide-y divide-[#E3E7F3] rounded-xl border border-[#E3E7F3] bg-white">
              {KINDS.map(([key, label, help]) => (
                <li key={key} className="flex items-center justify-between gap-4 px-4 py-3">
                  <div>
                    <p className="text-sm font-semibold">{label}</p>
                    <p className="text-xs text-[#5A6280]">{help}</p>
                  </div>
                  <input
                    type="checkbox"
                    aria-label={label}
                    className="h-5 w-5 accent-[#2F5BFF]"
                    checked={form.notification_settings[key] ?? true}
                    onChange={async (e) => {
                      const on = e.target.checked;
                      set("notification_settings", { ...form.notification_settings, [key]: on }); // show it at once
                      const ok = await save({ notification_settings: { [key]: on } }, "Saved.");
                      if (!ok) setForm((f) => (f ? { ...f, notification_settings: { ...f.notification_settings, [key]: !on } } : f));
                    }}
                  />
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
