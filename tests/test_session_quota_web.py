"""web_ui 接「最多錄幾場」的膠水（workbench#1015）：錄滿停用、不走每日重置、改大或清空就恢復。

flask 用假的（同 test_danmaku_connect），設定檔放 tempdir，DB 查詢與改 URL_config 用假的。
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
from test_danmaku_connect import _load_web_ui

URL = "https://live.douyin.com/100001"


class QuotaWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.web_ui = _load_web_ui()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        w = self.web_ui
        self.rows = []
        self.enabled = {URL: True}

        def fake_set_enabled(url, enabled, reason=""):
            if self.enabled.get(url) == enabled:
                return False
            self.enabled[url] = enabled
            return True

        for target, value in (
            ("LIMITS_FILE", Path(self.tmp.name) / "streamer_limits.json"),
            ("set_enabled", fake_set_enabled),
            ("_quota_sessions", lambda url, since: list(self.rows)),
            ("active_sessions", lambda: []),
            ("list_entries", lambda: [{"url": u, "enabled": v} for u, v in self.enabled.items()]),
        ):
            p = mock.patch.object(w, target, value)
            p.start()
            self.addCleanup(p.stop)

    def _limit_since(self, n, hours=10):
        """設定上限，起算時間往前挪（測試裡的場次是幾小時前錄的）。"""
        w = self.web_ui
        w.set_limit(URL, max_sessions=n)
        data = w.load_limits()
        data[URL]["sessions_since"] = self._ago(hours)
        w.save_limits(data)

    def _ago(self, hours):
        return (datetime.now() - timedelta(hours=hours)).isoformat(timespec="seconds")

    def test_full_then_disabled_and_not_daily_reset(self):
        w = self.web_ui
        self._limit_since(1)
        self.rows = [(self._ago(3), self._ago(2))]
        w._enforce_limits_once()
        self.assertFalse(self.enabled[URL])
        state = w.load_limits()["_state"][URL]
        self.assertEqual(state["reason"], "max_sessions_reached")
        # 假裝停用是前天的事：每日重置不該把它開回來
        data = w.load_limits()
        data["_state"][URL]["disabled_at"] = (datetime.now() - timedelta(days=2)).isoformat(timespec="seconds")
        w.save_limits(data)
        w._enforce_limits_once()
        self.assertFalse(self.enabled[URL])

    def test_enabled_elsewhere_is_rechecked_and_disabled_again(self):
        w = self.web_ui
        self._limit_since(1)
        self.rows = [(self._ago(3), self._ago(2))]
        w._enforce_limits_once()
        self.assertFalse(self.enabled[URL])
        self.enabled[URL] = True                 # Discord／批量／直接改檔打開，_state 沒清
        w._enforce_limits_once()                 # 這一輪清掉原因
        self.assertNotIn(URL, w.load_limits()["_state"])
        w._enforce_limits_once()                 # 下一輪照場數：還是滿的 → 再停用
        self.assertFalse(self.enabled[URL])
        self.assertEqual(w.load_limits()["_state"][URL]["reason"], "max_sessions_reached")

    def test_still_recording_is_not_cut(self):
        w = self.web_ui
        w.set_limit(URL, max_sessions=1)
        self.rows = [(self._ago(0), None)]
        w._enforce_limits_once()
        self.assertTrue(self.enabled[URL])

    def test_raise_or_clear_resumes(self):
        w = self.web_ui
        self._limit_since(1)
        self.rows = [(self._ago(3), self._ago(2))]
        w._enforce_limits_once()
        self.assertFalse(self.enabled[URL])
        w.set_limit(URL, max_sessions=1)        # 一樣大：還是滿的
        self.assertFalse(self.enabled[URL])
        w.set_limit(URL, max_sessions=2)        # 改大
        self.assertTrue(self.enabled[URL])
        self.assertNotIn(URL, w.load_limits()["_state"])
        self.rows.append((self._ago(1.2), self._ago(1)))
        w._enforce_limits_once()
        self.assertFalse(self.enabled[URL])
        w.set_limit(URL, max_sessions=0)        # 清空
        self.assertTrue(self.enabled[URL])
        self.assertNotIn("max_sessions", w.load_limits().get(URL, {}))

    def test_recorded_count_for_overview(self):
        w = self.web_ui
        self.assertIsNone(w.quota_recorded(URL, {}))
        self.rows = [(self._ago(3), self._ago(2))]
        self.assertEqual(w.quota_recorded(URL, {"max_sessions": 3, "sessions_since": self._ago(10)}), 1)


if __name__ == "__main__":
    unittest.main()
