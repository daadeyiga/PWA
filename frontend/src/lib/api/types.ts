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
  source: "live" | "manual";
  note: string | null;
};

export type DayState =
  | "done"
  | "skipped"
  | "missed"
  | "pending"
  | "not_scheduled"
  | "before_start"
  | "future";

export type Habit = {
  id: string;
  name: string;
  category_id: string | null;
  category_name: string | null;
  category_color: string | null;
  schedule_days: number[];
  archived_at: string | null;
  streak: number;
  best_streak: number;
  rate_30: number | null;
  today: DayState;
  week: { date: string; state: DayState }[];
};

export type HeatDay = { date: string; due: number; done: number };

export type MetricType = "tasks_completed" | "hours_logged" | "habit_completions";

export type Goal = {
  id: string;
  title: string;
  metric_type: MetricType;
  target_value: number;
  start_date: string;
  end_date: string;
  category_id: string | null;
  category_name: string | null;
  habit_id: string | null;
  habit_name: string | null;
  archived_at: string | null;
  period: "daily" | "weekly" | "monthly" | "long_term";
  status: "in_progress" | "completed" | "overdue";
  current_value: number;
  percent: number;
  remaining: number;
  days_left: number;
  per_day_needed: number | null;
};

export type GoalDetail = Goal & {
  linked_tasks: { id: string; title: string; status: string; category_color: string }[];
};

export type ScorePart = { value: number | null; weight: number; worth: number; points: number | null };

export type Review = {
  review_date: string;
  provisional: boolean;
  tasks_total: number;
  tasks_completed: number;
  work_minutes: number;
  break_minutes: number;
  planned_minutes: number;
  score: number | null;
  score_breakdown: Record<string, ScorePart>;
  weights_used: Record<string, number>;
  formula_version: number;
  observations: string[];
  reflection: string | null;
  generated_at: string;
  updated_at: string;
};

export type DayStat = {
  date: string;
  work_minutes: number;
  planned_minutes: number;
  tasks_completed: number;
  score: number | null;
  tasks_total: number | null;
};

export type Summary = {
  days: DayStat[];
  categories: { name: string; color: string; minutes: number }[];
  totals: {
    work_minutes: number;
    planned_minutes: number;
    tasks_completed: number;
    active_days: number;
    avg_work_minutes_per_active_day: number;
    avg_score: number | null;
    best_day: DayStat | null;
  };
};

export type Settings = {
  display_name: string | null;
  timezone: string;
  week_starts_on: 0 | 1;
  end_of_day_time: string; // "22:00:00"
  daily_work_goal_minutes: number;
  theme: "light" | "dark";
  score_weights: Record<string, number>;
  notification_settings: Record<string, boolean>;
};

export type JournalEntry = {
  entry_date: string;
  mood: number | null;
  achievements: string | null;
  challenges: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
};

export type AppNotification = {
  id: string;
  kind: string;
  title: string;
  body: string | null;
  related_type: string | null;
  related_id: string | null;
  created_at: string;
  read_at: string | null;
};

export type Activity = {
  id: string;
  event_type: string;
  task_id: string;
  task_title: string;
  created_at: string;
};
