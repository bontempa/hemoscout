#!/usr/bin/env python3
"""Usage: python3 tests/run_all.py BINARY | --self-test. Includes a real 60s lock timeout.

Interpretations of CONTRACT.md used by this independent suite:
* Times are Unix seconds. The rolling interval excludes exactly one hour ago;
  every attempt counts, including repeated IDs (even after compaction). The
  hot interval includes its start and excludes its end. No date skips grace.
  A pass never inherits another pass's cooldown. A failed pair ends in error.
* A broken search line might have occupied one slot; ignoring it cannot grant
  that slot. Malformed legacy files stop migration. Count and age limits apply together.
  A status file carries next=0. Atomic replacement is observed by holding an
  old descriptor; crash tests cannot prove a physical fsync or power-loss safety.
* Only-tags are OR; skip wins. Unresolved allow lists match nothing. Waiting
  reasons are human-readable English; until is an absolute retry timestamp.
  A sorted first page means the configured ascending Arr sort, not release order.
  Sonarr rotation starts at the first monitored series. Randomness is sampled.
* Session flags, limits, Host and HTTP rejection codes follow hemodock tests.
  The first schedule is due immediately. Busy covers all three controls across
  apps; before is exclusive and more counts matching records. Days may be sparse.
* Tidy live is independent of search live. Queue matching uses statusMessages;
  review age starts at first observation. A new search may be explicit or via
  skipRedownload=false. Hooks and reset counters survive separate invocations.
  Indexer warnings trigger resets; quiet holds client warnings, resets
  and the lockout a reset would clear. SQL is passed by argument. The second unreachable check is hard;
  an unchanged hard failure must be silent, with repeat exit status unspecified.
* List languages are allowed, genres/keywords forbidden, matches case-insensitive;
  keyword is a TMDb keyword, not title text. Temporary exclusions use a stored date or lookup.
  No tidy state schema was prescribed: age tests shift timestamps, not IDs.
"""

import ast
import collections
import http.client
import importlib
import json
import os
from pathlib import Path
import socket
import sys
import time
import unittest

from fake_arr import Case, HOST, episode, movie, reserve, search


class SelfTest(Case):
    def send(self, path, body=None):
        c = http.client.HTTPConnection(HOST, self.port, timeout=4)
        try:
            c.request(
                "GET" if body is None else "POST",
                path,
                None if body is None else json.dumps(body),
                {"X-Api-Key": self.key.read_text()},
            )
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def test_arr_paging_sort_filter_version(self):
        for path in ("wanted/missing", "wanted/cutoff"):
            self.r.data[path] = [movie(3), movie(2), movie(1, monitored=False)]
            code, raw = self.send(
                "/radarr/api/v3/" + path + "?page=2&pageSize=1&sortKey=movieMetadata.sortTitle&monitored=true"
            )
            self.assertEqual(code, 200)
            page = json.loads(raw)
            self.assertEqual((page["totalRecords"], page["records"][0]["id"]), (2, 3))
        self.s.data["episode"] = [episode(1), episode(2, 2)]
        self.assertEqual(
            json.loads(self.send("/sonarr/api/v3/episode?seriesId=2")[1]), self.s.data["episode"][1:]
        )
        self.r.data["queue"] = [dict(id=i) for i in range(3)]
        self.assertEqual(
            json.loads(self.send("/radarr/api/v3/queue?page=2&pageSize=2")[1])["records"], [dict(id=2)]
        )
        self.assertEqual(self.send("/prowlarr/api/v1/health"), (200, b"[]"))
        self.assertEqual(self.send("/prowlarr/api/v3/health")[0], 404)

    def test_resource_reads_and_exclusions(self):
        from fake_arr import series
        from tidy_test import manual

        self.r.data["movie"] = [movie(4)]
        self.r.data["tag"] = [dict(id=4, label="green")]
        self.s.data["series"] = [series(4)]
        self.s.data["manualimport"] = [manual(1), manual(2)]
        for app, arr, path in [
            ("radarr", self.r, "movie"),
            ("radarr", self.r, "system/status"),
            ("radarr", self.r, "tag"),
            ("sonarr", self.s, "series"),
        ]:
            self.assertEqual(json.loads(self.send(f"/{app}/api/v3/{path}")[1]), arr.data[path])
        self.assertEqual(
            json.loads(self.send("/sonarr/api/v3/manualimport?downloadId=FAKE1")[1]),
            self.s.data["manualimport"][:1],
        )
        c = http.client.HTTPConnection(HOST, self.port, timeout=4)
        try:
            c.request(
                "DELETE",
                "/radarr/api/v3/movie/4?addImportExclusion=true",
                headers={"X-Api-Key": self.credential},
            )
            self.assertEqual(c.getresponse().status, 200)
        finally:
            c.close()
        self.assertFalse(self.r.data["movie"])
        (row,) = json.loads(self.send("/radarr/api/v3/exclusions")[1])
        self.assertEqual(row["tmdbId"], 900004)

    def test_faults(self):
        self.r.data["wanted/missing"] = [movie(1)]
        self.r.fault["wanted/missing"] = [401, 500, "invalid", "half", "slow", "control", "huge"]
        path = "/radarr/api/v3/wanted/missing"
        for code in [401, 500]:
            self.assertEqual(self.send(path)[0], code)
        with self.assertRaises(json.JSONDecodeError):
            json.loads(self.send(path)[1])
        with self.assertRaises(http.client.IncompleteRead):
            self.send(path)
        start = time.monotonic()
        self.assertEqual(self.send(path)[0], 200)
        self.assertGreaterEqual(time.monotonic() - start, 0.9)
        self.assertIn("\x1b", json.loads(self.send(path)[1])["records"][0]["title"])
        self.assertGreater(len(self.send(path)[1]), 999999)
        with reserve() as sock, self.assertRaises(ConnectionRefusedError):
            socket.create_connection(sock.getsockname(), 1).close()

    def test_reject_premature_post_wrong_id_and_batch(self):
        cmd = dict(name="MoviesSearch", movieIds=[5])
        path = "/radarr/api/v3/command"
        self.assertEqual(self.send(path, cmd)[0], 200)
        self.seed([search(5)])
        with self.assertRaises(AssertionError):
            self.commands([5])  # journal created too late
        self.r.writes.clear()
        self.r.before.clear()
        self.send(path, cmd)
        self.commands([5])
        for wrong in ([], [6], [5, 5]):
            with self.assertRaises(AssertionError):
                self.commands(wrong)
        self.r.writes[0][-1]["movieIds"].append(6)
        with self.assertRaises(AssertionError):
            self.commands([5])

    def test_sandbox_recorders_and_safety_oracle(self):
        import tidy_test

        t = tidy_test.Tidy()
        self.addCleanup(t.doCleanups)
        t.setUp()
        t.unchanged()
        t.recorder("docker")
        t.recorder("sqlite3")
        import subprocess

        for args in [["docker", "stop", "fake-nebula"], ["sqlite3", str(t.root / "fiction.db"), "UPDATE"]]:
            subprocess.run(args, env=t.env, cwd=t.root, check=True)
        with self.assertRaises(AssertionError):
            t.assert_reset(1)
        with self.assertRaises(AssertionError):
            t.unchanged()
        subprocess.run(["docker", "start", "fake-nebula"], env=t.env, cwd=t.root, check=True)
        t.assert_reset(1)

    def test_inventory_rejects_partial_and_duplicate(self):
        self.assertFalse(complete(["a", "b"], ["a"]))
        self.assertFalse(complete(["a", "b"], ["a", "a"]))
        self.assertFalse(complete([], []))
        self.assertTrue(complete(["a", "b"], ["b", "a"]))


