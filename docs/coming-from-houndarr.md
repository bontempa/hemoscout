# Switch from Houndarr

Keep Houndarr running while you compare **previews only**. Don’t run two live schedulers against the same library. Each keeps its own history and neither can enforce the other’s limits.

1. Back up your current settings and history. Add each instance as a separate app in hemoscout. Re-enter its API key and test the connection. Choose `whisparr` for v2 or `whisparr3` for v3.
2. Copy the limits below and leave `live = no`. Check the waiting list and proposed searches. Random order and sampling can produce different lists.
3. Stop the old schedule. Give recent searches time to clear their cooldowns or exclude recently searched titles by tag. Starting with an empty history won’t protect those titles.
4. Enable one app at a time. Start with a small hourly cap. Check Activity and your indexer usage before adding more.

## Map instance settings

These names follow Houndarr’s public Instance Settings guide. See the [settings reference](settings.md) for values and limits.

| Houndarr control | hemoscout key |
|---|---|
| Missing search, Batch Size, Sleep (minutes) | `missing`, `missing_batch`, `every_minutes` |
| Hourly Cap, Cooldown (days) | `missing_per_hour`, `missing_days` |
| Post-Release Grace, Hot Retry Window, Hot Retry Interval | `grace_hours`, `hot_window_hours`, `hot_every_hours` |
| Missing or Cutoff Search Mode | `missing_group`, `cutoff_group`: yes for season, artist or author, no for individual searches |
| Tag Filter Include, Exclude | `only_tags`, `skip_tags` |
| Per-pass exclude | `missing_skip_tags`, `cutoff_skip_tags`, `upgrade_skip_tags` |
| Cutoff search, Batch, Cooldown, Cap | `cutoff`, `cutoff_batch`, `cutoff_days`, `cutoff_per_hour` |
| Upgrade search, Batch, Cooldown, Hourly Cap | `upgrade`, `upgrade_batch`, `upgrade_days`, `upgrade_per_hour` |
| Upgrade Series Window | `series_window` for Sonarr |
| Queue Limit, Allowed Search Window, Search Order | `queue_limit`, `hours`, `order` |

Library upgrades here cover Radarr and Sonarr only. There’s no grouped upgrade pass. Check the container time zone before copying hours. Don’t point hemoscout at Houndarr’s database or reuse its login or widget key. `import-searches` expects hemoscout search records, not a Houndarr backup.
