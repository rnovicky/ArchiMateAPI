"""
Load test (T9 of the multi-user epic, MU-27, BL-10): several people reading
and writing one model at the same time, against a running API.

    python tests/load/run_load.py --url http://127.0.0.1:8000 --key <admin or editor key>
    python tests/load/run_load.py --url … --key … --file ..\\test_data\\model.xml --readers 10 --writers 5 --seconds 120

Not part of the normal tests (pytest does not collect it). It imports the
file as a new model (a copy, `asNew`), then for `--seconds`:

* readers search, read elements and draw views;
* writers rename elements with If-Match (a 412 is a counted refusal, not an
  error), set their own property on elements in the changes endpoint, and
  make and delete elements.

With --listeners, that many clients hold a change-event stream of the model
open meanwhile (3.17.0, MU-14): the report gives the events each received and
how long after the change they arrived, so that a run with and without them
shows what the listeners cost the writers.

Every write that succeeded is read back at the end: a value a writer was told
it saved and that is not there is a **lost write**. The report gives, per
kind of request, the number, the median and 95th percentile answer times,
refusals (412, 409), errors, and "database is locked". The model copy is
deleted at the end unless --keep.

Needs httpx (requirements-dev.txt). Run it on SQLite and on MariaDB against
the same file, and compare (EPIC_STAGE2_DECISIONS.md, T8).
"""

from __future__ import annotations

import argparse
import datetime
import json
import random
import statistics
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FILE = ROOT / "tests" / "fixtures" / "Synthetic_Model.xml"
SEARCH_WORDS = ["a", "e", "service", "process", "data", "app", "order", "customer", "system", "server"]


class Stats:
    def __init__(self):
        self.lock = threading.Lock()
        self.times: dict[str, list[float]] = defaultdict(list)
        self.codes: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        self.locked = 0
        self.errors: list[str] = []

    def note(self, kind: str, started: float, resp: httpx.Response | None, error: str | None = None) -> None:
        with self.lock:
            self.times[kind].append((time.perf_counter() - started) * 1000)
            if resp is None:
                self.codes[kind][0] += 1
                self.errors.append(f"{kind}: {error}")
                return
            self.codes[kind][resp.status_code] += 1
            if resp.status_code >= 500:
                text = resp.text
                if "locked" in text.lower():
                    self.locked += 1
                self.errors.append(f"{kind}: {resp.status_code} {text[:200]}")


