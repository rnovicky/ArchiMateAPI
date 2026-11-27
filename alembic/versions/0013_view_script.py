"""A recipe made by a recipe script (3.24.0).

views.script: the name of the recipe script that made a recipe; views.script_key: which of its diagrams it is (the
name template, and for 'for each' the token of the element). Running the script again finds its recipes by them and
updates them. NULL for every other view. See RECIPE_SCRIPTS.md.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: Union[str, None] = "0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("views", sa.Column("script", sa.String(255), nullable=True))
    op.add_column("views", sa.Column("script_key", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("views") as batch:
        batch.drop_column("script_key")
        batch.drop_column("script")
