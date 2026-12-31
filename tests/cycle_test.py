"""Observe only HTTP, files, process results and lock contention."""

import fcntl
import os
import stat
import threading
import time
from fake_arr import Case, episode, event, movie, now, reserve, search, series, stamp, until, window

M, C = "wanted/missing", "wanted/cutoff"
STATUS = "app kind live checked ok error version missing cutoff waiting ready unreleased searched_hour searched_day searched_week next paused".split()


def calls(a, path):
    return [q for method, p, q, _ in a.calls if p == path and method == "GET"]


class Cycle(Case):
    def run_app(self, *args, code=0):
        return self.cli("run", "radarr", *args, code=code)[0]

    def status(self):
        return self.read("status-radarr.json")

    def waiting(self):
        rows = self.read("waiting-radarr.json")
        self.assertLessEqual(len(rows), 2000)
        for x in rows:
            self.assertTrue(set("item label kind reason until".split()) <= x.keys())
            self.assertTrue(x["reason"])
        return {x["item"]: x for x in rows}

    def test_order_summary_and_private_files(self):
        self.configure(queue_limit=3, only_tags="blue", cutoff="yes", upgrade="yes")
        a = self.r.data
        a["tag"] = [dict(id=1, label="blue")]
        a[M] = [movie(i, tags=[1]) for i in (4, 3, 2, 1)]
        a[C] = [movie(5, tags=[1], hasFile=True)]
        a["movie"] = a[C] + [movie(6, tags=[1], hasFile=True)]
        output = self.run_app()
        self.commands([1, 2, 5, 6])
        paths = [c[1] for c in self.r.calls]
        self.assertEqual(paths[:5], ["system/status", "queue", "tag", M, "queue"])
        self.assertLess(paths.index(C), paths.index("movie"))
        self.assertEqual(len(calls(self.r, "queue")), 2)
        self.assertEqual(calls(self.r, "queue")[0]["pageSize"], "1")
        self.assertEqual(calls(self.r, "queue")[0]["page"], "1")
        for path in (M, C):
            self.assertTrue(
                dict(
                    page="1",
                    pageSize="50",
                    monitored="true",
                    sortDirection="ascending",
                    sortKey="movieMetadata.sortTitle",
                ).items()
                <= calls(self.r, path)[0].items()
            )
        status = self.status()
        self.assertTrue(set(STATUS) <= status.keys())
        self.assertTrue(
            dict(
                ok=True,
                version="8.2.3",
                missing=4,
                cutoff=1,
                waiting=0,
                ready=2,
                next=0,
                live=True,
                app="radarr",
                kind="radarr",
            ).items()
            <= status.items()
        )
        self.assertEqual(set(self.waiting()), {3, 4})
        events = self.lines()
        self.assertEqual(len(output.splitlines()), len(events))
        self.assertEqual([e["action"] for e in events], ["searched"] * 4 + ["done"])
        self.assertTrue(all(e["trigger"] == "manual" for e in events))
        self.assertEqual(events[-1]["kind"], "cycle")
        self.assertIn("4", events[-1]["reason"])
        self.assertEqual([x["kind"] for x in self.ledger()], ["missing", "missing", "cutoff", "upgrade"])
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)
        for f in self.state.rglob("*"):
            if f.is_dir():
                self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o700)
                continue
            self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600, f.name)
            if self.key.read_bytes() in f.read_bytes():
                self.fail("credential leaked to state")

    def test_hours_before_key_and_paused(self):
        self.configure(hours=window(10, 20))
        key = self.key.read_text()
        self.key.write_text("")
        self.run_app("--scheduled")
        self.assertFalse(self.r.calls)
        self.run_app(code=1)
        self.assertFalse(self.status()["ok"])
        self.key.write_text(key)
        self.r.data[M] = [movie(1)]
        self.run_app()
        self.commands([1])
        self.configure(hours=window(-10, 10))
        self.seed([["radarr"]], "paused.json")
        self.r.calls.clear()
        self.run_app("--scheduled")
        self.assertFalse(self.r.calls)
        self.seed([[]], "paused.json")
        self.run_app("--scheduled")
        self.assertTrue(calls(self.r, M))
        self.assertEqual(self.lines()[-1]["trigger"], "scheduled")

    def test_queue_limit_inclusive_precedes_tags(self):
        self.configure(queue_limit=2, skip_tags="red")
        self.r.data["queue"] = [dict(id=i) for i in (1, 2)]
        self.r.fault["tag"] = 500
        self.run_app()
        self.assertEqual([c[1] for c in self.r.calls], ["system/status", "queue"])
        self.assertIn("download queue 2/2", self.lines()[-1]["reason"].lower())
        self.r.data["queue"].pop()
        self.run_app(code=1)
        self.assertFalse(calls(self.r, M))
        self.assertFalse(self.status()["ok"])
        self.commands([])

    def test_unreadable_queue_continues_with_info(self):
        self.configure(queue_limit=10)
        self.r.fault["queue"] = [500, "invalid"]
        self.r.data[M] = [movie(1)]
        self.run_app()
        self.commands([1])
        self.assertEqual(len(calls(self.r, "queue")), 2)
        self.assertTrue(any(e["action"] == "info" and "queue" in e["reason"].lower() for e in self.lines()))

    def test_recovered_queue_count_still_enforces_cap(self):
        self.configure(queue_limit=2, cutoff="yes", upgrade="yes")
        self.r.data[M] = [movie(1)]
        self.r.data[C] = [movie(2, hasFile=True)]
        self.r.data["queue"] = [dict(id=20, movieId=90), dict(id=21, movieId=91)]
        self.r.fault["queue"] = [500]
        self.run_app()
        self.commands([])
        self.assertEqual([q["pageSize"] for q in calls(self.r, "queue")], ["1", "100"])
        self.assertIn("download queue 2/2", self.lines()[-1]["reason"])
        self.assertFalse(calls(self.r, C))
        self.assertEqual(self.ledger(), [])

        self.r.data["queue"].pop()
        self.r.fault["queue"] = [500]
        self.run_app()
        self.commands([1, 2])

    def test_last_queue_page_is_checked_once(self):
        self.r.data["queue"] = [dict(id=i, movieId=i + 100) for i in range(1200)] + [dict(id=1201, movieId=1)]
        self.r.data[M] = [movie(i) for i in (1, 2, 3)]
        self.run_app()
        self.commands([2, 3])
        pages = calls(self.r, "queue")
        n = int(pages[0]["pageSize"])
        self.assertEqual([int(q["page"]) for q in pages], list(range(1, 1200 // n + 2)))
        self.assertIn("queue", self.waiting()[1]["reason"].lower())

    def test_first_reason_and_counts(self):
        self.configure(only_tags="blue green", skip_tags="red", missing_batch=1, missing_per_hour=0)
        self.r.data["tag"] = [dict(id=i, label=n) for i, n in enumerate(["blue", "green", "red"], 1)]
        self.r.data[M] = [
            movie(1, tags=[1, 3], isAvailable=False),
            movie(2, tags=[2], isAvailable=False),
            movie(3, tags=[1], digitalRelease=stamp(now() - 60)),
            movie(4, tags=[1]),
            movie(5, tags=[2]),
            movie(6, tags=[1]),
            movie(7),
        ]
        self.seed([search(i) for i in (1, 2, 3, 4)])
        self.r.data["queue"] = [dict(id=i, movieId=i) for i in (1, 2, 3, 4, 6, 7)]
        self.run_app()
        self.commands([5])
        w = self.waiting()
        self.assertEqual(set(w), {1, 2, 3, 4, 6, 7})
        for i, pattern in [
            (1, "tag|red"),
            (2, "releas|available"),
            (3, "grace"),
            (4, "cool|wait"),
            (6, "batch"),
            (7, "tag|blue"),
        ]:
            self.assertRegex(w[i]["reason"].lower(), pattern)
        self.assertEqual([self.status()[k] for k in ["waiting", "ready", "unreleased"]], [1, 1, 1])
        self.assertEqual(len(self.lines()), 2)

    def test_unknown_only_labels_never_open_filter(self):
        self.configure(only_tags="absent unknown")
        self.r.data[M] = [movie(1), movie(2, tags=[4])]
        self.run_app()
        self.commands([])
        self.assertFalse(calls(self.r, "queue"))
        self.assertEqual(sum(e["action"] == "info" for e in self.lines()), 1)

    def test_sonarr_series_tags_air_and_queue(self):
        self.configure("sonarr", only_tags="blue", grace_hours=1)
        self.s.data["tag"] = [dict(id=2, label="blue")]
        self.s.data[M] = [episode(1, tags=[2])] + [
            episode(i, 2, series=series(2, tags=[2])) for i in (2, 3, 4, 5)
        ]
        self.s.data[M][3]["airDateUtc"] = stamp(now() + 500)
        self.s.data[M][4]["airDateUtc"] = stamp(now() - 300)
        self.s.data["queue"] = [dict(id=1, episodeId=2, seriesId=2)]
        self.cli("run", "sonarr")
        self.commands([3], "sonarr")
        q = calls(self.s, M)[0]
        self.assertEqual((q["includeSeries"], q["sortKey"]), ("true", "episodes.airDateUtc"))
        self.assertEqual({x["item"] for x in self.read("waiting-sonarr.json")}, {1, 2, 4, 5})

    def test_release_date_precedence_and_absence(self):
        self.configure(missing_batch=20, missing_per_hour=0)
        dates = ["digitalRelease", "physicalRelease", "releaseDate", "inCinemas"]
        rows = []
        for i, k in enumerate(dates, 1):
            row = movie(i)
            del row["digitalRelease"]
            row.update({d: stamp(now() - 90000) for d in dates[i:]})
            row[k] = stamp(now() + 90000)
            rows.append(row)
        undated = movie(5)
        del undated["digitalRelease"]
        self.r.data[M] = rows + [
            undated,
            movie(6, physicalRelease=stamp(now() + 90000)),
            movie(7, isAvailable=False),
        ]
        self.run_app()
        self.commands([5, 6])
        self.assertEqual(self.status()["unreleased"], 5)

    def test_upgrade_stops_cutoff_pages_once_unknown_movies_classified(self):
        self.configure(missing="no", upgrade="yes", upgrade_batch=5, upgrade_per_hour=0)
        self.r.data[C] = [movie(i, hasFile=True) for i in range(1, 151)]
        self.r.data["movie"] = [
            movie(7, hasFile=True),
            movie(200, hasFile=True, movieFile=dict(qualityCutoffNotMet=False)),
        ]
        self.run_app()
        self.commands([200])
        self.assertEqual(len(calls(self.r, C)), 1)

    def test_boundaries_at_same_unix_second(self):
        # Anchor fixtures just after a tick; reject crossed ticks rather than testing the wrong second.
        self.configure(
            missing_batch=20,
            missing_per_hour=0,
            missing_days=1,
            grace_hours=1,
            hot_window_hours=6,
            hot_every_hours=2,
        )
        time.sleep(1.01 - time.time() % 1)
        t = now()
        self.r.data[M] = [movie(1), movie(2)] + [
            movie(i, digitalRelease=stamp(t - age))
            for i, age in [
                (3, 3599),
                (4, 3600),
                (5, 18000),
                (6, 18000),
                (7, 25199),
                (8, 25200),
                (9, 18000),
                (10, 18000),
            ]
        ]
        self.seed(
            [
                search(i, at=t - age)
                for i, age in [
                    (1, 86399),
                    (2, 86400),
                    (5, 7199),
                    (6, 7200),
                    (7, 7200),
                    (8, 7200),
                    (9, 14401),
                    (10, 14400),
                ]
            ]
        )
        self.run_app()
        self.assertEqual(self.status()["checked"], t, "clock crossed a tick; rerun")
        self.commands([2, 4, 6, 7, 9, 10])
        self.assertEqual(self.waiting()[1]["until"], t + 1)
        self.assertEqual(self.waiting()[5]["until"], t + 1)

    def test_one_early_retry_only(self):
        self.configure(grace_hours=1)
        time.sleep(1.01 - time.time() % 1)
        self.r.data[M] = [movie(i, digitalRelease=stamp(now() - 3800)) for i in (1, 2)]
        self.seed([search(1, at=now() - 201), search(2, at=now() - 199)])
        self.run_app()
        self.run_app()
        self.commands([1])

    def test_rolling_hour_cap_precedes_batch_and_queue(self):
        self.configure(missing_batch=1, missing_per_hour=2)
        time.sleep(1.01 - time.time() % 1)
        t = now()
        self.seed(
            [
                search(10, at=t - 3599),
                search(11, at=t - 3600),
                search(12, app="sonarr"),
                search(13, kind="cutoff"),
            ]
        )
        self.r.data[M] = [movie(1), movie(2)]
        self.r.data["queue"] = [dict(id=1, movieId=2)]
        self.run_app()
        self.assertEqual(self.status()["checked"], t, "clock crossed a tick; rerun")
        self.commands([1])
        self.assertRegex(self.waiting()[2]["reason"].lower(), "cap|hour")

    def test_pass_local_cooldowns_and_same_cycle_dedup(self):
        self.configure(cutoff="yes", cutoff_batch=3, cutoff_per_hour=3)
        self.seed([search(1, kind="cutoff"), search(2), search(3, kind="cutoff")])
        self.r.data[M] = [movie(1), movie(2), movie(4)]
        self.r.data[C] = [movie(i, hasFile=True, isAvailable=False) for i in (2, 3, 4)]
        self.run_app()
        self.commands([1, 4, 2])

    def test_radarr_upgrade_excludes_even_late_cutoffs(self):
        self.configure(missing="no", upgrade="yes", upgrade_batch=5, upgrade_per_hour=0)
        self.r.data[C] = [movie(i, hasFile=True) for i in range(1, 53)]
        self.r.data["movie"] = [
            movie(52, hasFile=True),
            movie(53),
            movie(54, monitored=False, hasFile=True),
            movie(55, hasFile=True),
        ]
        self.run_app()
        self.commands([55])
        self.assertFalse(calls(self.r, M))

    def test_sonarr_upgrade_rotation_wraps(self):
        self.configure(
            "sonarr", missing="no", upgrade="yes", series_window=1, upgrade_batch=5, upgrade_per_hour=0
        )
        self.s.data["series"] = [series(1), series(2, monitored=False), series(3)]
        self.s.data["episode"] = [
            episode(i, i, hasFile=True, episodeFile=dict(qualityCutoffNotMet=False)) for i in (1, 2, 3)
        ]
        self.s.data["episode"] += [
            episode(4),
            episode(5, hasFile=True, episodeFile=dict(qualityCutoffNotMet=True)),
            episode(6, hasFile=True, monitored=False, episodeFile=dict(qualityCutoffNotMet=False)),
        ]
        for _ in range(3):
            self.cli("run", "sonarr")
            self.read("rotation-sonarr.json")
        pages = calls(self.s, "episode")
        self.assertEqual([x["seriesId"] for x in pages], ["1", "3", "1"])
        self.assertTrue(all(x["includeEpisodeFile"] == "true" for x in pages))
        self.commands([1, 3], "sonarr")

    def test_simulated_live_and_dry(self):
        self.configure(live="no", missing_per_hour=1)
        self.r.data[M] = [movie(1), movie(2)]
        self.run_app()
        self.run_app()
        self.assertEqual([x["live"] for x in self.ledger()], [False])
        self.assertEqual(self.status()["waiting"], 1)
        self.configure(missing_per_hour=1)
        before = self.ledger()
        self.run_app("--dry-run")
        self.commands([])
        self.assertEqual(self.ledger(), before)
        self.assertEqual([e["action"] for e in self.lines() if e["kind"] == "missing"], ["would-search"] * 2)
        self.run_app()
        self.commands([1])

    def test_failed_commands_break_on_consecutive_pair(self):
        self.configure(missing_batch=10, missing_per_hour=4)
        self.r.data[M] = [movie(i) for i in range(1, 7)]
        self.r.fault["command"] = [500, None, 500, 500]
        self.run_app(code=1)
        self.commands([1, 2, 3, 4])
        self.assertFalse(self.status()["ok"])
        self.assertEqual(
            [e["action"] for e in self.lines() if e["kind"] == "missing"],
            ["error", "searched", "error", "error"],
        )
        self.run_app()
        self.commands([1, 2, 3, 4])
        self.assertEqual(self.status()["waiting"], 4)
        self.assertEqual(self.status()["ready"], 2)

    def test_status_errors_replace_success(self):
        self.run_app()
        self.r.data[M] = [movie(1)]
        for fault in (401, 500, "invalid", "half"):
            self.r.fault["system/status"] = fault
            self.run_app(code=1)
            self.assertFalse(self.status()["ok"])
            self.assertTrue(self.status()["error"])
            self.assertEqual(self.lines()[-1]["action"], "error")
        with reserve() as sock:
            self.configure(url=f"http://127.0.0.1:{sock.getsockname()[1]}/radarr")
            self.run_app(code=1)
        self.commands([])

    def test_malformed_wanted_not_empty_success(self):
        self.r.fault[M] = "invalid"
        self.run_app(code=1)
        self.assertFalse(self.status()["ok"])
        self.commands([])

    def test_hostile_titles_stay_one_line(self):
        self.configure(missing_days=0)
        self.r.data[M] = [movie(1)]
        for fault in ("control", "huge"):
            self.r.fault[M] = fault
            out = self.run_app()
            self.assertEqual(len(out.splitlines()), 2)
            self.assertNotRegex(out, r"[\x00-\x08\x0b-\x1f]")
        self.commands([1, 1])
        self.assertEqual(len(self.lines()), 4)

    def test_damaged_history_cannot_free_slot(self):
        self.configure(missing_per_hour=2)
        self.seed([search(9), '{"app":"radarr","at":'])
        self.r.data[M] = [movie(1), movie(2)]
        self.run_app(code=(0, 1))
        self.commands([])

    def test_unreadable_or_unappendable_searches(self):
        self.r.data[M] = [movie(1)]
        self.cli("history", "events")
        f = self.state / "store/records.sqlite"
        for mode in (0o200, 0o400):
            f.chmod(mode)
            self.run_app(code=1)
            self.commands([])
        f.chmod(0o600)
        self.state.chmod(0o500)
        try:
            f.chmod(0o400)
            self.run_app(code=1)
            self.commands([])
        finally:
            self.state.chmod(0o700)

    def test_readonly_new_state(self):
        self.r.data[M] = [movie(1)]
        self.state.mkdir(mode=0o500)
        try:
            self.run_app(code=1)
            self.commands([])
        finally:
            self.state.chmod(0o700)

    def test_killed_during_post_cannot_repeat(self):
        self.r.data[M] = [movie(1)]
        gate = threading.Event()
        self.r.fault["command"] = gate
        p = self.spawn("run", "radarr")
        try:
            until(lambda: self.r.writes)
            self.commands([1])
            p.kill()
            self.finish(p, -9)
        finally:
            gate.set()
        self.run_app()
        self.commands([1])
        self.assertEqual(self.status()["waiting"], 1)

    def test_status_replaced_on_error_and_waiting_refreshed(self):
        self.r.data[M] = [movie(1, isAvailable=False)]
        self.run_app()
        self.assertIn(1, self.waiting())
        self.r.data[M] = []
        self.run_app()
        self.assertEqual(self.waiting(), {})
        status = self.state / "status-radarr.json"
        with status.open("rb") as old:
            previous = old.read()
            self.r.fault["system/status"] = 401
            self.run_app(code=1)
            self.assertNotEqual(os.fstat(old.fileno()).st_ino, status.stat().st_ino)
            old.seek(0)
            self.assertEqual(old.read(), previous)
            self.assertFalse(self.status()["ok"])

    def test_same_item_retries_still_consume_hourly_capacity(self):
        self.configure(missing_days=0, missing_per_hour=2)
        self.r.data[M] = [movie(1)]
        for _ in range(4):
            self.run_app()
        self.commands([1, 1])

    def test_cutoff_and_upgrade_own_limits(self):
        self.configure(
            missing="no",
            cutoff="yes",
            cutoff_per_hour=2,
            cutoff_batch=1,
            cutoff_days=2,
            upgrade="yes",
            upgrade_per_hour=2,
            upgrade_batch=1,
            upgrade_days=7,
        )
        self.r.data[C] = [movie(i, hasFile=True) for i in range(1, 5)]
        self.r.data["movie"] = [movie(i, hasFile=True) for i in range(1, 9)]
        self.seed(
            [search(1, kind="cutoff", at=now() - 86400), search(5, kind="upgrade", at=now() - 6 * 86400)]
        )
        for count in (1, 2, 2):
            self.run_app()
            self.commands([2, 6, 3, 7][: 2 * count])

    def test_simultaneous_and_lock(self):
        self.r.data[M] = [movie(1)]
        gate = threading.Event()
        self.r.fault["command"] = gate
        p = self.spawn("run", "radarr")
        until(lambda: self.r.writes)
        q = self.spawn("run", "radarr")
        try:
            with (self.state / "lock").open() as f:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            time.sleep(0.2)
            self.assertIsNone(q.poll())
            self.assertEqual(len(calls(self.r, "system/status")), 1)
        finally:
            gate.set()
        self.finish(p)
        self.finish(q)
        self.commands([1])
        self.assertEqual(len(self.ledger()), 1)

    def test_lock_timeout_run_and_tidy(self):
        self.configure(extra="[tidy health]\napps = radarr\n")
        self.state.mkdir()
        with (self.state / "lock").open("w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            start = time.monotonic()
            ps = [self.spawn("run", "radarr"), self.spawn("tidy", "health")]
            while time.monotonic() - start < 58 and all(p.poll() is None for p in ps):
                time.sleep(0.25)
            self.assertTrue(all(p.poll() is None for p in ps))
            for p in ps:
                self.assertIn("another run is active", "".join(self.finish(p, 1, 8)).lower())
            self.assertLess(time.monotonic() - start, 67)
            self.assertFalse(self.r.calls)

    def test_compact_newest_line_not_highest_timestamp(self):
        self.seed([search(1, at=now() - 7200)] * 30 + [search(1, at=now() - 30 * 86400), search(2)])
        self.r.data[M] = [movie(1), movie(2)]
        f = self.state / "searches.jsonl"
        with f.open() as old:
            self.run_app()
            self.assertEqual(os.fstat(old.fileno()).st_ino, f.stat().st_ino)
            self.assertEqual(old.read(), f.read_text())
        self.commands([1])
        self.assertLessEqual(len(self.ledger()), 3)
        self.assertEqual({x["item"] for x in self.ledger()}, {1, 2})

    def test_large_history_and_event_retention(self):
        self.seed([search(i, at=now() - 7200) for i in range(1, 20001)] + [search(1)])
        self.seed(
            [event(i) for i in range(1, 20004)] + [event(77, at=now() - 31 * 86400)], "events.jsonl"
        )
        self.run_app()
        self.assertEqual(len(self.ledger()), 20000)
        events = self.lines()
        self.assertEqual(len(events), 20000)
        self.assertEqual(events[-1]["kind"], "cycle")
        self.assertEqual([e["item"] for e in events[:-1]], list(range(5, 20004)))

    def test_large_backlog_repeated_runs(self):
        self.configure(missing_batch=3, missing_per_hour=11)
        self.r.data[M] = [movie(i) for i in range(1, 2001)]
        for i in range(12):
            self.r.calls.clear()
            self.run_app()
            self.assertEqual(len(self.r.writes), min(11, 3 * (i + 1)))
            self.assertEqual(self.status()["missing"], 2000)
            pages = calls(self.r, M)
            self.assertEqual([int(x["page"]) for x in pages], list(range(1, len(pages) + 1)))
            self.assertLessEqual(len(pages), 10)
            self.assertLessEqual(len(self.waiting()), 500)
        self.commands(range(1, 12))
        self.assertFalse(calls(self.r, "queue"))

    def test_random_start_shuffle_wrap(self):
        self.configure(order="random", missing_batch=150, missing_per_hour=0, live="no", missing_days=0)
        self.r.data[M] = [movie(i) for i in range(1, 151)]
        starts = set()
        for _ in range(12):
            self.r.calls.clear()
            self.run_app()
            ids = [x["item"] for x in self.lines() if x["action"] == "would-search"][-150:]
            self.assertEqual(sorted(ids), list(range(1, 151)))
            self.assertNotEqual(ids[:50], sorted(ids[:50]))
            pages = [int(x["page"]) for x in calls(self.r, M)]
            self.assertEqual(set(pages), {1, 2, 3})
            starts.add((ids[0] - 1) // 50)
            if len(starts) > 1:
                break
        self.assertGreater(len(starts), 1, "first page never varies")
        self.commands([])


class MoreApps(Case):
    def test_hostname_recovery(self):
        self.r.data[M] = [movie(4)]
        with reserve() as sock:
            self.configure(url=f"http://localhost:{sock.getsockname()[1]}/radarr")
            self.cli("run", "radarr", code=1)
            self.assertIn("connection refused", self.read("status-radarr.json")["error"])
            self.assertEqual(self.ledger(), [])
        self.configure(url=f"http://localhost:{self.port}/radarr")
        self.cli("run", "radarr")
        self.commands([4])

    def test_tls_and_auth(self):
        import shutil
        import ssl
        import subprocess

        cert, key = self.root / "cert.pem", self.root / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-keyout", key, "-out", cert],
                       check=True, capture_output=True)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        self.srv.socket = ctx.wrap_socket(self.srv.socket, server_side=True)
        (self.root / "curl").symlink_to(shutil.which("curl"))
        self.r.data[M] = [movie(1)]
        url = self.url.replace("http:", "https:") + "/radarr"
        self.configure(url=url)
        self.cli("run", "radarr", code=1)
        self.assertIn("certificate", self.read("status-radarr.json")["error"])
        self.assertFalse(self.ledger())
        self.configure(url=url, verify_tls="no")
        self.r.fault["system/status"] = [401, None]
        self.cli("run", "radarr", code=1)
        self.assertEqual(self.read("status-radarr.json")["error"], "API key refused")
        self.cli("run", "radarr")
        self.commands([1])

    def test_albums_and_books(self):
        for kind, parent, item in [("lidarr", "artist", "album"), ("readarr", "author", "book")]:
            a = self.srv.apps[kind]
            a.data["tag"] = [dict(id=6, label="skip")]

            def row(i, owner, tags=(), future=False):
                return dict(id=i, title=f"Title {i}", monitored=True,
                            releaseDate="2099-01-01" if future else "2000-01-01",
                            **{parent + "Id": owner, parent: {parent + "Name": f"Name {owner}", "tags": tags}})

            a.data[M] = [row(1, 1), row(2, 1), row(3, 3, [6]), row(4, 4, future=True)]
            a.data[C] = [row(5, 3, [6]), row(6, 6)]
            a.data["queue"] = [{item + "Id": 6}]
            self.configure(kind, missing_group="yes", missing_skip_tags="skip", cutoff="yes",
                           cutoff_batch=4, cutoff_per_hour=4)
            self.cli("run", kind)
            self.assertEqual([w[3] for w in a.writes], [
                {"name": parent.capitalize() + "Search", parent + "Id": 1},
                {"name": item.capitalize() + "Search", item + "Ids": [5]}])
            for path in (M, C):
                q, = calls(a, path)
                self.assertEqual(q["sortKey"], item + "s.title")
                self.assertEqual(q["include" + parent.capitalize()], "true")
            status = self.read(f"status-{kind}.json")
            self.assertEqual((status["missing"], status["cutoff"], status["unreleased"]), (4, 2, 1))
            self.assertEqual([p["inspected"] for p in status["coverage"]], [4, 2])
            self.assertFalse(status["results"]["enabled"] or status["results"]["adaptive"])
            self.assertFalse(calls(a, "history"))
            self.assertEqual([e["label"] for e in self.lines() if e["app"] == kind and e["action"] == "searched"],
                             ["Name 1", "Name 3 - Title 5"])
            self.configure(kind, missing_skip_tags="skip", extra=f"[tidy queue]\napps = {kind}\n")
            self.cli("run", kind)
            self.assertEqual(self.read(f"status-{kind}.json")["waiting"], 2)
            count = len(a.calls)
            self.cli("tidy", "queue")
            self.assertEqual(len(a.calls), count)
            self.assertEqual(len(a.writes), 2)

    def test_season_and_ongoing_fallback(self):
        for kind in ("sonarr", "whisparr"):
            a = self.srv.apps[kind]
            a.data[M] = [episode(1, seasonNumber=0), episode(2), episode(3), episode(4, 2), episode(5, 2)]
            a.data["episode"] = a.data[M] + [episode(6, 2, airDateUtc=stamp(now() + 3600)),
                                             episode(7, monitored=False, airDateUtc=stamp(now() + 3600))]
            self.configure(kind, missing_group="yes", missing_per_hour=3, missing_batch=5)
            self.cli("run", kind)
            self.assertEqual([w[3] for w in a.writes], [
                dict(name="SeasonSearch", seriesId=1, seasonNumber=1),
                dict(name="EpisodeSearch", episodeIds=[4]), dict(name="EpisodeSearch", episodeIds=[5])])
            self.assertEqual(len(calls(a, "episode")), 2)
            self.assertEqual(len([s for s in self.ledger() if s["app"] == kind]), 3)
            self.cli("run", kind)
            self.assertEqual(len(a.writes), 3)
            self.configure(kind, missing_batch=5, missing_per_hour=5)
            self.cli("run", kind)
            self.assertEqual(self.read(f"status-{kind}.json")["waiting"], 4)
            self.assertEqual(len(a.writes), 3)

    def test_movie_variant_and_pass_tags(self):
        a = self.srv.apps["whisparr3"]
        a.data[M] = [movie(1, tags=[1]), movie(2)]
        a.data[C] = [movie(3, tags=[1]), movie(4, tags=[2])]
        a.data["tag"] = [dict(id=1, label="one"), dict(id=2, label="two")]
        self.configure("whisparr3", missing_skip_tags="one", cutoff="yes", cutoff_skip_tags="two")
        self.cli("run", "whisparr3")
        self.assertEqual([w[3] for w in a.writes], [dict(name="MoviesSearch", movieIds=[i]) for i in (2, 3)])

    def test_wrong_whisparr_generation_stops_before_search(self):
        a = self.srv.apps["whisparr3"]
        a.data[M] = [movie(1)]
        a.data["system/status"]["version"] = "2.3.1"
        self.configure("whisparr3")
        self.cli("run", "whisparr3", code=1)
        self.assertIn("Whisparr v3", self.read("status-whisparr3.json")["error"])
        self.assertFalse(self.ledger())
        self.assertFalse(a.writes)

    def test_cutoff_season_preview_and_pass_tags(self):
        self.s.data["tag"] = [dict(id=1, label="leave")]
        self.s.data[C] = [episode(1, series=series(1, tags=[1])), episode(2, 2), episode(3, 2)]
        self.s.data["episode"] = self.s.data[C]
        options = dict(missing="no", cutoff="yes", cutoff_group="yes", cutoff_skip_tags="leave")
        self.configure("sonarr", live="no", **options)
        self.cli("run", "sonarr")
        preview, = self.ledger()
        self.assertFalse(preview["live"])
        self.assertGreater(preview["item"], 2**31 - 1)
        self.assertEqual(self.s.writes, [])
        self.configure("sonarr", **options)
        self.cli("run", "sonarr")
        self.cli("run", "sonarr")
        self.assertEqual([w[3] for w in self.s.writes], [dict(name="SeasonSearch", seriesId=2, seasonNumber=1)])
        self.assertEqual(self.read("status-sonarr.json")["waiting"], 1)
        self.assertEqual(len(self.ledger()), 2)

    def test_upgrade_skip_tags(self):
        self.r.data["tag"] = [dict(id=1, label="leave")]
        self.r.data["movie"] = [movie(1, hasFile=True, tags=[1]), movie(2, hasFile=True)]
        self.configure(missing="no", upgrade="yes", upgrade_skip_tags="leave")
        self.cli("run", "radarr")
        self.commands([2])
