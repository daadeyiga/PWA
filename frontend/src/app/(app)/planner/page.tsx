"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { DateTime } from "luxon";
import FullCalendar from "@fullcalendar/react";
import dayGridPlugin from "@fullcalendar/daygrid";
import timeGridPlugin from "@fullcalendar/timegrid";
import interactionPlugin, { Draggable } from "@fullcalendar/interaction";
import luxonPlugin from "@fullcalendar/luxon3";
import type { EventClickArg, EventDropArg, EventSourceFunc } from "@fullcalendar/core";
import type { DropArg, EventResizeDoneArg } from "@fullcalendar/interaction";
import { api } from "@/lib/api/client";
import { APP_TIMEZONE } from "@/lib/config";
import { formatDate, formatMinutes } from "@/lib/format";
import type { ScheduleBlock, Task } from "@/lib/api/types";
import { Modal } from "@/components/ui/Modal";
import { Dot } from "@/components/ui/Dot";
import { ErrorText, Field, ghostBtn, inputClass, primaryBtn } from "@/components/ui/form";
import { TaskDetail } from "../tasks/TaskDetail";

const DEFAULT_START_HOUR = 9;

function msg(e: unknown) {
  return e instanceof Error ? e.message : "Something went wrong";
}

// "2026-12-21T00:00:00+01:00" -> "2026-12-21"
const dayOf = (iso: string) => iso.slice(0, 10);
const dayBefore = (ymd: string) => DateTime.fromISO(ymd, { zone: "utc" }).minus({ days: 1 }).toISODate()!;

