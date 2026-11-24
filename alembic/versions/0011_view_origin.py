"""Where a view comes from (BL-56; 3.15.0).

views.origin: 'source' for a view of the model's source (an import, a replace,
the update of a linked model), 'created' for one made through the API. Every
view there is now is 'source'. A created view also has based_on (the XMI
identifier of the source view it was copied from), lost (what an update from
the source took out of it), created_by, created_at and content_revision (how often
its content was saved: part of its version, so that saving it again is a change). See
CREATED_VIEWS.md.

Revision ID: 0011
Revises: 0010
Create Date: 2026-10-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: Union[str, None] = "0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = ("origin", "based_on", "lost", "created_by", "created_at", "content_revision")


def upgrade() -> None:
    op.add_column("views", sa.Column("origin", sa.String(10), nullable=False, server_default="source"))
    op.add_column("views", sa.Column("based_on", sa.String(255), nullable=True))
    op.add_column("views", sa.Column("lost", sa.JSON(), nullable=True))
    op.add_column("views", sa.Column("created_by", sa.String(255), nullable=True))
    op.add_column("views", sa.Column("created_at", sa.DateTime(), nullable=True))
    op.add_column("views", sa.Column("content_revision", sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("views") as batch:
        for column in _COLUMNS:
            batch.drop_column(column)
