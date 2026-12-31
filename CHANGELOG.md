# Changes

## 1.0.2

Ordered backlog scans fetch more rows per request while preserving 50-row selection windows. History reads verify and collect rows in a single pass, and writes checksum the final database contents.

## 1.0.1

- Refresh the dashboard and Activity with fewer verified store reads; queue issues arrive with the overview.
- Index history and queue matching so large outcome views stay linear, and stop cutoff pagination once every unknown movie is classified.
- Wake the idle scheduler at the next due task or settings change instead of every second, and drain complete app replies before checking their size and deadline.

## 1.0.0

- Start with Docker Compose and set a password in the browser. Add apps, test connections and preview searches before going live.
- Schedule missing and cutoff searches for Lidarr, Readarr and both Whisparr versions. Group by season, artist or author and exclude tags per pass.
- Use Docker service names and HTTPS for app connections.
- Set up notifications, a read-only widget key, Prometheus metrics and proxy sign-in.
- Sign-in, settings and the web server were tested against common attacks before this release. hemoscout has not had an independent security audit, so keep it on your own network or behind HTTPS.
- Keep existing token or private network access. Back up settings and state together before upgrading. If you still use JSON history, follow the migration guide first.
