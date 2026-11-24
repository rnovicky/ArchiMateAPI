"""
Who the request being served is for (3.11.0): the user, the key's label, the
client and the request's id. Set by the request middleware and by
authentication (app/main.py, app/auth.py); read by the record of changes
(app/services/change_log.py) and the log lines. Outside a request (the
command line, the updates of linked models) nothing is set.
"""

from __future__ import annotations

import logging
import re
from contextvars import ContextVar
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Caller:
    request_id: str | None = None
    client: str | None = None
    user: str | None = None
    key_label: str | None = None
    # MU-7 (3.12.0): the request's If-Match header, the version of the item the client read
    if_match: str | None = None
    # A GET (or HEAD, OPTIONS): its transaction only reads (app/database.py). Outside a request: False.
    reads_only: bool = False
    # 3.13.2: the model of the request's path (/api/v2/models/{id}/…), whose row a writing request locks
    # first on MariaDB (app/database.py). None for other paths.
    model_id: int | None = None


_current: ContextVar[Caller] = ContextVar("archimate_caller", default=Caller())


def current() -> Caller:
    return _current.get()


_MODEL_PATH = re.compile(r"^/api/v\d+/models/(\d+)(?:/|$)")


def begin(request_id: str | None, client: str | None, if_match: str | None = None, method: str = "GET",
          path: str = "") -> None:
    """At the start of a request, before anything else."""
    model = _MODEL_PATH.match(path)
    _current.set(Caller(request_id=request_id, client=client, if_match=if_match,
                        reads_only=method in ("GET", "HEAD", "OPTIONS"),
                        model_id=int(model.group(1)) if model else None))


def identify(user: str, key_label: str | None) -> None:
    """Once the key is known."""
    _current.set(replace(_current.get(), user=user, key_label=key_label))


class CallerFilter(logging.Filter):
    """Adds `caller` (" [user rid]") to every log record, so that a log line names the user (MU-24)."""

    def filter(self, record: logging.LogRecord) -> bool:
        c = _current.get()
        parts = [p for p in (c.user, c.request_id) if p]
        record.caller = f" [{' '.join(parts)}]" if parts else ""
        return True
