"""python3 tests/fake_engine.py PATH_TO_BINARY (loopback only)."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, value, code=200):
        if self.path == '/api/v3/movie':
            value[0]['overview'] = 'x' * 7_000_000
        if self.path.startswith('/api/v3/episode?'):
            value[0]['overview'] = 'x' * 6_600_000
        body = json.dumps(value).encode()
        self.send_response(code)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        path = url.path.removeprefix('/api/v3')
        gets.append(self.path)
        if path == '/system/status':
            self.send({'version': '9.0'})
        elif path == '/queue':
            page = parse_qs(url.query)['page'][0]
            records = [{'movieId': 1, 'episodeId': 1}] if page == '2' else []
            self.send({'totalRecords': 101, 'records': records})
        elif path == '/wanted/missing':
            self.send({'totalRecords': 8, 'records': [dict(
                id=i, title=f'Item {i}', tags=[4], isAvailable=True,
                series={'title': 'TV', 'tags': [4]}) for i in range(1, 9)]})
        elif path == '/wanted/cutoff':
            self.send({'totalRecords': 1, 'records': [dict(id=11, title='Below')]})
        elif path == '/tag':
            self.send([{'label': 'Allowed', 'id': 4}], 503 if fail_tags else 200)
        elif path == '/series':
            self.send([dict(id=i, title='Show', monitored=True) for i in [8, 9]])
        elif path == '/episode':
            i = int(parse_qs(url.query)['seriesId'][0])
            self.send([dict(id=i+10, monitored=True, hasFile=True,
                            episodeFile={'qualityCutoffNotMet': False})])
        elif path == '/movie':
            self.send([dict(id=11, monitored=True, hasFile=True),
                       dict(id=9, monitored=True, hasFile=True,
                            movieFile={'qualityCutoffNotMet': True}),
                       dict(id=10, monitored=True, hasFile=True,
                            movieFile={'qualityCutoffNotMet': False})])
        else:
            self.send({}, 404)

    def do_POST(self):
        assert self.path == '/api/v3/command'
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        field = {'EpisodeSearch': 'episodeIds', 'MoviesSearch': 'movieIds'}[body['name']]
        item, = body[field]
        reserved = json.loads(history.read_text().splitlines()[-1])
        assert reserved['live'] and reserved['item'] == item
        posts.append(item)
        if block:
            reached.set()
            release.wait(10)
            return
        self.send({}, 500 if fail_post else 201)


def settings(extra='', live='yes', kind='radarr'):
    config.write_text(f'''[app test]
type = {kind}
url = http://127.0.0.1:{http.server_port}
key_file = {root}/key
live = {live}
order = oldest
missing_per_hour = 3
{extra}
''')
    posts.clear()
    gets.clear()


def run(*args, code=0):
    p = subprocess.run(cmd + list(args or ('run', 'test')), capture_output=True,
                       text=True, timeout=10)
    assert p.returncode == code, (args, p.returncode, p.stdout, p.stderr)
    return p.stdout


for port in range(18900, 18930):
    try:
        http = ThreadingHTTPServer(('127.0.0.1', port), Fake)
        break
    except OSError:
        continue
else:
    raise RuntimeError('no free fake engine port')
threading.Thread(target=http.serve_forever, daemon=True).start()
with http, tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    config, state = root/'settings', root/'state'
    history = state/'searches.jsonl'
    (root/'key').write_text('f' * 24)
    cmd = [sys.argv[1], '--config', config, '--state', state]
    posts, gets = [], []
    fail_tags = fail_post = block = False
    reached, release = threading.Event(), threading.Event()
    settings()
    run('run', 'test', '--dry-run')
    assert not posts and not history.exists()
    settings(live='no')
    assert 'would-search' in run() and not posts
    assert not json.loads(history.read_text().splitlines()[0])['live']
    settings('only_tags = allowed')
    run()
    assert posts == [2, 3] and sum('/queue?' in g for g in gets) == 2
    run()
    run()
    assert posts == [2, 3, 4]
    assert json.loads(run('status', '--json'))[0]['searched_hour'] == 3
    assert 'test' in run('status')
    assert state.stat().st_mode & 0o777 == 0o700
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in state.iterdir())
    history.unlink()
    settings('queue_limit = 101')
    assert 'download queue 101/101' in run() and not posts
    settings('skip_tags = denied')
    fail_tags = True
    run(code=1)
    assert not posts and not json.loads(run('status', '--json'))[0]['ok']
    fail_tags = False
    settings('missing_batch = 3')
    fail_post = True
    run(code=1)
    assert posts == [2, 3]
    fail_post = False
    run()
    assert posts == [2, 3, 4]
    history.unlink()
    settings()
    state.chmod(0o500)
    try:
        if os.geteuid() != 0:
            run(code=1)
    finally:
        state.chmod(0o700)
    if os.geteuid() != 0:
        history.write_text('{')
        history.chmod(0o400)
        run(code=1)
        assert not posts
        history.unlink()
    history.mkdir()
    run(code=1)
    assert not posts
    history.rmdir()
    # Linux dnotify stops our own child on the first write in the state
    # directory: after the journal append, before the command can be sent.
    arm = """
