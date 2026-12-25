"use client";

import { useCallback, useEffect, useState } from "react";
import { DateTime } from "luxon";
import { api, ApiError } from "@/lib/api/client";
import { APP_TIMEZONE } from "@/lib/config";
import { formatDateTime, formatLongDate, formatMinutes } from "@/lib/format";
import type { Review } from "@/lib/api/types";
import { ErrorText, ghostBtn, inputClass, primaryBtn } from "@/components/ui/form";

const PARTS: Record<string, { label: string; skipped: string }> = {
  task_completion: { label: "Tasks", skipped: "No tasks were due, planned or finished" },
  time_utilisation: { label: "Time worked", skipped: "Nothing was tracked or planned" },
  planned_vs_actual: { label: "Plan vs actual", skipped: "Nothing was planned in the calendar" },
  habit_completion: { label: "Habits", skipped: "No habits were due" },
  goal_progress: { label: "Goals", skipped: "No goals were active" },
};

function msg(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

export default function DailyReviewPage() {
  const [day, setDay] = useState<string | null>(null);
  const [today, setToday] = useState<string | null>(null);
  const [review, setReview] = useState<Review | null>(null);
  const [saved, setSaved] = useState(false); // false = a preview that has not been stored
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reflection, setReflection] = useState("");
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    const t = DateTime.now().setZone(APP_TIMEZONE).toISODate()!;
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setToday(t);
    setDay(t);
  }, []);

  const load = useCallback(async (d: string) => {
    setLoading(true);
    setError(null);
    setNote(null);
    try {
      const r = await api<Review>(`/reviews/${d}`);
      setReview(r);
      setSaved(true);
      setReflection(r.reflection ?? "");
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) {
        try {
          const r = await api<Review>(`/reviews/${d}/live`);
          setReview(r);
          setSaved(false);
          setReflection("");
        } catch (e2) {
          setError(msg(e2));
        }
      } else {
        setError(msg(e));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (day) load(day);
  }, [day, load]);

  const shift = (n: number) => day && setDay(DateTime.fromISO(day).plus({ days: n }).toISODate()!);

  async function generate() {
    if (!day) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api<Review>(`/reviews/${day}/generate`, { method: "POST" });
      setReview(r);
      setSaved(true);
      setReflection(r.reflection ?? "");
      setNote("Saved.");
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  }

  async function saveReflection() {
    if (!day) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api<Review>(`/reviews/${day}/reflection`, { method: "PUT", body: JSON.stringify({ reflection }) });
      setReview(r);
      setNote("Reflection saved.");
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  }

  const score = review?.score ?? null;
  const ring = score === null ? 0 : score;

  return (
    <div className="mx-auto max-w-4xl">
      <h1 className="text-3xl font-bold">Daily review</h1>
      <p className="mt-1 text-[#5A6280]">How the day went, with a score you can break down.</p>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button className={ghostBtn} onClick={() => shift(-1)} aria-label="Previous day">
          ‹
        </button>
        <input
          type="date"
          className={`${inputClass} !w-auto`}
          value={day ?? ""}
          max={today ?? undefined}
          onChange={(e) => e.target.value && setDay(e.target.value)}
          aria-label="Review date"
        />
        <button className={ghostBtn} onClick={() => shift(1)} disabled={!day || !today || day >= today} aria-label="Next day">
          ›
        </button>
        <button className={ghostBtn} onClick={() => today && setDay(today)} disabled={day === today}>
          Today
        </button>
        {day && <span className="ml-2 text-[#5A6280]">{formatLongDate(day)}</span>}
      </div>

      <div className="mt-3">
        <ErrorText message={error} />
      </div>
      {loading && !review && <p className="mt-6 text-[#5A6280]">Loading...</p>}

      {review && (
        <div className={loading ? "opacity-60" : ""}>
          {!saved && (
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
              <span>This is a live preview. It has not been saved yet.</span>
              <button className={primaryBtn} disabled={busy} onClick={generate}>
                Save this review
              </button>
            </div>
          )}
          {saved && review.provisional && (
            <div className="mt-4 rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900">
              Provisional: the day is not finished or a timer is still running. It is redone automatically after your end-of-day time.
            </div>
          )}

          <div className="mt-4 grid gap-4 md:grid-cols-[16rem_1fr]">
            <section className="rounded-2xl bg-white p-6 text-center shadow-sm">
              <div
                className="mx-auto flex h-40 w-40 items-center justify-center rounded-full"
                style={{ background: `conic-gradient(#2F5BFF ${ring * 3.6}deg, #E6E9F5 0deg)` }}
                role="img"
                aria-label={score === null ? "No score" : `Score ${score} out of 100`}
              >
                <div className="flex h-32 w-32 flex-col items-center justify-center rounded-full bg-white">
                  <span className="text-4xl font-bold">{score === null ? "-" : Math.round(score)}</span>
                  <span className="text-xs text-[#5A6280]">{score === null ? "no score" : "out of 100"}</span>
                </div>
              </div>
              {score === null && <p className="mt-3 text-sm text-[#5A6280]">Nothing was planned or tracked, so there is nothing to score.</p>}
              <dl className="mt-5 space-y-2 text-left text-sm">
                <Row label="Tasks" value={`${review.tasks_completed} of ${review.tasks_total}`} />
                <Row label="Worked" value={formatMinutes(review.work_minutes)} />
                <Row label="Planned" value={formatMinutes(review.planned_minutes)} />
                <Row label="Breaks" value={formatMinutes(review.break_minutes)} />
              </dl>
            </section>

            <section className="rounded-2xl bg-white p-6 shadow-sm">
              <h2 className="text-lg font-semibold">How the score adds up</h2>
              <ul className="mt-3 space-y-4">
                {Object.entries(PARTS).map(([key, meta]) => {
                  const p = review.score_breakdown[key];
                  if (!p) return null;
                  const applies = p.points !== null;
                  return (
                    <li key={key}>
                      <div className="flex items-baseline justify-between text-sm">
                        <span className="font-medium">{meta.label}</span>
                        <span className={applies ? "font-semibold" : "text-[#8A92B2]"}>
                          {applies ? `${p.points} of ${p.worth} points` : "left out"}
                        </span>
                      </div>
                      <div className="mt-1 h-2 overflow-hidden rounded-full bg-[#E6E9F5]">
                        {applies && <div className="h-full bg-[#2F5BFF]" style={{ width: `${(p.value ?? 0) * 100}%` }} />}
                      </div>
                      <div className="mt-1 text-xs text-[#5A6280]">
                        {applies ? `${Math.round((p.value ?? 0) * 100)}% achieved, weight ${p.weight}` : meta.skipped}
                      </div>
                    </li>
                  );
                })}
              </ul>
              <p className="mt-4 text-xs text-[#5A6280]">
                Parts that do not apply are left out, and the rest are scaled up to make 100.
              </p>
            </section>
          </div>

          <section className="mt-4 rounded-2xl bg-white p-6 shadow-sm">
            <h2 className="text-lg font-semibold">What stood out</h2>
            <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm">
              {review.observations.map((o) => (
                <li key={o}>{o}</li>
              ))}
            </ul>
          </section>

          <section className="mt-4 rounded-2xl bg-white p-6 shadow-sm">
            <h2 className="text-lg font-semibold">Your reflection</h2>
            {saved ? (
              <>
                <textarea
                  className={`${inputClass} mt-3`}
                  rows={4}
                  maxLength={5000}
                  placeholder="What went well? What would you change tomorrow?"
                  value={reflection}
                  onChange={(e) => setReflection(e.target.value)}
                />
                <div className="mt-3 flex flex-wrap items-center gap-3">
                  <button className={primaryBtn} disabled={busy || reflection === (review.reflection ?? "")} onClick={saveReflection}>
                    Save reflection
                  </button>
                  <button className={ghostBtn} disabled={busy} onClick={generate}>
                    Recalculate the score
                  </button>
                  {note && <span className="text-sm text-green-700">{note}</span>}
                  <span className="ml-auto text-xs text-[#5A6280]">Calculated {formatDateTime(review.generated_at)}</span>
                </div>
              </>
            ) : (
              <p className="mt-2 text-sm text-[#5A6280]">Save the review first, then you can add a reflection.</p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between">
      <dt className="text-[#5A6280]">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}
