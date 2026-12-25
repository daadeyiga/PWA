export type Priority = "low" | "medium" | "high";
export type Status = "todo" | "in_progress" | "completed" | "cancelled";

export type Category = {
  id: string;
  name: string;
  color: string;
  icon: string | null;
  archived_at: string | null;
  open_tasks: number;
};

export type Task = {
  id: string;
  title: string;
  notes: string | null;
  priority: Priority;
  status: Status;
  estimate_minutes: number | null;
  due_date: string | null;
  completed_at: string | null;
  category_id: string;
  category_name: string;
  category_color: string;
  is_overdue: boolean;
  created_at: string;
  updated_at: string;
};

export type TaskEvent = {
  id: string;
  event_type: string;
  data: Record<string, unknown>;
  created_at: string;
};

export type TaskDetail = Task & { events: TaskEvent[] };

export type TaskInput = {
  title: string;
  category_id: string;
  notes: string | null;
  priority: Priority;
  estimate_minutes: number | null;
  due_date: string | null;
};

export type ScheduleBlock = {
  id: string;
  task_id: string;
  task_title: string;
  task_status: Status;
  category_color: string;
  start_at: string;
  end_at: string;
  original_start_at: string;
  original_end_at: string;
  conflicts: string[];
};

export type TrackedTask = {
  id: string;
  title: string;
  category_id: string;
  category_name: string;
  category_color: string;
  estimate_minutes: number | null;
};

export type TrackingState = {
  state: "idle" | "working" | "break";
  server_now: string;
  task: TrackedTask | null;
  segment_started_at: string | null;
  task_worked_seconds: number;
  today_worked_seconds: number;
};

export type TrackedSession = {
  id: string;
  task_id: string;
  task_title: string;
  category_name: string;
  category_color: string;
  started_at: string;
  ended_at: string | null;
  seconds: number;
  break_seconds: number;
};
