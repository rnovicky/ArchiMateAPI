"""
Models that share an XMI identifier (BL-45).

A model copied by copying its file keeps the identifier, so the identifier
does not name one model: the id does. A plain import of a file whose model
is already there is refused unless the caller says it wants a separate copy
(`asNew`), and a replacing import or a link needs the model's id once
several models have the identifier. The answer lists them (`candidates`).
"""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.archimate_model import ArchimateModel


class IdentifierConflict(HTTPException):
    """
    409 whose body also lists the models with the identifier: `candidates`, by
    id. `sameName`: the model has the *name* of the file (or request), the
    likely one to replace.
    """

    def __init__(self, detail: str, models: list[ArchimateModel], name: str | None) -> None:
        super().__init__(status_code=status.HTTP_409_CONFLICT, detail=detail)
        self.candidates = [
            {"id": m.id, "name": m.name, "revision": m.revision, "sameName": m.name == name} for m in models
        ]


def models_with_identifier(db: Session, identifier: str, *, lock: bool = False) -> list[ArchimateModel]:
    """The models with this XMI identifier, by id; locked for update with *lock*."""
    query = db.query(ArchimateModel).filter(ArchimateModel.xmi_identifier == identifier).order_by(ArchimateModel.id)
    return (query.with_for_update() if lock else query).all()


def describe(models: list[ArchimateModel]) -> str:
    return ", ".join(f"model {m.id} '{m.name}' (revision {m.revision})" for m in models)
