"""Live recipe scripts (3.26.0).

recipe_scripts.live: a script kept as a live template, which makes no views; its diagrams are worked out from the
model whenever they are asked for (GET …/recipe-scripts/{id}/recipes). False for a script whose runs make recipes.
See RECIPE_SCRIPTS.md.

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: Union[str, None] = "0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("recipe_scripts", sa.Column("live", sa.Boolean(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("recipe_scripts") as batch:
        batch.drop_column("live")
