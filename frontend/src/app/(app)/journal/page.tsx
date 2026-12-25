"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { DateTime } from "luxon";
import { api } from "@/lib/api/client";
import { APP_TIMEZONE } from "@/lib/config";
import { formatLongDate, formatTime } from "@/lib/format";
import type { JournalEntry, Review } from "@/lib/api/types";
import { ErrorText, Field, FieldGroup, ghostBtn, inputClass, primaryBtn } from "@/components/ui/form";

const MOODS = [
  [1, "Rough"],
  [2, "Low"],
  [3, "Okay"],
  [4, "Good"],
  [5, "Great"],
] as const;

function msg(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

export default function JournalPage() {
  const [today, setToday] = useState<string | null>(null);
  const [day, setDay] = useState<string | null>(null);
  const [entries, setEntries] = useState<JournalEntry[]>([]);
  const [search, setSearch] = useState("");
  const [saved, setSaved] = useState<JournalEntry | null>(null);
  const [mood, setMood] = useState<number | null>(null);
  const [achievements, setAchievements] = useState("");
  const [challenges, setChallenges] = useState("");
  const [notes, setNotes] = useState("");
  const [review, setReview] = useState<Review | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    // After the first paint, so server and browser agree on what is rendered first.
    void Promise.resolve().then(() => {
      const t = DateTime.now().setZone(APP_TIMEZONE).toISODate()!;
      setToday(t);
      setDay(t);
    });
  }, []);

  const loadList = useCallback(async (q: string) => {
    try {
      setEntries(await api<JournalEntry[]>(`/journal?limit=100${q.trim() ? `&q=${encodeURIComponent(q.trim())}` : ""}`));
    } catch (e) {
      setError(msg(e));
    }
  }, []);

  useEffect(() => {
    const id = setTimeout(() => void loadList(search), 250); // wait for the typing to pause
    return () => clearTimeout(id);
  }, [search, loadList]);

  useEffect(() => {
    if (!day) return;
    let stale = false;
    api<JournalEntry>(`/journal/${day}`)
      .then((e) => !stale && fill(e))
      .catch(() => !stale && fill(null)); // 404 means no entry yet
    api<Review>(`/reviews/${day}/live`)
      .then((r) => !stale && setReview(r))
      .catch(() => !stale && setReview(null));
    return () => {
      stale = true;
    };
  }, [day]);

  function fill(e: JournalEntry | null) {
    setSaved(e);
    setMood(e?.mood ?? null);
    setAchievements(e?.achievements ?? "");
    setChallenges(e?.challenges ?? "");
    setNotes(e?.notes ?? "");
  }

  async function save() {
    if (!day) return;
    setBusy(true);
    setError(null);
    try {
      const e = await api<JournalEntry>(`/journal/${day}`, {
        method: "PUT",
        body: JSON.stringify({ mood, achievements, challenges, notes }),
      });
      fill(e);
      await loadList(search);
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!day || !confirm("Delete this entry?")) return;
    setBusy(true);
    try {
      await api(`/journal/${day}`, { method: "DELETE" });
      fill(null);
      await loadList(search);
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  }

  const days = entries.map((e) => e.entry_date);
  const list = today && !days.includes(today) && !search.trim() ? [{ entry_date: today, mood: null } as JournalEntry, ...entries] : entries;

  return (
    <div>
      <h1 className="text-3xl font-bold">Journal</h1>
      <p className="mt-1 text-sm text-[#5A6280]">One entry per day. It sits next to that day&apos;s score and review.</p>

      <div className="mt-6 grid gap-6 lg:grid-cols-[320px_1fr]">
        <div>
          <input
            className={inputClass}
            placeholder="Search entries"
            aria-label="Search entries"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <ul className="mt-3 space-y-2">
            {list.map((e) => (
              <li key={e.entry_date}>
                <button
                  onClick={() => setDay(e.entry_date)}
                  className={`w-full rounded-xl border px-4 py-3 text-left ${
                    day === e.entry_date ? "border-[#2F5BFF] bg-[#EEF2FF]" : "border-[#E3E7F3] bg-white hover:bg-[#F9FAFD]"
                  }`}
                >
                  <span className="block text-sm font-semibold">{formatLongDate(e.entry_date)}</span>
                  <span className="text-xs text-[#5A6280]">
                    {e.created_at ? (e.mood ? `Mood ${e.mood}/5` : "No mood") : "Today, not written yet"}
                  </span>
                </button>
              </li>
            ))}
            {list.length === 0 && <li className="text-sm text-[#5A6280]">{search ? "Nothing matches." : "No entries yet."}</li>}
          </ul>
        </div>

        {day && (
          <section className="rounded-2xl border border-[#E3E7F3] bg-white p-6">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h2 className="text-xl font-bold">{formatLongDate(day)}</h2>
                {review && (
                  <p className="mt-1 text-sm text-[#5A6280]">
                    {review.score !== null ? `Score ${Math.round(review.score)}` : "No score"} &middot; {review.tasks_completed} of{" "}
                    {review.tasks_total} tasks &middot;{" "}
                    <Link href="/analytics/review" className="font-semibold text-[#2F5BFF]">
                      Open daily review
                    </Link>
                  </p>
                )}
              </div>
              {saved && <span className="text-xs text-[#5A6280]">Saved {formatTime(saved.updated_at)}</span>}
            </div>

            <div className="mt-5 space-y-4">
              <ErrorText message={error} />
              <FieldGroup label="Mood">
                <div className="flex flex-wrap gap-2">
                  {MOODS.map(([n, label]) => (
                    <button
                      key={n}
                      type="button"
                      aria-pressed={mood === n}
                      onClick={() => setMood(mood === n ? null : n)}
                      className={mood === n ? primaryBtn : ghostBtn}
                    >
                      {n} {label}
                    </button>
                  ))}
                </div>
              </FieldGroup>
              <Field label="What went well">
                <textarea className={inputClass} rows={3} maxLength={5000} value={achievements} onChange={(e) => setAchievements(e.target.value)} />
              </Field>
              <Field label="What was hard">
                <textarea className={inputClass} rows={3} maxLength={5000} value={challenges} onChange={(e) => setChallenges(e.target.value)} />
              </Field>
              <Field label="Notes">
                <textarea className={inputClass} rows={3} maxLength={5000} value={notes} onChange={(e) => setNotes(e.target.value)} />
              </Field>
              <div className="flex gap-2">
                <button className={primaryBtn} disabled={busy} onClick={save}>
                  Save entry
                </button>
                {saved && (
                  <button className={ghostBtn} disabled={busy} onClick={remove}>
                    Delete entry
                  </button>
                )}
              </div>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
