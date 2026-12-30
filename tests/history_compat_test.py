"""Open the frozen history written by Blood 0.0.25; no installed data is used.

To regenerate in this checkout, run:
  python3 -B tests/history_compat_test.py --capture /path/to/blood-0.0.25-built-hemoscout
"""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import unittest

from fake_arr import Case, event, search
from store_fixture import DB

FIXTURE = Path(__file__).resolve().parent / 'history-025'
EVENTS = [event(1, at=120, label='Fictional π'), event(2, at=120, label='Second record')]
SEARCHES = [search(7, at=119), search(8, at=120)]
REVIEW = dict(key='radarr:fictional', qid=7, downloadId='fictional', app='radarr', messages=[],
              title='Fictional review', first_seen=100, triggers=0, last_trigger=0,
              status='pending', note='', marked_at=0)


def checksum(db):
    digest = hashlib.sha256()
    for row in db.execute('SELECT section,app,payload FROM records ORDER BY id'):
        for value in row:
            raw = value.encode('utf-8')
            digest.update(f'{len(raw)}:'.encode() + raw)
    return digest.hexdigest()


def restore(fixture, state):
    shutil.copytree(fixture, state)
    state.chmod(0o700)
    (state / 'store').chmod(0o700)
    for file in state.rglob('*'):
        if file.is_file():
            file.chmod(0o600)


class HistoryCompatibility(Case):
    def capture(self):
        self.seed(EVENTS, 'events.jsonl')
        self.seed(SEARCHES)
        self.seed([[REVIEW]], 'review.json')
        self.cli('history', 'events')
        # A packaged fixture contains only durable state, not lock files or sidecars.
        (FIXTURE / 'store').mkdir(parents=True, exist_ok=True)
        for name in (DB, 'store.version', 'events.jsonl', 'searches.jsonl', 'review.json'):
            shutil.copyfile(self.state / name, FIXTURE / name)

    def assert_sealed(self):
        marker = (self.state / 'store.version').read_bytes()
        self.assertEqual(marker, (FIXTURE / 'store.version').read_bytes())
        with closing(sqlite3.connect(self.state / DB)) as db:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(), [('ok',)])
            expected = marker.decode() + ':' + checksum(db)
            self.assertEqual(db.execute('SELECT stamp FROM snapshot').fetchall(), [(expected,)])
            return expected

    def query(self, section):
        return json.loads(self.cli('history', section)[0])

    def test_old_fixture_under_concurrent_wal_and_restore(self):
        restore(FIXTURE, self.state)
        frozen = self.assert_sealed()
        self.assertEqual(self.query('events'), EVENTS[::-1])
        self.assertEqual(self.query('searches'), SEARCHES[::-1])
        with closing(sqlite3.connect(self.state / DB, isolation_level=None)) as writer:
            self.assertEqual(writer.execute('PRAGMA journal_mode=WAL').fetchone(), ('wal',))
            writer.execute('BEGIN IMMEDIATE')
            writer.execute("DELETE FROM records WHERE section='events'")
            self.assertTrue((self.state / (DB + '-wal')).is_file())
            self.assertEqual(self.query('events'), EVENTS[::-1])
            writer.rollback()
            writer.execute('BEGIN')
            writer.execute('SELECT count(*) FROM records').fetchone()
            self.cli('review', REVIEW['key'], 'handled', 'fixture update')
            self.assertGreater((self.state / (DB + '-wal')).stat().st_size, 32)
            prior, = writer.execute("SELECT payload FROM records WHERE section='reviews'").fetchone()
            self.assertEqual(json.loads(prior), REVIEW)
            self.assertEqual(self.query('reviews')[0]['status'], 'handled')
            writer.rollback()
        self.assertNotEqual(self.assert_sealed(), frozen)
        # A mismatched or missing authority must not replay the valid old journals.
        (self.state / DB).write_bytes(b'not a database')
        self.assertEqual(self.cli('history', 'events', code=1)[0], '')
        self.cli('run', 'radarr', code=1)
        self.assertFalse(self.r.calls)
        self.assertEqual((self.state / DB).read_bytes(), b'not a database')
        shutil.rmtree(self.state)
        restore(FIXTURE, self.state)
        self.assertEqual(self.query('reviews'), [REVIEW])
        self.assertEqual(self.query('events'), EVENTS[::-1])
        self.assertEqual(self.assert_sealed(), frozen)

    def test_old_fixture_rolls_back_late_seal_failure(self):
        restore(FIXTURE, self.state)
        frozen = self.assert_sealed()
        # The row replacement has already run when seal clears the old stamp.
        with closing(sqlite3.connect(self.state / DB)) as db:
            db.execute("CREATE TRIGGER refuse_seal BEFORE DELETE ON snapshot "
                       "BEGIN SELECT RAISE(ABORT, 'fixture abort'); END")
            db.commit()
        self.cli('review', REVIEW['key'], 'handled', 'must roll back', code=1)
        self.assertEqual(self.query('reviews'), [REVIEW])
        self.assertEqual(self.assert_sealed(), frozen)
        with closing(sqlite3.connect(self.state / DB)) as db:
            db.execute('DROP TRIGGER refuse_seal')
            db.commit()
        self.cli('review', REVIEW['key'], 'handled', 'retry')
        self.assertEqual(self.query('reviews')[0]['note'], 'retry')
        self.assertNotEqual(self.assert_sealed(), frozen)


if __name__ == '__main__':
    args = sys.argv[1:]
    if len(args) == 2 and args[0] == '--capture':
        Case.binary = str(Path(args[1]).resolve(strict=True))
        fixture = HistoryCompatibility()
        try:
            fixture.setUp()
            fixture.capture()
        finally:
            fixture.doCleanups()
    elif len(args) == 1:
        Case.binary = str(Path(args[0]).resolve(strict=True))
        unittest.main(argv=sys.argv[:1])
    else:
        sys.exit('usage: history_compat_test.py [--capture] BINARY')
