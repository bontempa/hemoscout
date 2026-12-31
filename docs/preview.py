"""Fictional dashboard for screenshots and interaction tests. Never enter real secrets.

python3 docs/preview.py [--first-run] [--base /demo] [--port 18933]
One shared, in-memory session. No files written and no outbound requests.
Any demo password of 10+ characters or nonempty token works.
"""
import argparse
import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
VERSION = '1.0.1'
TITLES = ['A Map of Hollow Comets', 'Kilnlight Harbour · S02E07', 'Postcards from Eridane',
          'Ferry to Copper Nine · S01E03', 'The Thirteenth Sundial', 'Meadow Circuit · S03E11',
          'Orbits of the Lemon Sea', 'Blackbird Tram · S02E02', 'Antenna for a Paper Town',
          'The Cloudwell Papers · S01E08', 'Nine Lanterns for Saffron', 'Saltwind Radio · S04E01']


def page():
    def part(file, name):
        source = (ROOT / (file + '.blood')).read_text()
        return source.split('const ' + name + ': str = r##"', 1)[1].split('"##', 1)[0]
    return (part('page', 'SHELL') + part('hemocore/ui', 'STYLE') + part('hemocore/ui', 'SCRIPT')
            + part('style', 'STYLE') + part('page', 'CONTENT') + part('client_wasm', 'CLIENT_WASM')
            + part('script', 'SCRIPT'))


def settings():
    return dict(editable=True, apps=list(apps.values()), notify=notify,
                setup=dict(password=True, token=True, proxy=False, api_key=True, has_api_key=has_key))


def snapshot(a, i, now):
    name = a['name']
    limits = {p: dict(on=a.get(p, p == 'missing'), batch=a.get(p+'_batch', b),
                      cap=a.get(p+'_per_hour', c), cooldown_days=a.get(p+'_days', d))
              for p, b, c, d in [('missing', 2, 4, 14), ('cutoff', 1, 1, 21), ('upgrade', 1, 1, 90)]}
    checked = runs.get(name, 0)
    sent = sum(e['app']==name and e['action']=='searched' and e['at']>now-3600 for e in events)
    if not args.first_run:
        sent = [8, 5, 0][i % 3] if a['live'] else 0
    missing = [182, 1248, 63][i % 3]
    return dict(app=name, kind=a['type'], live=a['live'], checked=checked, ok=True,
                paused=name in paused, missing=missing, cutoff=[39, 112, 8][i % 3],
                waiting=[94, 720, 31][i % 3], searched_hour=sent,
                next=(checked or now)+a.get('every_minutes', 30)*60, limits=limits,
                coverage=[dict(kind='Missing', inspected=50, total=missing, unit='items',
                               unevaluated=missing-50, cooldown=12, eligible=now+3600, estimate=7200)] if checked else [],
                every_minutes=a.get('every_minutes', 30))


