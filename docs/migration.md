# Upgrade a JSON state directory

`hemoscout history events|searches|reviews|retries [APP]` prints up to 200
matching rows as JSON, newest entry first. `retries` lists queue import
reservations, including duplicates. This is operational state, not an archive:
event retention and search compaction still apply. The CLI, scheduler, queue
worker and dashboard use Blood's embedded `bsqlite` in `store/records.sqlite`.
Status, waiting, schedule, outcomes, learning, pause, rotation, health and lists
snapshots remain separate. `history/index.sqlite` from older versions is an
unused cache; it is neither imported nor overwritten.

1. Stop `serve`, timers, hooks that run the CLI, and every old worker. Wait for
   in-flight jobs to exit. Disable automatic rollback to the old binary. Make a
   private offline backup of the **entire** state directory and old executable.
   Use the same service account and a trusted local state directory owned by
   that account, mode 0700. Set `umask 077`. Do not point at a new empty state.
2. With automation still off, set `BIN` to the new executable, `CONFIG` to the
   existing settings file and `STATE` to the existing state directory. Run:

   ```sh
   for section in searches events reviews retries; do
       "$BIN" --config "$CONFIG" --state "$STATE" history "$section" || exit 1
   done
   ```

   The first store access (including `serve`, a dry run or `check`) migrates
   under the normal engine lock. Use `history` first because it cannot dispatch
   actions. It imports `events.jsonl`, `searches.jsonl`, `review.json` and all
   of `tidy-queue.json` in one transaction, preserving repeated reservations,
   preview/live flags, manual decisions, retry counts and hook timing. Absent
   files mean empty sections. Malformed or oversized inputs (32 MiB per file)
   stop migration. Repair from a known-good backup, never by dropping lines.
3. Inspect the results privately against the original files (the CLI is capped).
   Verify `store/` is 0700 and `store/records.sqlite` and `store.version` are
   single-link owner-only 0600 files. Switch **all** entry points together;
   only then restart automation. Never let old and new writers share state.

The four originals remain untouched as rollback copies. Keep them in place:
source fingerprints detect a conflicting old writer, not a request to import
again. A missing or mismatched marker/database, changed originals or failed
integrity check stops store access. A busy engine waits up to 60 seconds;
short database operations use a separate two-second lock. External database
locks can fail immediately. Retry only after resolving contention. Never edit
or rebuild the database from old JSON. Back up stopped state as a unit,
including `store.version`, `store/` and any SQLite sidecars. No check can
identify a completely missing state directory as a prior installation.

**Rollback:** before any new jobs or edits, stop the candidate and restore the
whole pre-upgrade backup with the old binary (also for interrupted first
publication). After new activity, do **not** roll back to frozen JSON: it lacks
later reservations and could repeat actions. Keep automation off, preserve
both copies, and restore a consistent current backup or reconcile changes
before resuming. There is no automatic downgrade or dual write.
