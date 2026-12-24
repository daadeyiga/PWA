"""default categories for every user

Revision ID: 0003
Revises: 0002
"""
from pathlib import Path

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0003_default_categories.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text())


def downgrade() -> None:
    # seeded categories may already be in use, so they are left in place
    op.get_bind().exec_driver_sql(
        "create or replace function public.handle_new_user() returns trigger "
        "language plpgsql security definer set search_path = '' as $$ begin "
        "insert into public.profiles (id) values (new.id) on conflict do nothing; "
        "insert into public.user_preferences (user_id) values (new.id) on conflict do nothing; "
        "return new; end $$"
    )
