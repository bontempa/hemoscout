"""Disposable tidy jobs. PATH contains only recording stand-ins, never host tools."""

import calendar
import json
import time
from fake_arr import Case, episode, movie, now, series, stamp, until, window

QUEUE = "apps = radarr sonarr\nremove = spare copy|equal or better\nremove_if_file = verify copy|duplicate file\nblocklist = corrupt data|broken archive\nimport_by_id = yes\nreview_after_minutes = 60\n"
LISTS = "tag = auto\nexcept_tag = preserve\nlanguages = English French\nmin_year = 2000\ngenres = music\nkeywords = lizard|cactus\nreleased_only = yes\nmax_removals = 25\n"
MATCH = "Episode was matched to series by ID"
LOCKOUT = "Indexers unavailable due to failures for more than 6 hours: Blue, Copper"


def queued(i, msg="stuck", tv=False, **kw):
    item = dict(
        id=i,
        downloadId=f"FAKE{i}",
        title=f"Polar Kite {i}",
        status="completed",
        trackedDownloadState="importPending",
        trackedDownloadStatus="warning",
        sizeleft=0,
        added=stamp(now() - 7200),
        outputPath=f"/fiction/{i}",
        statusMessages=[dict(title="Import blocked", messages=[msg])],
    )
    item.update(dict(seriesId=7, episodeId=i) if tv else dict(movieId=i))
    return dict(item, **kw)


def manual(i, **kw):
    return dict(
        dict(
            id=i,
            downloadId=f"FAKE{i}",
            series=series(7),
            episodes=[episode(i, 7)],
            path=f"/fiction/{i}/part.mkv",
            relativePath="part.mkv",
            rejections=[],
            quality=dict(quality=dict(id=3, name="WEB")),
            languages=[dict(id=1, name="English")],
        ),
        **kw,
    )


def warning(msg, source="IndexerStatusCheck"):
    return dict(source=source, type="warning", message=msg, wikiUrl="")


def deletions(arr, root):
    return {
        int(p.split("/")[1]): q for m, p, q, _ in arr.writes if m == "DELETE" and p.startswith(root + "/")
    }


