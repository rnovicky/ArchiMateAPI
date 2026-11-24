"""
Release 3.17.0: change events (MU-14, EPIC_STAGE3_DECISIONS.md U1 to U7).

GET /api/v2/events is a stream that stays open, which FastAPI's TestClient does not serve as a stream: these
tests run the app in a real uvicorn on a free port, on the suite's database, and make the changes with the
TestClient.
"""

from __future__ import annotations

import json
import queue
import socket
import threading
import time
import uuid

import httpx
import pytest
import uvicorn

from app.config import settings
from app.main import app
from app.services import events

from .conftest import API_KEY, EDITOR_KEY, READER_KEY


@pytest.fixture(scope="module")
def server():
    """The app in uvicorn, reading the record of changes every 0.1 s."""
    poll = settings.events_poll_seconds
    settings.events_poll_seconds = 0.1
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="off"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(200):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    events.hub.close()
    srv.should_exit = True
    thread.join(10)
    settings.events_poll_seconds = poll


class Stream:
    """An open event stream, read in a thread: its events (and comments) one by one."""

    def __init__(self, url: str, key: str, **params):
        self.items: queue.Queue = queue.Queue()
        self.headers = {"X-API-Key": key, **params.pop("headers", {})}
        self.url, self.params = url, params
        self.status: int | None = None
        self.response_headers: httpx.Headers | None = None
        self._stop = threading.Event()
        self._opened = threading.Event()
        threading.Thread(target=self._read, daemon=True).start()
        assert self._opened.wait(10), "the stream did not answer"

    def _read(self):
        try:
            self._receive()
        except (httpx.HTTPError, OSError, ValueError, AttributeError):
            pass  # closed by close()
        finally:
            self._opened.set()

    def _receive(self):
        with httpx.Client(timeout=httpx.Timeout(5, read=None)) as http:
            self._http = http
            with http.stream("GET", self.url + "/api/v2/events", headers=self.headers, params=self.params) as r:
                self._response = r
                self.status, self.response_headers = r.status_code, r.headers
                if r.status_code != 200:
                    r.read()
                    self.body = r.json()
                    self._opened.set()
                    return
                self._opened.set()
                event: dict = {}
                for line in r.iter_lines():
                    if self._stop.is_set():
                        return
                    if line.startswith(":"):
                        self.items.put({"comment": line[1:].strip()})
                    elif line.startswith("id: "):
                        event["id"] = int(line[4:])
                    elif line.startswith("event: "):
                        event["event"] = line[7:]
                    elif line.startswith("data: "):
                        event["data"] = json.loads(line[6:])
                    elif line == "" and event:
                        self.items.put(event)
                        event = {}

    def next(self, kind: str = "change", timeout: float = 5) -> dict:
        """The next event of this kind (others before it are passed over)."""
        end = time.monotonic() + timeout
        while (left := end - time.monotonic()) > 0:
            try:
                item = self.items.get(timeout=left)
            except queue.Empty:
                break
            if item.get("event") == kind or (kind == "comment" and "comment" in item):
                return item
        raise AssertionError(f"no {kind} event within {timeout} s")

    def nothing(self, kind: str = "change", wait: float = 0.6) -> None:
        with pytest.raises(AssertionError):
            self.next(kind, wait)

    def close(self):
        """Closes the connection (from the test's thread, while the reader waits for a line)."""
        self._stop.set()
        response = getattr(self, "_response", None)
        if response is not None:
            try:
                response.close()
            except Exception:
                pass


@pytest.fixture()
def streams(server):
    opened: list[Stream] = []

    def open_(key: str = EDITOR_KEY, **params) -> Stream:
        stream = Stream(server, key, **params)
        opened.append(stream)
        return stream
    yield open_
    for stream in opened:
        stream.close()
    for _ in range(100):  # the API notices the closed connections
        if not events.hub.listeners:
            break
        time.sleep(0.05)
    assert not events.hub.listeners, "every stream let go"


