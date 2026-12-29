# Dashboard and scheduler

Run one `hemoscout serve` per state directory. On Linux, `serve` needs `/proc` and permission to create private files in its state directory. It never contacts a media app itself. It invokes its own executable for one job at a time.

## Access

The [starter installation](install.md) offers password setup. **Settings** lets you change the password and manage apps, notifications and a read-only API key. A file-managed app appears read-only. Server and housekeeping rules stay in the main file.

For token access, create the parent directory and run `hemoscout new-token /absolute/path/to/token`. This writes a private file without overwriting it or printing the token. Point `token_file` in `[server]` at that path. Sign in with its contents. To rotate, create another token, update the path and restart.

Keep plain HTTP on loopback or a trusted network. See [reverse proxies](reverse-proxy.md) for HTTPS and identity headers, and [the API](api.md) for sessions and automation.

### Without a password on one network

`passwordless_lan = IFACE/PREFIX` in `[server]` replaces `token_file`, with `bind` set to this machine's private IPv4 address on that interface. **Everyone on that network can then see the page and run, pause or resume searches.** Linux checks each connection: it must arrive on that interface from an address inside the prefix (16 to 30), so VPN, container and other networks are refused. Only the exact `http://ADDRESS:PORT` works, not a machine name, and proxies are refused. Every POST must also come from the page itself, so another website cannot trigger actions. On the machine itself only `http://127.0.0.1:PORT/health` answers.

### The same page over Tailscale

With `passwordless_lan` set, `tailscale_bind` (this machine's Tailscale IPv4 address), `tailscale_name` (its full MagicDNS name, optional) and `tailscale_devices` (up to 16 device addresses) open the page to those devices only, at `http://MACHINE:PORT` or the address. Other devices on the tailnet are refused. Linux checks that each connection arrived on `tailscale0`; a listed address arriving on another interface is refused. Tailscale may start later or restart without affecting this. The Host, Origin and proxy rules above apply here too.

## What the numbers mean

- **Run now** starts a manual cycle. It ignores search hours and the schedule pause, but not the search limits. **Pause** affects future automatic starts; it does not cancel a run. Actions return 409 while a child is busy.
- The app figures come from the most recent cycle. The hourly limit totals enabled passes; any uncapped pass makes that total unlimited. Each pass still has its own limits under Settings. **Waiting** on a card counts cooldowns; the Waiting tab also lists other reasons an item was skipped.
- The 14-day chart counts `searched` events in UTC days, not previews or failed attempts. Its history is limited by event retention. Other timestamps use the browser’s local time.
- Activity is newest first. Choose **Errors** under **All actions** to see failures, and narrow by app or kind (for example, **queue** for queue housekeeping). Enter a title fragment and press Enter to narrow the display. Letters must appear in order but may have gaps. **Clear filters** resets all four filters and returns to the newest unfiltered page. These filters never change automatic selection or queue decisions.
- `GET /api/events` accepts `app`, `kind`, `action`, `title` (case-insensitive fuzzy match on event labels, at most 128 UTF-8 bytes), `limit` (1–200, default 50) and an exclusive Unix-second `before`. To continue across a timestamp shared by several rows, use `before` one second after that timestamp and `skip` the number already shown in that second.
- The scheduler records starts in `schedule.json` before dispatch so restarting does not immediately repeat a run. An app is due on first start, then after `every_minutes` from its last start. Each configured housekeeping job defaults to 30 minutes. Pauses persist in `paused.json`. Run results come from the child’s state files, never its raw stdout or stderr.
- Restart after editing the main file. Page saves apply immediately to new jobs. A running job keeps its settings snapshot. App keys live in separate files.
