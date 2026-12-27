# Dashboard and scheduler

Run one `hemoscout serve` per state directory. On Linux, `serve` needs `/proc` and permission to create private files in its state directory. It never contacts a media app itself. It invokes its own executable for one job at a time.

## Access

Create the parent directory first, then run `hemoscout new-token /absolute/path/to/token`. This creates a private file without overwriting anything or printing the token. Give the `[server]` section a `token_file` pointing there. The default address is `http://127.0.0.1:8877/`. Sign in with the contents of the file, not its path. For a user service, see [the sample unit](../contrib/hemoscout.service).

Keep plain HTTP on loopback or a trusted network. For remote use, terminate HTTPS at a reverse proxy, preserve the Host header and set `secure_cookie = yes`. For a DNS alias set `allow_hosts` to the extra hostnames without ports. IP addresses, localhost and the machine name are accepted automatically. The proxy must not rewrite the browser’s Origin.

The page shell, `/health` and `/version` are public. API calls require the `hemoscout` session cookie or an `Authorization: Bearer …` header. Sessions expire after 12 hours, when displaced by newer sessions (32 maximum), at sign-out or on restart. Every POST, including `/login` and `/logout`, needs `Content-Type: application/json` and `X-Hemoscout: 1`. When present, Origin must match Host. The body limit is 4096 bytes. To revoke a token, create a fresh file, update the settings and restart.

### Without a password on one network

`passwordless_lan = IFACE/PREFIX` in `[server]` replaces `token_file`, with `bind` set to this machine's private IPv4 address on that interface. **Everyone on that network can then see the page and run, pause or resume searches.** Linux checks each connection: it must arrive on that interface from an address inside the prefix (16 to 30), so VPN, container and other networks are refused. Only the exact `http://ADDRESS:PORT` works, not a machine name, and proxies are refused. Every POST must also come from the page itself, so another website cannot trigger actions. On the machine itself only `http://127.0.0.1:PORT/health` answers.

### The same page over Tailscale

With `passwordless_lan` set, `tailscale_bind` (this machine's Tailscale IPv4 address), `tailscale_name` (its full MagicDNS name, optional) and `tailscale_devices` (up to 16 device addresses) open the page to those devices only, at `http://MACHINE:PORT` or the address. Other devices on the tailnet are refused. Linux checks that each connection arrived on `tailscale0`; a listed address arriving on another interface is refused. Tailscale may start later or restart without affecting this. The Host, Origin and proxy rules above apply here too.

## What the numbers mean

- **Run now** starts a manual cycle. It ignores search hours and the schedule pause, but not the search limits. **Pause** affects future automatic starts; it does not cancel a run. Actions return 409 while a child is busy.
- The app figures come from the most recent cycle. The hourly limit totals enabled passes; any uncapped pass makes that total unlimited. Each pass still has its own limits under Settings. **Waiting** on a card counts cooldowns; the Waiting tab also lists other reasons an item was skipped.
- The 14-day chart counts `searched` events in UTC days, not previews or failed attempts. Its history is limited by event retention. Other timestamps use the browser’s local time.
- Activity is newest first. Enter a title fragment and press Enter to narrow the display. Letters must appear in order but may have gaps. This filter never changes automatic selection or queue decisions. `GET /api/events` accepts `app`, `kind`, `action`, `title` (case-insensitive fuzzy match on event labels, at most 128 UTF-8 bytes), `limit` (1–200, default 50) and an exclusive Unix-second `before`. To continue across a timestamp shared by several rows, use `before` one second after that timestamp and `skip` the number already shown in that second.
- The scheduler records starts in `schedule.json` before dispatch so restarting does not immediately repeat a run. An app is due on first start, then after `every_minutes` from its last start. Each configured housekeeping job defaults to 30 minutes. Pauses persist in `paused.json`. Run results come from the child’s state files, never its raw stdout or stderr.
- Settings take effect after restart. Children read an unlinked, private snapshot of the startup settings. The token is also read at startup. App keys are separate files read by individual jobs.

## Disposable browser fixture

From the checkout, after building `./hemoscout`, run `python3 docs/preview.py /path/to/new-folder` with a **new** scratch path. The script creates fictional state, a fresh token and settings for `127.0.0.1:18933`. It creates no app credentials. Do not add any. Use only when the two loopback ports 18933 and 18959 are unused.

```sh
./hemoscout --config /path/to/new-folder/settings --state /path/to/new-folder serve
```

Check both themes, the long app name, filtered activity, Load more, and 2,000 waiting entries under `series`. The last app previews searches. Running it without credentials should report failure. Stop the test server and discard the fixture after testing. Python is only for generating this test data.
