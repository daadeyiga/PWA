"""initial schema

Revision ID: 0001
Revises:
"""
from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0001_initial_schema.sql"

TABLES = [
    "notifications", "journal_entries", "daily_reviews", "goal_tasks", "goals",
    "habit_logs", "habits", "break_sessions", "task_sessions", "task_events",
    "task_schedules", "subtasks", "tasks", "recurrence_rules", "categories",
    "user_preferences", "profiles",
]


def upgrade() -> None:
    conn = op.get_bind()
    conn.exec_driver_sql(SQL.read_text())
    # keep Alembic's own bookkeeping table closed to the public Data API too
    conn.exec_driver_sql("alter table alembic_version enable row level security")


def downgrade() -> None:
    conn = op.get_bind()
    conn.exec_driver_sql("drop trigger if exists on_auth_user_created on auth.users")
    conn.exec_driver_sql("drop function if exists public.handle_new_user()")
    for table in TABLES:
        conn.exec_driver_sql(f"drop table if exists {table} cascade")
    conn.exec_driver_sql("drop function if exists public.prevent_work_break_overlap()")
    conn.exec_driver_sql("drop function if exists public.set_updated_at()")
