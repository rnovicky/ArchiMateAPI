"""Users, their keys, and the record of changes (MU-1, MU-16; 3.11.0).

* users: a person or program with a role.
* api_keys: the keys of a user, as SHA-256 digests, with a label, an
  optional expiry date, the time they were revoked and last used.
* change_log: who changed which item of which model, when, before and after.
  No foreign keys, so that the entries outlive the model and the user.

The key file (API_KEYS_FILE) and API_KEY keep working next to the tables.

Revision ID: 0008
Revises: 0007
Create Date: 2026-10-26
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("display_name", sa.String(200), nullable=True),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("disabled", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("name"),
    )
    op.create_table(
        "api_keys",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("sha256"),
    )
    op.create_index("ix_api_keys_user_id", "api_keys", ["user_id"])
    op.create_table(
        "change_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("time", sa.DateTime(), nullable=False),
        sa.Column("model_id", sa.Integer(), nullable=True),
        sa.Column("model_name", sa.String(500), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=True),
        sa.Column("user_name", sa.String(100), nullable=True),
        sa.Column("key_label", sa.String(100), nullable=True),
        sa.Column("client", sa.String(100), nullable=True),
        sa.Column("request_id", sa.String(64), nullable=True),
        sa.Column("op", sa.String(20), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=True),
        sa.Column("xmi_identifier", sa.String(255), nullable=True),
        sa.Column("name", sa.String(500), nullable=True),
        sa.Column("before", sa.JSON(), nullable=True),
        sa.Column("after", sa.JSON(), nullable=True),
    )
    op.create_index("ix_change_log_time", "change_log", ["time"])
    op.create_index("ix_change_log_user_name", "change_log", ["user_name"])
    op.create_index("ix_change_log_model_time", "change_log", ["model_id", "time"])
    op.create_index("ix_change_log_item", "change_log", ["model_id", "kind", "item_id"])


def downgrade() -> None:
    op.drop_table("change_log")
    # the table takes its index with it; MariaDB refuses to drop the index alone while the foreign key on
    # user_id needs it (error 1553, found by BL-53)
    op.drop_table("api_keys")
    op.drop_table("users")
