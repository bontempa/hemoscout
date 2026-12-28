# Connect a dashboard or script

For read-only monitoring, create a key under **Settings** and copy it when shown. `api_key_file` must be configured. Store it privately. It grants access to exactly two GET routes: `/api/v1/widget` and `/metrics`. Send it in `X-Api-Key` or as a bearer token, never in the URL. Prefix routes with `url_base` if configured.

## Homepage

On a shared Docker network, add this [custom API widget](https://gethomepage.dev/widgets/services/customapi/) to `services.yaml`. Set `HOMEPAGE_VAR_HEMOSCOUT_KEY` on Homepage. Add `hemoscout` to `HEMOSCOUT_HOSTS` on hemoscout, as in the supplied Compose file.

```yaml
- Media:
    - hemoscout:
        widget:
          type: customapi
          url: http://hemoscout:8877/api/v1/widget
          headers:
            X-Api-Key: "{{HOMEPAGE_VAR_HEMOSCOUT_KEY}}"
          mappings:
            - field: missing
              label: Missing
              format: number
            - field: cutoff
              label: Below cutoff
              format: number
            - field: searched_today
              label: Searched today
              format: number
```

Widget fields: `status` (`ok`, `paused` or `problem`), `apps`, `missing`, `cutoff`, `searched_today`, `searched_hour`, `found_week`, `waiting`, `next_run` (Unix seconds) and `version`. `found_week` counts [verified imports](outcomes.md), not grabs.

## Prometheus

Mount a private file containing only the widget key into Prometheus. Add this job to `scrape_configs`:

```yaml
- job_name: hemoscout
  metrics_path: /metrics
  authorization:
    type: Bearer
    credentials_file: /etc/prometheus/hemoscout.key
  static_configs:
    - targets: ["hemoscout:8877"]
```

The text endpoint exports `hemoscout_build_info` and per-app gauges with label `app`: `hemoscout_app_up`, `hemoscout_missing_items`, `hemoscout_cutoff_items`, `hemoscout_waiting_items`, `hemoscout_searches_last_hour` and `hemoscout_last_cycle_timestamp_seconds`. A healthy HTTP listener doesn’t mean every app answered its last cycle.

## Sign-in and controls

`GET /health` works without sign-in even outside the base path. `GET /api/session` reports `signed_in`, `setup`, `methods`, `proxy` and `version`. For full access use the session cookie or the separate `token_file` value as a bearer token. Treat both as administrator credentials.

Send JSON with `Content-Type: application/json` and `X-Hemoscout: 1` on POST requests. Keep the browser’s Origin and Host aligned. Keep settings requests within 16 KiB. After five failed sign-ins from one address in 15 minutes, expect HTTP 429.

| Method and path | Purpose |
|---|---|
| `POST /setup` | First password (`password`, at least 10 characters). Returns 201 and a session, then closes setup. |
| `POST /login`, `POST /logout` | Sign in with `password` or `token`. Sign out with `{}`. |
| `GET /api/overview`, `/api/waiting/NAME`, `/api/review` | Read saved summaries, waiting reasons and review entries |
| `GET /api/events` | [Filter and page through activity](dashboard.md#what-the-numbers-mean) |
| `POST /api/apps/NAME/run`, `/pause`, `/resume` | Append the action to `/api/apps/NAME/` and send `{}`. A busy worker can return 409. |
| `GET /api/settings` | Read app and notification settings, ownership and secret presence, not stored keys or destinations |
| `POST /api/settings/apps` | Create or replace an app using `name`, `type`, `url`, `key` and [app settings](settings.md). Supply the key again for a new address. |
| `POST /api/settings/apps/NAME/delete` | Remove a page-managed app |
| `POST /api/settings/notify`, `/api/settings/notify/delete` | Save `kind`, `url` and `on` (array of event names), or remove the destination |
| `POST /api/settings/test` | Test `type`, `url`, `verify_tls` and `key` or a saved `name` at its existing address |
| `POST /api/settings/notify/test` | Start a test notification |
| `GET /api/settings/test` | After a test returns 202, check `running`, `ok` and `message` |
| `POST /api/settings/password` | Supply `old` and `new`. Other sessions end. |
| `POST /api/settings/api-key` | Set `action` to `create` or `delete`. Creation returns the new key once. |

Page management requires `web_settings = yes`. A conflicting file-managed section can return 409. Don’t log request bodies, sign-in headers or key creation responses.
