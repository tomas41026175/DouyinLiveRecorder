"""看直播的彈幕一直停在「連線中」（2026-12-25 回報；彈幕庫從 10-19 起沒有新資料）的回歸測試。

兩個原因各一組：
1. 設定檔的「抖音cookie」留空時，web_ui 把下一行「快手cookie =」當成 cookie 去查直播間編號，
   抖音回空的；影片那條路會改成不帶 cookie 再試，彈幕這條不會，查不到就不連、也沒留下原因。
2. 彈幕 websocket 的 Cookie 沒有 ttwid 時，抖音不升級連線（回 200 空內容）。

都不連網路：flask、spider、websocket 與抖音首頁用假的，假的行為照 2026-12-25 對抖音實測的結果寫。
"""
import importlib.util
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
from _loadmod import load

danmaku_capture = load("danmaku_capture")

ROOM_URL = "https://live.douyin.com/123456789"
ROOM_ID = "7000000000000000001"


async def _fake_room(url, proxy_addr=None, cookies=None):
    """抖音：帶了無效的 cookie 就回不出直播間（spider 吞掉錯誤、回空名字），不帶就正常。"""
    if cookies:
        return {"anchor_name": ""}
    return {"anchor_name": "A", "status": 2, "stream_url": {"flv_pull_url": {}}, "id_str": ROOM_ID}


def _load_web_ui():
    """web_ui 要 flask；這裡只借它查編號的函式，路由裝飾器原樣放行就好。"""
    class App:
        def __init__(self, *a, **k):
            pass

        def __getattr__(self, name):
            return lambda *a, **k: (lambda f: f)

    flask = types.ModuleType("flask")
    flask.Flask = App
    flask.jsonify = flask.request = flask.send_from_directory = flask.send_file = flask.abort = None
    path = Path(__file__).resolve().parent.parent / "web_ui.py"
    spec = importlib.util.spec_from_file_location("web_ui_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    with mock.patch.dict(sys.modules, {"flask": flask}), mock.patch.object(sys, "path", list(sys.path)):
        spec.loader.exec_module(mod)
    return mod


class RoomIdLookupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.web_ui = _load_web_ui()

    def lookup(self, cookie_line):
        spider = types.ModuleType("src.spider")
        spider.get_douyin_web_stream_data = spider.get_douyin_app_stream_data = _fake_room
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "config.ini"
            cfg.write_text(f"[Cookie]\n{cookie_line}\n快手cookie = \n", encoding="utf-8-sig")
            with mock.patch.dict(sys.modules, {"src.spider": spider}), \
                    mock.patch.object(self.web_ui, "APP_CONFIG", cfg), \
                    mock.patch.object(self.web_ui, "_dm_roomid_cache", {}):
                return self.web_ui._douyin_cookie(), self.web_ui._resolve_douyin_room_id(ROOM_URL)

    def test_empty_cookie_setting_does_not_swallow_the_next_line(self):
        self.assertEqual(self.lookup("抖音cookie = "), ("", ROOM_ID))

    def test_expired_cookie_falls_back_to_no_cookie(self):
        self.assertEqual(self.lookup("抖音cookie = ttwid=old"), ("ttwid=old", ROOM_ID))


class FakeWS:
    """抖音：Cookie 沒有 ttwid 就不升級成 websocket；有就連上（這裡連上後馬上由對方關閉）。"""
    seen = []

    def __init__(self, host, port, path, headers, timeout=20):
        self.headers = headers
        self.sock = mock.Mock()

    def connect(self):
        FakeWS.seen.append(self.headers.get("Cookie", ""))
        if "ttwid=" not in FakeWS.seen[-1]:
            raise ConnectionError("ws handshake failed: HTTP/1.1 200 OK")

    def recv_frame(self):
        return 0x8, b""

    def close(self):
        pass


def _home_page(*set_cookie):
    """抖音直播首頁的回應：不用登入就會用 Set-Cookie 發訪客識別碼。"""
    resp = mock.MagicMock()
    resp.__enter__.return_value.headers.get_all.return_value = list(set_cookie)
    return mock.patch("urllib.request.urlopen", return_value=resp)


class HandshakeCookieTests(unittest.TestCase):
    def setUp(self):
        FakeWS.seen = []
        for p in (mock.patch.object(danmaku_capture, "_WS", FakeWS),
                  mock.patch.object(danmaku_capture, "_generate_ws_signature", lambda q: None),
                  mock.patch.object(danmaku_capture, "_last_error", None)):
            p.start()
            self.addCleanup(p.stop)

    def connect(self, cookies):
        danmaku_capture.DouyinDanmakuClient(ROOM_URL, ROOM_ID, "A", None, cookies=cookies).run()
        return FakeWS.seen, danmaku_capture._last_error

    def test_without_cookie_connects_as_a_visitor(self):
        with _home_page("__ac_nonce=n; Path=/", "ttwid=1%7Cabc; Path=/; Domain=douyin.com; HttpOnly"):
            self.assertEqual(self.connect(""), (["ttwid=1%7Cabc"], None))
            FakeWS.seen = []
            self.assertEqual(self.connect("sessionid=s"), (["sessionid=s; ttwid=1%7Cabc"], None))

    def test_own_ttwid_is_used_as_is(self):
        with _home_page() as home:
            self.assertEqual(self.connect("ttwid=mine; a=1"), (["ttwid=mine; a=1"], None))
        home.assert_not_called()

    def test_no_visitor_id_is_reported(self):
        with _home_page("__ac_nonce=n; Path=/"):
            seen, err = self.connect("")
        self.assertEqual(seen, [])
        self.assertIn("ttwid", err)


class CoordinatorErrorTests(unittest.TestCase):
    def test_room_without_id_is_reported(self):
        """查不到編號以前什麼都不記，控制台只看得到「連線中…」，兩個月沒人發現。"""
        with mock.patch.object(danmaku_capture, "_last_error", None), \
                mock.patch.object(danmaku_capture, "_coordinator", None):
            danmaku_capture.start_coordinator(lambda: [{"url": ROOM_URL, "anchor_name": "A"}], store=None,
                                              resolve_room_id=lambda url: None, poll_seconds=3600)
            deadline = time.time() + 5
            while danmaku_capture._last_error is None and time.time() < deadline:
                time.sleep(0.01)
            self.assertIn("A: ", danmaku_capture._last_error or "")


if __name__ == "__main__":
    unittest.main()
