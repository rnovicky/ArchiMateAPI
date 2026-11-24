"""Unique property definition names per model (T10 of the multi-user epic; 3.12.0).

The code kept a model's property definitions apart by name; on MariaDB two
writers at the same moment (set_property with a new name) could both pass
that check. Now the database holds it. A database in which a model has two
definitions of one name stops the upgrade with a list of them: rename or
merge them first.

Revision ID: 0009
Revises: 0008
Create Date: 2026-10-26
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: Union[str, None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    twins = op.get_bind().execute(sa.text(
        "SELECT model_id, name, COUNT(*) FROM property_definitions GROUP BY model_id, name HAVING COUNT(*) > 1"
    )).fetchall()
    if twins:
        listed = "; ".join(f"model {m}: '{n}' ({c} definitions)" for m, n, c in twins[:20])
        raise RuntimeError(
            "Cannot make property definition names unique: " + listed
            + ". Rename or merge them (PUT or DELETE /property-definitions/{id}), then upgrade again.")
    with op.batch_alter_table("property_definitions") as batch:
        batch.create_unique_constraint("uq_propdef_model_name", ["model_id", "name"])


def downgrade() -> None:
    with op.batch_alter_table("property_definitions") as batch:
        batch.drop_constraint("uq_propdef_model_name", type_="unique")
