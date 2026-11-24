"""ETags tell models apart that had the same id (BL-43).

* models: etag_salt, random, set when a model is inserted and part of every
  ETag. SQLite gives a new model the id of the deleted model with the
  highest id, and a new model starts at revision 0, so without it the new
  model answered with the deleted one's ETags and clients kept the deleted
  model's results (304).

The column is nullable and added with a plain ADD COLUMN: making it NOT NULL
would rebuild `models` on SQLite, whose children are deleted with it
(ON DELETE CASCADE). Existing models get a salt here.

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-15
"""
import secrets
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("models", sa.Column("etag_salt", sa.String(16), nullable=True))
    bind = op.get_bind()
    for (model_id,) in bind.execute(sa.text("SELECT id FROM models")).all():
        bind.execute(
            sa.text("UPDATE models SET etag_salt = :salt WHERE id = :id"),
            {"salt": secrets.token_hex(8), "id": model_id},
        )


def downgrade() -> None:
    # A table rebuild on SQLite. Alembic's SQLite connection does not enforce
    # foreign keys, so the children are not deleted with the old table (see 0004).
    with op.batch_alter_table("models") as batch_op:
        batch_op.drop_column("etag_salt")
