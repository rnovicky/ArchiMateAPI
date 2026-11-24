from __future__ import annotations

import secrets
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, object_session, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.element import Element
    from app.models.relationship import Relationship
    from app.models.property_definition import PropertyDefinition
    from app.models.property_value import PropertyValue
    from app.models.organization import Organization
    from app.models.model_metadata import ModelMetadata
    from app.models.view import View


class ArchimateModel(Base):
    """
    Root record for an imported ArchiMate model.
    Maps to the `models` table.
    """

    __tablename__ = "models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Not unique: a model copied by copying its file keeps the identifier, and
    # both copies may be imported (BL-45). The id tells them apart.
    xmi_identifier: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    version: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    documentation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Grows by one with every change to the model or its content. Clients
    # cache derived results per revision (see bump_revision in routers/_utils).
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Random, set when the row is inserted. Goes into every ETag (see etag_for)
    # so that a model created under the id of a deleted one, which SQLite
    # hands out again, never answers with the deleted model's ETags (BL-43).
    # Nullable so that the migration adds it without rebuilding the table.
    etag_salt: Mapped[Optional[str]] = mapped_column(
        String(16), nullable=True, default=lambda: secrets.token_hex(8)
    )

    # ------------------------------------------------------------------ the master (BL-58, 3.16.0)
    # Not columns: worked out from the link and the record of changes when the model is answered.

    @property
    def master(self) -> Optional[str]:
        """'file' for a model linked to a file (it is updated from it, read-only), else 'api' (mastered here)."""
        from app.models.model_link import ModelLink

        if "dry_run_master" in self.__dict__:  # the model a dry run would leave (not in a session)
            return self.__dict__["dry_run_master"]
        session = object_session(self)
        if session is None or self.id is None:
            return None
        return "file" if session.get(ModelLink, self.id) is not None else "api"

    @property
    def edited_since_import(self) -> Optional[int]:
        """An API-mastered model: the changes made through the API since its last import (BL-57); else None."""
        from app.services.change_log import edits_since_import

        if self.master != "api":
            return None
        if "dry_run_master" in self.__dict__:
            return 0  # just imported
        return edits_since_import(object_session(self), self.id, last=0)["count"]

    # ------------------------------------------------------------------ owned collections
    elements: Mapped[List["Element"]] = relationship(
        "Element",
        back_populates="model",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    db_relationships: Mapped[List["Relationship"]] = relationship(
        "Relationship",
        back_populates="model",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    property_definitions: Mapped[List["PropertyDefinition"]] = relationship(
        "PropertyDefinition",
        back_populates="model",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    # All property values where model_id = this model's id.
    # The CHECK constraint on the properties table guarantees these are
    # model-level only (element_id IS NULL, relationship_id IS NULL).
    property_values: Mapped[List["PropertyValue"]] = relationship(
        "PropertyValue",
        back_populates="model",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="PropertyValue.model_id",
    )
    organizations: Mapped[List["Organization"]] = relationship(
        "Organization",
        back_populates="model",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    # Named `metadata_blocks` (not `metadata`) to avoid shadowing
    # DeclarativeBase's reserved `metadata` class attribute.
    metadata_blocks: Mapped[List["ModelMetadata"]] = relationship(
        "ModelMetadata",
        back_populates="model",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ModelMetadata.sort_order",
    )
    views: Mapped[List["View"]] = relationship(
        "View",
        back_populates="model",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="View.sort_order",
    )
