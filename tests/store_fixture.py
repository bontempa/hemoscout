"""Independent SQLite reader and timestamp fixture editor. Disposable states only."""
from contextlib import closing
import hashlib
import json
import sqlite3

DB = 'store/records.sqlite'
SECTIONS = {'events.jsonl': 'events', 'searches.jsonl': 'searches',
            'review.json': 'reviews', 'tidy-queue.json': 'queue'}


def rows(state, section):
    with closing(sqlite3.connect((state / DB).as_uri() + '?mode=ro', uri=True)) as db:
        return [json.loads(r[0]) for r in db.execute(
            'SELECT payload FROM records WHERE section=? ORDER BY id', (section,))]


def replace(state, section, items):
    with closing(sqlite3.connect((state / DB).as_uri() + '?mode=rw', uri=True)) as db, db:
        db.execute('DELETE FROM records WHERE section=?', (section,))
        if section == 'queue':
            db.execute("DELETE FROM records WHERE section='retries'")
            for mark in items[0].pop('marks', []):
                db.execute("INSERT INTO records(section,app,payload) VALUES('retries',?,?)",
                           (mark['key'].split(':')[0], json.dumps(mark)))
            items[0]['marks'] = []
        for item in items:
            db.execute('INSERT INTO records(section,app,payload) VALUES(?,?,?)',
                       (section, item.get('app', ''), json.dumps(item)))
        digest = hashlib.sha256()
        for record in db.execute('SELECT section,app,payload FROM records ORDER BY id'):
            for value in record:
                raw = value.encode()
                digest.update(f'{len(raw)}:'.encode() + raw)
        stamp = (state / 'store.version').read_text() + ':' + digest.hexdigest()
        db.execute('UPDATE snapshot SET stamp=?', (stamp,))
