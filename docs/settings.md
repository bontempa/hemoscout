# Configure searches and access

Use **Settings** to add an app or change its limits. For file management, start from [the example](../contrib/hemoscout.example.conf). The container reads `/config/hemoscout.conf`. Restart after editing it.

Put each `key = value` on its own line. A `#` starts a comment. Use `yes` or `no` for switches. Omit unused settings rather than leaving values blank. Don’t repeat a key or section. Use absolute paths as seen inside the container.

The page writes `apps.conf` beside the main file. It takes effect on save, except for jobs already running. Keep a given app or notification section in only one file. The page can display but not edit sections in the main file. Keep both files and all secrets private (mode `0600`, directory `0700`).

## Apps

Use up to 16 names, each 1 to 32 lowercase letters, digits or hyphens. Keep names stable because they identify search history. Example for Sonarr:

```ini
[app shows]
type = sonarr
url = http://sonarr:8989
key_file = /config/keys/shows.key
live = no
missing_batch = 1
missing_per_hour = 2
hours = 22:00-06:00
```

| Key | Default | Meaning |
|---|---|---|
| `type` | required | `radarr`, `sonarr`, `lidarr`, `readarr`, `whisparr` (v2) or `whisparr3` (v3) |
| `url` | required | HTTP or HTTPS address including any base path, without credentials, query or API endpoint |
| `key_file` | required | File with the API key alone or the app’s `config.xml`. The page uses `keys/NAME.key`. |
| `verify_tls` | yes | Check the HTTPS certificate. Disabling this puts the key at risk. |
| `live` | no | Send search commands instead of recording previews |
| `every_minutes` | 30 | Minutes between scheduled starts, 1 to 525600 |
| `hours` | always | Local windows separated by spaces or commas. Start included, end excluded. Midnight crossings work. If an interval ends outside a window, the run waits for the next opening. |
| `queue_limit` | 0 | Skip at this queue size, up to 10000. Zero disables the check. |
| `order` | random | `random` or `oldest` |
| `only_tags` | none | Require at least one listed tag. Separate labels with spaces or commas. |
| `skip_tags` | none | Exclude matching tags even if included above |
| `grace_hours` | 6 | Wait after release, 0 to 8760 hours |
| `hot_window_hours` | 0 | Use shorter retries for recent releases, up to 8760 hours. Zero disables this. |
| `hot_every_hours` | 2 | Retry interval during that window, 1 to 8760 hours |
| `series_window` | 5 | Sonarr series to inspect per upgrade cycle, 1 to 100 |
| `outcomes` | yes | Compare live attempts with Radarr or Sonarr history |
| `adaptive` | no | Allow delays and ordering based on [outcomes](outcomes.md) |
| `library_root` | none | Local directory for optional file verification. Like `adaptive`, requires outcomes and Radarr or Sonarr. |
| `arr_root` | same as `library_root` | Library directory in the app’s import events. Requires `library_root`. |

## Search passes

Missing looks for released items without files. Cutoff targets files below your quality cutoff. Upgrade looks for improvements even above cutoff, only in Radarr and Sonarr.

| Missing | Cutoff | Upgrade | Defaults in that order | Meaning |
|---|---|---|---|---|
| `missing` | `cutoff` | `upgrade` | yes, no, no | Enable this pass |
| `missing_batch` | `cutoff_batch` | `upgrade_batch` | 2, 1, 1 | Commands per cycle, 1 to 250 (upgrade: 1 to 5) |
| `missing_per_hour` | `cutoff_per_hour` | `upgrade_per_hour` | 4, 1, 1 | Commands in any 60 minutes, 0 to 10000. **Zero removes the cap.** |
| `missing_days` | `cutoff_days` | `upgrade_days` | 14, 21, 90 | Days before repeating, 0 to 3650 (upgrade: at least 7) |
| `missing_skip_tags` | `cutoff_skip_tags` | `upgrade_skip_tags` | none | Extra exclusions for this pass |
| `missing_group` | `cutoff_group` | not available | no, no | Search the season, artist or author |

Tags belong to the movie, series, artist or author. Grouping works for Sonarr and Whisparr v2 seasons, Lidarr artists and Readarr authors. A group uses one command and its cooldown covers the items in it. Season zero never gets a season search. When monitored episodes have yet to air, the worker searches aired gaps individually.

