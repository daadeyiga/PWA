"""advisory lock for work/break overlap, move btree_gist out of public

Revision ID: 0002
Revises: 0001
"""
from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0002_advisory_lock_and_extension_schema.sql"


def upgrade() -> None:
    op.get_bind().exec_driver_sql(SQL.read_text())


def downgrade() -> None:
    # the function change is not reversed on purpose: the old version could deadlock
    op.get_bind().exec_driver_sql("alter extension btree_gist set schema public")