import fcntl, os, signal, sys
fd = os.open(sys.argv[5], os.O_RDONLY | os.O_DIRECTORY)
os.set_inheritable(fd, True)
fcntl.fcntl(fd, fcntl.F_SETOWN, os.getpid())
fcntl.fcntl(fd, fcntl.F_SETSIG, signal.SIGSTOP)
fcntl.fcntl(fd, fcntl.F_NOTIFY, fcntl.DN_MODIFY)
os.execv(sys.argv[1], sys.argv[1:])
"""
    p = subprocess.Popen([sys.executable, '-c', arm, *cmd, 'run', 'test'])
    try:
        for _ in range(500):
            pid, status = os.waitpid(p.pid, os.WNOHANG | os.WUNTRACED)
            if pid:
                assert os.WIFSTOPPED(status) and os.WSTOPSIG(status) == signal.SIGSTOP
                break
            time.sleep(0.01)
        else:
            raise AssertionError('child did not stop on journal append')
        assert not posts and json.loads(history.read_text())['item'] == 2
    finally:
        p.kill()
        p.wait()
    run()
    assert posts == [3, 4]
    settings()
    # Also exercise recovery with a missing final newline.
    s = dict(app='test', kind='missing', at=int(time.time()), item=2)
    history.write_text(json.dumps(dict(s, live=True)))
    run()
    assert posts == [3, 4]
    assert [json.loads(row)['item'] for row in history.read_text().splitlines()] == [2, 3, 4]
    history.unlink()
    settings()
    data = root/'import'
    data.write_text(json.dumps(dict(s, at=s['at']-14*86400)) + '\n')
    assert '1 searches added' in run('import-searches', data)
    assert '0 searches added' in run('import-searches', data)
    for bad in [dict(s, kind='other'), dict(s, app='other')]:
        data.write_text(json.dumps(bad))
        run('import-searches', data, code=2)
    run()
    assert posts == [2, 3]
    history.unlink()
    settings(kind='sonarr')
    block = True
    p = subprocess.Popen(cmd + ['run', 'test'], stdout=subprocess.PIPE)
    try:
        assert reached.wait(5)
    finally:
        p.kill()
        p.wait()
        block = False
        release.set()
    run()
    assert posts == [2, 3, 4]
    settings('missing = no\nupgrade = yes\nseries_window = 1\nupgrade_per_hour = 0', kind='sonarr')
    run()
    run()
    assert posts == [18, 19]
    settings('missing = no\nupgrade = yes\nupgrade_per_hour = 0')
    run()
    assert posts == [10] and any('/wanted/cutoff?' in p for p in gets)
    settings('missing = no\ncutoff = yes')
    assert 'searched' in run() and posts == [11]
    settings()
    old = dict(s, live=True, at=1)
    history.write_text((json.dumps(old)+'\n') * 20001 + 'bad\n')
    events = state/'events.jsonl'
    event = json.loads(events.read_text().splitlines()[0])
    events.write_text(json.dumps(dict(event, at=1))+'\n'+(json.dumps(event)+'\n')*20001)
    run()
    assert posts == [2, 3] and len(history.read_text().splitlines()) < 10
    run()
    assert posts == [2, 3]
    assert len(events.read_text().splitlines()) == 20000
    # Unreadable lines use up the cap for one hour, not for ever.
    settings()
    history.write_text('bad\n' * 3)
    run()
    assert not posts
    rows = [json.loads(line) for line in history.read_text().splitlines()]
    history.write_text(''.join(json.dumps(dict(r, at=r.get('at', 0) - 3600)) + '\n' for r in rows))
    run()
    assert posts == [2, 3], posts
    # A run without a free slot must not move on to the next show.
    settings('missing = no\nupgrade = yes\nseries_window = 1\nupgrade_batch = 1\nupgrade_per_hour = 1', kind='sonarr')
    history.unlink()
    (state/'rotation-test.json').unlink(missing_ok=True)
    run()
    first = list(posts)
    run()
    assert len(first) == 1 and posts == first
    rows = [json.loads(line) for line in history.read_text().splitlines()]
    history.write_text(''.join(json.dumps(dict(r, at=r['at'] - 3600)) + '\n' for r in rows))
    run()
    assert len(posts) == 2 and posts[0] != posts[1], posts
    # An import keeps the older search of the same hour in the count.
    settings()
    now = int(__import__('time').time())
    row = dict(s, live=True, kind='missing', item=900)
    history.write_text(json.dumps(dict(row, at=now - 1800)) + '\n')
    data.write_text(json.dumps(dict(row, at=now - 60)) + '\n')
    run('import-searches', data)
    run()
    assert len(posts) == 1, posts
    settings()
    (state/'paused.json').write_text('["test"]')
    run('run', 'test', '--scheduled')
    assert not gets and not posts
    print('fake engine checks passed')