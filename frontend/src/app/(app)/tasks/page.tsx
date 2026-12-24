"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/client";
import type { Category, Status, Task } from "@/lib/api/types";
import { Modal } from "@/components/ui/Modal";
import { Dot } from "@/components/ui/Dot";
import { ErrorText, inputClass, primaryBtn } from "@/components/ui/form";
import { formatDate, formatMinutes } from "@/lib/format";
import { TaskForm } from "./TaskForm";
import { TaskDetail } from "./TaskDetail";

type Tab = "open" | "done" | "cancelled" | "all";

const TABS: { key: Tab; label: string; statuses: Status[] }[] = [
  { key: "open", label: "Open", statuses: ["todo", "in_progress"] },
  { key: "done", label: "Done", statuses: ["completed"] },
  { key: "cancelled", label: "Cancelled", statuses: ["cancelled"] },
  { key: "all", label: "All", statuses: [] },
];

const PRIORITY_STYLE: Record<string, string> = {
  high: "bg-red-50 text-red-700",
  medium: "bg-amber-50 text-amber-700",
  low: "bg-slate-100 text-slate-600",
};

export default function TasksPage() {
  const [tab, setTab] = useState<Tab>("open");
  const [categoryId, setCategoryId] = useState("");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState(""); // search text after the typing pause
  const [overdue, setOverdue] = useState(false);
  const [sort, setSort] = useState("due_date");

  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  const [formFor, setFormFor] = useState<Task | "new" | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);

  useEffect(() => {
    const t = setTimeout(() => setQuery(search.trim()), 300);
    return () => clearTimeout(t);
  }, [search]);

  useEffect(() => {
    api<Category[]>("/categories")
      .then(setCategories)
      .catch((e) => setError(e instanceof Error ? e.message : "Could not load categories"));
  }, []);

  const load = useCallback(async () => {
    const p = new URLSearchParams();
    TABS.find((t) => t.key === tab)!.statuses.forEach((s) => p.append("status", s));
    if (categoryId) p.set("category_id", categoryId);
    if (query) p.set("q", query);
    if (overdue) p.set("overdue", "true");
    p.set("sort", sort);
    if (sort === "priority") p.set("descending", "true"); // highest first
    try {
      setTasks(await api<Task[]>(`/tasks?${p}`));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load tasks");
    }
  }, [tab, categoryId, query, overdue, sort]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load();
  }, [load, version]);

  const reload = () => setVersion((v) => v + 1);

  async function toggle(t: Task) {
    try {
      await api(`/tasks/${t.id}/${t.status === "completed" ? "reopen" : "complete"}`, { method: "POST" });
      reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    }
  }

  return (
    <div className="mx-auto max-w-4xl">
      <div className="flex items-center justify-between">
        <h1 className="text-3xl font-bold">Tasks</h1>
        <button className={primaryBtn} onClick={() => setFormFor("new")} disabled={categories.length === 0}>
          New task
        </button>
      </div>

      <div className="mt-5 flex flex-wrap gap-1 rounded-xl bg-white p-1 shadow-sm" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab === t.key}
            onClick={() => setTab(t.key)}
            className={`rounded-lg px-4 py-1.5 text-sm font-medium ${
              tab === t.key ? "bg-[#2F5BFF] text-white" : "text-[#5A6280] hover:bg-[#F4F6FB]"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="mt-3 grid gap-2 sm:grid-cols-[1fr_auto_auto_auto]">
        <input
          className={inputClass}
          placeholder="Search tasks"
          aria-label="Search tasks"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select className={inputClass} aria-label="Category" value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
          <option value="">All categories</option>
          {categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <select className={inputClass} aria-label="Sort by" value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="due_date">Sort: due date</option>
          <option value="priority">Sort: priority</option>
          <option value="created_at">Sort: created</option>
          <option value="title">Sort: title</option>
        </select>
        <label className="flex items-center gap-2 px-1 text-sm">
          <input type="checkbox" checked={overdue} onChange={(e) => setOverdue(e.target.checked)} />
          Overdue only
        </label>
      </div>

      <div className="mt-3">
        <ErrorText message={error} />
      </div>

      {tasks === null && !error && <p className="mt-6 text-[#5A6280]">Loading...</p>}
      {tasks?.length === 0 && (
        <div className="mt-4 rounded-2xl bg-white px-5 py-10 text-center text-[#5A6280] shadow-sm">
          {query || categoryId || overdue ? "No tasks match these filters." : "No tasks here yet."}
        </div>
      )}

      {tasks && tasks.length > 0 && (
        <ul className="mt-4 divide-y divide-[#E6E9F5] rounded-2xl bg-white shadow-sm">
          {tasks.map((t) => (
            <li key={t.id} className="flex items-center gap-3 px-4 py-3">
              <input
                type="checkbox"
                aria-label={t.status === "completed" ? `Reopen ${t.title}` : `Mark ${t.title} as done`}
                checked={t.status === "completed"}
                disabled={t.status === "cancelled"}
                onChange={() => toggle(t)}
                className="h-4 w-4 shrink-0"
              />
              <button onClick={() => setOpenId(t.id)} className="min-w-0 flex-1 text-left">
                <div className={`truncate font-medium ${t.status === "completed" || t.status === "cancelled" ? "text-[#8A92B2] line-through" : ""}`}>
                  {t.title}
                </div>
                <div className="mt-0.5 flex flex-wrap items-center gap-x-3 text-sm text-[#5A6280]">
                  <span className="flex items-center gap-1.5">
                    <Dot color={t.category_color} />
                    {t.category_name}
                  </span>
                  {t.due_date && (
                    <span className={t.is_overdue ? "font-medium text-red-600" : ""}>
                      {t.is_overdue ? "Overdue: " : "Due "}
                      {formatDate(t.due_date)}
                    </span>
                  )}
                  {t.estimate_minutes && <span>{formatMinutes(t.estimate_minutes)}</span>}
                </div>
              </button>
              <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${PRIORITY_STYLE[t.priority]}`}>
                {t.priority}
              </span>
            </li>
          ))}
        </ul>
      )}

      <Modal open={formFor !== null} onClose={() => setFormFor(null)} title={formFor === "new" ? "New task" : "Edit task"}>
        <TaskForm
          key={formFor === "new" || formFor === null ? "new" : formFor.id}
          task={formFor === "new" || formFor === null ? null : formFor}
          categories={categories}
          onClose={() => setFormFor(null)}
          onSaved={() => {
            setFormFor(null);
            reload();
          }}
        />
      </Modal>

      <Modal open={openId !== null} onClose={() => setOpenId(null)} title="Task">
        {openId && (
          <TaskDetail
            key={openId}
            id={openId}
            version={version}
            onEdit={(t) => {
              setOpenId(null);
              setFormFor(t);
            }}
            onChanged={() => {
              reload();
              setOpenId(null);
            }}
          />
        )}
      </Modal>
    </div>
  );
}
