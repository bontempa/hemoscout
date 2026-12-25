"""Build a disposable, fictional snapshot for browser tests, never a live setup."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

os.umask(0o077)
root = Path(sys.argv[1]).resolve()
root.mkdir(mode=0o700)
now = int(time.time())
apps = ['cinema', 'series', 'experimental-archive-long-name-1']
jobs = ['queue', 'health', 'lists']

def save(name, data):
    (root / name).write_text(json.dumps(data))

subprocess.run(['./hemoscout', 'new-token', root / 'token'], check=True)
settings = f'[server]\nport = 18933\ntoken_file = {root}/token\n'
for i, app in enumerate(apps):
    kind = 'sonarr' if i == 1 else 'radarr'
    settings += (f'[app {app}]\ntype = {kind}\nurl = http://127.0.0.1:18959\n'
                 f'key_file = {root}/absent\nlive = {"no" if i == 2 else "yes"}\n'
                 'every_minutes = 120\ncutoff = yes\nmissing_per_hour = 9\ncutoff_per_hour = 3\n')
    save(f'status-{app}.json', dict(app=app, kind=kind, live=i != 2, checked=now-125*(i+1),
         ok=True, missing=[182, 140285, 8][i], cutoff=[39, 931, 0][i], waiting=[94, 2000, 3][i],
         searched_hour=[8, 12, 1][i]))
    save(f'waiting-{app}.json', [dict(item=k, kind='missing', label='Paper Moons · '+str(k),
         reason='Cooldown' if k else 'Not released', until=now+300*k if k else 0)
         for k in range([94, 2000, 3][i])])
for job, summary in zip(jobs, ['2 downloads need review', 'All checks passed', 'No changes']):
    settings += f'[tidy {job}]\napps = cinema\nevery_minutes = 120\n'
    save(f'tidy-{job}.json', dict(job=job, checked=now-600, ok=True, summary=summary))
(root / 'settings').write_text(settings)
save('schedule.json', [dict(what='run' if name in apps else 'tidy', app=name, at=now-125*(k+1))
                       for k, name in enumerate(apps+jobs)])
save('review.json', [dict(app='cinema', key='preview-'+str(k), qid=k, downloadId='',
    first_seen=now-3600, status='pending', title=name, messages=['Choose the correct edition.'])
    for k, name in enumerate(['Antenna House', 'Lake of Glyphs · '+'X'*130])])
with (root / 'events.jsonl').open('w') as stream:
    for day in reversed(range(14)):
        for i, app in enumerate(apps[:2]):
            for k in range(2+(day*17+i*13)%31):
                print(json.dumps(dict(at=now-day*86400-800, app=app, kind='missing',
                      action='searched', label='Orchard of Glass · '+str(k), item=k,
                      reason='Missing file', trigger='scheduled')), file=stream)
    print('invalid line', file=stream)
    print(json.dumps(dict(at=now-10, app=apps[-1], kind='upgrade', action='would-search',
          label='<img src=x> · '+'W'*130, reason='Log only')), file=stream)
