# Frequently asked questions

## Does preview contact my apps?

Yes. It reads the library and records what it would search. It doesn’t issue search commands. Connection tests, notifications and independent housekeeping jobs can still contact other services.

## How much indexer traffic will I use?

The hourly cap counts commands per app and pass. A command can query several indexers. Check the actual query counts in your indexer manager before increasing limits. A failed command still consumes a slot because the app might have received it.

## Do I need Prowlarr or media folders?

No. Searches use the configured app’s API. Prowlarr health checks and [file verification](outcomes.md) are optional. Only file verification needs library access. Keep that mount read-only.

## Why does the page show no verified imports?

A grab or an import event alone doesn’t confirm that a file contains readable video and audio streams. Verification needs `ffprobe` and matching library paths. The supplied image doesn’t include `ffprobe`. Import messages and the widget’s `found_week` don’t need it: they use the import record of Radarr or Sonarr.

## Can I edit an app in a file and on the page?

Not at the same time. Keep each section in one place. The main file wins control of its sections, but duplicates prevent startup. See [settings](settings.md).

## Can I run two copies?

Don’t share a state directory between schedulers. Separate copies don’t coordinate limits. If another scheduler targets the same library, keep one in preview or disable its schedule.
