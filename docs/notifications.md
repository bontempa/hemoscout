# Notifications

Choose **Notifications** in the page, select a destination and the events you want, and send a test. Use a Discord channel webhook, an ntfy topic URL (including the topic), or an HTTP endpoint that accepts JSON. A test sends a real message even if all apps are in preview. It does not run a search.

For file-managed settings, put the full address on one line in a private file readable by hemoscout (mode `0600`). Use the path **inside** the container. Add this section to the main settings file instead of configuring notifications in the page:

```ini
[notify]
kind = ntfy
url_file = /config/keys/notify.url
on = problem review import
```

`kind` is `discord`, `ntfy` or `json`. List one or more events after `on`. Run `hemoscout --config /config/hemoscout.conf notify-test` to check delivery. To rotate the address, replace the contents of the file. Keep the file out of source control and protect backups. Use HTTPS outside a trusted network. Treat anyone with access to the channel or topic as able to see the messages, including download titles.

## When messages arrive

- **problem**: after two consecutive failed live search cycles for an app, then once on recovery. A skipped cycle does not count. A live `tidy health` warning or failure alerts on the first affected run, once per app until clear. `check` also reports live scheduled jobs it detects as unfinished after ten minutes. Repeated checks do not count as new search attempts.
- **review**: when a live `tidy queue` job finds new pending downloads that need a decision. No hook is required. The message lists the app, queue ID and title. The same download does not alert again while it remains on the list.
- **import**: when a live search first has a [verified outcome](outcomes.md). This requires Radarr or Sonarr, outcomes enabled, `library_root` configured and a successful `ffprobe` check. A grab, queue completion or import history entry alone is not enough. Messages identify the app, movie or episode ID and search type, not a file path.

Automatic messages require `live = yes` on the relevant app or tidy job. Dry runs send nothing. Keep the state directory across restarts: `notify.json` remembers failure streaks, open problems and review fingerprints. Verified imports are tracked with the app's saved outcomes.

## Delivery

Each POST contains at most ten item lines, followed by `and N more` if necessary. Long lines are shortened. Discord receives one embed with formatting escaped and mentions disabled. ntfy receives plain text with `Title`, `Priority` and `Tags` headers. JSON receivers get an object like this (`at` is Unix time in seconds):

```json
{
  "event": "review",
  "title": "Downloads need review",
  "lines": ["movies #15: Polar Kite"],
  "at": 1781000000,
  "version": "1.0.0"
}
```

A test uses `event: "test"`. Delivery uses `curl` with a ten-second timeout, certificate verification and no redirects. The URL travels to curl on standard input, not the command line. Return HTTP 2xx. Automatic delivery is best effort: failures do not fail the job and messages are not retried. If messages stop, use the test command to check the address file, curl installation, certificate and HTTP status without printing the address or receiver response.