def overview():
    now = int(time.time())
    tidy = [dict(job=j, live=j!='lists', checked=now-600, ok=True, summary=s)
            for j, s in [('Queue', 'No stalled downloads'), ('Health', 'All checks passed'),
                         ('Lists', 'No changes')]] if not args.first_run else []
    days = [dict(app=a['name'], day=(now//86400-day)*86400,
                 searched=(2+(day*17+i*13) % 31) if a['live'] and not args.first_run else 0)
            for day in reversed(range(14)) for i, a in enumerate(apps.values())]
    if args.first_run:
        for entry in days:
            entry['searched'] = sum(e['app']==entry['app'] and e['action']=='searched'
                                    and entry['day']<=e['at']<entry['day']+86400 for e in events)
    return dict(version=VERSION, now=now, apps=[snapshot(a, i, now) for i, a in enumerate(apps.values())],
                days=days, tidy=tidy, running=None)


def event(name, label, at, kind='missing', trigger='scheduled'):
    live = apps[name]['live']
    return dict(app=name, kind=kind, label=label, at=at, trigger=trigger,
                action='searched' if live else 'would-search',
                reason=('Below quality cutoff' if kind=='cutoff' else 'Missing file') if live else 'Preview only')


def get(path, q):
    if path == '/api/overview':
        data = overview()
        if q.get('ui') == '1': data['review'] = []
        return data
    if path == '/api/review': return []
    if path == '/api/settings': return settings()
    if path == '/api/settings/test': return dict(running=False, ok=True, message=message)
    if path.startswith('/api/waiting/'):
        return [dict(kind='missing', label=t, reason='Cooldown', until=int(time.time())+300*i)
                for i, t in enumerate(TITLES, 1)]
    if path == '/api/events':
        rows = [e for e in events if all(not q.get(k) or e[k]==q[k] for k in ('app','kind','action'))
                and q.get('title','').lower() in e['label'].lower() and e['at'] < int(q.get('before', 2**40))]
        rows = rows[int(q.get('skip', 0)):]
        limit = int(q.get('limit', 50))
        return dict(events=rows[:limit], more=len(rows)>limit)


def post(path, data):
    global notify, has_key, message
    if path == '/api/settings/apps':
        name = data['name']
        if not re.fullmatch('[a-z0-9-]{1,32}', name): raise ValueError('Invalid app name.')
        if not data.pop('key', '') and apps.get(name, {}).get('url') != data['url']:
            raise ValueError('Enter the API key for this address.')
        apps[name] = dict(data, managed='page', has_key=True)
    elif path.startswith('/api/settings/apps/') and path.endswith('/delete'):
        name = path.split('/')[4]
        apps.pop(name, None); runs.pop(name, None); paused.discard(name)
    elif path == '/api/settings/notify':
        notify = dict(kind=data['kind'], on=data['on'], has_url=True, managed='page')
    elif path == '/api/settings/notify/delete':
        notify = dict(kind='', on=[], has_url=False, managed='none')
    elif path == '/api/settings/api-key':
        has_key = data['action']=='create'
        return dict(key='fictional-demo-key-not-for-real-use') if has_key else {}
    elif path == '/api/settings/password': return {}
    elif path in ('/api/settings/test', '/api/settings/notify/test'):
        message = data['type'].capitalize()+' answered (demo).' if 'type' in data else 'Test sent (demo).'
        return dict(running=True)
    elif path.startswith('/api/apps/'):
        name, action = path.split('/')[3:]
        if action == 'pause': paused.add(name)
        elif action == 'resume': paused.discard(name)
        elif action == 'run':
            runs[name] = int(time.time())
            events.insert(0, event(name, TITLES[0], runs[name], trigger='manual'))
        return {}
    else: return None
    return settings()


class PreviewServer(ThreadingHTTPServer):
    # Browser polling and sign-in refresh can open several connections at once.
    request_queue_size = 32


class Preview(BaseHTTPRequestHandler):
    def reply(self, data, status=200, html=False):
        body = (data if html else json.dumps(data)).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'text/html; charset=utf-8' if html else 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        wasm = " 'wasm-unsafe-eval'" if html else ''
        self.send_header('Content-Security-Policy', f"default-src 'none'; script-src 'unsafe-inline'{wasm}; style-src 'unsafe-inline'; img-src data:; connect-src 'self'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        global setup, signed
        u = urlsplit(self.path)
        if not u.path.startswith(args.base+'/'): return self.reply({}, 404)
        path = u.path[len(args.base):]
        if self.command=='GET':
            if path=='/': return self.reply(page(), html=True)
            if path=='/api/session':
                return self.reply(dict(signed_in=signed, setup=setup, methods=['password','token'], proxy=False, version=VERSION))
            if not signed: return self.reply({}, 401)
            result = get(path, {k:v[0] for k,v in parse_qs(u.query).items()})
            status = 200
        else:
            if self.headers.get('X-Hemoscout')!='1': return self.reply({}, 403)
            try:
                data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                if path=='/setup' and setup and len(data.get('password',''))>=10:
                    setup, signed = False, True
                    return self.reply({}, 201)
                if path=='/login' and not setup:
                    signed = bool(data.get('token') or len(data.get('password',''))>=10)
                    return self.reply({}, 200 if signed else 401)
                if path=='/logout':
                    signed = False
                    return self.reply({})
                if not signed: return self.reply({}, 401)
                result = post(path, data)
                status = 202 if path.endswith('/test') else 200
            except (KeyError, TypeError, ValueError):
                return self.reply(dict(error='Check the demo settings and try again.'), 400)
        self.reply(result, status if result is not None else 404)

    do_POST = do_GET


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=18933)
    parser.add_argument('--base', default='')
    parser.add_argument('--first-run', action='store_true')
    args = parser.parse_args()
    args.base = args.base.rstrip('/')
    setup, signed = args.first_run, not args.first_run
    apps, events, runs, paused = {}, [], {}, set()
    notify = dict(kind='', on=[], has_url=False, managed='none')
    has_key, message = False, ''
    if not setup:
        now = int(time.time())
        for i, (name, kind, port) in enumerate([('cinema','radarr',7878), ('series','sonarr',8989), ('archive','radarr',7878)]):
            apps[name] = dict(name=name, type=kind, live=i!=2, url=f'http://{name}:{port}',
                              has_key=True, managed='page', every_minutes=30, cutoff=True,
                              missing_per_hour=9, cutoff_per_hour=3)
            runs[name] = now-125*(i+1)
        for i in range(72):
            name = 'archive' if i%7==2 else ['cinema','series'][i%2]
            events.append(event(name, TITLES[i%len(TITLES)], now-125-i*267, 'cutoff' if i%4==3 else 'missing'))
        events[:0] = [dict(app='series', kind='missing', label='Paper Moon Circuit', at=now-60,
                           trigger='scheduled', action='error', reason='Search command timed out'),
                      dict(app='', kind='queue', label='', at=now-90, trigger='scheduled',
                           action='error', reason='Queue could not be read')]
    PreviewServer(('127.0.0.1', args.port), Preview).serve_forever()
