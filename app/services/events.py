"""
MU-14 (3.17.0): change events, the API's part of stage 3 of the multi-user epic
(EPIC_STAGE3_DECISIONS.md, U1 to U7).

The record of changes (change_log, 3.11.0) is what happened; this module reads it
and tells listeners. One hub per process: while anyone listens, it reads the
entries newer than the last one it saw, about once a second (EVENTS_POLL_SECONDS),
groups them by transaction and hands each group to every listener (U2 b). So every
writer is seen (another worker process, the scheduler, a script on the database),
and only what was committed. With nobody listening it reads nothing.

An event is one transaction (U4 b): the first change, how many there were, the
first CHANGES_LISTED of them; user, client and request id only for keys that may
read the record of changes (role editor). Its id is the id of the transaction's
last entry, so a client that reconnects with Last-Event-ID gets what it missed
(U6 b), or one `reset` event when that cannot be told.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from sqlalchemy import func, or_, select
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.database import SessionLocal
from app.models.change_entry import ChangeEntry

logger = logging.getLogger(__name__)

# Changes listed in an event of many; `count` says how many there were.
CHANGES_LISTED = 20
# Entries a resuming client is given at most; with more it gets a `reset`.
REPLAY_MAX = 500
# Entries read per pass of the hub.
BATCH = 2000
# MariaDB gives an entry its id when it is inserted, not when it is committed: a transaction that commits
# a moment after a later one has ids below what the hub has seen. The ids missing between those it read
# are looked for again on each pass, for this many seconds (a rolled-back insert leaves an id that never
# comes); at most MISSING_MAX of them. Reading only these, and not a window of ids back, keeps a pass
# short under load: every row read waits for its turn at the interpreter (BL-54).
MISSING_SECONDS = 30.0
MISSING_MAX = 1000


class TooManyStreams(Exception):
    """EVENT_STREAMS_PER_KEY or EVENT_STREAMS_MAX reached (503)."""


# What an event is made of: the entries without their before and after, which can be large (an element
# created holds all its fields) and which the events do not give.
_COLUMNS = [ChangeEntry.id, ChangeEntry.time, ChangeEntry.model_id, ChangeEntry.model_name, ChangeEntry.revision,
            ChangeEntry.user_name, ChangeEntry.client, ChangeEntry.request_id, ChangeEntry.op, ChangeEntry.kind,
            ChangeEntry.item_id, ChangeEntry.xmi_identifier, ChangeEntry.name]


@dataclass
class Group:
    """The entries of one transaction."""

    entries: list[Any]  # rows of _COLUMNS (or ChangeEntry objects)
    _text: dict[bool, str] = field(default_factory=dict, repr=False)

    def sse(self, *, full: bool) -> str:
        """The event's text, made once per kind of listener and not once per listener."""
        if full not in self._text:
            self._text[full] = _sse("change", self.event(full=full), self.id)
        return self._text[full]

    @property
    def id(self) -> int:
        return self.entries[-1].id

    @property
    def model_id(self) -> int | None:
        return self.entries[0].model_id

    @property
    def model_level(self) -> bool:
        """A model created, renamed, imported, replaced, unlinked or deleted: told to every listener."""
        return any(e.kind == "model" for e in self.entries)

    def event(self, *, full: bool) -> dict[str, Any]:
        first = next((e for e in self.entries if e.kind == "model"), self.entries[0])
        last = self.entries[-1]
        out: dict[str, Any] = {
            "modelId": first.model_id, "modelName": last.model_name, "revision": last.revision,
            "time": first.time.isoformat() + "Z", "op": first.op, "kind": first.kind, "itemId": first.item_id,
            "xmiIdentifier": first.xmi_identifier, "name": first.name, "count": len(self.entries),
        }
        if len(self.entries) > 1:
            out["changes"] = [{"op": e.op, "kind": e.kind, "itemId": e.item_id, "xmiIdentifier": e.xmi_identifier,
                               "name": e.name} for e in self.entries[:CHANGES_LISTED]]
        if full:  # what /history gives (role editor)
            out.update({"user": first.user_name, "client": first.client, "requestId": first.request_id})
        return out


def group(entries: list[ChangeEntry]) -> list[Group]:
    """Entries in id order, grouped by transaction: the same model, revision and request (one insert)."""
    groups: list[Group] = []
    for e in entries:
        if groups:
            prev = groups[-1].entries[-1]
            if (prev.model_id, prev.revision, prev.request_id) == (e.model_id, e.revision, e.request_id):
                groups[-1].entries.append(e)
                continue
        groups.append(Group([e]))
    return groups


@dataclass(eq=False)
class Listener:
    who: tuple[str, str | None]
    models: frozenset[int]
    full: bool
    queue: asyncio.Queue = field(default_factory=asyncio.Queue)

    def wants(self, g: Group) -> bool:
        return not self.models or g.model_level or g.model_id in self.models


