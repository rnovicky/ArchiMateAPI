"""Models may share an XMI identifier (BL-45).

* models: the unique constraint uq_models_xmi_identifier becomes the plain
  index ix_models_xmi_identifier. A model copied by copying its file keeps
  the identifier, and both copies can now be imported (`asNew=true`); the
  model's id is what tells them apart.

On SQLite the table is rebuilt. Alembic's SQLite connection does not enforce
foreign keys, so the children are not deleted with the old table (see 0004).

The downgrade refuses while two models share an identifier.

Revision ID: 0007
Revises: 0006
Create Date: 2026-10-16
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("models") as batch_op:
        batch_op.drop_constraint("uq_models_xmi_identifier", type_="unique")
        batch_op.create_index("ix_models_xmi_identifier", ["xmi_identifier"])


def downgrade() -> None:
    shared = op.get_bind().execute(
        sa.text("SELECT xmi_identifier FROM models GROUP BY xmi_identifier HAVING COUNT(*) > 1")
    ).scalars().all()
    if shared:
        raise RuntimeError(
            "Models share these XMI identifiers; delete the copies before downgrading: " + ", ".join(shared)
        )
    with op.batch_alter_table("models") as batch_op:
        batch_op.drop_index("ix_models_xmi_identifier")
        batch_op.create_unique_constraint("uq_models_xmi_identifier", ["xmi_identifier"])
