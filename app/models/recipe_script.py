from __future__ import annotations

import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RecipeScript(Base):
    """
    A recipe script as it was last run (3.25.0): its text, kept with the model so that it can be opened, changed
    and run again from anywhere. The recipes it made are the views whose `script` is its name. Written by every run
    (POST …/recipe-scripts/run), or kept without running (POST …/recipe-scripts), also as a live template
    (3.26.0); deleting it leaves the recipes. Maps to the `recipe_scripts` table.
    """

    __tablename__ = "recipe_scripts"
    __table_args__ = (UniqueConstraint("model_id", "name", name="uq_recipe_scripts_model_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"), nullable=False, index=True)
    # The name of `script "…"`, which views.script holds
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # 3.26.0: a live template, which makes no views; its diagrams are worked out whenever asked for
    live: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    created_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime, nullable=True)
