"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api/client";
import type { TaskDetail as Detail, TaskEvent } from "@/lib/api/types";
import { Dot } from "@/components/ui/Dot";
import { ErrorText, ghostBtn } from "@/components/ui/form";
import { formatDate, formatDateTime, formatMinutes } from "@/lib/format";

const LABELS: Record<string, string> = {
  title: "title",
  category_id: "category",
  notes: "notes",
  priority: "priority",
  estimate_minutes: "estimate",
  due_date: "due date",
};

function describe(e: TaskEvent): string {
  switch (e.event_type) {
    case "created":
      return "Created";
    case "completed":
      return "Marked as done";
    case "cancelled":
      return "Cancelled";
    case "reopened":
      return "Reopened";
    case "deleted":
      return "Deleted";
    case "started":
      return "Started tracking";
    case "paused":
      return "Paused for a break";
    case "resumed":
      return "Resumed";
    case "stopped":
      return "Stopped tracking";
    case "scheduled":
      return "Planned in the calendar";
    case "rescheduled":
      return "Plan moved";
    case "unscheduled":
      return "Removed from the calendar";
    case "updated": {
      const fields = Object.keys(e.data).map((k) => LABELS[k] ?? k);
      return `Changed ${fields.join(", ")}`;
    }
    default:
      return e.event_type;
  }
}

export function TaskDetail({
  id,
  version,
  onEdit,
  onChanged,
}: {
  id: string;
  version: number; // bumps when the list reloads, so history refreshes too
  onEdit?: (t: Detail) => void;
  onChanged: () => void;
}) {
  const [task, setTask] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    api<Detail>(`/tasks/${id}`)
      .then((t) => live && setTask(t))
      .catch((e) => live && setError(e instanceof Error ? e.message : "Could not load task"));
    return () => {
      live = false;
    };
  }, [id, version]);

  async function act(path: string, method = "POST") {
    setError(null);
    try {
      await api(`/tasks/${id}${path}`, { method });
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    }
  }

  if (error && !task) return <ErrorText message={error} />;
  if (!task) return <p className="text-[#5A6280]">Loading...</p>;

  const open = task.status === "todo" || task.status === "in_progress";

  return (
    <div className="space-y-5">
      <div>
        <h3 className="text-lg font-semibold">{task.title}</h3>
        <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-[#5A6280]">
          <span className="flex items-center gap-1.5">
            <Dot color={task.category_color} />
            {task.category_name}
          </span>
          <span className="capitalize">{task.priority} priority</span>
          <span>{task.status.replace("_", " ")}</span>
          {task.due_date && (
            <span className={task.is_overdue ? "font-medium text-red-600" : ""}>Due {formatDate(task.due_date)}</span>
          )}
          {task.estimate_minutes && <span>{formatMinutes(task.estimate_minutes)}</span>}
        </div>
        {task.notes && <p className="mt-3 whitespace-pre-wrap text-sm">{task.notes}</p>}
      </div>

      <ErrorText message={error} />

      <div className="flex flex-wrap gap-2">
        {open && (
          <button className={ghostBtn} onClick={() => act("/complete")}>
            Mark done
          </button>
        )}
        {!open && (
          <button className={ghostBtn} onClick={() => act("/reopen")}>
            Reopen
          </button>
        )}
        {onEdit && (
          <button className={ghostBtn} onClick={() => onEdit(task)}>
            Edit
          </button>
        )}
        {open && (
          <button className={ghostBtn} onClick={() => act("/cancel")}>
            Cancel task
          </button>
        )}
        <button
          className={`${ghostBtn} text-red-700`}
          onClick={() => {
            if (confirm("Delete this task? It will disappear from your lists.")) act("", "DELETE");
          }}
        >
          Delete
        </button>
      </div>

      <div>
        <h4 className="mb-2 text-sm font-semibold uppercase tracking-wide text-[#8E98D6]">History</h4>
        <ul className="space-y-1.5 text-sm">
          {task.events.map((e) => (
            <li key={e.id} className="flex justify-between gap-3">
              <span>{describe(e)}</span>
              <span className="shrink-0 text-[#5A6280]">{formatDateTime(e.created_at)}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
