"""Only local state and the stand-in server from fake_arr."""
import json
import sqlite3
import threading
import fcntl
from contextlib import closing

from fake_arr import Case, event, search, movie, until
from store_fixture import DB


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
        self.assertEqual(self.r.writes + self.s.writes, [])
        with closing(sqlite3.connect(self.state / DB)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("SELECT count(*) FROM records").fetchone(), (8,))
        self.assertEqual(self.read('tidy-queue.json')['last_hook'], 100)
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        self.assertEqual(self.query('searches'), self.ledger()[::-1])
        (self.state / 'searches.jsonl').write_text('')
        self.cli('history', 'events', code=1)
        self.cli('run', 'radarr', code=1)
        self.assertFalse(self.r.calls)

    def test_malformed_input_rolls_back_all_sections(self):
        self.seed([search(1)])
        self.seed([dict(job='other')], 'tidy-queue.json')
        self.cli('history', 'searches', code=1)
        self.assertFalse((self.state / DB).exists())
        self.assertFalse((self.state / 'store.version').exists())
        self.seed([dict(job='queue')], 'tidy-queue.json')
        self.assertEqual(len(self.query('searches')), 1)
        self.assertFalse(self.r.calls)

    def test_lock_corruption_and_absence_never_fall_back(self):
        self.r.data['wanted/missing'] = [movie(2)]
        self.seed([search(1)])
        first = self.query('searches')
        path = self.state / DB
        with closing(sqlite3.connect(path)) as db:
            db.execute('BEGIN EXCLUSIVE')
            self.cli('history', 'searches', code=1)
            self.cli('run', 'radarr', code=1)
        self.assertEqual(self.query('searches'), first)
        saved = path.read_bytes()
        for raw in (b'broken database', b'', None):
            if raw is None:
                path.unlink()
            else:
                path.write_bytes(raw)
            self.cli('history', 'searches', code=1)
            self.cli('run', 'radarr', code=1)
        self.assertFalse(self.r.calls)
        path.write_bytes(saved)
        path.chmod(0o600)
        self.assertEqual(self.query('searches'), first)
        (self.state / 'store.version').unlink()
        self.cli('run', 'radarr', code=1)
        self.assertFalse(self.r.calls)

    def test_lock_after_fetch_prevents_reservation_and_post(self):
        self.r.data['wanted/missing'] = [movie(2)]
        gate = threading.Event()
        self.r.fault['wanted/missing'] = gate
        proc = self.spawn('run', 'radarr')
        try:
            until(lambda: any(x[1] == 'wanted/missing' for x in self.r.calls))
            with closing(sqlite3.connect(self.state / DB)) as db:
                db.execute('BEGIN EXCLUSIVE')
                gate.set()
                self.finish(proc, 1)
        finally:
            gate.set()
        self.commands([])
        self.assertEqual(self.query('searches'), [])
        with (self.state / 'store/lock').open() as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.cli('run', 'radarr', code=1)
        self.commands([])
        self.cli('run', 'radarr')
        self.commands([2])
        self.assertFalse((self.state / 'searches.jsonl').exists())
        self.assertFalse((self.state / 'events.jsonl').exists())

    def test_private_and_bounded(self):
        self.assertEqual(self.query("events"), [])
        dbdir = self.state / "store"
        self.assertEqual(dbdir.stat().st_mode & 0o777, 0o700)
        self.assertEqual((dbdir / "records.sqlite").stat().st_mode & 0o777, 0o600)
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
        saved = (self.state / DB).read_bytes()
        for sql in ("DELETE FROM records WHERE id=1", "UPDATE records SET payload='null'",
                    "UPDATE records SET app='other'", "DROP TABLE records"):
            with closing(sqlite3.connect(self.state / "store/records.sqlite")) as db:
                db.execute(sql)
                db.commit()
            self.cli("history", "searches", code=1)
            self.cli("run", "radarr", code=1)
            self.assertFalse(self.r.calls)
            (self.state / DB).write_bytes(saved)
            self.assertEqual(self.query("searches", "radarr"), expected)

    def test_private_database_rejects_aliases_and_unsafe_modes(self):
        self.seed([search(9)])
        self.query("searches")
        path = self.state / "store/records.sqlite"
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

    def test_append_digest_matches_full_checksum_and_rolls_back(self):
        import hashlib
        self.r.data["wanted/missing"] = [movie(2)]
        self.seed([search(1)])
        self.seed([event(0)], "events.jsonl")
        self.assertEqual(self.query("searches"), self.ledger())
        path = self.state / DB
        marker = (self.state / "store.version").read_text()

        def expected(db):
            digest = hashlib.sha256()
            for row in db.execute("SELECT section,app,payload FROM records ORDER BY id"):
                for value in row:
                    raw = value.encode("utf-8")
                    digest.update(f"{len(raw)}:".encode() + raw)
            return marker + ":" + digest.hexdigest()

        with closing(sqlite3.connect(path)) as db:
            before = db.execute("SELECT count(*) FROM records").fetchone()[0]
            self.assertEqual(db.execute("SELECT stamp FROM snapshot").fetchall(), [(expected(db),)])
        self.cli("run", "radarr")
        self.commands([2])
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("SELECT stamp FROM snapshot").fetchall(), [(expected(db),)])
            after = db.execute("SELECT count(*) FROM records").fetchone()[0]
        self.assertGreater(after, before)
        events, searches = self.query("events"), self.query("searches")
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TRIGGER refuse_append_seal BEFORE DELETE ON snapshot "
                       "BEGIN SELECT RAISE(ABORT, 'fixture abort'); END")
            db.commit()
        self.r.writes.clear()
        self.r.before.clear()
        self.r.data["wanted/missing"] = [movie(3)]
        self.cli("run", "radarr", code=1)
        self.assertEqual(self.r.writes, [])
        self.assertEqual(self.query("events"), events)
        self.assertEqual(self.query("searches"), searches)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM records").fetchone()[0], after)
            self.assertEqual(db.execute("SELECT stamp FROM snapshot").fetchall(), [(expected(db),)])
            db.execute("DROP TRIGGER refuse_append_seal")
            db.commit()
        self.r.data["wanted/missing"] = [movie(3)]
        self.cli("run", "radarr")
        self.commands([3])
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("SELECT stamp FROM snapshot").fetchall(), [(expected(db),)])
        self.assertNotEqual(self.query("events"), events)

    def test_trigger_pruning_append_reseals_actual_rows(self):
        import hashlib
        self.r.data["wanted/missing"] = [movie(2)]
        original = event(0)
        self.seed([original], "events.jsonl")
        self.assertEqual(self.query("events"), [original])
        path = self.state / DB
        marker = (self.state / "store.version").read_text()

        def expected(db):
            digest = hashlib.sha256()
            for row in db.execute("SELECT section,app,payload FROM records ORDER BY id"):
                for value in row:
                    raw = value.encode("utf-8")
                    digest.update(f"{len(raw)}:".encode() + raw)
            return marker + ":" + digest.hexdigest()

        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TRIGGER prune AFTER INSERT ON records WHEN new.id>1 "
                       "BEGIN DELETE FROM records WHERE id=1; END")
            db.commit()
        self.cli("run", "radarr")
        self.commands([2])
        events = self.query("events")
        self.assertNotIn(original, events)
        self.assertGreater(len(events), 0)
        with closing(sqlite3.connect(path)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("SELECT stamp FROM snapshot").fetchall(), [(expected(db),)])
