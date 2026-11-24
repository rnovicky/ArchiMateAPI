"""Relationships: source/target may reference another relationship, not just
an element (the XSD's source/target attributes are plain xs:IDREF, unconstrained
to a concept kind — see xmi-basic-description.md §3).

Replaces the single NOT NULL source_id/target_id (FK -> elements only) with
two nullable FK pairs each: source_element_id/source_relationship_id and
target_element_id/target_relationship_id, with a CHECK constraint requiring
exactly one of each pair to be set. Existing rows are backfilled into the
*_element_id columns, since every pre-existing relationship pointed at an
element.

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-04
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Plain op.add_column (not batch_alter_table) — SQLite supports ADD COLUMN
    # natively, so this runs as a real ALTER TABLE with no table recreate.
    # Keeping it out of the batch block below avoids a two-batch-blocks-on-
    # the-same-table quirk where the second block's recreate re-declares
    # columns the first block already added, raising "duplicate column name"
    # (reproduced while developing this migration).
    op.add_column("relationships", sa.Column("source_element_id", sa.Integer(), nullable=True))
    op.add_column("relationships", sa.Column("source_relationship_id", sa.Integer(), nullable=True))
    op.add_column("relationships", sa.Column("target_element_id", sa.Integer(), nullable=True))
    op.add_column("relationships", sa.Column("target_relationship_id", sa.Integer(), nullable=True))

    # Every existing relationship's source/target was an element — backfill
    # before dropping the old columns.
    op.execute(
        "UPDATE relationships SET source_element_id = source_id, "
        "target_element_id = target_id"
    )

    with op.batch_alter_table("relationships") as batch_op:
        batch_op.drop_constraint("fk_relationships_source", type_="foreignkey")
        batch_op.drop_constraint("fk_relationships_target", type_="foreignkey")
        # Explicit index drops: SQLite batch-mode recreate otherwise tries to
        # re-create these plain (non-constraint) indexes on the new table
        # after the columns they cover are gone, failing with "no such
        # column" (reproduced while developing this migration).
        batch_op.drop_index("ix_relationships_source_id")
        batch_op.drop_index("ix_relationships_target_id")
        batch_op.drop_column("source_id")
        batch_op.drop_column("target_id")
        batch_op.create_foreign_key(
            "fk_relationships_source_element", "elements",
            ["source_element_id"], ["id"], ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_relationships_source_relationship", "relationships",
            ["source_relationship_id"], ["id"], ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_relationships_target_element", "elements",
            ["target_element_id"], ["id"], ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_relationships_target_relationship", "relationships",
            ["target_relationship_id"], ["id"], ondelete="CASCADE",
        )
        batch_op.create_check_constraint(
            "chk_relationships_source",
            "(source_element_id IS NOT NULL) + (source_relationship_id IS NOT NULL) = 1",
        )
        batch_op.create_check_constraint(
            "chk_relationships_target",
            "(target_element_id IS NOT NULL) + (target_relationship_id IS NOT NULL) = 1",
        )

    op.create_index("ix_relationships_source_element_id", "relationships", ["source_element_id"])
    op.create_index("ix_relationships_source_relationship_id", "relationships", ["source_relationship_id"])
    op.create_index("ix_relationships_target_element_id", "relationships", ["target_element_id"])
    op.create_index("ix_relationships_target_relationship_id", "relationships", ["target_relationship_id"])


def downgrade() -> None:
    # Only reversible for data where every source/target is still an element —
    # a relationship-to-relationship reference has no home in the old NOT NULL
    # source_id/target_id (FK -> elements only) and the final alter_column to
    # NOT NULL will fail loudly in that case, rather than silently dropping it.
    op.add_column("relationships", sa.Column("source_id", sa.Integer(), nullable=True))
    op.add_column("relationships", sa.Column("target_id", sa.Integer(), nullable=True))

    op.execute(
        "UPDATE relationships SET source_id = source_element_id, "
        "target_id = target_element_id"
    )

    with op.batch_alter_table("relationships") as batch_op:
        batch_op.drop_constraint("chk_relationships_source", type_="check")
        batch_op.drop_constraint("chk_relationships_target", type_="check")
        batch_op.drop_constraint("fk_relationships_source_element", type_="foreignkey")
        batch_op.drop_constraint("fk_relationships_source_relationship", type_="foreignkey")
        batch_op.drop_constraint("fk_relationships_target_element", type_="foreignkey")
        batch_op.drop_constraint("fk_relationships_target_relationship", type_="foreignkey")
        batch_op.drop_index("ix_relationships_source_element_id")
        batch_op.drop_index("ix_relationships_source_relationship_id")
        batch_op.drop_index("ix_relationships_target_element_id")
        batch_op.drop_index("ix_relationships_target_relationship_id")
        batch_op.drop_column("source_element_id")
        batch_op.drop_column("source_relationship_id")
        batch_op.drop_column("target_element_id")
        batch_op.drop_column("target_relationship_id")
        batch_op.alter_column("source_id", existing_type=sa.Integer(), nullable=False)
        batch_op.alter_column("target_id", existing_type=sa.Integer(), nullable=False)
        batch_op.create_foreign_key(
            "fk_relationships_source", "elements", ["source_id"], ["id"], ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_relationships_target", "elements", ["target_id"], ["id"], ondelete="CASCADE",
        )

    op.create_index("ix_relationships_source_id", "relationships", ["source_id"])
    op.create_index("ix_relationships_target_id", "relationships", ["target_id"])
