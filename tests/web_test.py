"""Raw requests for duplicate/missing headers and spares; never follow redirects."""

import http.client
import json
import select
import socket
import subprocess
import threading
import time
from contextlib import contextmanager, ExitStack
from pathlib import Path
from fake_arr import Case, HOST, event, movie, now, reserve, until
from cycle_test import STATUS

OV = "/api/overview"
APP = "/api/apps/radarr/"


class Web(Case):
    def setup_server(self, token=True, secure=False, extra=""):
        with reserve() as sock:
            self.addr = sock.getsockname()
        self.host = f"{HOST}:{self.addr[1]}"
        server = f"[server]\nbind = {HOST}\nport = {self.addr[1]}\nallow_hosts = test.invalid\n"
        if token:
            server += f"token_file = {self.root}/token\n"
        if secure:
            server += "secure_cookie = yes\n"
        self.configure(extra=server + extra, every_minutes=17)

    def connect(self):
        return socket.create_connection(self.addr, timeout=2)

    def request(self, path, status=200, method="GET", auth=True, body=b"", extra=(), omit=()):
        headers = [("Host", self.host), ("Content-Length", str(len(body)))]
        if auth:
            headers.append(("Authorization", "Bearer " + self.token))
        if method == "POST":
            headers += [("Content-Type", "application/json"), ("X-Hemoscout", "1")]
        wire = (
            [f"{method} {path} HTTP/1.1"] + [k + ": " + v for k, v in headers if k not in omit] + list(extra)
        )
        with self.connect() as s:
            s.sendall(("\r\n".join(wire) + "\r\n\r\n").encode() + body)
            s.shutdown(socket.SHUT_WR)
            with http.client.HTTPResponse(s) as resp:
                resp.begin()
                raw = resp.read()
                self.assertIn(
                    resp.status, status if isinstance(status, tuple) else (status,), method + " " + path
                )
                if self.token.encode() in raw or self.key.read_bytes() in raw:
                    self.fail("credential leaked in HTTP response")
                return resp.headers, raw

    def get(self, path=OV):
        h, raw = self.request(path)
        self.assertIn("application/json", h.get("Content-Type", ""))
        return json.loads(raw)

    @contextmanager
    def serving(self, restart=False, wait=True, **kw):
        if not restart:
            self.setup_server(**kw)
        p = self.spawn("serve")

        def ready():
            if p.poll() is not None:
                self.fail("server exited at startup")
            try:
                self.request("/health", auth=False)
                return True
            except ConnectionRefusedError:
                return False

        try:
            until(ready)
            if wait:
                until(
                    lambda: (self.state / "status-radarr.json").exists() and self.get()["running"] is None, 15
                )
            yield p
        finally:
            if p.poll() is None:
                p.terminate()
            self.finish(p, timeout=5)

    def login(self, secure=False):
        h, _ = self.request("/login", 204, "POST", False, json.dumps(dict(token=self.token)).encode())
        cookie, *attrs = h["Set-Cookie"].split(";")
        self.assertTrue(cookie.startswith("hemoscout=") and len(cookie) > len("hemoscout="))
        self.assertFalse(self.token in cookie)
        flags = {x.strip().lower() for x in attrs}
        self.assertTrue({"httponly", "path=/", "samesite=strict", "max-age=43200"} <= flags)
        self.assertEqual("secure" in flags, secure)
        return ["Cookie: " + cookie]

    def test_passwordless_lan(self):
        """A preloaded adapter presents loopback as a fictional 10.20.4.7/22; 127.0.X.Y is peer 10.20.X.Y."""
        adapter = self.root / "lan.so"
        source = Path(__file__).with_name("lan_fixture.c")
        subprocess.run(["cc", "-Wall", "-Werror", "-shared", "-fPIC", source, "-o", adapter], check=True)
        self.env = dict(self.env, LD_PRELOAD=str(adapter))
        ip = "10.20.4.7"
        with reserve() as sock:
            port = sock.getsockname()[1]
        host = f"{ip}:{port}"

        def settings(lan="lo/22", bind=ip, extra=""):
            self.configure(extra=f"[server]\nport = {port}\nbind = {bind}\npasswordless_lan = {lan}\n{extra}")

        tailnet = ("tailscale_bind = 100.100.4.7\ntailscale_name = fixture.example.ts.net\n"
                   "tailscale_devices = 100.100.4.9 100.100.4.11\n")
        for a, b in (("100.100.4.7", ip), ("100.100.4.9", "10.20.4.9"), ("100.100.4.9", "100.100.4.7"),
                     ("tailscale_bind = 100.100.4.7\n", ""), ("100.100.4.9 100.100.4.11", "")):
            settings(extra=tailnet.replace(a, b))
            self.finish(self.spawn("serve"), (1, 2), 3)
        self.configure(extra=f"[server]\nport = {port}\ntoken_file = {self.root}/token\n{tailnet}")
        self.finish(self.spawn("serve"), (1, 2), 3)
        for kw in (dict(lan="lo/21"), dict(lan="lo/0"), dict(lan="missing/22"), dict(bind="0.0.0.0"),
                   dict(bind="127.0.0.2"), dict(extra=f"token_file = {self.root}/token\n"),
                   dict(extra="allow_hosts = other\n"), dict(extra="secure_cookie = yes\n")):
            settings(**kw)
            self.finish(self.spawn("serve"), (1, 2), 3)

        def ask(path, status=200, src="127.0.7.254", post=False, local=False, tail="", **override):
            target = "127.0.0.1" if local else "127.0.0.3" if tail else "127.0.0.2"
            headers = {"Host": f"127.0.0.1:{port}" if local else f"{tail}:{port}" if tail else host}
            if post:
                headers.update({"Origin": "http://" + headers["Host"], "Content-Type": "application/json", "X-Hemoscout": "1"})
            headers.update({k.replace("_", "-"): v for k, v in override.items()})
            c = http.client.HTTPConnection(target, port, timeout=3, source_address=(src, 0))
            try:
                c.request("POST" if post else "GET", path, "{}" if post else None,
                          {k: v for k, v in headers.items() if v is not None})
                r = c.getresponse()
                self.assertEqual(r.status, status, path)
                self.assertIsNone(r.getheader("Set-Cookie"))
                return r.read()
            except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError):
                if status is not None:
                    raise
            finally:
                c.close()

        settings(extra=tailnet)
        p = self.spawn("serve")

        def ready():
            if p.poll() is not None:
                self.fail("server exited at startup")
            try:
                return ask("/health", src="127.0.0.1", local=True) == b"ok"
            except ConnectionRefusedError:
                return False

        until(ready)
        self.assertIn(b"hemoscout", ask("/"))
        until(lambda: json.loads(ask(OV))["running"] is None and (self.state / "status-radarr.json").exists(), 15)
        self.assertTrue(json.loads(ask(OV))["passwordless_lan"])
        for path in ("/api/events", "/api/review", "/api/waiting/radarr"):
            ask(path)
        # Loopback answers /health and nothing else; the host is not a network client.
        for path in ("/", OV, "/version", "/health?x"):
            ask(path, 403, src="127.0.0.1", local=True)
        ask(APP + "pause", 403, src="127.0.0.1", local=True, post=True)
        for src in ("127.0.3.255", "127.0.8.0", "127.0.4.0", "127.0.7.255", "127.0.4.7"):
            ask(OV, None, src=src)
            ask(APP + "pause", None, src=src, post=True)
        ask("/login", 404, post=True)
        ask("/logout", 404, post=True)
        for bad in (dict(Origin=None), dict(Origin="http://other"), dict(Origin="null"), dict(Host="other"),
                    dict(X_Hemoscout=None), dict(X_Forwarded_For=ip), dict(Forwarded="for=" + ip)):
            ask(APP + "pause", 403, post=True, **bad)
        ask(OV, 403, Host="localhost")
        ask(OV, 403, Origin="http://other")
        ask(APP + "pause", 415, post=True, Content_Type="text/plain")
        self.assertFalse((self.state / "paused.json").exists())
        ask(APP + "pause", 204, post=True)
        self.assertEqual(json.loads((self.state / "paused.json").read_text()), ["radarr"])
        ask(APP + "resume", 204, post=True)
        # The listed Tailscale devices, by address, full name or short name; nobody else.
        for name in ("100.100.4.7", "fixture.example.ts.net", "fixture"):
            self.assertIn(b"hemoscout", ask("/", src="127.1.4.9", tail=name))
            ask(APP + "pause", 204, src="127.1.4.11", post=True, tail=name)
            ask(APP + "resume", 204, src="127.1.4.9", post=True, tail=name)
        for src in ("127.1.4.10", "127.1.4.7", "127.0.0.1"):
            ask(OV, None, src=src, tail="fixture")
        for name in (ip, "other", "localhost"):
            ask(OV, 403, src="127.1.4.9", tail=name)
        ask(OV, 403, Host=f"fixture:{port}")
        ask(APP + "pause", 403, src="127.1.4.9", post=True, tail="fixture", Origin="http://" + host)
        ask(APP + "pause", 403, src="127.1.4.9", post=True, tail="fixture", X_Forwarded_For=ip)
        self.assertEqual(json.loads((self.state / "paused.json").read_text()), [])
        p.terminate()
        self.finish(p, timeout=5)

    def test_token_required_at_start(self):
        self.setup_server(token=False)
        self.finish(self.spawn("serve"), (1, 2), 3)
        self.assertFalse(self.r.calls)

    def test_public_and_protected_routes(self):
        with self.serving():
            self.assertEqual(self.request("/health", auth=False)[1].strip(), b"ok")
            self.assertTrue(self.request("/version", auth=False)[1].strip())
            h, page = self.request("/", auth=False)
            self.assertIn("text/html", h["Content-Type"])
            self.assertIn(b"hemoscout", page.lower())
            self.assertRegex(page.lower(), b"restart|at start|on start")
            for path in (OV, "/api/events", "/api/review", "/api/waiting/radarr"):
                self.request(path, 401, auth=False)
            for path in (APP + "run", APP + "pause", APP + "resume", "/logout"):
                self.request(path, 401, "POST", False, b"{}")
            self.request(OV, 401, auth=False, extra=["Authorization: Bearer wrong"])
            self.request("/absent", 404)
            self.request("/api/waiting/unknown", 404)
            for op in ("run", "pause", "resume"):
                self.request("/api/apps/unknown/" + op, 404, "POST", body=b"{}")

    def test_session_eviction_logout_and_replay(self):
        with self.serving():
            for bad in (b"{}", b'{"token":"no"}'):
                self.request("/login", 401, "POST", False, bad)
            sessions = [self.login() for _ in range(33)]
            self.request(OV, 401, auth=False, extra=sessions[0])
            for cookie in (sessions[1], sessions[-1]):
                self.request(OV, auth=False, extra=cookie)
            h, _ = self.request("/logout", 204, "POST", False, b"{}", cookie)
            self.assertIn("max-age=0", h["Set-Cookie"].lower())
            self.request(OV, 401, auth=False, extra=cookie)
            self.request(OV, auth=False, extra=sessions[1])
        with self.serving(restart=True):
            self.request(OV, 401, auth=False, extra=sessions[1])

    def test_overview_only_exposes_aggregate_outcomes(self):
        self.r.data["wanted/missing"] = [movie(23)]
        with self.serving():
            app = self.get()["apps"][0]
            self.assertEqual(app["results"]["types"][0]["searches"], 1)
            self.assertEqual(app["coverage"][0]["inspected"], 1)
            self.assertNotIn("item", json.dumps(app["results"]))
            self.assertNotIn("library_root", app)
            page = self.request("/", auth=False)[1]
            self.assertIn(b'id="insights"', page)
            self.assertIn(b'By indexer', page)
            self.assertNotIn("history", [c[1] for c in self.r.calls])

    def test_secure_cookie(self):
        with self.serving(secure=True):
            self.login(True)

    def test_hosts_and_origin(self):
        with self.serving():
            for hosts, code in [
                ([], 403),
                ([self.host] * 2, 403),
                (["alien.invalid"], 403),
                (["localhost"], 200),
                (["test.invalid"], 200),
                ([self.host], 200),
            ]:
                self.request("/health", code, auth=False, omit=["Host"], extra=["Host: " + x for x in hosts])
            for origin, code in [
                ("http://other.invalid", 403),
                ("http://127.0.0.1", 403),
                ("http://" + self.host, 204),
            ]:
                self.request("/logout", code, "POST", body=b"{}", extra=["Origin: " + origin])

    def test_method_framing_and_size(self):
        with self.serving():
            for method, path in [
                ("GET", "/login"),
                ("GET", "/logout"),
                ("PUT", OV),
                ("GET", APP + "run"),
                ("POST", "/health"),
                ("POST", "/api/review"),
                ("POST", "/api/events"),
            ]:
                self.request(path, 405, method)
            for omit, extra, code in [
                (["X-Hemoscout"], [], 403),
                (["X-Hemoscout"], ["X-Hemoscout: 0"], 403),
                (["Content-Type"], ["Content-Type: text/plain"], 415),
                ([], ["Transfer-Encoding: chunked"], 400),
                ([], ["Content-Length: 2"], 400),
                (["Content-Length"], ["Content-Length: -2"], 400),
                (["Content-Length"], ["Content-Length: " + "9" * 40], (400, 413)),
                (["Content-Length"], ["Content-Length: 8"], 400),
                (["Content-Length"], ["Content-Length: 1"], 400),
                ([], ["X-Test: " + "z" * 8300], 431),
            ]:
                self.request("/logout", code, "POST", body=b"{}", extra=extra, omit=omit)
            self.request("/logout", 413, "POST", body=b"x" * 4097)

    def test_scheduled_live_jobs_with_hook_and_reset(self):
        """The server hands jobs a private copy of the settings; their safety check must accept it."""
        extra = (
            "[tidy queue]\napps = radarr\nlive = yes\nhook = /bin/true\n"
            f"[tidy health]\napps = radarr\nlive = yes\nreset_indexers = yes\n"
            f"container.radarr = fake-nebula\ndatabase.radarr = {self.root}/fiction.db\n"
        )
        with self.serving(extra=extra):
            until(lambda: (self.state / 'tidy-health.json').exists() and self.get()['running'] is None, 15)
            for job in ('queue', 'health'):
                saved = self.read(f'tidy-{job}.json')
                self.assertTrue(saved["ok"] and saved["live"], saved)
        # A settings file others can edit must not reach jobs that run commands.
        self.cfg.chmod(0o666)
        p = self.spawn("serve")
        self.assertEqual(p.wait(10), 2)

    def test_overview_waiting_and_review(self):
        self.r.data["wanted/missing"] = [movie(i) for i in range(1, 5)]
        with self.serving(extra="[tidy health]\napps = radarr\nlive = no\n"):
            until(
                lambda: (
                    self.r.calls
                    and any(x[1] == "health" for x in self.r.calls)
                    and self.get()["running"] is None
                ),
                15,
            )
            o = self.get()
            self.assertTrue(set("now version apps tidy running days".split()) <= o.keys())
            self.assertLess(abs(now() - o["now"]), 5)
            self.assertTrue(o["version"])
            self.assertIsNone(o["running"])
            (a,) = o["apps"]
            self.assertTrue(set(STATUS) <= a.keys())
            self.assertEqual((a["app"], a["every_minutes"], a["live"]), ("radarr", 17, True))
            self.assertGreater(a["next"], now())
            self.assertLessEqual(a["next"], now() + 17 * 60)
            self.assertEqual(self.read("status-radarr.json")["next"], 0)
            for k in ("missing", "cutoff", "upgrade"):
                self.assertTrue({"on", "batch", "cap", "cooldown_days"} <= a["limits"][k].keys())
            self.assertTrue(
                dict(on=True, batch=2, cap=4, cooldown_days=14).items() <= a["limits"]["missing"].items()
            )
            (h,) = [x for x in o["tidy"] if x["job"] == "health"]
            self.assertTrue({"job", "live", "checked", "ok", "summary"} <= h.keys())
            self.assertFalse(h["live"])
            self.assertGreater(h["checked"], 0)
            days = o["days"]
            self.assertTrue(all({"day", "app", "searched"} <= d.keys() for d in days))
            self.assertLessEqual(len({d["day"] for d in days}), 14)
            self.assertEqual(sum(d["searched"] for d in days if d["app"] == "radarr"), 2)
            waiting = self.get("/api/waiting/radarr")
            self.assertEqual(waiting, self.read("waiting-radarr.json"))
            self.assertEqual(len(waiting), 2)
            review = [dict(key="cloud", app="radarr", title="Ferry <x>", qid=1, downloadId="abc", messages=[], first_seen=1)]
            self.seed([review], "review.json")
            self.assertEqual(self.get("/api/review"), review)

    def test_review_cli_updates_running_dashboard(self):
        review = dict(key='radarr:abc', app='radarr', title='Ferry', qid=1,
                      downloadId='abc', messages=[], first_seen=1)
        self.seed([[review]], 'review.json')
        with self.serving():
            self.assertEqual(self.get('/api/review')[0]['status'], 'pending')
            self.cli('review', review['key'], 'human', 'hold')
            row, = self.get('/api/review')
            self.assertEqual((row['status'], row['note']), ('human', 'hold'))
            self.assertEqual(json.loads((self.state / 'review.json').read_text()), [review])
            (self.state / 'review.json').write_text('[]')
            self.request('/api/review', 503)

    def test_structured_startup_redacts_address(self):
        self.env["HEMOSCOUT_LOG_JSON"] = "true"
        with self.serving() as proc:
            self.assertTrue(select.select([proc.stderr], [], [], 3)[0])
            line = proc.stderr.readline().decode()
            report = json.loads(line)
            self.assertEqual((report["event"], report["status"], report["detail"]),
                             ("startup", 200, "[redacted]"))
            self.assertGreaterEqual(report["elapsed_ms"], 0)
            self.assertNotIn(self.host, line)
            self.assertNotIn(self.token, line)
            self.assertEqual(self.request("/health", auth=False)[1], b"ok")

    def test_fuzzy_title_is_display_only(self):
        with self.serving():
            rows = [event(1, label="Moon Rise"), event(2, label="Blue"),
                    event(3, label="MOON RIVER"), event(4, label="Moon Rock", action="error")]
            self.seed(rows, "events.jsonl")
            q = "/api/events?title=mn%20r&action=searched&limit=1"
            self.assertEqual(self.get(q), dict(events=[rows[2]], more=True))
            self.assertEqual(self.get(q + "&skip=1"), dict(events=[rows[0]], more=False))
            self.assertEqual(self.get("/api/events?title=nope"), dict(events=[], more=False))
            self.request("/api/events?title=" + "x" * 129, 400)
            self.assertEqual(self.get("/api/events")["events"], rows[::-1])

    def test_event_filters_order_and_more(self):
        with self.serving(extra=self.app("sonarr")):
            t = now() - 300
            rows = [event(i, at=t + i) for i in range(201)]
            rows += [
                event(211, at=t + 211, app="sonarr"),
                event(212, at=t + 212, action="error"),
                event(213, at=t + 213, kind="cutoff"),
            ]
            self.seed(rows, "events.jsonl")
            for query, expected, more in [
                ("limit=1", rows[-1:], True),
                ("limit=200", rows[-200:], True),
                ("app=sonarr", [rows[-3]], False),
                ("kind=cutoff", rows[-1:], False),
                ("action=error", [rows[-2]], False),
                (f"app=radarr&kind=missing&action=searched&before={t + 2}&limit=2", rows[:2], False),
            ]:
                reply = self.get("/api/events?" + query)
                self.assertEqual(reply["events"], expected[::-1])
                self.assertIs(reply["more"], more)

    def test_pause_persists_resume_and_busy(self):
        with self.serving():
            self.request(APP + "pause", 204, "POST", body=b"{}")
            self.assertEqual(self.read("paused.json"), ["radarr"])
            self.assertTrue(self.get()["apps"][0]["paused"])
        with self.serving(restart=True):
            self.assertTrue(self.get()["apps"][0]["paused"])
            self.request(APP + "resume", 204, "POST", body=b"{}")
            self.assertEqual(self.read("paused.json"), [])
            self.assertFalse(self.get()["apps"][0]["paused"])
            gate = threading.Event()
            self.r.fault["system/status"] = gate
            self.r.calls.clear()
            try:
                self.request(APP + "run", 202, "POST", body=b"{}")
                until(lambda: self.r.calls)
                run = self.get()["running"]
                self.assertTrue({"what", "app", "since"} <= run.keys())
                self.assertEqual(run["app"], "radarr")
                self.assertLess(abs(now() - run["since"]), 5)
                for op in ("run", "pause", "resume"):
                    self.request(APP + op, 409, "POST", body=b"{}")
            finally:
                gate.set()
            until(lambda: self.get()["running"] is None)
            self.assertEqual(self.lines()[-1]["trigger"], "manual")

    def test_scheduler_serializes_and_remembers_restart(self):
        gate = threading.Event()
        self.r.fault["system/status"] = gate
        self.s.fault["system/status"] = gate
        with self.serving(wait=False, extra=self.app("sonarr")):
            try:
                until(lambda: self.r.calls or self.s.calls)
                time.sleep(0.4)
                self.assertEqual(len(self.r.calls) + len(self.s.calls), 1)
                other = "sonarr" if self.r.calls else "radarr"
                self.request("/api/apps/" + other + "/run", 409, "POST", body=b"{}")
            finally:
                gate.set()
            until(
                lambda: (
                    all((self.state / f"status-{a}.json").exists() for a in ("radarr", "sonarr"))
                    and self.get()["running"] is None
                ),
                20,
            )
            self.assertEqual([x["trigger"] for x in self.lines() if x["kind"] == "cycle"], ["scheduled"] * 2)
            self.assertTrue(self.read("schedule.json"))
            self.cfg.write_text(self.cfg.read_text().replace("every_minutes = 17", "every_minutes = 99"))
            self.assertEqual(next(x for x in self.get()["apps"] if x["app"] == "radarr")["every_minutes"], 17)
        self.r.calls.clear()
        self.s.calls.clear()
        with self.serving(restart=True):
            time.sleep(3)
            self.assertFalse(self.r.calls or self.s.calls)

    def test_spares_slow_deadline_and_clean_term(self):
        with ExitStack() as peers:
            with self.serving():
                silent, slow, late = [peers.enter_context(self.connect()) for _ in range(3)]
                for byte in b"GET /":
                    slow.sendall(bytes([byte]))
                    time.sleep(0.1)
                start = time.monotonic()
                self.request("/health")
                self.assertLess(time.monotonic() - start, 0.5)
                time.sleep(1.5)
                late.sendall(b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n")
                self.assertTrue(late.recv(99).startswith(b"HTTP/1.1 200"))
                time.sleep(4)
                self.assertEqual(silent.recv(99), b"")
                try:
                    while slow.recv(1024):
                        pass
                except ConnectionResetError:
                    pass
                for _ in range(80):
                    peers.enter_context(self.connect())
                start = time.monotonic()
                self.request("/health")
                self.assertLess(time.monotonic() - start, 1)
            with self.assertRaises(ConnectionRefusedError):
                self.connect().close()