class Tidy(Case):
    def job(self, name, settings, live="yes"):
        self.configure(extra=self.app("sonarr") + f"[tidy {name}]\nlive = {live}\n" + settings)

    def tidy(self, job, *args, code=0):
        return "".join(self.cli("tidy", job, *args, code=code))

    def check(self, code=0):
        return "".join(self.cli("check", code=code)).strip()

    def unchanged(self):
        self.assertFalse(self.r.writes or self.s.writes or self.p.writes)
        self.assertFalse(self.log())

    def log(self):
        f = self.root / "record"
        return f.read_text().splitlines() if f.exists() else []

    def recorder(self, name, action="exit 0"):
        f = self.root / name
        f.write_text(f'#!/bin/sh\nprintf "%s\\n" "{name} $*" >> "{self.root}/record"\n' + action + "\n")
        f.chmod(0o700)
        return f

    def test_absent_sections_do_nothing(self):
        self.r.data["queue"] = [queued(1, "equal or better")]
        for job in ("queue", "health", "lists"):
            self.tidy(job, code=(0, 1, 2))
        self.unchanged()
        self.assertFalse(self.r.calls)

    def test_queue_remove_file_resolution_blocklist_and_guards(self):
        self.job("queue", QUEUE)
        self.r.data["queue"] = [
            queued(1, "equal or better"),
            queued(2, "verify copy"),
            queued(3, "duplicate file"),
            queued(4, "broken archive"),
            queued(5, "duplicate file", movieId=None),
            queued(6, "spare copy", status="downloading"),
            queued(7, "duplicate file", movieId=None),
            queued(8, "corrupt data", status="downloading"),
            queued(9, "not listed"),
        ]
        self.r.data["movie"] = [movie(2, hasFile=True), movie(3), movie(5, hasFile=True)]
        self.r.data["manualimport"] = [manual(5, movie=movie(5, hasFile=True))]
        self.s.data["queue"] = [queued(10, "broken archive", True), queued(11, "equal or better", True)]
        self.tidy("queue")
        drops = deletions(self.r, "queue")
        self.assertEqual(set(drops), {1, 2, 4, 5})
        self.assertEqual(set(deletions(self.s, "queue")), {11})
        for i, q in drops.items():
            self.assertEqual(q.get("removeFromClient"), "true")
            self.assertEqual(q.get("blocklist", "false"), "true" if i == 4 else "false")
        self.assertTrue(
            any(m == "POST" and p == "command" and b.get("movieIds") == [4] for m, p, q, b in self.r.writes)
            or drops[4].get("skipRedownload") == "false"
        )
        self.assertTrue(any(p == "manualimport" for _, p, _, _ in self.r.calls))
        self.read("tidy-queue.json")

    def test_queue_simulation_and_dry(self):
        self.r.data["queue"] = [queued(1, "spare copy"), queued(2, "corrupt data"), queued(3, "verify copy")]
        self.r.data["movie"] = [movie(3, hasFile=True)]
        self.s.data["queue"] = [queued(4, MATCH, True)]
        self.s.data["manualimport"] = [manual(4)]
        for live, args in [("no", ()), ("yes", ("--dry-run",))]:
            self.job("queue", QUEUE, live)
            self.tidy("queue", *args)
            self.unchanged()
            self.assertTrue(any(e["kind"] == "queue" and e["action"] == "would-do" for e in self.lines()))

    def test_blocklist_leaves_review_after_uncertain_replacement(self):
        self.job("queue", QUEUE)
        self.r.data["queue"] = [queued(4, "broken archive"), queued(5, "broken archive")]
        self.r.fault["command"] = ["half"]  # request reaches Arr; response is incomplete
        self.tidy("queue", code=1)
        self.assertEqual(self.r.data["queue"], [])
        self.assertEqual(
            [(method, path, body and body["movieIds"]) for method, path, _, body in self.r.writes],
            [("DELETE", "queue/4", None), ("POST", "command", [4]),
             ("DELETE", "queue/5", None), ("POST", "command", [5])],
        )
        (row,) = json.loads(self.cli("review")[0])
        self.assertEqual((row["qid"], row["status"]), (4, "pending"))
        self.assertRegex(" ".join(row["messages"]), r"movie 4.*Radarr")

        writes = self.r.writes[:]
        self.tidy("queue")
        self.assertEqual(json.loads(self.cli("review")[0]), [row])
        self.assertEqual(self.r.writes, writes)
        self.cli("review", row["key"], "handled", "Confirmed in Arr")
        self.tidy("queue")
        self.assertEqual(json.loads(self.cli("review")[0]), [])
        self.assertEqual(self.r.writes, writes)

    def test_sonarr_only_one_clean_matching_file_two_tries(self):
        self.job("queue", QUEUE)
        self.s.data["queue"] = [queued(i, MATCH, True) for i in range(1, 8)] + [queued(8, "other", True)]
        self.s.data["manualimport"] = [
            manual(1),
            manual(2),
            manual(2, id=20),
            manual(3, rejections=[dict(reason="bad")]),
            manual(4, series=series(9)),
            manual(5, episodes=[episode(90, 7)]),
            manual(6, episodes=[]),
            manual(8),
        ]
        for count in (1, 2, 2):
            self.tidy("queue")
            self.assertEqual(len(self.s.writes), count)
        for m, p, q, b in self.s.writes:
            self.assertEqual((m, p, b["name"]), ("POST", "command", "ManualImport"))
            (f,) = b["files"]
            self.assertEqual((f["seriesId"], f["episodeIds"], f["path"]), (7, [1], manual(1)["path"]))

    def test_migrated_retries_and_hook_limit_are_not_replayed(self):
        hook = self.recorder('notify')
        self.job('queue', QUEUE + f'hook = {hook} ferry\n')
        self.s.data['queue'] = [queued(1, MATCH, True)]
        self.s.data['manualimport'] = [manual(1)]
        mark = dict(key='sonarr:FAKE1', at=now() - 60)
        self.seed([dict(job='queue', marks=[mark, mark], last_hook=now())], 'tidy-queue.json')
        self.seed([[dict(app='sonarr', key=mark['key'], first_seen=now() - 7200,
                         qid=1, downloadId='FAKE1', title='Polar Kite', messages=[])]], 'review.json')
        self.cli('history', 'events')
        self.assertFalse(self.s.calls or self.r.calls)
        for _ in range(2):
            self.tidy('queue')
            self.unchanged()
            self.assertEqual(json.loads(self.cli('history', 'retries', 'sonarr')[0]), [mark, mark])

    def test_import_disabled_and_manual_failure(self):
        self.s.data["queue"] = [queued(1, MATCH, True)]
        self.s.data["manualimport"] = [manual(1)]
        self.job("queue", QUEUE.replace("import_by_id = yes", "import_by_id = no"))
        self.tidy("queue")
        self.unchanged()
        self.job("queue", QUEUE)
        self.s.fault["manualimport"] = 500
        self.tidy("queue", code=(0, 1))
        self.unchanged()

    def test_review_delay_hook_and_departure(self):
        hook = self.recorder("notify")
        self.job("queue", QUEUE + f"hook = {hook} ferry\n")
        self.r.data["queue"] = [queued(1)]
        self.tidy("queue")
        self.assertFalse(self.log())

        # Age only timestamps in this disposable job's persisted state, not IDs.
        def age(seconds):
            def older(x):
                if isinstance(x, dict):
                    return {k: older(v) for k, v in x.items()}
                if isinstance(x, list):
                    return list(map(older, x))
                return x - seconds if type(x) == int and now() - 172800 < x <= now() else x

            for name in ("tidy-queue.json", "review.json"):
                self.seed([older(self.read(name))], name)

        age(3700)
        self.tidy("queue")
        self.assertEqual(len(self.read("review.json")), 1)
        until(lambda: self.log())
        self.assertIn("notify ferry", self.log()[0])
        self.tidy("queue")
        self.assertEqual(len(self.log()), 1)
        age(21700)
        self.tidy("queue")
        until(lambda: len(self.log()) >= 2)
        age(21700)
        self.tidy("queue")
        time.sleep(0.15)
        self.assertEqual(len(self.log()), 2)
        self.r.data["queue"] = []
        self.tidy("queue")
        self.assertEqual(self.read("review.json"), [])

    def test_health_changed_partial_ignore_and_prowlarr(self):
        self.job(
            "health",
            f"apps = radarr sonarr\nprowlarr = {self.url}/prowlarr {self.key}\nignore = Blue|Cosmetic\n",
            "no",
        )
        self.r.data["health"] = [warning(LOCKOUT)]
        self.s.data["health"] = [warning("Cosmetic only", "Housekeeping")]
        self.p.data["health"] = [warning("Planetary relay offline", "Relay")]
        self.tidy("health")
        self.assertTrue(all(any(p == "health" for _, p, _, _ in a.calls) for a in (self.r, self.s, self.p)))
        self.read("tidy-health.json")
        text = self.check()
        self.assertIn("Copper", text)
        self.assertIn("Planetary relay offline", text)
        self.assertNotRegex(text, "Blue|Cosmetic")
        self.assertFalse(self.check())
        self.tidy("health")
        self.assertFalse(self.check())
        self.p.data["health"] = [warning("Relay temperature high", "Relay")]
        self.tidy("health")
        self.assertIn("Relay temperature high", self.check())
        self.read("checked.json")
        self.unchanged()

    def reset(self, live="yes", quiet=False, container=True, database=True):
        self.r.data["health"] = [warning(LOCKOUT)]
        rules = "apps = radarr\nreset_indexers = yes\n"
        if quiet:
            rules += "quiet = " + window(-30, 30) + "\n"
        if container:
            rules += "container.radarr = fake-nebula\n"
        if database:
            (self.root / "fiction.db").touch()
            rules += f"database.radarr = {self.root}/fiction.db\n"
        self.job("health", rules, live)

    def assert_reset(self, n):
        rows = self.log()
        self.assertEqual(len(rows), 3 * n)
        for i in range(0, len(rows), 3):
            self.assertEqual(rows[i], "docker stop fake-nebula")
            self.assertIn("sqlite3 ", rows[i + 1])
            self.assertIn(str(self.root / "fiction.db"), rows[i + 1])
            self.assertIn("UPDATE", rows[i + 1].upper())
            self.assertEqual(rows[i + 2], "docker start fake-nebula")

    def test_reset_limit_and_recovery(self):
        self.recorder("docker")
        self.recorder("sqlite3")
        self.reset()
        for i in range(3):
            self.r.data["health"] = [warning(LOCKOUT + str(i))]
            # The fake keeps its warning, so each reset is reported as failed.
            self.tidy("health", code=(0, 1))
            self.assert_reset(min(i + 1, 2))

    def test_ordinary_health_warning_is_not_a_lockout(self):
        self.recorder("docker")
        self.recorder("sqlite3")
        self.reset()
        self.r.data["health"] = [warning("Space running low", "DiskSpaceCheck")]
        self.tidy("health")
        self.assertIn("Space running low", self.check())
        self.unchanged()

    def test_reset_failure_restarts_and_check_hard(self):
        self.recorder("docker")
        self.recorder("sqlite3", "exit 7")
        self.reset()
        self.tidy("health", code=(0, 1))
        self.assert_reset(1)
        self.assertTrue(self.check(1))
        self.assertFalse(self.check((0, 1)))

    def test_reset_sigterm_restarts(self):
        self.recorder("docker")
        self.recorder("sqlite3", "/bin/sleep 1")
        self.reset()
        p = self.spawn("tidy", "health")
        until(lambda: len(self.log()) >= 2)
        p.terminate()
        self.finish(p, (0, 1, 143, -15), 8)
        until(lambda: len(self.log()) >= 3)
        self.assert_reset(1)

    def test_reset_disabled_dry_or_unconfigured(self):
        self.recorder("docker")
        self.recorder("sqlite3")
        for kw in [dict(live="no"), dict(container=False), dict(database=False), {}]:
            self.reset(**kw)
            self.tidy("health", *(() if kw else ("--dry-run",)), code=(0, 1, 2))
            self.unchanged()
        self.reset()
        self.cfg.write_text(self.cfg.read_text().replace("reset_indexers = yes", "reset_indexers = no"))
        self.tidy("health")
        self.unchanged()

    def test_quiet_holds_download_clients_never_resets(self):
        self.recorder("docker")
        self.recorder("sqlite3")
        self.reset(quiet=True)
        self.r.data["health"].append(
            warning("Download clients unavailable: PolarDrop", "DownloadClientStatusCheck")
        )
        self.tidy("health")
        msg = self.check()
        self.assertNotIn("PolarDrop", msg)
        # A lockout is left for the next run after the window, which can clear it.
        self.assertNotIn("Copper", msg)
        self.unchanged()

    def test_missing_programs_reported(self):
        self.reset()
        for name in ("docker", "sqlite3"):
            if name == "sqlite3":
                self.recorder("docker")
            text = self.tidy("health", code=(0, 1))
            text += self.check((0, 1))
            if (self.state / "store/records.sqlite").exists():
                text += json.dumps(self.lines())
            self.assertIn(name, text.lower())
            if self.log():
                self.assertEqual(self.log()[-1], "docker start fake-nebula")

    def test_check_reports_a_scheduled_job_that_never_finished(self):
        self.job("health", "apps = radarr\n", "no")
        self.tidy("health")
        file = self.state / "schedule.json"
        start = lambda at: file.write_text(json.dumps([dict(what="tidy", app="health", at=at)]))
        start(now() - 60)  # may still be running
        self.assertFalse(self.check())
        saved = self.state / "tidy-health.json"
        saved.write_text(json.dumps(dict(json.loads(saved.read_text()), checked=now() - 1800)))
        start(now() - 900)
        self.assertIn("health: the scheduled job did not finish", self.check(1))
        self.assertFalse(self.check(1))
        self.tidy("health")
        self.assertFalse(self.check())

    def test_check_reports_first_run_without_status_after_grace(self):
        self.state.mkdir(mode=0o700)
        schedule = self.state / "schedule.json"
        schedule.write_text(json.dumps([dict(what="run", app="radarr", at=0)]))
        self.assertFalse(self.check())
        schedule.write_text(json.dumps([dict(what="run", app="radarr", at=now() - 60)]))
        self.assertFalse(self.check())
        schedule.write_text(json.dumps([dict(what="run", app="radarr", at=now() - 900),
                                        dict(what="run", app="removed", at=now() - 900)]))
        self.assertEqual(self.check(1), "radarr: the scheduled job did not finish")
        self.assertFalse(self.check(1))  # unchanged warning is not printed twice
        self.cli("run", "radarr")
        self.assertFalse(self.check())

    def test_check_healthy_then_two_failures_then_recovery(self):
        self.job("health", "apps = radarr\n", "no")
        self.tidy("health")
        self.assertFalse(self.check())
        self.r.fault["health"] = 500
        self.tidy("health", code=(0, 1))
        self.check()
        self.tidy("health", code=(0, 1))
        self.assertTrue(self.check(1))
        self.assertFalse(self.check((0, 1)))
        self.r.fault.clear()
        self.tidy("health")
        self.assertFalse(self.check())
        self.unchanged()

    def lists(self, live="yes", limit=25):
        self.job("lists", LISTS.replace("= 25", f"= {limit}"), live)
        self.r.data["tag"] = [dict(id=1, label="auto"), dict(id=2, label="preserve")]
        other = dict(id=4, name="Spanish")
        self.r.data["movie"] = [
            movie(1, tags=[1], hasFile=True, originalLanguage=other),
            movie(2, tags=[1], hasFile=True, genres=["Music"]),
            movie(3, tags=[1], title="Cactus Loop", keywords=["Cactus"], hasFile=True),
            movie(4, tags=[1], year=1999),
            movie(5, tags=[1], isAvailable=False, status="announced", digitalRelease=stamp(now() + 90000)),
            movie(6, tags=[1, 2], originalLanguage=other),
            movie(7, genres=["Music"]),
            movie(8, tags=[1], hasFile=True, year=1999),
            movie(
                9,
                tags=[1],
                hasFile=True,
                isAvailable=False,
                status="announced",
                digitalRelease=stamp(now() + 90000),
            ),
            movie(10, tags=[1], originalLanguage=dict(id=0, name="Unknown")),
            movie(11, tags=[1], year=2000),
            movie(12, tags=[1], originalLanguage=dict(id=2, name="French")),
            movie(13, tags=[1], title="Lizard Orbit", keywords=["lizard"]),
        ]

    def test_list_rules_files_exclusions_exact_limit(self):
        self.lists(limit=6)
        self.tidy("lists")
        drops = deletions(self.r, "movie")
        self.assertEqual(set(drops), {1, 2, 3, 4, 5, 13})
        for i, q in drops.items():
            if i <= 3:
                self.assertEqual(q.get("deleteFiles"), "true")
            self.assertTrue(
                q.get("addImportExclusion") == "true"
                or any(
                    m == "POST" and p == "exclusions" and b["tmdbId"] == 900000 + i
                    for m, p, _, b in self.r.writes
                )
            )
        self.assertFalse(self.s.calls)
        self.read("tidy-lists.json")

    def test_list_takes_over_other_exclusions(self):
        file = self.root / "held.tsv"
        self.lists()
        self.job("lists", LISTS + f"held_file.radarr = {file}\n")
        self.r.data["movie"] = []
        due, later, gone = movie(5), movie(6, digitalRelease=stamp(now() + 90000)), movie(7)
        self.r.catalog = [due, later]
        self.r.data["exclusions"] = [
            dict(id=20 + n, tmdbId=m["tmdbId"], movieTitle=m["title"], movieYear=m["year"])
            for n, m in enumerate([due, later, gone])
        ]
        line = "2026-01-01T00:00:00Z\t{}\t2026\tTitle\n".format
        text = "".join(line(m["tmdbId"]) for m in (due, later, gone)) + "junk\n"
        file.write_text(text + line(due["tmdbId"])[:-1])  # the last line is still being written
        held = lambda: [m["tmdb"] for m in json.loads((self.state / "tidy-lists.json").read_text())["held"]]
        self.tidy("lists", "--dry-run")
        self.assertFalse(self.r.writes)
        self.assertEqual(len(held()), 3)
        self.tidy("lists")
        self.assertEqual([w[1] for w in self.r.writes], ["exclusions/20"])
        self.assertEqual(held(), [later["tmdbId"]])
        # Lines already taken stay taken; a new line for the same movie counts again.
        self.tidy("lists")
        self.assertEqual([w[1] for w in self.r.writes], ["exclusions/20"])
        self.r.data["exclusions"].append(dict(id=30, tmdbId=due["tmdbId"], movieTitle="x", movieYear=2026))
        file.write_text(text + line(due["tmdbId"]))
        self.tidy("lists")
        self.assertEqual([w[1] for w in self.r.writes], ["exclusions/20", "exclusions/30"])
        self.assertEqual(file.read_text(), text + line(due["tmdbId"]))

    def test_list_temporary_exclusion_only(self):
        self.lists()
        row = self.r.data["movie"][4]
        self.r.data["movie"] = [row]
        self.tidy("lists")
        self.assertIn(5, deletions(self.r, "movie"))
        self.r.data["exclusions"] = [
            dict(id=21, tmdbId=row["tmdbId"], movieTitle=row["title"], movieYear=row["year"]),
            dict(id=22, tmdbId=900088, movieTitle="Other", movieYear=2001),
        ]
        self.tidy("lists")
        self.assertFalse(deletions(self.r, "exclusions"))
        # Time-travel the stored release date and lookup result, preserving unrelated exclusions.
        f = self.state / "tidy-lists.json"
        old = row["digitalRelease"]
        f.write_text(
            f.read_text()
            .replace(old[:10], stamp(now() - 90000)[:10])
            .replace(str(calendar.timegm(time.strptime(old, "%Y-%m-%dT%H:%M:%SZ"))), str(now() - 90000))
        )
        self.r.data["movie"] = [movie(5)]
        self.tidy("lists")
        self.assertEqual(set(deletions(self.r, "exclusions")), {21})

    def test_lists_over_limit_atomic_and_check_hard(self):
        self.lists(limit=5)
        self.tidy("lists", code=(0, 1))
        self.unchanged()
        self.assertTrue(self.check(1))
        self.assertFalse(self.check((0, 1)))

    def test_lists_dry_not_live_and_failed_tags(self):
        for live, args in [("no", ()), ("yes", ("--dry-run",))]:
            self.lists(live)
            self.tidy("lists", *args)
            self.unchanged()
            self.assertTrue(any(e["kind"] == "lists" and e["action"] == "would-do" for e in self.lines()))
        self.r.fault["tag"] = "invalid"
        self.tidy("lists", code=(0, 1))
        self.unchanged()
