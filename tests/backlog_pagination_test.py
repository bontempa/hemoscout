"""Adaptive ordered backlog pagination against the loopback fake Arr fixture."""

import unittest
from fake_arr import Case, episode, movie, series


M = "wanted/missing"


def wanted_calls(app):
    return [
        (q.get("page"), q.get("pageSize"))
        for method, path, q, _ in app.calls
        if method == "GET" and path == M
    ]


class BacklogPagination(Case):
    def test_ordered_scan_reduces_requests_and_preserves_decisions(self):
        self.configure(missing_batch=250, missing_per_hour=0, missing_days=0, live="no", order="oldest")
        rows = [movie(i, isAvailable=False) for i in range(1, 251)] + [movie(i) for i in range(251, 2001)]
        self.r.data[M] = rows
        self.cli("run", "radarr")
        self.assertEqual(wanted_calls(self.r), [("1", "50"), ("1", "250"), ("2", "250")])
        events = [e["item"] for e in self.lines() if e["action"] == "would-search"]
        self.assertEqual(events, list(range(251, 501)))
        status = self.read("status-radarr.json")
        self.assertEqual((status["missing"], status["unreleased"], status["ok"]), (2000, 250, True))

    def test_early_exit_does_not_prefetch_an_adaptive_chunk(self):
        self.configure(missing_batch=3, missing_per_hour=11, missing_days=0, live="no", order="oldest")
        self.r.data[M] = [movie(i) for i in range(1, 2001)]
        self.cli("run", "radarr")
        self.assertEqual(wanted_calls(self.r), [("1", "50")])
        self.assertEqual([e["item"] for e in self.lines() if e["action"] == "would-search"], [1, 2, 3])
        status = self.read("status-radarr.json")
        self.assertEqual((status["ready"], status["missing"]), (47, 2000))

    def test_last_partial_window_bound_is_not_treated_as_clamping(self):
        self.configure(missing_batch=200, missing_per_hour=0, missing_days=0, live="no", order="oldest")
        self.r.data[M] = [movie(i) for i in range(1, 121)]
        self.cli("run", "radarr")
        self.assertEqual(wanted_calls(self.r), [("1", "50"), ("1", "150")])
        self.assertEqual([e["item"] for e in self.lines() if e["action"] == "would-search"], list(range(1, 121)))

    def test_clamped_page_size_falls_back_to_learned_supported_chunks(self):
        self.configure(missing_batch=250, missing_per_hour=0, missing_days=0, live="no", order="oldest")
        self.r.data[M] = [movie(i, isAvailable=False) for i in range(1, 251)] + [
            movie(i) for i in range(251, 601)
        ]
        clamp = 100
        original = self.r.reply

        def clamp_reply(method, path, q, body):
            if method == "GET" and path == M and int(q.get("pageSize", "10")) > clamp:
                q = dict(q, pageSize=str(clamp))
            return original(method, path, q, body)

        self.r.reply = clamp_reply
        self.cli("run", "radarr")
        self.assertEqual(
            wanted_calls(self.r),
            [("1", "50"), ("1", "250"), ("2", "100"), ("3", "100"), ("4", "100"), ("5", "100")],
        )
        self.assertEqual(
            [e["item"] for e in self.lines() if e["action"] == "would-search"], list(range(251, 501))
        )
        self.assertEqual(self.read("status-radarr.json")["unreleased"], 250)

    def test_rejected_large_page_size_retries_with_base_window(self):
        self.configure(missing_batch=200, missing_per_hour=0, missing_days=0, live="no", order="oldest")
        self.r.data[M] = [movie(i) for i in range(1, 121)]
        self.r.fault[M] = [None, 400]
        self.cli("run", "radarr")
        self.assertEqual(
            wanted_calls(self.r),
            [("1", "50"), ("1", "150"), ("2", "50"), ("3", "50")],
        )
        self.assertEqual([e["item"] for e in self.lines() if e["action"] == "would-search"], list(range(1, 121)))
        self.assertTrue(self.read("status-radarr.json")["ok"])

    def test_rejected_large_page_size_422_also_retries_with_base_window(self):
        self.configure(missing_batch=200, missing_per_hour=0, missing_days=0, live="no", order="oldest")
        self.r.data[M] = [movie(i) for i in range(1, 121)]
        self.r.fault[M] = [None, 422]
        self.cli("run", "radarr")
        self.assertEqual(
            wanted_calls(self.r),
            [("1", "50"), ("1", "150"), ("2", "50"), ("3", "50")],
        )
        self.assertEqual([e["item"] for e in self.lines() if e["action"] == "would-search"], list(range(1, 121)))

    def test_later_clamp_never_infers_offset_and_rechecks_exact_current_pages(self):
        self.configure(missing_batch=5, missing_per_hour=0, missing_days=0, live="no", order="oldest")
        self.r.data[M] = [movie(i, isAvailable=i > 250) for i in range(1, 501)]
        original = self.r.reply

        def clamp_later(method, path, q, body):
            if method == "GET" and path == M and q.get("page") == "2" and q.get("pageSize") == "250":
                q = dict(q, pageSize="100")
            return original(method, path, q, body)

        self.r.reply = clamp_later
        self.cli("run", "radarr")
        self.assertEqual(wanted_calls(self.r), [("1", "50"), ("1", "250"), ("2", "250"), ("6", "50")])
        self.assertEqual([e["item"] for e in self.lines() if e["action"] == "would-search"], [251, 252, 253, 254, 255])
        self.assertEqual(self.read("status-radarr.json")["unreleased"], 250)

    def test_short_final_page_with_later_clamp_keeps_exact_tail(self):
        self.configure(missing_batch=250, missing_per_hour=0, missing_days=0, live="no", order="oldest")
        self.r.data[M] = [movie(i, isAvailable=i > 300) for i in range(1, 361)]
        original = self.r.reply

        def clamp_later(method, path, q, body):
            if method == "GET" and path == M and q.get("page") == "2" and q.get("pageSize") == "250":
                q = dict(q, pageSize="100")
            return original(method, path, q, body)

        self.r.reply = clamp_later
        self.cli("run", "radarr")
        self.assertEqual(
            wanted_calls(self.r),
            [("1", "50"), ("1", "250"), ("2", "250"), ("6", "50"), ("7", "50"), ("8", "50")],
        )
        self.assertEqual(
            [e["item"] for e in self.lines() if e["action"] == "would-search"], list(range(301, 361))
        )
        status = self.read("status-radarr.json")
        self.assertEqual((status["missing"], status["unreleased"]), (360, 300))

    def test_oversized_adaptive_reply_falls_back_to_exact_base_windows(self):
        self.configure(missing_batch=200, missing_per_hour=0, missing_days=0, live="no", order="oldest")
        self.r.data[M] = [movie(i, id=2147483648 + i) for i in range(1, 112)]
        self.r.fault[M] = "huge"
        self.cli("run", "radarr")
        self.assertEqual(
            wanted_calls(self.r),
            [("1", "50"), ("1", "150"), ("2", "50"), ("3", "50")],
        )
        status = self.read("status-radarr.json")
        self.assertEqual((status["ok"], status["missing"], status["waiting"]), (True, 111, 0))
        self.assertFalse([e for e in self.lines() if e["action"] == "would-search"])

    def test_other_http_failures_still_fail_the_cycle_without_retry(self):
        self.configure(missing_batch=200, missing_per_hour=0, missing_days=0, live="no", order="oldest")
        self.r.data[M] = [movie(i) for i in range(1, 121)]
        self.r.fault[M] = [None, 500]
        self.cli("run", "radarr", code=1)
        self.assertEqual(wanted_calls(self.r), [("1", "50"), ("1", "150")])
        status = self.read("status-radarr.json")
        self.assertEqual((status["ok"], status["error"]), (False, "HTTP 500"))

    def test_filtered_rows_keep_raw_fifty_row_window_boundaries(self):
        self.configure("sonarr", missing_batch=200, missing_per_hour=0, missing_days=0, live="no", order="oldest")
        rows = []
        for i in range(1, 121):
            item = episode(i, sid=(i % 7) + 1)
            if i % 9 == 0:
                item["seasonNumber"] = 0
            if i % 13 == 0:
                item["series"] = dict(item["series"], monitored=False)
            rows.append(item)
        self.s.data[M] = rows
        self.cli("run", "sonarr")
        self.assertEqual(wanted_calls(self.s), [("1", "50"), ("1", "150")])
        expected = [i for i in range(1, 121) if i % 9 != 0 and i % 13 != 0]
        self.assertEqual([e["item"] for e in self.lines() if e["action"] == "would-search"], expected)

    def test_random_order_keeps_base_windows_and_full_selection(self):
        self.configure(order="random", missing_batch=150, missing_per_hour=0, missing_days=0, live="no")
        self.r.data[M] = [movie(i) for i in range(1, 151)]
        self.cli("run", "radarr")
        calls = wanted_calls(self.r)
        self.assertTrue(calls and all(size == "50" for _, size in calls))
        self.assertEqual({page for page, _ in calls}, {"1", "2", "3"})
        ids = [e["item"] for e in self.lines() if e["action"] == "would-search"]
        self.assertEqual(sorted(ids), list(range(1, 151)))
        self.assertNotEqual(ids[:50], sorted(ids[:50]))


if __name__ == "__main__":
    import sys
    from pathlib import Path

    if len(sys.argv) != 2:
        raise SystemExit("usage: backlog_pagination_test.py BINARY")
    Case.binary = str(Path(sys.argv[1]).resolve())
    unittest.main(argv=[sys.argv[0]])
