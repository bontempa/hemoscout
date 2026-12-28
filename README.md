# <img src="docs/logo.svg" width="42" alt=""> hemoscout

hemoscout asks your media apps to search for missing releases and upgrades, a few at a time.

[![CI](https://github.com/bontempa/hemoscout/actions/workflows/ci.yml/badge.svg)](https://github.com/bontempa/hemoscout/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/bontempa/hemoscout)](https://github.com/bontempa/hemoscout/releases)
[![Image](https://img.shields.io/badge/ghcr.io-hemoscout-blue)](https://github.com/bontempa/hemoscout/pkgs/container/hemoscout)
[![MIT licence](https://img.shields.io/badge/licence-MIT-green)](LICENSE)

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
      - "127.0.0.1:8877:8877"
    environment:
      TZ: UTC
      HEMOSCOUT_HOSTS: hemoscout
    volumes:
      - ./config:/config
    read_only: true
    tmpfs:
      - /tmp:mode=1777,size=32m
    security_opt:
      - no-new-privileges:true
    restart: unless-stopped
```

Run `docker compose up -d hemoscout`. Open [the page](http://127.0.0.1:8877/) on the Docker host and choose a password. **Keep setup private:** whoever reaches the page first can set it. For a remote server, use [a tunnel or private proxy](docs/install.md).

1. Choose **Add your first app**. Enter its address and API key from **Settings → General** in the media app.
2. On a shared Docker network use `http://radarr:7878`, not `localhost`. Test the connection and save in **Preview only**.
3. Check the proposed searches in Activity. When the list and limits look right, edit the app, select **Send searches** and save.

## What you get

- Missing and below-cutoff searches for Radarr, Sonarr, Lidarr, Readarr and Whisparr v2 and v3. Search individual items or group by season, artist or author where supported.
- Optional searches above cutoff and import tracking for Radarr and Sonarr. File verification needs a separate `ffprobe` installation.
- A waiting list with reasons, activity history, notifications and a read-only dashboard key.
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

## Credit

[Houndarr](https://github.com/av1155/houndarr) inspired the limited search passes. hemoscout is an independent implementation based on public documentation. It contains no Houndarr code.

## Licence

[MIT](LICENSE)
