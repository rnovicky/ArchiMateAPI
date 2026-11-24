"""Model metadata, views, nodes, connections, bendpoints; properties gets
view_id + lang; elements.name becomes nullable.

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-05
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # elements.name becomes nullable: Grouping, Location, AndJunction,
    # OrJunction don't require <name> per the XSD (see
    # xmi-basic-description.md §2). batch_alter_table is required for
    # SQLite, which cannot ALTER COLUMN directly.
    # ------------------------------------------------------------------
    with op.batch_alter_table("elements") as batch_op:
        batch_op.alter_column(
            "name",
            existing_type=sa.String(500),
            nullable=True,
        )

    # ------------------------------------------------------------------
    # model_metadata
    # ------------------------------------------------------------------
    op.create_table(
        "model_metadata",
        sa.Column("id",             sa.Integer(),   autoincrement=True, nullable=False),
        sa.Column("model_id",       sa.Integer(),   nullable=False),
        sa.Column("schema_name",    sa.String(255), nullable=True),
        sa.Column("schema_version", sa.String(50),  nullable=True),
        sa.Column("content",        sa.Text(),      nullable=False),
        sa.Column("sort_order",     sa.Integer(),   nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(
            ["model_id"], ["models.id"],
            name="fk_metadata_model", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_model_metadata_model_id", "model_metadata", ["model_id"])

    # ------------------------------------------------------------------
    # views
    # ------------------------------------------------------------------
    op.create_table(
        "views",
        sa.Column("id",             sa.Integer(),   autoincrement=True, nullable=False),
        sa.Column("model_id",       sa.Integer(),   nullable=False),
        sa.Column("xmi_identifier", sa.String(255), nullable=False),
        sa.Column("type",           sa.String(50),  nullable=False, server_default="Diagram"),
        sa.Column("name",           sa.String(500), nullable=False),
        sa.Column("documentation",  sa.Text(),      nullable=True),
        sa.Column("viewpoint",      sa.String(255), nullable=True),
        sa.Column("viewpoint_ref",  sa.String(255), nullable=True),
        sa.Column("sort_order",     sa.Integer(),   nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(
            ["model_id"], ["models.id"],
            name="fk_views_model", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("model_id", "xmi_identifier", name="uq_views_model_xmi"),
    )
    op.create_index("ix_views_model_id", "views", ["model_id"])

    # ------------------------------------------------------------------
    # nodes
    # ------------------------------------------------------------------
    op.create_table(
        "nodes",
        sa.Column("id",                          sa.Integer(),      autoincrement=True, nullable=False),
        sa.Column("model_id",                     sa.Integer(),      nullable=False),
        sa.Column("view_id",                      sa.Integer(),      nullable=False),
        sa.Column("parent_node_id",               sa.Integer(),      nullable=True),
        sa.Column("xmi_identifier",                sa.String(255),   nullable=False),
        sa.Column("type",                          sa.String(20),    nullable=False),
        sa.Column("x",                             sa.Integer(),     nullable=False),
        sa.Column("y",                             sa.Integer(),     nullable=False),
        sa.Column("w",                             sa.Integer(),     nullable=False),
        sa.Column("h",                             sa.Integer(),     nullable=False),
        sa.Column("element_ref_id",                sa.Integer(),     nullable=True),
        sa.Column("concept_ref_element_id",        sa.Integer(),     nullable=True),
        sa.Column("concept_ref_relationship_id",   sa.Integer(),     nullable=True),
        sa.Column("xpath_part",                    sa.String(1000),  nullable=True),
        sa.Column("label",                         sa.String(500),   nullable=True),
        sa.Column("documentation",                 sa.Text(),        nullable=True),
        sa.Column("view_ref_id",                   sa.Integer(),     nullable=True),
        sa.Column("sort_order",                    sa.Integer(),     nullable=False, server_default="0"),
        sa.Column("line_color_r", sa.Integer(), nullable=True),
        sa.Column("line_color_g", sa.Integer(), nullable=True),
        sa.Column("line_color_b", sa.Integer(), nullable=True),
        sa.Column("line_color_a", sa.Integer(), nullable=True),
        sa.Column("fill_color_r", sa.Integer(), nullable=True),
        sa.Column("fill_color_g", sa.Integer(), nullable=True),
        sa.Column("fill_color_b", sa.Integer(), nullable=True),
        sa.Column("fill_color_a", sa.Integer(), nullable=True),
        sa.Column("font_name",    sa.String(255), nullable=True),
        sa.Column("font_size",    sa.Numeric(4, 1), nullable=True),
        sa.Column("font_style",   sa.String(50),  nullable=True),
        sa.Column("font_color_r", sa.Integer(), nullable=True),
        sa.Column("font_color_g", sa.Integer(), nullable=True),
        sa.Column("font_color_b", sa.Integer(), nullable=True),
        sa.Column("font_color_a", sa.Integer(), nullable=True),
        sa.Column("line_width",   sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "type <> 'Element' OR element_ref_id IS NOT NULL",
            name="chk_nodes_element_ref",
        ),
        sa.CheckConstraint(
            "concept_ref_element_id IS NULL OR concept_ref_relationship_id IS NULL",
            name="chk_nodes_concept_ref",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["models.id"],
            name="fk_nodes_model", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["view_id"], ["views.id"],
            name="fk_nodes_view", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parent_node_id"], ["nodes.id"],
            name="fk_nodes_parent", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["element_ref_id"], ["elements.id"],
            name="fk_nodes_element_ref", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["concept_ref_element_id"], ["elements.id"],
            name="fk_nodes_concept_ref_element", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["concept_ref_relationship_id"], ["relationships.id"],
            name="fk_nodes_concept_ref_relationship", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["view_ref_id"], ["views.id"],
            name="fk_nodes_view_ref", ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("model_id", "xmi_identifier", name="uq_nodes_model_xmi"),
    )
    op.create_index("ix_nodes_model_id",                    "nodes", ["model_id"])
    op.create_index("ix_nodes_view_id",                     "nodes", ["view_id"])
    op.create_index("ix_nodes_parent_node_id",              "nodes", ["parent_node_id"])
    op.create_index("ix_nodes_element_ref_id",              "nodes", ["element_ref_id"])
    op.create_index("ix_nodes_concept_ref_element_id",      "nodes", ["concept_ref_element_id"])
    op.create_index("ix_nodes_concept_ref_relationship_id", "nodes", ["concept_ref_relationship_id"])
    op.create_index("ix_nodes_view_ref_id",                 "nodes", ["view_ref_id"])

    # ------------------------------------------------------------------
    # connections
    # ------------------------------------------------------------------
    op.create_table(
        "connections",
        sa.Column("id",                   sa.Integer(),     autoincrement=True, nullable=False),
        sa.Column("model_id",             sa.Integer(),     nullable=False),
        sa.Column("view_id",              sa.Integer(),     nullable=False),
        sa.Column("xmi_identifier",       sa.String(255),   nullable=False),
        sa.Column("type",                 sa.String(20),    nullable=False),
        sa.Column("source_node_id",       sa.Integer(),     nullable=True),
        sa.Column("target_node_id",       sa.Integer(),     nullable=True),
        sa.Column("relationship_ref_id",  sa.Integer(),     nullable=True),
        sa.Column("label",                sa.String(500),   nullable=True),
        sa.Column("documentation",        sa.Text(),        nullable=True),
        sa.Column("source_attachment_x",  sa.Integer(),     nullable=True),
        sa.Column("source_attachment_y",  sa.Integer(),     nullable=True),
        sa.Column("target_attachment_x",  sa.Integer(),     nullable=True),
        sa.Column("target_attachment_y",  sa.Integer(),     nullable=True),
        sa.Column("view_ref_id",          sa.Integer(),     nullable=True),
        sa.Column("sort_order",           sa.Integer(),     nullable=False, server_default="0"),
        sa.Column("line_color_r", sa.Integer(), nullable=True),
        sa.Column("line_color_g", sa.Integer(), nullable=True),
        sa.Column("line_color_b", sa.Integer(), nullable=True),
        sa.Column("line_color_a", sa.Integer(), nullable=True),
        sa.Column("fill_color_r", sa.Integer(), nullable=True),
        sa.Column("fill_color_g", sa.Integer(), nullable=True),
        sa.Column("fill_color_b", sa.Integer(), nullable=True),
        sa.Column("fill_color_a", sa.Integer(), nullable=True),
        sa.Column("font_name",    sa.String(255), nullable=True),
        sa.Column("font_size",    sa.Numeric(4, 1), nullable=True),
        sa.Column("font_style",   sa.String(50),  nullable=True),
        sa.Column("font_color_r", sa.Integer(), nullable=True),
        sa.Column("font_color_g", sa.Integer(), nullable=True),
        sa.Column("font_color_b", sa.Integer(), nullable=True),
        sa.Column("font_color_a", sa.Integer(), nullable=True),
        sa.Column("line_width",   sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "type = 'Line' OR ("
            "source_node_id IS NOT NULL AND "
            "target_node_id IS NOT NULL AND "
            "relationship_ref_id IS NOT NULL)",
            name="chk_connections_endpoints",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["models.id"],
            name="fk_connections_model", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["view_id"], ["views.id"],
            name="fk_connections_view", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_node_id"], ["nodes.id"],
            name="fk_connections_source", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["target_node_id"], ["nodes.id"],
            name="fk_connections_target", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["relationship_ref_id"], ["relationships.id"],
            name="fk_connections_relationship", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["view_ref_id"], ["views.id"],
            name="fk_connections_view_ref", ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("model_id", "xmi_identifier", name="uq_connections_model_xmi"),
    )
    op.create_index("ix_connections_model_id",            "connections", ["model_id"])
    op.create_index("ix_connections_view_id",              "connections", ["view_id"])
    op.create_index("ix_connections_source_node_id",       "connections", ["source_node_id"])
    op.create_index("ix_connections_target_node_id",       "connections", ["target_node_id"])
    op.create_index("ix_connections_relationship_ref_id",  "connections", ["relationship_ref_id"])
    op.create_index("ix_connections_view_ref_id",          "connections", ["view_ref_id"])

    # ------------------------------------------------------------------
    # bendpoints
    # ------------------------------------------------------------------
    op.create_table(
        "bendpoints",
        sa.Column("id",            sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("connection_id", sa.Integer(), nullable=False),
        sa.Column("x",             sa.Integer(), nullable=False),
        sa.Column("y",             sa.Integer(), nullable=False),
        sa.Column("sort_order",    sa.Integer(), nullable=False, server_default="0"),
        sa.ForeignKeyConstraint(
            ["connection_id"], ["connections.id"],
            name="fk_bendpoints_connection", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bendpoints_connection_id", "bendpoints", ["connection_id"])

    # ------------------------------------------------------------------
    # properties: add view_id + lang, extend the single-owner CHECK to 4 ways.
    # batch_alter_table required so SQLite can recreate the table with the
    # new CHECK constraint (SQLite has no ALTER TABLE ... DROP CONSTRAINT).
    #
    # NOTE: the replacement CHECK constraint is added via an explicit
    # create_check_constraint() call below, NOT via batch_alter_table's
    # `table_args=` parameter. table_args is only honored when the table is
    # actually recreated (SQLite's batch mode always recreates; MariaDB/MySQL
    # and PostgreSQL run plain ALTER TABLE statements instead and silently
    # ignore table_args) — using it here left MariaDB with NO CHECK
    # constraint at all after this migration, verified against a real
    # MariaDB 11.7 instance while working BL-5 (api/IMPROVEMENTS.md).
    # create_check_constraint() is an explicit operation that Alembic applies
    # on every dialect, recreate or not.
    # ------------------------------------------------------------------
    with op.batch_alter_table("properties") as batch_op:
        batch_op.add_column(sa.Column("lang", sa.String(35), nullable=True))
        batch_op.add_column(sa.Column("view_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_properties_view", "views", ["view_id"], ["id"], ondelete="CASCADE"
        )
        batch_op.drop_constraint("chk_properties_single_owner", type_="check")
        batch_op.create_check_constraint(
            "chk_properties_single_owner",
            "(model_id IS NOT NULL) + (element_id IS NOT NULL) + "
            "(relationship_id IS NOT NULL) + (view_id IS NOT NULL) = 1",
        )

    op.create_index("ix_properties_view_id", "properties", ["view_id"])


def downgrade() -> None:
    # NOTE: dropping ix_properties_view_id as a standalone op BEFORE the FK
    # is dropped fails on MariaDB/MySQL ("index needed in a foreign key
    # constraint") — verified against a real MariaDB 11.7 instance while
    # working BL-5 (api/IMPROVEMENTS.md). Dropping the fk_properties_view
    # constraint first works on every dialect; MariaDB additionally
    # auto-drops the index once its only column (view_id) is dropped, but
    # SQLite's batch-mode recreate does NOT — it still tries to re-create
    # ix_properties_view_id on the new table and fails with "no such column:
    # view_id" (found testing a full downgrade-to-base chain while working
    # on 0003's relationship source/target change). batch_op.drop_index()
    # is required on SQLite; harmless to include unconditionally since the
    # FK is already gone by this point on every dialect.
    with op.batch_alter_table("properties") as batch_op:
        batch_op.drop_constraint("chk_properties_single_owner", type_="check")
        batch_op.drop_constraint("fk_properties_view", type_="foreignkey")
        batch_op.drop_index("ix_properties_view_id")
        batch_op.drop_column("view_id")
        batch_op.drop_column("lang")
        batch_op.create_check_constraint(
            "chk_properties_single_owner",
            "(model_id IS NOT NULL) + (element_id IS NOT NULL) + (relationship_id IS NOT NULL) = 1",
        )

    op.drop_table("bendpoints")
    op.drop_table("connections")
    op.drop_table("nodes")
    op.drop_table("views")
    op.drop_table("model_metadata")

    with op.batch_alter_table("elements") as batch_op:
        batch_op.alter_column(
            "name",
            existing_type=sa.String(500),
            nullable=False,
        )
