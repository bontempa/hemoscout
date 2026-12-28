"""Real curl, disposable loopback destinations only."""
import json
import secrets
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fake_arr import Case, HOST, movie, now
from outcomes_test import history
from tidy_test import queued, warning


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        srv = self.server
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        srv.posts.append((self.headers, body))
        srv.started.set()
        srv.resume.wait(5)
        self.send_response(srv.code if self.path == srv.route else 404)
        self.end_headers()
        if srv.code >= 400:
            self.wfile.write(srv.route.encode())  # A hostile receiver echoes the secret.


class Notifications(Case):
    def setUp(self):
        super().setUp()
        srv = self.receiver = ThreadingHTTPServer((HOST, 0), Receiver)
        srv.route = "/" + secrets.token_hex(18) + "?key=fixture"
        srv.posts = []
        srv.code = 204
        srv.started = threading.Event()
        srv.resume = threading.Event()
        srv.resume.set()
        threading.Thread(target=srv.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.addCleanup(srv.resume.set)
        self.address = self.root / "destination"
        self.address.write_text(f"http://{HOST}:{srv.server_port}{srv.route}\n")
        self.address.chmod(0o600)
        (self.root / "curl").symlink_to(shutil.which("curl"))
        self.settings()

    def settings(self, kind="json", on="problem review import", job="", **kw):
        section = f"[notify]\nkind = {kind}\non = {on}\nurl_file = {self.address}\n"
        self.configure(extra=section + job, **kw)

    def private(self, raw):
        if self.receiver.route[1:].split("?")[0].encode() in raw:
            self.fail("notification secret leaked")

    def finish(self, *args, **kw):
        result = super().finish(*args, **kw)
        self.private("".join(result).encode())
        for path in self.state.rglob("*"):
            if path.is_file():
                self.private(path.read_bytes())
        return result

    def messages(self):
        return [json.loads(body) for _, body in self.receiver.posts]

    def test_test_command_and_private_arguments(self):
        self.receiver.resume.clear()
        proc = self.spawn("notify-test")
        try:
            self.assertTrue(self.receiver.started.wait(4))
            children = Path(f"/proc/{proc.pid}/task/{proc.pid}/children").read_text().split()
            self.assertTrue(children)
            args = b"".join(Path(f"/proc/{pid}/cmdline").read_bytes() for pid in [proc.pid, *children])
            self.private(args)
            self.assertIn(b"--config\0-\0", args)
            self.assertIn(b"--max-time\x0010\x00", args)
        finally:
            self.receiver.resume.set()
        self.finish(proc)
        msg, = self.messages()
        self.assertEqual(set(msg), {"event", "title", "lines", "version", "at"})
        self.assertEqual(msg["event"], "test")
        self.assertLessEqual(abs(now() - msg["at"]), 10)
        self.assertIn(msg["version"], self.cli("--version")[0])
        self.receiver.code = 403
        self.cli("notify-test", code=1)
        self.address.write_text(self.address.read_text() + 'url = "file:///invalid"')
        self.cli("notify-test", code=1)
        self.assertEqual(len(self.receiver.posts), 2)
        self.address.unlink()
        self.cli("notify-test", code=1)

    def test_cycles_across_restarts_filter_dry_and_delivery_failure(self):
        self.r.fault["system/status"] = 500
        self.settings(on="review")
        for _ in range(2):
            self.cli("run", "radarr", code=1)
        self.settings(live="no")
        self.cli("run", "radarr", code=1)
        self.settings()
        self.cli("run", "radarr", "--dry-run", code=1)
        self.cli("run", "radarr", code=1)
        self.r.fault.clear()
        self.cli("run", "radarr")
        self.r.fault["system/status"] = 500
        self.cli("run", "radarr", code=1)
        self.cli("check", code=(0, 1))
        self.assertFalse(self.receiver.posts)
        self.receiver.code = 500
        for _ in range(2):
            self.cli("run", "radarr", code=1)
        self.r.fault.clear()
        for _ in range(2):
            self.cli("run", "radarr")
        self.assertEqual([(m["event"], m["title"]) for m in self.messages()],
                         [("problem", "radarr cycle failed"), ("problem", "radarr cycle recovered")])

    def test_damaged_state_and_missing_curl_do_not_break_jobs(self):
        self.settings("ntfy", job="[tidy health]\napps = radarr\nlive = yes\n")
        self.state.mkdir(mode=0o700, exist_ok=True)
        state = self.state / "notify.json"
        state.write_text("broken")
        state.chmod(0o600)
        self.r.data["health"] = [warning("Low space")]
        self.cli("tidy", "health")
        self.assertEqual(state.read_text(), "broken")
        self.assertFalse(self.receiver.posts)
        state.unlink()
        self.cli("tidy", "health")
        headers, _ = self.receiver.posts[0]
        self.assertEqual((headers["Priority"], headers["Tags"]), ("4", "warning"))
        (self.root / "curl").unlink()
        self.r.data["health"] = []
        self.cli("tidy", "health")
        self.cli("notify-test", code=1)
        self.assertEqual(len(self.receiver.posts), 1)

    def test_health_and_check_independent(self):
        self.settings(job="[tidy health]\napps = radarr\nlive = yes\n")
        self.r.data["health"] = [warning("Low space")]
        self.cli("tidy", "health", "--dry-run")
        self.assertFalse(self.receiver.posts)
        for _ in range(2):
            self.cli("tidy", "health")
            self.cli("check")
        self.r.data["health"] = []
        self.cli("tidy", "health")
        self.cli("check")
        self.assertEqual([m["title"] for m in self.messages()], ["radarr health failed", "radarr health recovered"])
        saved = self.state / "tidy-health.json"
        saved.write_text(json.dumps(dict(json.loads(saved.read_text()), checked=now() - 1800)))
        (self.state / "schedule.json").write_text(json.dumps([dict(what="tidy", app="health", at=now()-900)]))
        self.cli("check", code=1)
        self.cli("check", code=1)
        self.cli("tidy", "health")
        self.cli("check")
        self.assertEqual([m["title"] for m in self.messages()[2:]],
                         ["Scheduled tidy health failed", "Scheduled tidy health recovered"])

    def test_review_discord_and_ntfy(self):
        job = "[tidy queue]\napps = radarr\nlive = yes\n"
        self.settings("discord", job=job)
        self.r.data["queue"] = [queued(i, title="*Étoile*\r\n@everyone [x](y)") for i in range(1, 14)]
        self.cli("tidy", "queue", "--dry-run")
        self.assertFalse(self.receiver.posts)
        for _ in range(2):
            self.cli("tidy", "queue")
        msg, = self.messages()
        self.assertEqual(msg["allowed_mentions"], {"parse": []})
        embed, = msg["embeds"]
        lines = embed["description"].splitlines()
        self.assertEqual(len(lines), 11)
        self.assertEqual(lines[-1], "and 3 more")
        self.assertIn(r"\*Étoile\*  @everyone \[x\]\(y\)", lines[0])
        self.settings("ntfy", job=job)
        self.r.data["queue"].extend([queued(15), queued(16, title='Étoile "blue" \\n')])
        self.cli("tidy", "queue")
        self.assertEqual(len(self.receiver.posts), 2)
        headers, body = self.receiver.posts[-1]
        self.assertEqual(headers.get_all("Content-Type"), ["text/plain; charset=utf-8"])
        self.assertEqual((headers["Title"], headers["Priority"], headers["Tags"]), ("Downloads need review", "3", "eyes"))
        self.assertEqual(body, 'radarr #15: Polar Kite 15\nradarr #16: Étoile "blue" \\n')

    def test_only_first_verified_import(self):
        self.settings(arr_root="/library", library_root=self.root)
        self.r.data["wanted/missing"] = [movie(42)]
        self.cli("run", "radarr")
        self.r.data["wanted/missing"] = []
        self.r.data["history"] = [history(42, "grabbed"), history(42, "downloadFolderImported", importedPath="/library/item.mkv")]
        self.cli("run", "radarr")
        self.assertFalse(self.receiver.posts)
        (self.root / "item.mkv").write_bytes(b"fixture")
        probe = self.root / "ffprobe"
        streams = [{"codec_type": "video"}, {"codec_type": "audio", "channels": 2}]
        probe.write_text("#!/bin/sh\necho '" + json.dumps({"streams": streams}) + "'\n")
        probe.chmod(0o700)
        for _ in range(2):
            self.cli("run", "radarr")
        msg, = self.messages()
        self.assertEqual((msg["event"], msg["lines"]), ("import", ["radarr: movie #42 (missing)"]))
