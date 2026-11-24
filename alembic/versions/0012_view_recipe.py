"""A created view that is a recipe (3.22.0).

views.recipe: for a created view that holds no drawing but the recipe of a generated diagram, as the
ArchiMate Browser's links carry it (the part after '#', without model= and the selection: d=, and f=, p=,
n=, lo=, m= when given). Items are named in it by XMI identifier, so it survives a replace of the model.
NULL for every other view. See CREATED_VIEWS.md, "Recipes".

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-20
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: Union[str, None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("views", sa.Column("recipe", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("views") as batch:
        batch.drop_column("recipe")