class Hub:
    """The listeners of this process and the reader of change_log that serves them."""

    def __init__(self) -> None:
        self.listeners: set[Listener] = set()
        self.last_id: int | None = None
        self._missing: dict[int, float] = {}  # ids not seen between those read -> when that was noticed
        self._task: asyncio.Task | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self.closing = False

    # ------------------------------------------------------------ listeners

    def admit(self, who: tuple[str, str | None]) -> None:
        """Raises TooManyStreams when another stream of `who` would be too many."""
        if len(self.listeners) >= settings.event_streams_max:
            raise TooManyStreams(f"The API serves {settings.event_streams_max} event streams already "
                                 "(EVENT_STREAMS_MAX).")
        if sum(1 for x in self.listeners if x.who == who) >= settings.event_streams_per_key:
            raise TooManyStreams(f"This key has {settings.event_streams_per_key} event streams open already "
                                 "(EVENT_STREAMS_PER_KEY).")

    def add(self, listener: Listener) -> None:
        """Added when its stream starts (and removed when it ends), so that a stream never started holds none."""
        self.listeners.add(listener)
        self.closing = False
        self._loop = asyncio.get_running_loop()
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="change events")

    def remove(self, listener: Listener) -> None:
        self.listeners.discard(listener)

    def close(self) -> None:
        """The server shuts down: every stream ends (callable from a signal handler)."""
        self.closing = True
        if self._loop is not None and not self._loop.is_closed():
            for listener in list(self.listeners):
                self._loop.call_soon_threadsafe(listener.queue.put_nowait, None)

    # ------------------------------------------------------------ the reader

    async def start_id(self) -> int:
        """The id the hub reads from; read now when it has not started (what is there then is not news)."""
        if self.last_id is None:
            last = await run_in_threadpool(_max_id)
            if self.last_id is None:
                self.last_id, self._missing = last, {}
        return self.last_id

    async def _run(self) -> None:
        await self.start_id()
        while self.listeners and not self.closing:
            try:
                await self.read_once()
            except Exception:  # the database away for a moment: try again on the next pass
                logger.exception("Reading the record of changes for the change events failed.")
            await asyncio.sleep(settings.events_poll_seconds)
        # Nobody listens: what happens until the next listener comes is not news to it
        self.last_id, self._missing = None, {}

    async def read_once(self) -> None:
        start = await self.start_id()
        now = time.monotonic()
        self._missing = {i: t for i, t in self._missing.items() if now - t < MISSING_SECONDS}
        new, last = await run_in_threadpool(_entries_after, start, sorted(self._missing), BATCH)
        if last < start:  # the log was emptied (SQLite gives its ids again): read it from the start
            self.last_id, self._missing = 0, {}
            return
        if not new:
            return
        expected = start + 1
        for e in new:
            if e.id <= start:
                self._missing.pop(e.id, None)  # came late: told now
                continue
            for gap in range(expected, min(e.id, expected + MISSING_MAX)):
                self._missing.setdefault(gap, now)
            expected = e.id + 1
        if len(self._missing) > MISSING_MAX:
            self._missing = dict(sorted(self._missing.items())[-MISSING_MAX:])
        self.last_id = max(start, new[-1].id)
        for g in group(new):
            for listener in list(self.listeners):
                if listener.wants(g):
                    listener.queue.put_nowait(g)


def _max_id() -> int:
    with SessionLocal() as db:
        return db.execute(select(func.max(ChangeEntry.id))).scalar() or 0


def _entries_after(after: int, missing: list[int], limit: int) -> tuple[list[Any], int]:
    """The entries after `after` and those of the `missing` ids that have come, in id order; the last id there is."""
    where = ChangeEntry.id > after
    if missing:
        where = or_(where, ChangeEntry.id.in_(missing))
    with SessionLocal() as db:
        rows = db.execute(select(*_COLUMNS).where(where).order_by(ChangeEntry.id).limit(limit)).all()
        if rows and rows[-1].id > after:
            return list(rows), rows[-1].id
        return list(rows), db.execute(select(func.max(ChangeEntry.id))).scalar() or 0


def _replay(after: int) -> list[Any] | None:
    """The entries after `after` for a resuming client, or None when that cannot be told (U6): a gap."""
    with SessionLocal() as db:
        low, high = db.execute(select(func.min(ChangeEntry.id), func.max(ChangeEntry.id))).one()
        if high is None:
            return None if after > 0 else []
        if after > high or (low > after + 1 and after > 0) or (after == 0 and low > 1):
            return None  # the log was emptied, trimmed (CHANGE_LOG_DAYS) or is another database
        rows = db.execute(select(*_COLUMNS).where(ChangeEntry.id > after).order_by(ChangeEntry.id)
                          .limit(REPLAY_MAX + 1)).all()
        return None if len(rows) > REPLAY_MAX else list(rows)


hub = Hub()


# ---------------------------------------------------------------- the stream

def _sse(event: str, data: dict[str, Any], event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}\n\n"


async def stream(listener: Listener, after: int | None) -> AsyncIterator[str]:
    """The text of the stream: `ready`, what came since `after`, then each change, with keep-alive comments."""
    hub.add(listener)
    try:
        start = await hub.start_id()
        yield "retry: 3000\n\n"
        told: set[int] = set()
        if after is not None:
            missed = await run_in_threadpool(_replay, after)
            if missed is None:
                yield _sse("reset", {"reason": "The changes since the last event cannot be told: load again."},
                           start)
            else:
                for g in group(missed):
                    told.update(e.id for e in g.entries)
                    if listener.wants(g):
                        yield g.sse(full=listener.full)
        ready = max(start, *told) if told else start
        yield _sse("ready", {"lastId": ready}, ready)
        while True:
            try:
                g = await asyncio.wait_for(listener.queue.get(), timeout=settings.events_keepalive_seconds)
            except asyncio.TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if g is None or hub.closing:
                return
            if g.entries[-1].id in told:
                continue
            yield g.sse(full=listener.full)
    finally:
        hub.remove(listener)
