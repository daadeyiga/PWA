"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api/client";
import type { Category } from "@/lib/api/types";
import { Modal } from "@/components/ui/Modal";
import { Dot } from "@/components/ui/Dot";
import { ErrorText, Field, ghostBtn, inputClass, primaryBtn } from "@/components/ui/form";

const SWATCHES = ["#2F5BFF", "#16A34A", "#F59E0B", "#EF4444", "#8B5CF6", "#0EA5E9", "#EC4899", "#64748B"];

function message(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

export default function CategoriesPage() {
  const [items, setItems] = useState<Category[] | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<Category | "new" | null>(null);
  const [archiving, setArchiving] = useState<Category | null>(null);

  const load = useCallback(async () => {
    try {
      setItems(await api<Category[]>(`/categories?include_archived=${showArchived}`));
      setError(null);
    } catch (e) {
      setError(message(e));
    }
  }, [showArchived]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load();
  }, [load]);

  async function restore(c: Category) {
    try {
      await api(`/categories/${c.id}/restore`, { method: "POST" });
      await load();
    } catch (e) {
      setError(message(e));
    }
  }

  const active = (items ?? []).filter((c) => !c.archived_at);
  const archived = (items ?? []).filter((c) => c.archived_at);

  return (
    <div className="mx-auto max-w-3xl">
      <div className="flex items-center justify-between">
        <h1 className="text-3xl font-bold">Categories</h1>
        <button className={primaryBtn} onClick={() => setEditing("new")}>
          New category
        </button>
      </div>
      <p className="mt-1 text-[#5A6280]">Every task, habit and time entry belongs to one category.</p>

      <div className="mt-4">
        <ErrorText message={error} />
      </div>

      {items === null && !error && <p className="mt-6 text-[#5A6280]">Loading...</p>}

      <ul className="mt-4 divide-y divide-[#E6E9F5] rounded-2xl bg-white shadow-sm">
        {active.map((c) => (
          <li key={c.id} className="flex items-center gap-3 px-5 py-4">
            <Dot color={c.color} />
            <div className="min-w-0 flex-1">
              <div className="truncate font-medium">{c.name}</div>
              <div className="text-sm text-[#5A6280]">
                {c.open_tasks} open {c.open_tasks === 1 ? "task" : "tasks"}
              </div>
            </div>
            <button className={ghostBtn} onClick={() => setEditing(c)}>
              Edit
            </button>
            <button className={ghostBtn} onClick={() => setArchiving(c)}>
              Archive
            </button>
          </li>
        ))}
        {items !== null && active.length === 0 && <li className="px-5 py-6 text-[#5A6280]">No categories yet.</li>}
      </ul>

      <label className="mt-4 flex items-center gap-2 text-sm">
        <input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />
        Show archived
      </label>

      {showArchived && archived.length > 0 && (
        <ul className="mt-3 divide-y divide-[#E6E9F5] rounded-2xl bg-white/60 shadow-sm">
          {archived.map((c) => (
            <li key={c.id} className="flex items-center gap-3 px-5 py-3 text-[#5A6280]">
              <Dot color={c.color} />
              <span className="flex-1 truncate">{c.name}</span>
              <button className={ghostBtn} onClick={() => restore(c)}>
                Restore
              </button>
            </li>
          ))}
        </ul>
      )}

      <CategoryForm
        category={editing}
        onClose={() => setEditing(null)}
        onSaved={() => {
          setEditing(null);
          load();
        }}
      />
      <ArchiveDialog
        category={archiving}
        others={active.filter((c) => c.id !== archiving?.id)}
        onClose={() => setArchiving(null)}
        onDone={() => {
          setArchiving(null);
          load();
        }}
      />
    </div>
  );
}

function CategoryForm({
  category,
  onClose,
  onSaved,
}: {
  category: Category | "new" | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const existing = category && category !== "new" ? category : null;
  return (
    <Modal open={category !== null} onClose={onClose} title={existing ? "Edit category" : "New category"}>
      {/* keyed so the form starts fresh every time it opens */}
      <FormBody key={existing?.id ?? "new"} existing={existing} onClose={onClose} onSaved={onSaved} />
    </Modal>
  );
}

function FormBody({
  existing,
  onClose,
  onSaved,
}: {
  existing: Category | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState(existing?.name ?? "");
  const [color, setColor] = useState(existing?.color ?? SWATCHES[0]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(existing ? `/categories/${existing.id}` : "/categories", {
        method: existing ? "PATCH" : "POST",
        body: JSON.stringify({ name, color }),
      });
      onSaved();
    } catch (err) {
      setError(message(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Name">
        <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} maxLength={60} required autoFocus />
      </Field>
      <div>
        <span className="mb-1 block text-sm font-medium">Colour</span>
        <div className="flex flex-wrap items-center gap-2">
          {SWATCHES.map((s) => (
            <button
              type="button"
              key={s}
              onClick={() => setColor(s)}
              aria-label={`Colour ${s}`}
              aria-pressed={color === s}
              className={`h-8 w-8 rounded-full ring-offset-2 ${color === s ? "ring-2 ring-[#151A3A]" : ""}`}
              style={{ backgroundColor: s }}
            />
          ))}
          <input type="color" value={color} onChange={(e) => setColor(e.target.value.toUpperCase())} aria-label="Custom colour" className="h-8 w-10 cursor-pointer" />
        </div>
      </div>
      <ErrorText message={error} />
      <div className="flex justify-end gap-2">
        <button type="button" className={ghostBtn} onClick={onClose}>
          Cancel
        </button>
        <button className={primaryBtn} disabled={busy}>
          {busy ? "Saving..." : "Save"}
        </button>
      </div>
    </form>
  );
}

function ArchiveDialog({
  category,
  others,
  onClose,
  onDone,
}: {
  category: Category | null;
  others: Category[];
  onClose: () => void;
  onDone: () => void;
}) {
  return (
    <Modal open={category !== null} onClose={onClose} title="Archive category">
      {category && <ArchiveBody key={category.id} category={category} others={others} onClose={onClose} onDone={onDone} />}
    </Modal>
  );
}

function ArchiveBody({
  category,
  others,
  onClose,
  onDone,
}: {
  category: Category;
  others: Category[];
  onClose: () => void;
  onDone: () => void;
}) {
  // Habits live in categories too, and the list only counts tasks, so always offer the move.
  const needsMove = others.length > 0;
  const [target, setTarget] = useState(others[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await api(`/categories/${category.id}/archive`, {
        method: "POST",
        body: JSON.stringify({ reassign_to: needsMove ? target : null }),
      });
      onDone();
    } catch (e) {
      setError(message(e));
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <p className="text-sm">
        <strong>{category.name}</strong> will be hidden from pickers. Finished tasks keep it, and you can restore it
        later.
      </p>
      {needsMove && (
        <Field label="Move its open tasks and habits to">
          <select className={inputClass} value={target} onChange={(e) => setTarget(e.target.value)}>
            {others.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </Field>
      )}
      <ErrorText message={error} />
      <div className="flex justify-end gap-2">
        <button className={ghostBtn} onClick={onClose}>
          Cancel
        </button>
        <button className={primaryBtn} onClick={confirm} disabled={busy || !target}>
          {busy ? "Archiving..." : "Archive"}
        </button>
      </div>
    </div>
  );
}
