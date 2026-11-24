"""Initial schema — all six ArchiMate XMI tables.

Revision ID: 0001
Revises:
Create Date: 2026-05-29
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # models
    # ------------------------------------------------------------------
    op.create_table(
        "models",
        sa.Column("id",             sa.Integer(),     autoincrement=True, nullable=False),
        sa.Column("xmi_identifier", sa.String(255),   nullable=False),
        sa.Column("version",        sa.String(50),    nullable=True),
        sa.Column("name",           sa.String(500),   nullable=False),
        sa.Column("documentation",  sa.Text(),        nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("xmi_identifier", name="uq_models_xmi_identifier"),
    )

    # ------------------------------------------------------------------
    # elements
    # ------------------------------------------------------------------
    op.create_table(
        "elements",
        sa.Column("id",             sa.Integer(),    autoincrement=True, nullable=False),
        sa.Column("model_id",       sa.Integer(),    nullable=False),
        sa.Column("xmi_identifier", sa.String(255),  nullable=False),
        sa.Column("type",           sa.String(100),  nullable=False),
        sa.Column("name",           sa.String(500),  nullable=False),
        sa.Column("documentation",  sa.Text(),       nullable=True),
        sa.ForeignKeyConstraint(
            ["model_id"], ["models.id"],
            name="fk_elements_model", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("model_id", "xmi_identifier", name="uq_elements_model_xmi"),
    )
    op.create_index("ix_elements_model_id", "elements", ["model_id"])
    op.create_index("ix_elements_type",     "elements", ["type"])

    # ------------------------------------------------------------------
    # relationships
    # ------------------------------------------------------------------
    op.create_table(
        "relationships",
        sa.Column("id",                 sa.Integer(),    autoincrement=True, nullable=False),
        sa.Column("model_id",           sa.Integer(),    nullable=False),
        sa.Column("xmi_identifier",     sa.String(255),  nullable=False),
        sa.Column("type",               sa.String(100),  nullable=False),
        sa.Column("source_id",          sa.Integer(),    nullable=False),
        sa.Column("target_id",          sa.Integer(),    nullable=False),
        sa.Column("name",               sa.String(500),  nullable=True),
        sa.Column("documentation",      sa.Text(),       nullable=True),
        sa.Column("access_type",        sa.String(20),   nullable=True),
        sa.Column("influence_modifier", sa.String(255),  nullable=True),
        sa.Column("is_directed",        sa.Boolean(),    nullable=True),
        sa.ForeignKeyConstraint(
            ["model_id"],  ["models.id"],
            name="fk_relationships_model",  ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["elements.id"],
            name="fk_relationships_source", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["target_id"], ["elements.id"],
            name="fk_relationships_target", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("model_id", "xmi_identifier", name="uq_relationships_model_xmi"),
    )
    op.create_index("ix_relationships_model_id",  "relationships", ["model_id"])
    op.create_index("ix_relationships_source_id", "relationships", ["source_id"])
    op.create_index("ix_relationships_target_id", "relationships", ["target_id"])

    # ------------------------------------------------------------------
    # property_definitions
    # ------------------------------------------------------------------
    op.create_table(
        "property_definitions",
        sa.Column("id",             sa.Integer(),   autoincrement=True, nullable=False),
        sa.Column("model_id",       sa.Integer(),   nullable=False),
        sa.Column("xmi_identifier", sa.String(255), nullable=False),
        sa.Column("name",           sa.String(255), nullable=False),
        sa.Column("data_type",      sa.String(20),  nullable=False),
        sa.ForeignKeyConstraint(
            ["model_id"], ["models.id"],
            name="fk_propdef_model", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("model_id", "xmi_identifier", name="uq_propdef_model_xmi"),
    )
    op.create_index("ix_propdef_model_id", "property_definitions", ["model_id"])

    # ------------------------------------------------------------------
    # properties  (property values)
    # ------------------------------------------------------------------
    op.create_table(
        "properties",
        sa.Column("id",                     sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("property_definition_id", sa.Integer(), nullable=False),
        sa.Column("value",                  sa.Text(),    nullable=False),
        sa.Column("model_id",               sa.Integer(), nullable=True),
        sa.Column("element_id",             sa.Integer(), nullable=True),
        sa.Column("relationship_id",        sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "(model_id IS NOT NULL) + (element_id IS NOT NULL) + (relationship_id IS NOT NULL) = 1",
            name="chk_properties_single_owner",
        ),
        sa.ForeignKeyConstraint(
            ["property_definition_id"], ["property_definitions.id"],
            name="fk_properties_propdef", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"],        ["models.id"],
            name="fk_properties_model",        ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["element_id"],      ["elements.id"],
            name="fk_properties_element",      ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["relationship_id"], ["relationships.id"],
            name="fk_properties_relationship", ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_properties_propdef_id",     "properties", ["property_definition_id"])
    op.create_index("ix_properties_model_id",       "properties", ["model_id"])
    op.create_index("ix_properties_element_id",     "properties", ["element_id"])
    op.create_index("ix_properties_relationship_id","properties", ["relationship_id"])

    # ------------------------------------------------------------------
    # organizations
    # ------------------------------------------------------------------
    op.create_table(
        "organizations",
        sa.Column("id",                  sa.Integer(),   autoincrement=True, nullable=False),
        sa.Column("model_id",            sa.Integer(),   nullable=False),
        sa.Column("parent_id",           sa.Integer(),   nullable=True),
        sa.Column("xmi_identifier",      sa.String(255), nullable=True),
        sa.Column("label",               sa.String(500), nullable=True),
        sa.Column("sort_order",          sa.Integer(),   nullable=False, server_default="0"),
        sa.Column("ref_element_id",      sa.Integer(),   nullable=True),
        sa.Column("ref_relationship_id", sa.Integer(),   nullable=True),
        sa.ForeignKeyConstraint(
            ["model_id"],            ["models.id"],
            name="fk_org_model",         ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"],           ["organizations.id"],
            name="fk_org_parent",        ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["ref_element_id"],      ["elements.id"],
            name="fk_org_element",       ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["ref_relationship_id"], ["relationships.id"],
            name="fk_org_relationship",  ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_organizations_model_id",  "organizations", ["model_id"])
    op.create_index("ix_organizations_parent_id", "organizations", ["parent_id"])


def downgrade() -> None:
    # Drop in reverse dependency order.
    op.drop_table("organizations")
    op.drop_table("properties")
    op.drop_table("property_definitions")
    op.drop_table("relationships")
    op.drop_table("elements")
    op.drop_table("models")