def _model(client, name: str) -> int:
    made = client.post("/api/v2/models", json={"xmiIdentifier": f"id-{uuid.uuid4().hex}", "name": name})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def _changes(client, model_id: int, *operations, **headers) -> list[int]:
    done = client.post(f"/api/v2/models/{model_id}/changes", json={"operations": list(operations)}, headers=headers)
    assert done.status_code == 200, done.text
    return [r.get("id") for r in done.json()["results"]]


def _element(name: str) -> dict:
    return {"op": "createElement", "type": "BusinessActor", "name": name}


def test_a_change_is_an_event_with_who_made_it_for_editors_only(client, streams):
    model = _model(client, "Events")
    editor, reader = streams(EDITOR_KEY, model=model), streams(READER_KEY, model=model)
    ready = editor.next("ready")
    assert ready["id"] == ready["data"]["lastId"]
    reader.next("ready")
    assert editor.response_headers["content-type"].startswith("text/event-stream")
    assert editor.response_headers["cache-control"] == "no-store"

    [element] = _changes(client, model, _element("Customer"), **{"X-Client": "Test client 1.0"})
    seen = editor.next()
    data = seen["data"]
    assert (data["modelId"], data["op"], data["kind"], data["itemId"], data["name"], data["count"]) == (
        model, "create", "element", element, "Customer", 1)
    assert data["revision"] == client.get(f"/api/v2/models/{model}").json()["revision"]
    assert (data["user"], data["client"]) == ("default", "Test client 1.0") and data["requestId"]
    assert seen["id"] > ready["id"]
    told = reader.next()["data"]
    assert told["itemId"] == element
    assert not {"user", "client", "requestId"} & set(told), "who made it: for editors, as /history"


def test_many_changes_in_one_transaction_are_one_event(client, streams):
    model = _model(client, "Events many")
    stream = streams(model=model)
    stream.next("ready")
    _changes(client, model, *[_element(f"Actor {i}") for i in range(25)])
    data = stream.next()["data"]
    assert data["count"] >= 25 and len(data["changes"]) == events.CHANGES_LISTED
    assert data["changes"][0]["name"] == "Actor 0"
    stream.nothing()


def test_a_stream_of_some_models_gets_their_changes_and_every_change_of_a_model_as_a_whole(client, streams):
    mine, other = _model(client, "Mine"), _model(client, "Other")
    stream = streams(model=mine)
    stream.next("ready")
    _changes(client, other, _element("Elsewhere"))
    assert client.put(f"/api/v2/models/{other}", json={"name": "Other, renamed"}).status_code == 200
    data = stream.next()["data"]
    assert (data["modelId"], data["kind"], data["op"], data["modelName"]) == (other, "model", "update", "Other, renamed")
    _changes(client, mine, _element("Here"))
    assert stream.next()["data"]["name"] == "Here"

    everything = streams()
    everything.next("ready")
    _changes(client, other, _element("Seen by all"))
    assert everything.next()["data"]["name"] == "Seen by all"
    stream.nothing()


def test_a_deleted_model_and_a_new_one_reach_every_stream(client, streams):
    stream = streams(model=999999)
    stream.next("ready")
    model = _model(client, "Come and go")
    assert stream.next()["data"]["op"] == "create"
    assert client.delete(f"/api/v2/models/{model}").status_code == 204
    data = stream.next()["data"]
    assert (data["op"], data["modelId"]) == ("deleteModel", model)


def test_resuming_gives_what_came_since_or_a_reset(client, streams, server):
    model = _model(client, "Resume")
    first = streams(model=model)
    last = first.next("ready")["id"]
    first.close()
    _changes(client, model, _element("While away 1"))
    _changes(client, model, _element("While away 2"))

    again = streams(model=model, headers={"Last-Event-ID": str(last)})
    names = [again.next()["data"]["name"], again.next()["data"]["name"]]
    assert names == ["While away 1", "While away 2"]
    ready = again.next("ready")
    _changes(client, model, _element("After"))
    after = again.next()
    assert after["data"]["name"] == "After" and after["id"] > ready["id"]

    by_query = streams(model=model, after=last)
    assert by_query.next()["data"]["name"] == "While away 1"

    gone = streams(model=model, after=10**9)
    reset = gone.next("reset")
    assert "load again" in reset["data"]["reason"]
    gone.next("ready")


