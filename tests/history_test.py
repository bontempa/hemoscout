"""Only local state and the stand-in server from fake_arr."""
import json
import sqlite3
from contextlib import closing

from fake_arr import Case, event, search


class History(Case):
    def query(self, *args):
        return json.loads(self.cli("history", *args)[0])

    def test_migrate_reopen_and_refresh(self):
        repeated = search(7)
        self.seed([repeated, repeated, search(7, live=False)])
        self.seed([event(1, kind="queue", action="done", reason="blocklist")], "events.jsonl")
        review = dict(key="radarr:abc", qid=7, downloadId="abc", app="radarr", messages=[],
                      title="O'Brien", first_seen=1, triggers=2, last_trigger=100, status="human",
                      note="not a command", marked_at=123)
        self.seed([[review]], "review.json")
        mark = dict(key="sonarr:xyz", at=88)
        self.seed([dict(job="queue", marks=[mark, mark], last_hook=100)], "tidy-queue.json")
        before = {p: p.read_bytes() for p in self.state.iterdir()}
        for _ in range(2):
            self.assertEqual(self.query("searches"), self.ledger()[::-1])
            self.assertEqual(self.query("reviews"), [review])
            self.assertEqual(self.query("retries", "sonarr"), [mark, mark])
            self.assertEqual(self.query("events"), self.lines())
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        self.assertEqual(self.query("reviews", "' OR 1=1 --"), [])
        self.assertEqual(self.query("retries", "radarr"), [])
        self.cli("review", "radarr:abc", "handled", "keep me")
        self.assertEqual(self.query("reviews"), self.read("review.json"))
        self.seed([repeated])
        self.assertEqual(self.query("searches"), [repeated])
        self.assertEqual(self.r.writes + self.s.writes, [])
        with closing(sqlite3.connect(self.state / "history/index.sqlite")) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("SELECT count(*) FROM records").fetchone(), (5,))

    def test_failure_rolls_back_and_does_not_control_search(self):
        self.seed([search(1)])
        first = self.query("searches")
        path = self.state / "history/index.sqlite"
        self.seed([search(2), "{bad"])
        self.assertEqual(self.cli("history", "searches", code=1)[0], "")
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual([json.loads(r[0]) for r in db.execute("SELECT payload FROM records")], first)
            db.execute("BEGIN EXCLUSIVE")
            self.seed([search(3)])
            self.assertEqual(self.cli("history", "searches", code=1)[0], "")
        self.assertEqual(self.query("searches"), self.ledger())
        path.write_bytes(b"broken database")
        self.assertEqual(self.cli("history", "searches", code=1)[0], "")
        self.cli("run", "radarr")
        self.assertEqual(self.r.writes, [])
        path.unlink()
        self.assertEqual(self.query("searches"), self.ledger())

    def test_private_and_bounded(self):
        self.assertEqual(self.query("events"), [])
        dbdir = self.state / "history"
        self.assertEqual(dbdir.stat().st_mode & 0o777, 0o700)
        self.assertEqual((dbdir / "index.sqlite").stat().st_mode & 0o777, 0o600)
        dbdir.chmod(0o755)
        self.cli("history", "events", code=1)
        dbdir.chmod(0o700)
        review = self.state / "review.json"
        review.touch()
        self.cli("history", "reviews", code=1)
        review.unlink()
        review.symlink_to(self.root / "absent")
        self.cli("history", "reviews", code=1)
        review.unlink()
        with (self.state / "events.jsonl").open("wb") as f:
            f.truncate(33554433)
        self.cli("history", "events", code=1)

    def test_snapshot_rows_are_checked_even_when_sources_are_unchanged(self):
        self.seed([search(3), search(4)])
        expected = self.query("searches")
        for sql in ("DELETE FROM records WHERE id=1", "UPDATE records SET payload='null'",
                    "UPDATE records SET app='other'", "DROP TABLE records"):
            with closing(sqlite3.connect(self.state / "history/index.sqlite")) as db:
                db.execute(sql)
                db.commit()
            self.assertEqual(self.query("searches", "radarr"), expected)

    def test_private_database_rejects_aliases_and_unsafe_modes(self):
        self.seed([search(9)])
        self.query("searches")
        path = self.state / "history/index.sqlite"
        saved = path.read_bytes()
        for mode in (0o644, 0o660, 0o700):
            path.chmod(mode)
            self.assertEqual(self.cli("history", "searches", code=1)[0], "")
            self.assertEqual(path.stat().st_mode & 0o777, mode)
        path.chmod(0o600)
        alias = self.root / "external"
        alias.hardlink_to(path)
        self.cli("history", "searches", code=1)
        path.unlink()
        path.symlink_to(alias)
        self.cli("history", "searches", code=1)
        self.assertEqual(alias.read_bytes(), saved)
        path.unlink()
        alias.rename(path)
        self.assertEqual(self.query("searches"), self.ledger())

    def test_filtered_limit(self):
        self.seed([event(i) for i in range(203)] + [event(300, app="sonarr")], "events.jsonl")
        self.assertEqual(self.query("events", "radarr"), self.lines()[-2:-202:-1])
        self.assertEqual(self.query("events", "sonarr"), self.lines()[-1:])
        self.cli("history", "unknown", code=2)
