# Install and update hemoscout

Run one scheduler per state directory. Use local storage that supports locking and file permissions. You don’t need a media mount to search.

## Docker Compose

Use [compose.yaml](../compose.yaml) and run `docker compose up -d hemoscout`. Open `http://YOUR-SERVER:8877` and set a password of at least 10 characters straight away. Until you do, anyone on your network can. Setup refuses visitors from public addresses and anything a reverse proxy passes on, so do this step at the server's own address. Some Docker setups, such as rootless Docker or IPv6 through its built-in proxy, hide the visitor's address: on a server that faces the internet, use the tunnel below.

On a server that faces the internet, publish the port on loopback only (`127.0.0.1:8877:8877`) and open a tunnel from your computer, replacing the example SSH destination:

```sh
ssh -N -L 8877:127.0.0.1:8877 user@server.example.org
```

Then visit `http://127.0.0.1:8877/`. Use an [HTTPS proxy](reverse-proxy.md) for ongoing remote access.

If the apps run in a separate stack, join their network. Replace `media_default` with its actual Docker network name. Merge the following into the Compose file, keeping the original service settings:

```yaml
services:
  hemoscout:
    networks: [media]
networks:
  media:
    external: true
    name: media_default
```

Use service names and **container** ports (for example, `http://sonarr:8989`). To change the browser port, change the host side only, for example `9000:8877`.

The Alpine image includes curl, CA certificates and time zone data. Set these environment variables under the service as needed:

- `TZ` defaults to `UTC`. Use a zone such as `America/Chicago` for local search hours.
- `PUID` and `PGID` default to `1000`. On a normal start, the entrypoint sets ownership and mode `0700` on `/config`, then drops privileges. Use a dedicated directory. It won’t change the ownership of existing files inside it.
- `UMASK` defaults to `077`. Keep secrets private.
- `HEMOSCOUT_HOSTS` lists public host names you use to open the page, without ports. IP addresses, plain names such as `mynas`, and names ending in `.local`, `.lan`, `.home`, `.internal` or `.home.arpa` always work.

With `user: "1001:1001"` (or Docker `--user 1001:1001`), prepare `/config` and its contents for those IDs first. This bypasses ownership changes and ignores `PUID` and `PGID`. A read-only root filesystem works with writable `/config` and a temporary `/tmp` as in Compose.

For Unraid, use the [Docker template](../contrib/unraid/hemoscout.xml). Choose a dedicated appdata directory and matching IDs. Set the password right after the first start.

## Linux binary

Download `hemoscout-linux-amd64` or `hemoscout-linux-arm64` and `SHA256SUMS` from the [same release](https://github.com/bontempa/hemoscout/releases). Install curl and system CA certificates for HTTPS and notifications. For example, on x86-64:

```sh
sha256sum --ignore-missing -c SHA256SUMS
install -Dm755 hemoscout-linux-amd64 "$HOME/.local/bin/hemoscout"
umask 077
~/.local/bin/hemoscout init
```

The starter settings listen on every address. To keep the page on this machine, change `bind` to `127.0.0.1` in `~/.config/hemoscout/hemoscout.conf`. Run `~/.local/bin/hemoscout serve` or install the [systemd user unit](../contrib/hemoscout.service). The default state directory is `~/.local/state/hemoscout`.

## Back up and update

1. Pause scheduling and wait for active jobs to finish. Stop the service with `docker compose stop hemoscout`.
2. Back up **all** of `./config` privately, including keys, password hash and `state/`. Include external secret files if configured. Preserve ownership and permissions. For native installs back up both default directories. For older JSON records, follow the [migration steps](migration.md) before starting.
3. Run `docker compose pull hemoscout` and `docker compose up -d hemoscout`. Check the page, history and limits before resuming. Tag `1` tracks the major version, `1.0` the minor version, and `1.0.0` pins a release. `latest` follows new releases.

For a restore, stop all writers first. Restore the whole matching set. Don’t resume from stale state without accounting for newer searches: lost attempts can repeat.

## Run a command

Use `docker compose exec hemoscout entrypoint.sh status --json` to run as the service account with the container’s settings and state. Replace `status --json` with another command below. On Linux use `hemoscout` directly. `--config FILE` and `--state DIR` override paths.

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
| `init` | create starter settings if missing |
| `healthcheck` | check the local HTTP service |
| `set-password` | read a replacement password from standard input |
| `check-app APP` | test the connection and app type |
| `notify-test` | send a test message |
| `history events\|searches\|reviews\|retries [APP]` | show up to 200 recent records as JSON |
