"""Schema changes for API v2.

* connections: a connection may end on another connection of the same view
  (API-9). New columns source_connection_id and target_connection_id; the
  endpoint CHECK is rewritten for them.
* organizations: a leaf may reference a view (API-11, ref_view_id); a folder
  keeps its documentation (BL-19); at most one reference per row; a leaf is
  now deleted with the element or relationship it references (ON DELETE
  CASCADE instead of SET NULL). Leaves already orphaned by the old SET NULL
  are deleted. The indexes on ref_element_id and ref_relationship_id, which
  the ORM has always declared and 0001 never created, are added.
* models: revision counter (HLP-0).

View folders of models imported before this migration were dropped at
import and cannot be recovered here; those models must be imported again.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-10
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_CONNECTION_CHECK = (
    "type = 'Line' OR ("
    "source_node_id IS NOT NULL AND "
    "target_node_id IS NOT NULL AND "
    "relationship_ref_id IS NOT NULL)"
)

# CASE sums rather than adding boolean expressions: portable beyond SQLite
# and MariaDB.
_NEW_CONNECTION_CHECK = (
    "(CASE WHEN source_node_id IS NOT NULL THEN 1 ELSE 0 END"
    " + CASE WHEN source_connection_id IS NOT NULL THEN 1 ELSE 0 END) <= 1"
    " AND (CASE WHEN target_node_id IS NOT NULL THEN 1 ELSE 0 END"
    " + CASE WHEN target_connection_id IS NOT NULL THEN 1 ELSE 0 END) <= 1"
    " AND (type = 'Line' OR ("
    "relationship_ref_id IS NOT NULL"
    " AND (source_node_id IS NOT NULL OR source_connection_id IS NOT NULL)"
    " AND (target_node_id IS NOT NULL OR target_connection_id IS NOT NULL)))"
)

_ORGANIZATION_CHECK = (
    "(CASE WHEN ref_element_id IS NOT NULL THEN 1 ELSE 0 END"
    " + CASE WHEN ref_relationship_id IS NOT NULL THEN 1 ELSE 0 END"
    " + CASE WHEN ref_view_id IS NOT NULL THEN 1 ELSE 0 END) <= 1"
)


def _delete_orphan_leaves() -> int:
    """
    Delete organization rows with no label, no reference and no children:
    what ON DELETE SET NULL left behind when a referenced element or
    relationship was deleted. Done in Python because MariaDB cannot delete
    from a table that the same statement reads in a subquery.
    """
    bind = op.get_bind()
    parents = {
        row[0]
        for row in bind.execute(
            sa.text("SELECT DISTINCT parent_id FROM organizations WHERE parent_id IS NOT NULL")
        )
    }
    candidates = bind.execute(
        sa.text(
            "SELECT id FROM organizations "
            "WHERE label IS NULL AND ref_element_id IS NULL AND ref_relationship_id IS NULL"
        )
    )
    orphans = [row[0] for row in candidates if row[0] not in parents]
    for orphan_id in orphans:
        bind.execute(sa.text("DELETE FROM organizations WHERE id = :id"), {"id": orphan_id})
    return len(orphans)


def upgrade() -> None:
    # Columns are added with plain op.add_column and everything else follows
    # in one batch block per table. Two batch blocks on one table make
    # SQLite's table recreate declare the new columns twice (see 0003).

    # ------------------------------------------------------------------ models
    op.add_column(
        "models",
        sa.Column("revision", sa.Integer(), nullable=False, server_default="0"),
    )

    # ------------------------------------------------------------------ connections
    op.add_column("connections", sa.Column("source_connection_id", sa.Integer(), nullable=True))
    op.add_column("connections", sa.Column("target_connection_id", sa.Integer(), nullable=True))
    with op.batch_alter_table("connections") as batch_op:
        batch_op.drop_constraint("chk_connections_endpoints", type_="check")
        batch_op.create_foreign_key(
            "fk_connections_source_connection", "connections",
            ["source_connection_id"], ["id"], ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_connections_target_connection", "connections",
            ["target_connection_id"], ["id"], ondelete="CASCADE",
        )
        # Explicit create_check_constraint, not table_args: table_args is
        # ignored where no table recreate happens, i.e. on MariaDB (see 0002).
        batch_op.create_check_constraint("chk_connections_endpoints", _NEW_CONNECTION_CHECK)
    op.create_index("ix_connections_source_connection_id", "connections", ["source_connection_id"])
    op.create_index("ix_connections_target_connection_id", "connections", ["target_connection_id"])

    # ------------------------------------------------------------------ organizations
    _delete_orphan_leaves()
    op.add_column("organizations", sa.Column("ref_view_id", sa.Integer(), nullable=True))
    op.add_column("organizations", sa.Column("documentation", sa.Text(), nullable=True))
    with op.batch_alter_table("organizations") as batch_op:
        batch_op.drop_constraint("fk_org_element", type_="foreignkey")
        batch_op.drop_constraint("fk_org_relationship", type_="foreignkey")
        batch_op.create_foreign_key(
            "fk_org_element", "elements", ["ref_element_id"], ["id"], ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_org_relationship", "relationships", ["ref_relationship_id"], ["id"], ondelete="CASCADE",
        )
        batch_op.create_foreign_key(
            "fk_org_view", "views", ["ref_view_id"], ["id"], ondelete="CASCADE",
        )
        batch_op.create_check_constraint("chk_organizations_single_ref", _ORGANIZATION_CHECK)
    op.create_index("ix_organizations_ref_element_id", "organizations", ["ref_element_id"])
    op.create_index("ix_organizations_ref_relationship_id", "organizations", ["ref_relationship_id"])
    op.create_index("ix_organizations_ref_view_id", "organizations", ["ref_view_id"])


def downgrade() -> None:
    # Loses data that the older schema cannot hold: leaves that reference a
    # view, folder documentation, connections that end on a connection, and
    # the revision counters.
    bind = op.get_bind()

    # ------------------------------------------------------------------ organizations
    bind.execute(sa.text("DELETE FROM organizations WHERE ref_view_id IS NOT NULL"))
    with op.batch_alter_table("organizations") as batch_op:
        batch_op.drop_constraint("chk_organizations_single_ref", type_="check")
        # Foreign keys before the indexes and columns they depend on (MariaDB),
        # and indexes dropped explicitly before their columns (SQLite batch mode).
        batch_op.drop_constraint("fk_org_view", type_="foreignkey")
        batch_op.drop_constraint("fk_org_element", type_="foreignkey")
        batch_op.drop_constraint("fk_org_relationship", type_="foreignkey")
        batch_op.drop_index("ix_organizations_ref_view_id")
        batch_op.drop_index("ix_organizations_ref_element_id")
        batch_op.drop_index("ix_organizations_ref_relationship_id")
        batch_op.drop_column("ref_view_id")
        batch_op.drop_column("documentation")
        batch_op.create_foreign_key(
            "fk_org_element", "elements", ["ref_element_id"], ["id"], ondelete="SET NULL",
        )
        batch_op.create_foreign_key(
            "fk_org_relationship", "relationships", ["ref_relationship_id"], ["id"], ondelete="SET NULL",
        )

    # ------------------------------------------------------------------ connections
    # Every connection attached to another one has a connection end itself, so
    # one statement removes whole chains. Bendpoints are deleted explicitly:
    # Alembic's SQLite connection does not enforce foreign keys, so the
    # ON DELETE CASCADE would not fire there.
    attached = "source_connection_id IS NOT NULL OR target_connection_id IS NOT NULL"
    bind.execute(
        sa.text(
            f"DELETE FROM bendpoints WHERE connection_id IN (SELECT id FROM connections WHERE {attached})"
        )
    )
    bind.execute(sa.text(f"DELETE FROM connections WHERE {attached}"))
    with op.batch_alter_table("connections") as batch_op:
        batch_op.drop_constraint("chk_connections_endpoints", type_="check")
        batch_op.drop_constraint("fk_connections_source_connection", type_="foreignkey")
        batch_op.drop_constraint("fk_connections_target_connection", type_="foreignkey")
        batch_op.drop_index("ix_connections_source_connection_id")
        batch_op.drop_index("ix_connections_target_connection_id")
        batch_op.drop_column("source_connection_id")
        batch_op.drop_column("target_connection_id")
        batch_op.create_check_constraint("chk_connections_endpoints", _OLD_CONNECTION_CHECK)

    # ------------------------------------------------------------------ models
    with op.batch_alter_table("models") as batch_op:
        batch_op.drop_column("revision")