export default function PlannerPage() {
  const calendar = useRef<FullCalendar>(null);
  const sidebar = useRef<HTMLDivElement>(null);
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<{ blockId: string; taskId: string } | null>(null);
  const [planFor, setPlanFor] = useState<Task | null>(null);
  const [version, setVersion] = useState(0);

  const refetch = useCallback(() => calendar.current?.getApi().refetchEvents(), []);

  const loadTasks = useCallback(async () => {
    try {
      setTasks(await api<Task[]>("/tasks?status=todo&status=in_progress&sort=due_date"));
    } catch (e) {
      setError(msg(e));
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    loadTasks();
  }, [loadTasks, version]);

  // Lets the task cards in the side panel be dragged onto the calendar.
  useEffect(() => {
    if (!sidebar.current) return;
    const d = new Draggable(sidebar.current, { itemSelector: ".plan-item" });
    return () => d.destroy();
  }, []);

  const fetchBlocks: EventSourceFunc = useCallback(async (info, success, failure) => {
    try {
      const from = dayOf(info.startStr);
      const to = dayBefore(dayOf(info.endStr));
      const blocks = await api<ScheduleBlock[]>(`/schedules?from=${from}&to=${to}`);
      success(
        blocks.map((b) => ({
          id: b.id,
          title: (b.conflicts.length ? "⚠ " : "") + b.task_title,
          start: b.start_at,
          end: b.end_at,
          backgroundColor: b.category_color,
          borderColor: b.category_color,
          classNames: [
            ...(b.conflicts.length ? ["has-conflict"] : []),
            ...(b.task_status === "completed" || b.task_status === "cancelled" ? ["is-done"] : []),
          ],
          extendedProps: { taskId: b.task_id, conflicts: b.conflicts.length },
        })),
      );
      setError(null);
    } catch (e) {
      setError(msg(e));
      failure(e as Error);
    }
  }, []);

  async function create(taskId: string, startIso: string, minutes?: number) {
    const body: Record<string, unknown> = { task_id: taskId, start_at: startIso };
    if (minutes) body.end_at = DateTime.fromISO(startIso).plus({ minutes }).toISO();
    try {
      await api("/schedules", { method: "POST", body: JSON.stringify(body) });
      setError(null);
      refetch();
    } catch (e) {
      setError(msg(e));
    }
  }

  function onDrop(info: DropArg) {
    const taskId = info.draggedEl.dataset.taskId;
    if (!taskId) return;
    // dropped on a month cell or the all-day strip: no time given, so start at 09:00
    const start = info.allDay
      ? DateTime.fromISO(info.dateStr.slice(0, 10), { zone: APP_TIMEZONE }).set({ hour: DEFAULT_START_HOUR }).toISO()!
      : info.dateStr; // already carries the offset, e.g. 2026-12-24T09:00:00+01:00
    create(taskId, start);
  }

  async function onMove(info: EventDropArg | EventResizeDoneArg) {
    const { event } = info;
    if (!event.startStr || !event.endStr) {
      info.revert();
      return;
    }
    try {
      await api(`/schedules/${event.id}`, {
        method: "PATCH",
        body: JSON.stringify({ start_at: event.startStr, end_at: event.endStr }),
      });
      setError(null);
      refetch(); // conflict markers can change
    } catch (e) {
      setError(msg(e));
      info.revert();
    }
  }

  function onEventClick(info: EventClickArg) {
    setSelected({ blockId: info.event.id, taskId: info.event.extendedProps.taskId });
  }

  async function removeBlock() {
    if (!selected) return;
    try {
      await api(`/schedules/${selected.blockId}`, { method: "DELETE" });
      setSelected(null);
      refetch();
    } catch (e) {
      setError(msg(e));
    }
  }

  function afterTaskChange() {
    setSelected(null);
    setVersion((v) => v + 1);
    refetch();
  }

  return (
    <div className="mx-auto max-w-[90rem]">
      <h1 className="text-3xl font-bold">Planner</h1>
      <p className="mt-1 text-[#5A6280]">Drag a task onto the calendar to give it a time. Drag or resize a block to change the plan.</p>

      <div className="mt-3">
        <ErrorText message={error} />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-[1fr_18rem]">
        <div className="rounded-2xl bg-white p-4 shadow-sm">
          <FullCalendar
            ref={calendar}
            plugins={[dayGridPlugin, timeGridPlugin, interactionPlugin, luxonPlugin]}
            timeZone={APP_TIMEZONE}
            locale="en-gb"
            firstDay={1}
            initialView="timeGridWeek"
            headerToolbar={{
              left: "prev,next today",
              center: "title",
              right: "dayGridMonth,timeGridWeek,timeGridDay",
            }}
            buttonText={{ today: "Today", month: "Month", week: "Week", day: "Day" }}
            slotLabelFormat={{ hour: "2-digit", minute: "2-digit", hour12: false }}
            eventTimeFormat={{ hour: "2-digit", minute: "2-digit", hour12: false }}
            slotDuration="00:30:00"
            snapDuration="00:15:00"
            scrollTime="07:00:00"
            nowIndicator
            allDaySlot={false}
            editable
            droppable
            eventDurationEditable
            dayMaxEvents={4}
            height="78vh"
            events={fetchBlocks}
            drop={onDrop}
            eventDrop={onMove}
            eventResize={onMove}
            eventClick={onEventClick}
          />
        </div>

        <aside ref={sidebar} className="rounded-2xl bg-white p-4 shadow-sm lg:max-h-[calc(78vh+5rem)] lg:overflow-y-auto">
          <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-[#8E98D6]">To plan</h2>
          {tasks === null && <p className="text-sm text-[#5A6280]">Loading...</p>}
          {tasks?.length === 0 && <p className="text-sm text-[#5A6280]">No open tasks. Add some on the Tasks page.</p>}
          <ul className="space-y-2">
            {tasks?.map((t) => (
              <li
                key={t.id}
                data-task-id={t.id}
                className="plan-item cursor-grab rounded-lg border border-[#E6E9F5] bg-[#F9FAFE] p-3 active:cursor-grabbing"
              >
                <div className="text-sm font-medium">{t.title}</div>
                <div className="mt-1 flex flex-wrap items-center gap-x-3 text-xs text-[#5A6280]">
                  <span className="flex items-center gap-1.5">
                    <Dot color={t.category_color} />
                    {t.category_name}
                  </span>
                  {t.estimate_minutes && <span>{formatMinutes(t.estimate_minutes)}</span>}
                  {t.due_date && (
                    <span className={t.is_overdue ? "font-medium text-red-600" : ""}>{formatDate(t.due_date)}</span>
                  )}
                </div>
                <button
                  className="mt-2 text-xs font-semibold text-[#2F5BFF] hover:underline"
                  onClick={() => setPlanFor(t)}
                >
                  Pick a time
                </button>
              </li>
            ))}
          </ul>
        </aside>
      </div>

      <Modal open={selected !== null} onClose={() => setSelected(null)} title="Planned task">
        {selected && (
          <div className="space-y-4">
            <TaskDetail key={selected.blockId} id={selected.taskId} version={version} onChanged={afterTaskChange} />
            <div className="border-t border-[#E6E9F5] pt-4">
              <button className={ghostBtn} onClick={removeBlock}>
                Remove this block from the calendar
              </button>
            </div>
          </div>
        )}
      </Modal>

      <Modal open={planFor !== null} onClose={() => setPlanFor(null)} title="Pick a time">
        {planFor && (
          <PlanForm
            key={planFor.id}
            task={planFor}
            onClose={() => setPlanFor(null)}
            onSubmit={async (startIso, minutes) => {
              await create(planFor.id, startIso, minutes);
              setPlanFor(null);
            }}
          />
        )}
      </Modal>
    </div>
  );
}

function PlanForm({
  task,
  onClose,
  onSubmit,
}: {
  task: Task;
  onClose: () => void;
  onSubmit: (startIso: string, minutes: number) => Promise<void>;
}) {
  const [start, setStart] = useState(
    DateTime.now().setZone(APP_TIMEZONE).plus({ hours: 1 }).startOf("hour").toFormat("yyyy-LL-dd'T'HH:mm"),
  );
  const [minutes, setMinutes] = useState(String(task.estimate_minutes ?? 60));
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    const iso = DateTime.fromISO(start, { zone: APP_TIMEZONE }).toISO()!;
    await onSubmit(iso, Number(minutes));
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <p className="text-sm font-medium">{task.title}</p>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Starts">
          <input type="datetime-local" className={inputClass} value={start} onChange={(e) => setStart(e.target.value)} required />
        </Field>
        <Field label="Minutes">
          <input type="number" min={5} max={1440} className={inputClass} value={minutes} onChange={(e) => setMinutes(e.target.value)} required />
        </Field>
      </div>
      <div className="flex justify-end gap-2">
        <button type="button" className={ghostBtn} onClick={onClose}>
          Cancel
        </button>
        <button className={primaryBtn} disabled={busy}>
          Add to calendar
        </button>
      </div>
    </form>
  );
}
