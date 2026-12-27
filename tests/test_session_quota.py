"""Tests for src/session_quota.py（每位主播最多錄幾場，workbench#1015）。
Run from repo root: python -m unittest discover -s tests -v"""
import sys, os, unittest
from datetime import datetime
sys.path.insert(0, os.path.dirname(__file__))
from _loadmod import load
sq = load("session_quota")

SINCE = "2026-12-01T00:00:00"
NOW = datetime(2026, 12, 27, 12, 0, 0)


class CountShowsTests(unittest.TestCase):
    def test_only_sessions_after_since(self):
        rows = [("2026-11-30T20:00:00", "2026-11-30T22:00:00"),
                ("2026-12-02T20:00:00", "2026-12-02T22:00:00")]
        self.assertEqual(sq.count_shows(rows, SINCE), 1)

    def test_reconnect_within_gap_is_same_show(self):
        rows = [("2026-12-02T20:00:00", "2026-12-02T20:40:00"),
                ("2026-12-02T20:45:00", "2026-12-02T22:00:00"),
                ("2026-12-03T20:00:00", "2026-12-03T21:00:00")]
        self.assertEqual(sq.count_shows(rows, SINCE), 2)

    def test_gap_longer_than_threshold_is_new_show(self):
        rows = [("2026-12-02T20:00:00", "2026-12-02T20:40:00"),
                ("2026-12-02T21:20:00", "2026-12-02T22:00:00")]
        self.assertEqual(sq.count_shows(rows, SINCE), 2)

    def test_active_session_counts(self):
        rows = [("2026-12-27T11:00:00", None)]
        self.assertEqual(sq.count_shows(rows, SINCE), 1)

    def test_unordered_and_bad_rows(self):
        rows = [("2026-12-03T20:00:00", "2026-12-03T21:00:00"), ("壞掉", None),
                ("2026-12-02T20:00:00", "2026-12-02T21:00:00")]
        self.assertEqual(sq.count_shows(rows, SINCE), 2)

    def test_no_since_counts_nothing(self):
        self.assertEqual(sq.count_shows([("2026-12-02T20:00:00", None)], None), 0)


class ShouldDisableTests(unittest.TestCase):
    def test_full_and_ended_long_ago(self):
        rows = [("2026-12-26T20:00:00", "2026-12-26T22:00:00")]
        self.assertTrue(sq.should_disable(1, rows, SINCE, NOW))

    def test_not_full(self):
        rows = [("2026-12-26T20:00:00", "2026-12-26T22:00:00")]
        self.assertFalse(sq.should_disable(2, rows, SINCE, NOW))

    def test_full_but_still_recording_does_not_cut(self):
        rows = [("2026-12-27T11:00:00", None)]
        self.assertFalse(sq.should_disable(1, rows, SINCE, NOW))

    def test_full_but_just_ended_waits_for_reconnect_gap(self):
        rows = [("2026-12-27T10:00:00", "2026-12-27T11:50:00")]
        self.assertFalse(sq.should_disable(1, rows, SINCE, NOW))
        self.assertTrue(sq.should_disable(1, rows, SINCE, datetime(2026, 12, 27, 12, 20)))

    def test_unset_limit_never_disables(self):
        rows = [("2026-12-26T20:00:00", "2026-12-26T22:00:00")] * 5
        self.assertFalse(sq.should_disable(None, rows, SINCE, NOW))
        self.assertFalse(sq.should_disable(0, rows, SINCE, NOW))


class ApplyMaxSessionsTests(unittest.TestCase):
    def test_first_set_records_since(self):
        out = sq.apply_max_sessions({"note": "x"}, 3, "2026-12-27T12:00:00")
        self.assertEqual(out, {"note": "x", "max_sessions": 3, "sessions_since": "2026-12-27T12:00:00"})

    def test_change_keeps_since(self):
        cur = {"max_sessions": 3, "sessions_since": SINCE}
        out = sq.apply_max_sessions(cur, 5, "2026-12-27T12:00:00")
        self.assertEqual(out, {"max_sessions": 5, "sessions_since": SINCE})
        self.assertEqual(cur["max_sessions"], 3)  # 不改傳入的

    def test_clear_with_zero_or_blank(self):
        cur = {"max_sessions": 3, "sessions_since": SINCE, "note": "x"}
        self.assertEqual(sq.apply_max_sessions(cur, 0, "t"), {"note": "x"})
        self.assertEqual(sq.apply_max_sessions(cur, "", "t"), {"note": "x"})

    def test_none_means_untouched(self):
        cur = {"max_sessions": 3, "sessions_since": SINCE}
        self.assertEqual(sq.apply_max_sessions(cur, None, "t"), cur)


class ShouldResumeTests(unittest.TestCase):
    def test_raise_above_recorded_resumes(self):
        self.assertTrue(sq.should_resume(sq.REASON, 5, 3))

    def test_still_full_stays_disabled(self):
        self.assertFalse(sq.should_resume(sq.REASON, 3, 3))

    def test_cleared_resumes(self):
        self.assertTrue(sq.should_resume(sq.REASON, None, 3))

    def test_other_reasons_untouched(self):
        self.assertFalse(sq.should_resume("manual_stop", None, 0))


if __name__ == "__main__":
    unittest.main()
