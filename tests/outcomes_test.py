"""Independent CLI invocations, disposable Arr and local synthetic streams only."""
import json
import os
import shutil
import subprocess
from fake_arr import Case, episode, movie, now, search, series, stamp


def history(item, event, download="fixture-id", tv=False, **data):
    return {"episodeId" if tv else "movieId": item, "eventType": event,
            "downloadId": download, "sourceTitle": "Private.Release.Name",
            "date": stamp(now()), "data": data}


class Outcomes(Case):
    def cycle(self, name="radarr", *args):
        self.cli("run", name, *args)
        return self.read(f"status-{name}.json")

    def test_long_term_series_window_keeps_displaced_series(self):
        self.configure("sonarr", order="random", adaptive="yes", missing="no", upgrade="yes",
                       upgrade_batch=1, upgrade_per_hour=0, series_window=3)
        self.state.mkdir(mode=0o700)
        archive = self.state / "learning-sonarr.json"
        archive.write_text(json.dumps([dict(kind="upgrade", series=3, item=i, at=now()-days*86400,
                                            imported=True, won=True) for i, days in [(52, 96), (51, 190)]]))
        self.s.data["series"] = [series(i) for i in (1, 2, 3, 4)]
        self.s.data["episode"] = [episode(i, i, hasFile=True, episodeFile=dict(qualityCutoffNotMet=False))
                                  for i in (1, 2, 3, 4)]
        for _ in range(4):
            self.cycle("sonarr")
        reads = [q["seriesId"] for _, path, q, _ in self.s.calls if path == "episode"]
        self.assertEqual(reads, ["3", "2", "1", "4"])
        self.commands([3, 2, 1, 4], "sonarr")
        self.assertEqual(sum(x["won"] for x in self.read(archive.name)), 2)

    def test_learning_survives_short_window_and_recovers(self):
        self.configure(adaptive="yes", missing="no", upgrade="yes", upgrade_per_hour=1, upgrade_days=90)
        self.r.data["movie"] = [movie(12, hasFile=True, qualityCutoffNotMet=False)]
        last = now()-90*86400-120
        self.seed([search(12, kind="upgrade", at=last)])
        archive = self.state / "learning-radarr.json"
        attempts = self.state / "outcomes-radarr.json"
        attempts.write_text(json.dumps([dict(kind="upgrade", item=12, at=last-d*86400, failed=True)
                                        for d in (0, 91)]))
        self.assertEqual(self.cycle()["results"]["saved"], 1)
        self.assertEqual(self.read(attempts.name), [])
        self.assertEqual(len(self.read(archive.name)), 2)
        self.assertEqual(self.cycle()["results"]["saved"], 1)
        self.commands([])
        attempts.write_text(json.dumps([dict(kind="upgrade", item=12, at=now()-1, imported=True)]))
        self.assertEqual(self.cycle()["results"]["saved"], 0)
        self.assertEqual(self.read(archive.name), [])
        self.commands([12])

    def test_writable_root_rejects_special_files_nonzero_and_swapped_paths(self):
        root = self.root / "public"
        root.mkdir()
        root.chmod(0o777)
        self.configure(arr_root="/movies", library_root=root)
        path = root / "file.mkv"
        os.mkfifo(path)
        (root / "hard.mkv").write_bytes(b"fixture")
        os.link(root / "hard.mkv", root / "alias.mkv")
        probe = self.root / "ffprobe"
        payload = json.dumps({"streams": [{"codec_type": "video"}, {"codec_type": "audio", "channels": 2}]})
        probe.write_text("#!/bin/sh\necho ran >> log\necho '"+payload+"'\nexit 3\n")
        probe.chmod(0o700)
        self.r.data["wanted/missing"] = [movie(1), movie(2)]
        self.cycle()
        for item, name in enumerate(("file.mkv", "alias.mkv"), 1):
            self.r.data["history"].extend([history(item, "grabbed", str(item), releaseSource="UserInvokedSearch"),
                history(item, "downloadFolderImported", str(item), importedPath="/movies/"+name)])
        self.assertEqual(self.cycle()["results"]["samples"], [])
        log = self.root / "log"
        self.assertFalse(log.exists())
        path.unlink()
        path.write_bytes(b"placeholder")
        self.assertEqual(self.cycle()["results"]["samples"], [])
        self.assertEqual(log.read_text(), "ran\n")
        self.r.data["wanted/missing"] = [movie(3)]
        self.cycle()
        self.r.data["history"] = [history(3, "grabbed", "three", releaseSource="UserInvokedSearch"),
            history(3, "downloadFolderImported", "three", importedPath="/movies/file.mkv")]
        probe.write_text("#!/bin/sh\necho swap >> log\n/bin/mv public/file.mkv public/old.mkv\n"
                         "echo replaced > public/file.mkv\necho '"+payload+"'\n")
        self.assertEqual(self.cycle()["results"]["samples"], [])
        self.assertEqual(log.read_text(), "ran\nswap\n")
        self.assertEqual(path.read_text(), "replaced\n")
        # The writable root itself must not prevent a stable, pinned read.
        self.env["FFREPORT"] = "file=report"
        probe.write_text("#!/bin/sh\n[ -z \"$FFREPORT\" ] || exit 2\n"
                         "case \"$*\" in *'-protocol_whitelist file '*'-i /proc/'*'/fd/'*) ;; *) exit 4;; esac\n"
                         "echo '"+payload+"'\n")
        self.assertEqual(self.cycle()["results"]["samples"], [{"tracks": ["und 2ch"], "surround": "no"}])
        self.commands([1, 2, 3])

    def test_persistent_import_and_probe(self):
        self.configure(arr_root="/library", library_root=self.root)
        self.r.data["wanted/missing"] = [movie(42)]
        first = self.cycle()
        self.assertEqual(first["results"]["types"][0]["searches"], 1)
        self.r.data["wanted/missing"] = []
        self.r.data["history"] = [history(42, "grabbed", indexer="Fixture A"),
                                  history(43, "downloadFolderImported"),
                                  history(42, "downloadFolderImported", "other")]
        r = self.cycle()["results"]
        self.assertEqual((r["types"][0]["grabs"], r["types"][0]["imports"]), (1, 0))
        self.r.data["history"] = [history(42, "downloadFolderImported", importedPath="/library/file.mkv")]
        r = self.cycle()["results"]
        self.assertEqual((r["types"][0]["imports"], r["types"][0]["verified"]), (1, 0))
        path = self.root / "file.mkv"
        if os.environ.get("TEST_LOCAL_FFPROBE") == "1":
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=32x32",
                            "-f", "lavfi", "-i", "anullsrc=cl=5.1", "-f", "lavfi", "-i", "anullsrc=cl=stereo",
                            "-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:v", "ffv1", "-c:a", "ac3",
                            "-metadata:s:a:0", "language=eng", "-metadata:s:a:1", "language=fra", "-t", "0.2", path], check=True)
            (self.root / "ffprobe").symlink_to(shutil.which("ffprobe"))
        else:
            path.write_bytes(b"fixture")
            probe = self.root / "ffprobe"
            payload = {"streams": [{"codec_type": "video"},
                {"codec_type": "audio", "tags": {"language": "eng"}, "channels": 6, "channel_layout": "5.1(side)"},
                {"codec_type": "audio", "tags": {"language": "fra"}, "channels": 2}]}
            probe.write_text("#!/bin/sh\necho '" + json.dumps(payload) + "'\n")
            probe.chmod(0o700)
        r = self.cycle()["results"]
        self.assertEqual(r["samples"], [{"tracks": ["eng 5.1(side)", "fra 2ch"], "surround": "yes"}])
        self.assertEqual(r["indexers"][0]["verified"], 1)
        self.assertEqual(r["indexers"][0]["name"], "Fixture A")
        self.assertEqual(self.cycle()["results"], r)
        self.commands([42])
        for token in ("fixture-id", "Private.Release.Name", "file.mkv"):
            self.assertNotIn(token, (self.state / "outcomes-radarr.json").read_text())
        self.assertNotIn("downloadId", json.dumps(r))

    def test_disabled_corrupt_and_bounded_observations(self):
        self.configure(outcomes="no")
        self.r.data["wanted/missing"] = [movie(1)]
        self.cycle()
        file = self.state / "outcomes-radarr.json"
        self.assertFalse(file.exists())
        self.configure()
        file.write_text("broken")
        self.assertEqual(self.cycle()["results"]["note"], "Invalid outcomes")
        self.assertEqual(file.read_text(), "broken")
        rows = [dict(at=now(), item=i+1, kind="missing", rejected=True) for i in range(4100)]
        rows[-1]["at"] -= 31*86400
        file.write_text(json.dumps(rows))
        self.cycle()
        kept = self.read(file.name)
        self.assertLessEqual(len(kept), 4096)
        self.assertTrue(kept and all(x["at"] > now()-86400 for x in kept))
        self.assertNotIn("history", [c[1] for c in self.r.calls])
        self.commands([1])

    def test_probe_rejects_escape_and_symlink(self):
        root = self.root / "library"
        root.mkdir()
        probe = self.root / "ffprobe"
        probe.write_text("#!/bin/sh\necho called > called\n")
        probe.chmod(0o700)
        (self.root / "outside.mkv").write_bytes(b"fixture")
        (root / "link.mkv").symlink_to(self.root / "outside.mkv")
        self.configure(arr_root="/movies", library_root=root)
        self.r.data["wanted/missing"] = [movie(1), movie(2)]
        self.cycle()
        for item, path in enumerate(("/movies/link.mkv", "/movies/../outside.mkv"), 1):
            self.r.data["history"].extend([history(item, "grabbed", str(item)),
                history(item, "downloadFolderImported", str(item), importedPath=path)])
        s = self.cycle()["results"]["types"][0]
        self.assertEqual((s["imports"], s["verified"]), (2, 0))
        self.assertFalse((self.root / "called").exists())
        self.commands([1, 2])

    def test_repeated_failures_and_budget(self):
        self.configure(adaptive="yes", missing_days=1, missing_batch=1)
        self.r.data["wanted/missing"] = [movie(7)]
        self.cycle()
        self.r.data["history"] = [history(7, "grabbed", "one", indexer="A"), history(7, "downloadFailed", "one")]
        self.assertEqual(self.cycle()["results"]["types"][0]["failures"], 1)
        file = self.state / "outcomes-radarr.json"
        rows = self.read(file.name)
        rows[0]["at"] -= 190000
        rows[0]["grab"] -= 190000
        file.write_text(json.dumps(rows))
        self.seed([search(7, at=now()-190000)])
        self.r.data["history"] = []
        self.cycle()
        self.r.data["history"] = [history(7, "grabbed", "two", indexer="B"), history(7, "downloadFailed", "two")]
        self.assertEqual(self.cycle()["results"]["repeats"], 1)
        self.r.data["wanted/missing"].append(movie(8))
        self.seed([search(7, at=now()-87000)])
        status = self.cycle()
        self.assertEqual(status["results"]["saved"], 1)
        self.assertEqual(status["coverage"][0]["deferred"], 1)
        self.assertGreater(status["coverage"][0]["eligible"], now())
        self.commands([7, 7])
        self.assertEqual(len(self.ledger()), 1)
        self.seed([search(7, at=now()-110000)])
        self.cycle()
        self.commands([7, 7, 7])

    def test_coverage_queue_and_history_errors(self):
        self.configure("sonarr", missing_batch=1)
        self.s.data["wanted/missing"] = [episode(i) for i in range(1, 66)]
        c = self.cycle("sonarr")["coverage"][0]
        self.assertEqual((c["inspected"], c["total"], c["unevaluated"]), (50, 65, 15))
        self.assertGreater(c["estimate"], 0)
        self.s.data["history"] = [history(1, "grabbed", tv=True, indexer="Fixture")]
        self.s.data["queue"] = [dict(episodeId=1, downloadId="fixture-id", status="completed")]
        s = self.cycle("sonarr")["results"]["types"][0]
        self.assertEqual((s["downloads"], s["imports"]), (1, 0))
        self.s.fault["history"] = "invalid"
        self.assertEqual(self.cycle("sonarr")["results"]["note"], "History unavailable")
        self.commands([1, 2, 3], "sonarr")
        self.s.calls.clear()
        self.cycle("sonarr", "--dry-run")
        self.assertNotIn("history", [c[1] for c in self.s.calls])
