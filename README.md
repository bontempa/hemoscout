# hemoscout

hemoscout asks Radarr and Sonarr to search for missing or upgradable items, a few at a time, within limits you set. It can also tidy the download queue, report health warnings and keep import lists in check. It is a single program of about 1.4 MB written in [Blood](https://github.com/anomalyco/blood), with a command line and a web page. There is no database.

![The overview page: one card per app, searches per day and housekeeping](docs/overview.png)

(Example values.)

## Why limits matter

Radarr and Sonarr mostly notice new posts. Older gaps stay open until something searches for them, and searching for everything at once can use up an indexer's daily allowance. hemoscout has three separate passes, each with its own batch size, hourly limit and waiting time per item:

- **missing**: released items without a file.
- **cutoff**: items below the quality you chose.
- **upgrade**: items that already meet it, in case a better release has appeared. Off by default.

Each search is saved to disk before it is sent, so a crash cannot repeat it. If it cannot be saved, nothing is sent. A failed search still counts.

**Nothing is sent until you write `live = yes`.** Until then hemoscout records what it would have done.

## Build

You need Blood 0.0.23, Clang 16 or newer, and LLD. hemoscout runs on Linux.

```sh
blood pkg fetch
blood test
blood build hemoscout.main --release -o ./hemoscout
```

Set `BLOOD_CPU=generic` when building for an older processor than your own.

## Start

1. Copy [the example settings](contrib/hemoscout.example.conf) to `~/.config/hemoscout/hemoscout.conf` and edit them.
2. Create the page's access token: `hemoscout new-token ~/.config/hemoscout/token`
3. Try one cycle without sending anything: `hemoscout run movies --dry-run`
4. Start the page and scheduler: `hemoscout serve`, then open http://127.0.0.1:8877 and sign in with the token in that file.

[contrib/hemoscout.service](contrib/hemoscout.service) runs it as a systemd user service. [docs/dashboard.md](docs/dashboard.md) covers the page, remote access and the API.

## Command line

| Command | Effect |
|---|---|
| `serve` | web page and scheduler |
| `run APP [--dry-run]` | one search cycle now; the limits still apply |
| `tidy queue\|health\|lists [--dry-run]` | one housekeeping job |
| `check` | print problems that changed since the last check |
| `status [--json]` | the state of each app |
| `review [KEY handled\|human\|pending [NOTE]]` | downloads that need a decision |
| `import-searches FILE` | load searches made by another tool, one JSON object per line |
| `new-token FILE` | write a random access token to a new private file |

`--config FILE` and `--state DIR` pick other locations. The exit code is 0 for success, 1 for failure and 2 for a wrong command line or settings file.

Set `HEMOSCOUT_LOG_JSON=1` before starting `serve` to send startup and scheduler
warning messages to stderr as JSON with redacted details. This does not change
activity records, API responses, or CLI output. The default is plain text.

## Local history (optional)

`hemoscout history events|searches|reviews|retries [APP]` refreshes a private
SQLite snapshot and prints up to 200 matching rows as JSON, last file entry
first. For example, `hemoscout history retries sonarr` lists the saved import
attempts, including repeated reservations for the same download. `reviews`
shows current decisions and hook counters, `events` includes queue actions and
search results, and `searches` includes preview and live reservations.

The first query creates `history/index.sqlite` under the state directory using
Blood's `bsqlite`. Later calls refresh changed state under the normal writer
lock. This is a snapshot, **not an archive**: source retention and compaction
apply. No requests, hooks, imports or replays occur. The scheduler and review
commands still use the original JSON files exclusively. Back those up, not the
index. Use a trusted state directory: `history/` must be owned by the running
user with mode 0700, and `index.sqlite` must be owned by that user with mode
0600, a regular file with one link. The command refuses unsafe files instead
of silently changing their permissions.

If a source is malformed or exceeds 32 MiB, or the database cannot be updated,
the command fails rather than serving stale data. To rebuild a damaged index,
move the whole `history` directory aside with no history commands running and
query again. Do not edit the database or open it with another writer.

## Search settings

Each `[app NAME]` section needs `type`, `url` and `key_file`. The address starts with `http://` and uses an IP address or `localhost`.

| Setting | Default | Meaning |
|---|---|---|
| `live` | `no` | send searches |
| `every_minutes` | 30 | time between cycles |
| `missing`, `cutoff`, `upgrade` | `yes`, `no`, `no` | switch a pass on or off |
| `PASS_batch` | 2, 1, 1 | searches per cycle; at most 5 for upgrades |
| `PASS_per_hour` | 4, 1, 1 | searches in any 60 minutes; 0 means no limit |
| `PASS_days` | 14, 21, 90 | wait before searching the same item again |
| `grace_hours` | 6 | wait after release |
| `hot_window_hours`, `hot_every_hours` | 0, 2 | search new releases more often for a while |
| `queue_limit` | 0 | skip the cycle when this many downloads are queued; 0 means never |
| `series_window` | 5 | Sonarr series looked at per upgrade cycle |
| `order` | `random` | or `oldest` |
| `hours` | always | for example `22:00-06:00`, local time |
| `only_tags`, `skip_tags` | none | choose items by tag |
| `outcomes` | `yes` | match live searches to recent Arr history |
| `adaptive` | `no` | allow conservative delays and success-based ordering |
| `library_root` | unset | trusted local media directory for optional read-only `ffprobe` verification |
| `arr_root` | same as `library_root` | library prefix in Arr import events |

See [Backlog and outcomes](docs/outcomes.md) for what counts as verified, what stays unknown, and how to enable probing. The Overview and `status --json` use saved results, not additional dashboard polls.

## Housekeeping

Each job is off until its section exists, and only reports until it says `live = yes`. See [contrib/tidy.example.conf](contrib/tidy.example.conf) for every setting.

- **`[tidy queue]`** handles finished downloads that Radarr or Sonarr refuses to import. You list the message texts that mean "delete" or "block and search again". Everything else waits for your decision. Deleting removes the downloaded files.
- **`[tidy health]`** reports health warnings. If you allow it, it clears an indexer lockout by stopping the app's container, resetting the lockout in its database and starting it again, at most twice a day. This needs `docker` and `sqlite3`.
- **`[tidy lists]`** removes movies that an import list added against your rules. It needs a tag that marks those movies. A language, genre or keyword match is deleted together with its files. If more movies match than `max_removals`, it removes none.

## Limits

- Plain HTTP only, both to the apps and for the page. Keep it on your own machine or network, or put an HTTPS proxy in front of the page.
- Sonarr searches are per episode, never per season.
- Settings are read at start; restart after a change.
- Tested with Radarr and Sonarr's v3 API. Lidarr, Readarr and Whisparr are not supported.

## Tests

`blood test` covers the rules. `python3 tests/run_all.py ./hemoscout` drives the built program against stand-in servers and takes just over a minute. Python is needed only for these tests.

## Credit

The idea of small, limited search passes comes from [Houndarr](https://github.com/av1155/houndarr) (AGPL-3.0), which supports more apps and has more features. hemoscout was written from Houndarr's public documentation and contains none of its code.

## Licence

MIT