class Run:
    def __init__(self, args):
        self.args = args
        self.client = httpx.Client(base_url=args.url.rstrip("/") + "/api/v2", timeout=120,
                                   headers={"X-API-Key": args.key, "X-Client": "load test"})
        self.stats = Stats()
        self.until = 0.0
        self.saved: dict[tuple[int, str], str] = {}  # (element id, property name) -> last value saved
        self.saved_lock = threading.Lock()
        self.events: list[int] = []        # per listener: the change events received
        self.lags: list[float] = []        # ms from a change to its event
        self.streams: list[httpx.Response] = []

    # ------------------------------------------------------------ set up

    def set_up(self) -> None:
        data = Path(self.args.file).read_bytes()
        resp = self.client.post("/models/import", params={"asNew": "true"},
                                files={"file": (Path(self.args.file).name, data, "application/xml")})
        resp.raise_for_status()
        self.model = resp.json()["model"]["id"]
        self.base = f"/models/{self.model}"
        self.elements = self._all("elements")
        self.views = [v["id"] for v in self._all("views")]
        print(f"Model {self.model}: {len(self.elements)} elements, {len(self.views)} views")

    def _all(self, path: str) -> list[dict]:
        items: list[dict] = []
        while True:
            page = self.client.get(f"{self.base}/{path}", params={"limit": 1000, "offset": len(items)}).json()
            items += page["items"]
            if len(items) >= page["total"] or not page["items"]:
                return items

    # ------------------------------------------------------------ what people do

    def _call(self, kind: str, method: str, url: str, **kw) -> httpx.Response | None:
        started = time.perf_counter()
        try:
            resp = self.client.request(method, url, **kw)
        except httpx.HTTPError as exc:
            self.stats.note(kind, started, None, repr(exc))
            return None
        self.stats.note(kind, started, resp)
        return resp

    def reader(self, n: int) -> None:
        rnd = random.Random(n)
        while time.time() < self.until:
            pick = rnd.random()
            if pick < 0.4:
                self._call("search", "GET", f"{self.base}/search", params={"q": rnd.choice(SEARCH_WORDS), "limit": 20})
            elif pick < 0.8 or not self.views:
                e = rnd.choice(self.elements)
                self._call("read element", "GET", f"{self.base}/elements/{e['id']}", params={"include": "degree"})
            else:
                self._call("draw view", "GET", f"{self.base}/views/{rnd.choice(self.views)}/content")

    def listener(self, n: int) -> None:
        """A change-event stream of the model (3.17.0), open until the run ends."""
        received = 0
        try:
            with httpx.Client(base_url=self.client.base_url, timeout=httpx.Timeout(10, read=None),
                              headers=dict(self.client.headers)) as http:
                with http.stream("GET", "/events", params={"model": self.model}) as resp:
                    if resp.status_code != 200:
                        self.stats.errors.append(f"listener {n}: {resp.status_code}")
                        return
                    with self.saved_lock:
                        self.streams.append(resp)
                    for line in resp.iter_lines():
                        if time.time() >= self.until:
                            break
                        if line.startswith("data: ") and '"revision"' in line:
                            data = json.loads(line[6:])
                            changed = datetime.datetime.fromisoformat(data["time"].rstrip("Z")).replace(
                                tzinfo=datetime.timezone.utc)
                            lag = (datetime.datetime.now(datetime.timezone.utc) - changed).total_seconds() * 1000
                            received += 1
                            with self.saved_lock:
                                self.lags.append(lag)
        except (httpx.HTTPError, OSError, ValueError):
            pass  # closed at the end of the run
        finally:
            with self.saved_lock:
                self.events.append(received)

    def writer(self, n: int) -> None:
        rnd = random.Random(1000 + n)
        prop = f"LoadTest-{n}"
        count = 0
        while time.time() < self.until:
            count += 1
            e = rnd.choice(self.elements)
            pick = rnd.random()
            if pick < 0.4:  # read, then rename with the version read
                got = self._call("read element", "GET", f"{self.base}/elements/{e['id']}")
                if got is None or got.status_code != 200:
                    continue
                body = got.json()
                self._call("rename (If-Match)", "PUT", f"{self.base}/elements/{e['id']}",
                           json={"name": (body.get("name") or "x").split(" #")[0] + f" #{n}.{count}"},
                           headers={"If-Match": got.headers.get("etag", "")})
            elif pick < 0.85:  # a property of this writer, in the changes endpoint
                value = f"{n}.{count}"
                resp = self._call("set property", "POST", f"{self.base}/changes", json={"operations": [
                    {"op": "setProperty", "owner": {"kind": "element", "id": e["id"]}, "name": prop, "value": value}]})
                if resp is not None and resp.status_code == 200:
                    with self.saved_lock:
                        self.saved[(e["id"], prop)] = value
            else:  # make an element and delete it again
                resp = self._call("create element", "POST", f"{self.base}/changes", json={"operations": [
                    {"op": "createElement", "type": "BusinessObject", "name": f"Load {n}.{count}"}]})
                if resp is not None and resp.status_code == 200:
                    new = resp.json()["results"][0]["id"]
                    self._call("delete element", "DELETE", f"{self.base}/elements/{new}")

    # ------------------------------------------------------------ the end

    def lost_writes(self) -> list[str]:
        lost = []
        by_element: dict[int, list[tuple[str, str]]] = defaultdict(list)
        for (element, prop), value in self.saved.items():
            by_element[element].append((prop, value))
        for element, expected in by_element.items():
            props = {p["propertyDefinitionName"]: p["value"]
                     for p in self.client.get(f"{self.base}/elements/{element}").json()["properties"]}
            lost += [f"element {element}: {prop} should be {value}, is {props.get(prop)}"
                     for prop, value in expected if props.get(prop) != value]
        return lost

    def report(self, seconds: float, lost: list[str]) -> int:
        total = sum(len(t) for t in self.stats.times.values())
        print(f"\n{self.args.readers} readers, {self.args.writers} writers, {seconds:.0f} s: "
              f"{total} requests ({total / seconds:.1f}/s)\n")
        print(f"{'request':<20} {'count':>7} {'median ms':>10} {'p95 ms':>9}  answers")
        for kind in sorted(self.stats.times):
            times = sorted(self.stats.times[kind])
            p95 = times[min(len(times) - 1, int(len(times) * 0.95))]
            codes = ", ".join(f"{code}: {n}" for code, n in sorted(self.stats.codes[kind].items()))
            print(f"{kind:<20} {len(times):>7} {statistics.median(times):>10.0f} {p95:>9.0f}  {codes}")
        print(f"\n'database is locked': {self.stats.locked}")
        print(f"errors (5xx, no answer): {len(self.stats.errors)}")
        for line in self.stats.errors[:10]:
            print("  " + line)
        if self.args.listeners:
            lags = sorted(self.lags) or [0.0]
            print(f"listeners: {self.args.listeners}, change events received: {min(self.events, default=0)} to "
                  f"{max(self.events, default=0)} each, from change to event: median {statistics.median(lags):.0f} ms, "
                  f"p95 {lags[min(len(lags) - 1, int(len(lags) * 0.95))]:.0f} ms")
        print(f"writes read back: {len(self.saved)}, lost: {len(lost)}")
        for line in lost[:10]:
            print("  " + line)
        return 1 if lost or self.stats.errors else 0

    def main(self) -> int:
        self.set_up()
        try:
            started = time.time()
            self.until = started + self.args.seconds
            with ThreadPoolExecutor(self.args.readers + self.args.writers + self.args.listeners) as pool:
                for i in range(self.args.listeners):
                    pool.submit(self.listener, i)
                for i in range(self.args.readers):
                    pool.submit(self.reader, i)
                for i in range(self.args.writers):
                    pool.submit(self.writer, i)
                time.sleep(self.args.seconds + 1)
                for resp in list(self.streams):  # a quiet stream would wait for its next line
                    try:
                        resp.close()
                    except Exception:
                        pass
            seconds = time.time() - started
            return self.report(seconds, self.lost_writes())
        finally:
            if not self.args.keep:
                self.client.delete(self.base)


def parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Several people reading and writing one model at once.")
    p.add_argument("--url", default="http://127.0.0.1:8000", help="The API, without /api/v2")
    p.add_argument("--key", required=True, help="A key with the role editor or admin (deleting the copy needs admin)")
    p.add_argument("--file", default=str(DEFAULT_FILE), help="The exchange file to load (default: the synthetic model)")
    p.add_argument("--readers", type=int, default=8)
    p.add_argument("--writers", type=int, default=4)
    p.add_argument("--seconds", type=float, default=60)
    p.add_argument("--listeners", type=int, default=0, help="Change-event streams held open meanwhile (3.17.0)")
    p.add_argument("--keep", action="store_true", help="Keep the model copy")
    return p.parse_args(argv)


if __name__ == "__main__":
    sys.exit(Run(parse(sys.argv[1:])).main())