def test_a_quiet_stream_gets_keep_alive_comments(client, streams, monkeypatch):
    monkeypatch.setattr(settings, "events_keepalive_seconds", 0.2)
    stream = streams()
    stream.next("ready")
    assert stream.next("comment", 3)["comment"] == "keep-alive"


def test_too_many_streams_are_refused_with_503(client, streams, monkeypatch):
    monkeypatch.setattr(settings, "event_streams_per_key", 1)
    first = streams(READER_KEY)
    first.next("ready")
    refused = streams(READER_KEY)
    assert refused.status == 503 and refused.response_headers["retry-after"] == "60"
    assert "EVENT_STREAMS_PER_KEY" in refused.body["message"]
    assert streams(EDITOR_KEY).status == 200, "per key"
    monkeypatch.setattr(settings, "event_streams_max", 2)
    assert streams(API_KEY).status == 503


def test_a_closed_stream_is_let_go(client, streams):
    before = len(events.hub.listeners)
    stream = streams()
    stream.next("ready")
    assert len(events.hub.listeners) == before + 1
    stream.close()
    for _ in range(100):
        if len(events.hub.listeners) == before:
            break
        time.sleep(0.05)
    assert len(events.hub.listeners) == before


def test_events_can_be_turned_off(client, monkeypatch):
    monkeypatch.setattr(settings, "events", False)
    off = client.get("/api/v2/events")
    assert off.status_code == 404 and "EVENTS=false" in off.json()["message"]


def test_events_need_a_key(unauthenticated_client):
    assert unauthenticated_client.get("/api/v2/events").status_code == 401


def test_entries_are_grouped_by_transaction():
    from app.models.change_entry import ChangeEntry

    def entry(i, model, revision, rid, kind="element"):
        return ChangeEntry(id=i, model_id=model, revision=revision, request_id=rid, op="create", kind=kind)
    groups = events.group([entry(1, 1, 5, "a"), entry(2, 1, 5, "a"), entry(3, 1, 6, "a"), entry(4, 2, 1, None),
                           entry(5, 2, 1, None, "model")])
    assert [[e.id for e in g.entries] for g in groups] == [[1, 2], [3], [4, 5]]
    assert [g.id for g in groups] == [2, 3, 5]
    assert groups[2].model_level and not groups[0].model_level


def test_an_entry_committed_after_a_later_one_is_still_told(client):
    """MariaDB gives ids at insert: id n+1 may be committed after n+2. The hub looks for the missing id again."""
    import asyncio
    import datetime

    from sqlalchemy import insert

    from app.database import engine
    from app.models.change_entry import ChangeEntry

    model = _model(client, "Late")
    base = client.get(f"/api/v2/models/{model}/history").json()["items"][0]["id"]

    def write(i: int, name: str) -> None:
        with engine.begin() as connection:
            connection.execute(insert(ChangeEntry.__table__), [{
                "id": i, "time": datetime.datetime(2026, 10, 30), "model_id": model, "revision": i, "op": "create",
                "kind": "element", "item_id": i, "name": name, "request_id": f"r{i}"}])

    async def run() -> list[str]:
        hub = events.Hub()
        listener = events.Listener(("t", None), frozenset({model}), full=True)
        hub.listeners.add(listener)
        await hub.start_id()
        write(base + 2, "second")
        await hub.read_once()
        write(base + 1, "first, late")
        await hub.read_once()
        await hub.read_once()  # told once only
        names = []
        while not listener.queue.empty():
            names.append(listener.queue.get_nowait().entries[0].name)
        return names

    assert asyncio.run(run()) == ["second", "first, late"]