def complete(expected, seen):
    return bool(expected) and collections.Counter(expected) == collections.Counter(seen)


def inventory(module):
    tree = ast.parse(Path(module.__file__).read_text())
    for cls in tree.body:
        if isinstance(cls, ast.ClassDef):
            for fn in cls.body:
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name.startswith("test_"):
                    yield ".".join([module.__name__, cls.name, fn.name])


class Report(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.seen = []
        self.passed = []

    def startTest(self, test):
        super().startTest(test)
        self.seen.append(test.id())

    def addSuccess(self, test):
        super().addSuccess(test)
        self.passed.append(test.id())
        print("ok", test.id(), flush=True)

    def problem(self, test, err):
        tb = err[2]
        while tb.tb_next and "unittest" not in tb.tb_next.tb_frame.f_code.co_filename:
            tb = tb.tb_next
        where = Path(tb.tb_frame.f_code.co_filename).name + ":" + str(tb.tb_lineno)
        text = " ".join(str(err[1]).split())
        for key in ("token", "credential"):
            value = getattr(test, key, None)
            if value:
                text = text.replace(value, "[redacted]")
        text = text[:250]
        print("FAIL", test.id(), where, err[0].__name__, text, flush=True)

    def addError(self, test, err):
        super().addError(test, err)
        self.problem(test, err)

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.problem(test, err)

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        print("FAIL", test.id(), "skipped", flush=True)


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    if sys.argv[1] == "--self-test":
        modules = [sys.modules[__name__]]
    else:
        binary = Path(sys.argv[1]).resolve()
        if not binary.is_file() or not os.access(binary, os.X_OK):
            print("not an executable file")
            return 1
        Case.binary = str(binary)
        modules = [importlib.import_module(x) for x in ("cycle_test", "backlog_pagination_test", "web_test", "tidy_test", "outcomes_test", "history_test", "history_compat_test", "notify_test")]
    expected = [name for mod in modules for name in inventory(mod)]
    report = Report()
    for mod in modules:
        unittest.defaultTestLoader.loadTestsFromModule(mod).run(report)
    print(f"{len(report.passed)} passed, {report.testsRun} ran, {len(expected)} defined")
    return int(
        not (report.wasSuccessful() and complete(expected, report.seen) and complete(expected, report.passed))
    )


if __name__ == "__main__":
    sys.exit(main())
