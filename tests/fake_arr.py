"""Loopback-only Arr fixtures and disposable CLI harness. No third-party modules."""

import datetime as dt
import json
import store_fixture as store
import os
import secrets
import signal
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl

HOST = "127.0.0.1"
PORTS = range(18960, 18990)


def now():
    return int(time.time())


def stamp(at):
    return dt.datetime.fromtimestamp(at, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def window(start, end):
    return "-".join(time.strftime("%H:%M", time.localtime(now() + x * 60)) for x in (start, end))


def movie(i, **kw):
    name = f"Nebula Ferry {i:06d}"
    return dict(
        dict(
            id=i,
            tmdbId=900000 + i,
            title=name,
            sortTitle=name.lower(),
            monitored=True,
            hasFile=False,
            isAvailable=True,
            year=2021,
            digitalRelease=stamp(now() - 500 * 86400),
            status="released",
            tags=[],
            genres=["Drama"],
            originalLanguage={"id": 1, "name": "English"},
        ),
        **kw,
    )


def series(i, **kw):
    return dict(dict(id=i, title=f"Cloudsmith {i}", monitored=True, tags=[]), **kw)


def episode(i, sid=1, **kw):
    return dict(
        dict(
            id=i,
            seriesId=sid,
            series=series(sid),
            seasonNumber=1,
            episodeNumber=i,
            title=f"Petal Station {i}",
            monitored=True,
            airDateUtc=stamp(now() - 1000000 + i),
            hasFile=False,
        ),
        **kw,
    )


def event(i, **kw):
    return dict(
        dict(
            at=now(),
            app="radarr",
            item=i,
            label=f"Moon {i}",
            kind="missing",
            action="searched",
            trigger="manual",
            cycle="test",
            reason="ok",
        ),
        **kw,
    )


def search(i, **kw):
    return dict(dict(at=now(), app="radarr", item=i, kind="missing", live=True), **kw)


def reserve():
    for port in PORTS:
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((HOST, port))
            return s  # Bound but not listening: connection refused.
        except OSError:
            s.close()
    raise RuntimeError("no free test port")


class Arr:
    def __init__(self):
        self.data = {
            k: []
            for k in (
                "history",
                "wanted/missing",
                "wanted/cutoff",
                "movie",
                "series",
                "episode",
                "queue",
                "tag",
                "manualimport",
                "health",
                "exclusions",
            )
        }
        self.data["system/status"] = {"version": "8.2.3"}
        self.fault = {}  # path -> status, fault name, gate Event or ordered list thereof
        self.catalog = []
        self.calls = []
        self.writes = []
        self.before = []

    def reply(self, method, path, q, body):
        if method != "GET":
            if path == "exclusions" and method == "POST":
                row = dict(body, id=500 + len(self.writes))
                self.data[path].append(row)
                return row
            if method == "DELETE":
                root, _, i = path.partition("/")
                if root == "movie" and q.get("addImportExclusion") == "true":
                    row = next(x for x in self.data[root] if str(x["id"]) == i)
                    self.catalog.append(row)
                    self.data["exclusions"].append(
                        dict(
                            id=500 + len(self.writes),
                            tmdbId=row["tmdbId"],
                            movieTitle=row["title"],
                            movieYear=row["year"],
                        )
                    )
                if root in self.data:
                    self.data[root][:] = [x for x in self.data[root] if str(x["id"]) != i]
                return {}
            if path == "command":
                return {"id": len(self.writes), "status": "queued", "name": body["name"]}
            raise KeyError(path)
        if path.startswith("movie/"):
            if path == "movie/lookup/tmdb":
                rows = self.data["movie"] + self.catalog  # a lookup also knows movies no longer in the library
                return next(x for x in rows if str(x["tmdbId"]) == q.get("tmdbId"))
            if path.startswith("movie/lookup"):
                return self.data["movie"]
            return next(x for x in self.data["movie"] if str(x["id"]) == path.split("/")[-1])
        if path.startswith("command/"):
            return {"id": int(path.split("/")[1]), "status": "completed"}
        rows = self.data[path]
        if path == "episode":
            return [x for x in rows if str(x["seriesId"]) == q.get("seriesId")]
        if path == "manualimport":
            return [x for x in rows if x.get("downloadId") in (None, q.get("downloadId"))]
        if path.startswith("wanted/") or path in ("queue", "history"):
            if q.get("monitored") == "true":
                rows = [x for x in rows if x.get("monitored", True)]
            if "sortKey" in q:
                key = q["sortKey"].split(".")[-1]
                rows = sorted(
                    rows, key=lambda x: x.get(key) or "", reverse=q.get("sortDirection") == "descending"
                )
            p, n = int(q.get("page", 1)), int(q.get("pageSize", 10))
            return dict(page=p, pageSize=n, totalRecords=len(rows), records=rows[(p - 1) * n : p * n])
        return rows


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle_request(self):
        u = urlsplit(self.path)
        try:
            _, app, api, ver, path = u.path.split("/", 4)
            a = self.server.apps[app]
            if api != "api" or ver != ("v1" if app in ("prowlarr", "lidarr", "readarr") else "v3"):
                raise KeyError("version")
            if self.headers.get("X-Api-Key") != self.server.key:
                return self.send_error(401)
            q = dict(parse_qsl(u.query))
            data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            body = json.loads(data) if data else None
            call = (self.command, path, q, body)
            if self.command != "GET":
                f = self.server.journal
                if (f.parent / store.DB).exists():
                    journal = store.rows(f.parent, 'searches')
                    a.before.append(b''.join(json.dumps(row).encode() + b'\n' for row in journal))
                else:
                    a.before.append(f.read_bytes() if f.is_file() else b"")
                a.writes.append(call)
            a.calls.append(call)
            fault = a.fault.get(path)
            if isinstance(fault, list):
                fault = fault.pop(0) if fault else None
            if isinstance(fault, int):
                return self.send_error(fault)
            if fault == "slow":
                time.sleep(1)
            if isinstance(fault, threading.Event):
                fault.wait(15)
            obj = a.reply(*call)
            if fault in ("huge", "control"):
                obj = dict(
                    obj,
                    records=[
                        dict(x, title="X" * 1000000 if fault == "huge" else "Bell\x07\n\r\x1b[31m\tFerry")
                        for x in obj["records"]
                    ],
                )
            raw = b"{oops" if fault == "invalid" else json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw[: len(raw) // 2] if fault == "half" else raw)
        except (ValueError, KeyError, StopIteration, TypeError):
            if "/movie/lookup/tmdb" in self.path:
                return self.send_error(500, "Movie was not found")  # as Radarr answers
            self.send_error(404)
        except ConnectionError:
            pass

    do_GET = do_POST = do_DELETE = do_PUT = handle_request


def until(predicate, timeout=8):
    end = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= end:
            raise AssertionError("deadline waiting for " + predicate.__name__)
        time.sleep(0.03)


class Case(unittest.TestCase):
    binary = None

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.state = self.root / "state"
        self.cfg = self.root / "settings"
        self.key = self.root / "key"
        self.token = secrets.token_hex(32)
        self.credential = secrets.token_hex(16)
        self.key.write_text(self.credential)
        (self.root / "token").write_text(self.token)
        (self.root / "token").chmod(0o600)
        for port in PORTS:
            try:
                srv = ThreadingHTTPServer((HOST, port), Handler)
                break
            except OSError:
                continue
        else:
            self.fail("no free test port")
        self.port = port
        self.url = f"http://{HOST}:{port}"
        self.r, self.s, self.p = Arr(), Arr(), Arr()
        srv.apps = dict(radarr=self.r, sonarr=self.s, prowlarr=self.p)
        self.srv = srv
        for kind in ("lidarr", "readarr", "whisparr", "whisparr3"):
            srv.apps[kind] = Arr()
        for kind, app in srv.apps.items():
            status = app.data["system/status"]
            status["appName"] = kind.rstrip("3").capitalize()
            if kind.startswith("whisparr"):
                status["version"] = "2.3" if kind == "whisparr" else "3.6"
        srv.key = self.key.read_text()
        srv.journal = self.state / "searches.jsonl"
        threading.Thread(target=srv.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        # No fallback to host programs, even in missing-dependency cases.
        self.env = dict(
            HOME=str(self.root),
            PATH=str(self.root),
            LC_ALL="C",
            DOCKER_HOST="unix://" + str(self.root / "absent.sock"),
        )
        self.configure()

    def app(self, name="radarr", **kw):
        opts = dict(
            dict(type=name, url=self.url + "/" + name, key_file=self.key, live="yes", order="oldest"), **kw
        )
        return f"[app {name}]\n" + "".join(f"{k} = {v}\n" for k, v in opts.items())

    def configure(self, name="radarr", extra="", **kw):
        self.cfg.write_text(self.app(name, **kw) + extra)

    def spawn(self, *args):
        p = subprocess.Popen(
            [self.binary, "--config", self.cfg, "--state", self.state, *args],
            cwd=self.root,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )

        def stop():
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            p.stdout.close()
            p.stderr.close()

        self.addCleanup(stop)
        return p

    def finish(self, p, code=0, timeout=25):
        out, err = p.communicate(timeout=timeout)
        for secret in (self.token, self.credential):
            if secret and secret.encode() in out + err:
                self.fail("credential leaked to output")
        self.assertIn(p.returncode, code if isinstance(code, tuple) else (code,), err[:180])
        return out.decode(), err.decode()

    def cli(self, *args, code=0):
        return self.finish(self.spawn(*args), code)

    def seed(self, rows, file="searches.jsonl"):
        self.state.mkdir(mode=0o700, exist_ok=True)
        if file in store.SECTIONS and (self.state / store.DB).exists():
            store.replace(self.state, store.SECTIONS[file], rows[0] if file == 'review.json' else rows)
            return
        with (self.state / file).open("w") as f:
            for row in rows:
                print(row if isinstance(row, str) else json.dumps(row), file=f)

    def lines(self, file="events.jsonl"):
        return store.rows(self.state, store.SECTIONS[file])

    def read(self, file):
        if file == 'review.json':
            return store.rows(self.state, 'reviews')
        if file == 'tidy-queue.json':
            state, = store.rows(self.state, 'queue')
            state['marks'] = store.rows(self.state, 'retries')
            return state
        return json.loads((self.state / file).read_text())

    def ledger(self):
        return self.lines("searches.jsonl")

    def commands(self, ids, app="radarr"):
        a, name, field = (
            (self.r, "MoviesSearch", "movieIds")
            if app == "radarr"
            else (self.s, "EpisodeSearch", "episodeIds")
        )
        self.assertEqual(a.writes, [("POST", "command", {}, dict(name=name, **{field: [i]})) for i in ids])
        self.assertEqual(len(a.before), len(ids))
        for i, raw in zip(ids, a.before):
            self.assertTrue(raw.endswith(b"\n"), "incomplete search at POST")
            last = json.loads(raw.splitlines()[-1])
            self.assertEqual((last["app"], last["item"], last["live"]), (app, i, True))
