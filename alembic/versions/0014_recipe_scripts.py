"""Stored recipe scripts (3.25.0).

recipe_scripts: the text of a recipe script as it was last run, per model and script name (the name views.script
holds), with who wrote it first and last and when. Written by every run of the script; deleted with the model.
See RECIPE_SCRIPTS.md.

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: Union[str, None] = "0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "recipe_scripts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("model_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_by", sa.String(255), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("model_id", "name", name="uq_recipe_scripts_model_name"),
    )
    op.create_index("ix_recipe_scripts_model_id", "recipe_scripts", ["model_id"])


def downgrade() -> None:
    op.drop_index("ix_recipe_scripts_model_id", table_name="recipe_scripts")
    op.drop_table("recipe_scripts")
