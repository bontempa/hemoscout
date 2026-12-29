# <img src="docs/logo.svg" width="42" alt=""> hemoscout

Schedule backlog searches for Radarr, Sonarr, Lidarr, Readarr and Whisparr. Set a search budget and preview the backlog before sending any searches.

[![CI](https://github.com/bontempa/hemoscout/actions/workflows/ci.yml/badge.svg)](https://github.com/bontempa/hemoscout/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/bontempa/hemoscout)](https://github.com/bontempa/hemoscout/releases)
[![Image](https://img.shields.io/badge/ghcr.io-hemoscout-blue)](https://github.com/bontempa/hemoscout/pkgs/container/hemoscout)
[![MIT licence](https://img.shields.io/badge/licence-MIT-green)](LICENSE)

[Hemo Suite](https://github.com/bontempa/hemo-suite) · [Hemodock](https://github.com/bontempa/hemodock) · [Hemofiles](https://github.com/bontempa/hemofiles) · [HemoGate](https://github.com/bontempa/hemogate) · [Hemoscout](https://github.com/bontempa/hemoscout) · [Hemovane](https://github.com/bontempa/hemovane)

[Start with Docker Compose](#start-with-docker-compose) · [How search limits work](#how-limits-work)

![Overview with example libraries, recent searches and waiting counts](docs/overview.png)

## Why search again?

Radarr and Sonarr watch feeds for new posts. If you add an older series today, the releases you want might already have left those feeds. Searching every episode at once can use up your indexer allowance. Instead, set a budget and let hemoscout work through the backlog.

## Start with Docker Compose

Save this as `compose.yaml`, or add the `hemoscout` service to the Compose project that runs your media apps:

```yaml
services:
  hemoscout:
    image: ghcr.io/bontempa/hemoscout:1
    ports:
      - "8877:8877"
    environment:
      TZ: Etc/UTC
    volumes:
      - ./config:/config
    read_only: true
    tmpfs:
      - /tmp:mode=1777,size=32m
    security_opt:
      - no-new-privileges:true
    restart: unless-stopped
```

Run `docker compose up -d hemoscout`, open `http://YOUR-SERVER:8877` and choose a password straight away. The first password can only be chosen from a private network address, but anyone on that network could get there before you.

1. Choose **Add your first app**. Enter its address and API key from **Settings → General** in the media app.
2. On a shared Docker network use `http://radarr:7878`, not `localhost`. Test the connection and save in **Preview only**.
3. Check the proposed searches in Activity. When the list and limits look right, edit the app, select **Send searches** and save.

## What you get

- One small program: a 35 MB image that used about 9 MB of memory with six apps connected. No telemetry, no accounts, no database server.
- Missing and below-cutoff searches for Radarr, Sonarr, Lidarr, Readarr and Whisparr v2 and v3. Search individual items or group by season, artist or author where supported.
- Optional searches above cutoff and import tracking for Radarr and Sonarr. File verification needs a separate `ffprobe` installation.
- A waiting list that says why each item waits, a history of every search, and messages through Discord, ntfy or a webhook.
- A [Homepage](https://gethomepage.dev/) widget, Prometheus metrics, sign-in through your reverse proxy and sub-path support.
- Optional queue, health and import-list jobs, configured separately in a file.

![App settings with example values](docs/settings.png)

## How limits work

1. Preview reads the app but sends no search commands.
2. Each pass has its own batch size, rolling hourly cap and cooldown.
3. The worker records an attempt on disk before sending it. If the write fails, it stops.
4. Failed attempts still count across restarts. Keep the same `/config` directory.
5. Housekeeping has separate live switches. Some rules **delete files** even if searches are in preview.

## How it differs

[Radarr](https://radarr.video/) and [Sonarr](https://sonarr.tv/) still decide what to grab and import. [Prowlarr](https://prowlarr.com/) manages indexers. hemoscout schedules searches through the media apps, not directly against indexers. One search command can cause several indexer requests.

Like [Houndarr](https://github.com/av1155/houndarr), hemoscout schedules limited searches. It pairs a preview and a persistent search record with optional queue review and file checks. The two tools have separate settings and histories. [Switching from Houndarr](docs/coming-from-houndarr.md) explains how to avoid overlapping searches.

## Settings and guides

The page saves apps and notifications. For server access and housekeeping, edit `hemoscout.conf`. Records live in an embedded SQLite-format file. You don’t need a database server.

- [Install, update and back up](docs/install.md) · [Upgrade from JSON](docs/migration.md) · [Build and test](CONTRIBUTING.md)
- [All settings](docs/settings.md) · [Dashboard and scheduler](docs/dashboard.md) · [Backlog and imports](docs/outcomes.md)
- [Notifications](docs/notifications.md) · [API, Homepage and Prometheus](docs/api.md) · [Reverse proxies](docs/reverse-proxy.md)
- [Troubleshooting](docs/troubleshooting.md) · [FAQ](docs/faq.md) · [Report a security issue](SECURITY.md)

## Build and release

Follow the [build instructions](CONTRIBUTING.md) to compile with the pinned Blood toolchain. CI tests native Linux amd64 and arm64 builds, runs the Docker smoke test on both, and checks the [fictional dashboard](docs/preview.py) in Chromium on amd64. To repeat the browser test with `playwright-core` and its Chromium installed, run `bash .github/scripts/browser.sh`.

A pushed `vX.Y.Z` tag must match the package, executable and changelog. After CI passes, the release workflow publishes the tested multi-architecture image and the standalone `hemoscout-linux-amd64` and `hemoscout-linux-arm64` binaries. Download both binaries and `SHA256SUMS` into one directory and run `sha256sum -c SHA256SUMS` to verify them.

## Credit

[Houndarr](https://github.com/av1155/houndarr) inspired the limited search passes. hemoscout is an independent implementation based on public documentation. It contains no Houndarr code.

## Licence

[MIT](LICENSE)
