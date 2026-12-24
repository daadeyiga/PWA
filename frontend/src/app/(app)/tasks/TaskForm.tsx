"use client";

import { useState } from "react";
import { api } from "@/lib/api/client";
import type { Category, Priority, Task, TaskInput } from "@/lib/api/types";
import { ErrorText, Field, ghostBtn, inputClass, primaryBtn } from "@/components/ui/form";

export function TaskForm({
  task,
  categories,
  onClose,
  onSaved,
}: {
  task: Task | null; // null = new task
  categories: Category[]; // active ones
  onClose: () => void;
  onSaved: () => void;
}) {
  const [title, setTitle] = useState(task?.title ?? "");
  const [categoryId, setCategoryId] = useState(task?.category_id ?? categories[0]?.id ?? "");
  const [priority, setPriority] = useState<Priority>(task?.priority ?? "medium");
  const [due, setDue] = useState(task?.due_date ?? "");
  const [estimate, setEstimate] = useState(task?.estimate_minutes?.toString() ?? "");
  const [notes, setNotes] = useState(task?.notes ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // A task can keep an archived category while it is being edited.
  const options =
    task && !categories.some((c) => c.id === task.category_id)
      ? [{ id: task.category_id, name: `${task.category_name} (archived)` }, ...categories]
      : categories;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const body: TaskInput = {
      title,
      category_id: categoryId,
      priority,
      due_date: due || null,
      estimate_minutes: estimate ? Number(estimate) : null,
      notes: notes.trim() || null,
    };
    try {
      await api(task ? `/tasks/${task.id}` : "/tasks", {
        method: task ? "PATCH" : "POST",
        body: JSON.stringify(body),
      });
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Title">
        <input className={inputClass} value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} required autoFocus />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Category">
          <select className={inputClass} value={categoryId} onChange={(e) => setCategoryId(e.target.value)} required>
            {options.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Priority">
          <select className={inputClass} value={priority} onChange={(e) => setPriority(e.target.value as Priority)}>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
          </select>
        </Field>
        <Field label="Due date">
          <input type="date" className={inputClass} value={due} onChange={(e) => setDue(e.target.value)} />
        </Field>
        <Field label="Estimate (minutes)">
          <input type="number" min={1} max={1440} className={inputClass} value={estimate} onChange={(e) => setEstimate(e.target.value)} />
        </Field>
      </div>
      <Field label="Notes">
        <textarea className={inputClass} rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={5000} />
      </Field>
      <ErrorText message={error} />
      <div className="flex justify-end gap-2">
        <button type="button" className={ghostBtn} onClick={onClose}>
          Cancel
        </button>
        <button className={primaryBtn} disabled={busy}>
          {busy ? "Saving..." : task ? "Save changes" : "Add task"}
        </button>
      </div>
    </form>
  );
}
