"""Folded copies of the searched texts (BL-54; 3.13.1).

name_folded and documentation_folded on elements, relationships and views,
value_folded on properties: str.casefold() of the text, kept by the API on
every write (app/models/folding.py). The search compares these, inside the
database, instead of calling Python from SQL for every row. Filled here for
the rows there are.

Revision ID: 0010
Revises: 0009
Create Date: 2026-10-26
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: Union[str, None] = "0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TEXTS = {
    "elements": {"name_folded": "name", "documentation_folded": "documentation"},
    "relationships": {"name_folded": "name", "documentation_folded": "documentation"},
    "views": {"name_folded": "name", "documentation_folded": "documentation"},
    "properties": {"value_folded": "value"},
}


def _fold(text):
    return text.casefold() if isinstance(text, str) else None


def upgrade() -> None:
    bind = op.get_bind()
    for table, columns in _TEXTS.items():
        for folded in columns:
            op.add_column(table, sa.Column(folded, sa.Text(), nullable=True))
        sources = list(columns.values())
        rows = bind.execute(sa.text(f"SELECT id, {', '.join(sources)} FROM {table}")).fetchall()
        sets = ", ".join(f"{folded} = :{folded}" for folded in columns)
        update = sa.text(f"UPDATE {table} SET {sets} WHERE id = :id")
        batch = []
        for row in rows:
            values = dict(zip(sources, row[1:]))
            batch.append({"id": row[0], **{folded: _fold(values[source]) for folded, source in columns.items()}})
            if len(batch) == 1000:
                bind.execute(update, batch)
                batch = []
        if batch:
            bind.execute(update, batch)


def downgrade() -> None:
    for table, columns in _TEXTS.items():
        with op.batch_alter_table(table) as batch:
            for folded in columns:
                batch.drop_column(folded)
