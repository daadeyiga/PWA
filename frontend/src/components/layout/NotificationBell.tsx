"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api/client";
import { formatDateTime } from "@/lib/format";
import type { AppNotification } from "@/lib/api/types";

const LINKS: Record<string, string> = {
  review_ready: "/analytics/review",
  overdue_tasks: "/tasks",
  habit_reminder: "/habits",
  long_timer: "/tracker",
  block_starting: "/planner",
};

export function NotificationBell() {
  const [count, setCount] = useState(0);
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<AppNotification[] | null>(null);
  const box = useRef<HTMLDivElement>(null);

  const refreshCount = useCallback(async () => {
    try {
      setCount((await api<{ count: number }>("/notifications/unread-count")).count);
    } catch {
      // the bell is a nice-to-have: stay quiet if the API is unreachable
    }
  }, []);

  useEffect(() => {
    const first = setTimeout(() => void refreshCount(), 0);
    const id = setInterval(() => void refreshCount(), 60_000);
    return () => {
      clearTimeout(first);
      clearInterval(id);
    };
  }, [refreshCount]);

  // close when clicking elsewhere or pressing Esc
  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => box.current && !box.current.contains(e.target as Node) && setOpen(false);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next) {
      try {
        setItems(await api<AppNotification[]>("/notifications?limit=20"));
        void refreshCount();
      } catch {
        setItems([]);
      }
    }
  }

  async function read(n: AppNotification) {
    if (n.read_at) return;
    try {
      await api(`/notifications/${n.id}/read`, { method: "POST" });
      setItems((list) => list?.map((x) => (x.id === n.id ? { ...x, read_at: new Date().toISOString() } : x)) ?? null);
      setCount((c) => Math.max(0, c - 1));
    } catch {
      // it will show as unread again on the next refresh
    }
  }

  async function readAll() {
    try {
      await api("/notifications/read-all", { method: "POST" });
      setItems((list) => list?.map((x) => ({ ...x, read_at: x.read_at ?? new Date().toISOString() })) ?? null);
      setCount(0);
    } catch {
      // ignore
    }
  }

  return (
    <div ref={box} className="relative">
      <button
        onClick={toggle}
        aria-label={count ? `Notifications, ${count} unread` : "Notifications"}
        aria-expanded={open}
        className="relative rounded-full bg-white p-2.5 shadow-sm hover:bg-[#EEF2FF]"
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
          <path d="M13.7 21a2 2 0 0 1-3.4 0" />
        </svg>
        {count > 0 && (
          <span className="absolute -right-1 -top-1 min-w-5 rounded-full bg-[#E5484D] px-1.5 text-center text-xs font-bold leading-5 text-white">
            {count > 9 ? "9+" : count}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 z-30 mt-2 w-96 max-w-[calc(100vw-2rem)] rounded-2xl border border-[#E3E7F3] bg-white shadow-xl">
          <div className="flex items-center justify-between px-4 py-3">
            <h2 className="font-bold">Notifications</h2>
            <button onClick={readAll} disabled={count === 0} className="text-sm font-semibold text-[#2F5BFF] disabled:text-[#9AA2C0]">
              Mark all read
            </button>
          </div>
          <ul className="max-h-96 divide-y divide-[#EEF0F6] overflow-y-auto border-t border-[#EEF0F6]">
            {items === null && <li className="px-4 py-6 text-sm text-[#5A6280]">Loading...</li>}
            {items?.length === 0 && <li className="px-4 py-6 text-sm text-[#5A6280]">Nothing yet. Reminders show up here.</li>}
            {items?.map((n) => (
              <li key={n.id}>
                <Link
                  href={LINKS[n.kind] ?? "/"}
                  onClick={() => {
                    void read(n);
                    setOpen(false);
                  }}
                  className={`flex gap-3 px-4 py-3 hover:bg-[#F9FAFD] ${n.read_at ? "" : "bg-[#F3F6FF]"}`}
                >
                  <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${n.read_at ? "bg-transparent" : "bg-[#2F5BFF]"}`} />
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold">{n.title}</span>
                    {n.body && <span className="block truncate text-sm text-[#5A6280]">{n.body}</span>}
                    <span className="block text-xs text-[#9AA2C0]">{formatDateTime(n.created_at)}</span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