## Server

These are parser defaults for `[server]`, **not** the starter file. `init` listens on `0.0.0.0:8877`, sets password and widget key paths, and enables page edits. Keep access private until you choose a password.

| Key | Default | Meaning |
|---|---|---|
| `bind`, `port` | `127.0.0.1`, `8877` | Listen address and port (1 to 65535) |
| `password_file` | unset | Argon2id hash file. If configured but missing, the page offers password setup. |
| `token_file` | unset | Full access token for sign-in or bearer requests. Can coexist with a password. |
| `api_key_file` | unset | Separate [widget and metrics key](api.md), not a login |
| `web_settings` | no | Let signed-in visitors edit apps and notifications |
| `allow_hosts` | no extras | Additional accepted hostnames without ports, separated by spaces or commas |
| `secure_cookie` | no | Send cookies only over HTTPS |
| `url_base` | root | Path such as `/hemoscout` without a trailing slash (up to 64 characters) |
| `proxy_header`, `trusted_proxies` | unset | Identity header and trusted peer addresses or ranges. [Set both together](reverse-proxy.md). |
| `passwordless_lan` | unset | Interface and prefix such as `eth0/24`. Grants access to the whole [private network](dashboard.md#without-a-password-on-one-network). |
| `tailscale_bind`, `tailscale_name`, `tailscale_devices` | unset | Optional listener address, full DNS name and allowed device addresses for that mode |

`HEMOSCOUT_HOSTS` adds comma-separated names to `allow_hosts`. Set `HEMOSCOUT_LOG_JSON=1` for JSON startup and scheduler warnings on standard error. For `TZ`, `PUID`, `PGID` and `UMASK`, see [installation](install.md).

## Notifications

In `[notify]` set `kind` to `discord`, `ntfy` or `json`. Put the destination address in a private file and set `url_file` to its path. Set `on` to one or more of `problem review import`. The page uses `keys/notify.url`. See [notification examples](notifications.md).

## Housekeeping

Omit a section to disable the job. Each section takes `apps` (names separated by commas or spaces, otherwise all compatible apps), `every_minutes` (default 30) and its own `live` (default `no`). Test with `tidy queue --dry-run`, substituting the job name. **Live rules can delete downloads or library files.** The [annotated example](../contrib/tidy.example.conf) shows matching rules and file formats.

### `[tidy queue]`

- `remove`, `remove.radarr`, `remove.sonarr`: delete completed downloads matching case-sensitive message fragments separated by `|`.
- `remove_if_file`, `blocklist`: Radarr rules. The first requires a library file. The second deletes, blocklists and requests a replacement. If the replacement request is not confirmed, Needs you keeps a follow-up even after the download leaves the queue. Check Radarr before searching manually, then mark the review `handled` with `hemoscout review KEY handled`.
- `import_by_id` (no), `id_message` (`matched to series by ID`): retry a Sonarr import with one file, one episode and no rejections.
- `review_after_minutes` (60): wait before flagging unresolved items. `hook` runs a command without a shell. `hook_argument_file` adds one argument. Don’t use it for secrets: process arguments can be visible.

### `[tidy health]`

- `prowlarr`: additional HTTP address and key file separated by a space. `ignore` filters warnings. `client_messages` and `indexer_message` select warning text. The example shows the defaults for those two patterns.
- `quiet`: local time windows to hold client warnings and skip resets.
- `reset_indexers` (no), `container.NAME`, `database.NAME`: stop the named container, clear indexer backoff in its database and restart it. At most two attempts per app per rolling day. Requires Docker CLI and sqlite3 outside the stock image. Don’t mount a Docker socket into hemoscout.

### `[tidy lists]`

- `tag` selects Radarr movies. `except_tag` protects a subset. `max_removals` (25) stops changes if too many match.
- `languages` lists allowed languages. `genres`, `keywords`, `studios` and `overview` reject genres, keywords, studio fragments and overview prefixes. `keyword_except` and `overview_except` exempt genres from their respective rules.
- `soft_keywords` requires a genre in `soft_genres` and none in `soft_except`. Separate content matches with `|` and languages with spaces. These content rules can delete files.
- `min_year` (0) and `released_only` (no) only remove movies without files. `held_file.NAME` imports a list of temporary exclusions for later release.
