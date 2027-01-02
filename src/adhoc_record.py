"""臨時錄製（工作檯看直播的「錄製」按鈕）的純邏輯，IO 由 web_ui 注入、可單元測試。

- 錄「現在看的這一場」，不加入監控主播清單（不碰 URL_config.ini、不經過錄影 exe）。
- 綁著頁面：按停止、換主播、離開頁面時前端會直接送停止；前端每 10 秒送心跳，超過 HEARTBEAT_TIMEOUT 秒沒心跳
  （停止沒送到、手機沒電）才自動停。斷線幾分鐘再連回來，錄製還在。
- 斷流（ffmpeg 自己結束）先接回去：每 RECONNECT_EVERY 秒重新解析一次直播間，還在播就換一個檔接著錄（同一筆錄製）；
  確定關播、或 RECONNECT_FOR 秒都接不上才結束。這段時間 state 仍是 recording，另外帶 reconnecting=true。
- web_ui 直接起 ffmpeg 以 -c copy 錄 FLV（沒有 FLV 才用 HLS），先寫 .ts，停止後轉封裝成 .mp4（失敗就保留 .ts）。
- 安全上限：同時最多 MAX_ACTIVE 場、每場最長 MAX_SECONDS（ffmpeg -t）。
"""
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

HEARTBEAT_TIMEOUT = 300
RECONNECT_EVERY = 10
RECONNECT_FOR = 300
MAX_ACTIVE = 3
MAX_SECONDS = 6 * 3600
FOLDER = "手動錄製"
USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/130.0.0.0 Safari/537.36")

# 錄最好的畫質：原畫 → 超清 → 高清 → 標清（純音訊不錄）
_RECORD_ORDER = ["origin", "hd", "sd", "md", "ld"]


def _https(u: str) -> str:
    return "https://" + u[len("http://"):] if u.startswith("http://") else u


def best_record_url(room: Dict[str, Any], stream_data: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """room_data（與解析好的 stream_data）→ {"url", "quality", "kind"}：優先 FLV（單一連線、最穩），沒有才 HLS。"""
    for key in _RECORD_ORDER:
        main = ((stream_data or {}).get(key) or {}).get("main") or {}
        for kind in ("flv", "hls"):
            u = main.get(kind)
            if u:
                return {"url": _https(u), "quality": key, "kind": kind}
    su = (room or {}).get("stream_url") or {}
    for kind, field in (("flv", "flv_pull_url"), ("hls", "hls_pull_url_map")):
        m = su.get(field) or {}
        for k in ("FULL_HD1", "HD1", "SD2", "SD1"):
            if m.get(k):
                return {"url": _https(m[k]), "quality": k, "kind": kind}
    return None


def stream_state(room: Optional[Dict[str, Any]]) -> str:
    """斷流之後這一場還在不在："live"／"over"／"unknown"。抖音擋下查詢時回空的或缺欄位，那不算關播。"""
    status = (room or {}).get("status")
    if status is None:
        return "unknown"
    if status != 2:
        return "over"
    return "live" if room.get("stream_url") else "unknown"


def safe_name(name: str, fallback: str = "未命名") -> str:
    """Windows 檔名不能有 \\/:*?"<>| 與控制字元；去頭尾空白與點，最長 40 字。"""
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", (name or "").strip()).strip(" .")
    return (s or fallback)[:40]


def plan_output(save_root: Path, anchor: str, now: datetime) -> Path:
    """<直播保存路径>/手動錄製/<主播>/<主播>_YYYY-MM-DD_HH-MM-SS.ts"""
    a = safe_name(anchor)
    return Path(save_root) / FOLDER / a / f"{a}_{now:%Y-%m-%d_%H-%M-%S}.ts"


def ffmpeg_cmd(ffmpeg: str, src: str, out: Path, max_seconds: int = MAX_SECONDS) -> List[str]:
    return [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-rw_timeout", "15000000",
        "-user_agent", USER_AGENT,
        "-headers", "Referer: https://live.douyin.com/\r\n",
        "-i", src,
        "-map", "0", "-c", "copy", "-t", str(int(max_seconds)),
        "-f", "mpegts", str(out),
    ]


def remux_cmd(ffmpeg: str, ts: Path) -> List[str]:
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(ts),
            "-map", "0", "-c", "copy", "-movflags", "+faststart", str(ts.with_suffix(".mp4"))]


class LimitError(Exception):
    pass


class AdhocRegistry:
    """進行中的臨時錄製。spawn(cmd) 回傳 process-like（poll()／terminate()／stdin）；stop(proc) 由 web_ui 注入（送 q 優雅結束）。"""

    def __init__(self, spawn: Callable[[List[str]], Any], stop: Callable[[Any], None],
                 clock: Callable[[], float] = time.time, max_active: int = MAX_ACTIVE,
                 timeout: int = HEARTBEAT_TIMEOUT, max_seconds: int = MAX_SECONDS,
                 reconnect_for: int = RECONNECT_FOR):
        self._spawn = spawn
        self._stop = stop
        self._clock = clock
        self.max_active = max_active
        self.timeout = timeout
        self.max_seconds = max_seconds
        self.reconnect_for = reconnect_for
        self._lock = threading.Lock()
        self._items: Dict[str, Dict[str, Any]] = {}
        self._segments: List[Dict[str, Any]] = []  # 斷流前錄好的那幾段，等著轉檔

    def start(self, url: str, anchor: str, cmd: List[str], out: Path) -> Dict[str, Any]:
        with self._lock:
            self._reap_locked()
            for it in self._items.values():
                if it["url"] == url and it["state"] == "recording":
                    it["seen"] = self._clock()
                    return self._public(it)  # 同一場已經在錄：沿用（重新整理頁面、重複按）
            if sum(1 for it in self._items.values() if it["state"] == "recording") >= self.max_active:
                raise LimitError(f"同時最多錄 {self.max_active} 場")
            proc = self._spawn(cmd)
            now = self._clock()
            rid = uuid.uuid4().hex[:12]
            self._items[rid] = {"id": rid, "url": url, "anchor": anchor, "file": str(out), "proc": proc,
                                "started": now, "seen": now, "state": "recording", "reason": None, "ended": None,
                                "lost": None, "tried": now}
            return self._public(self._items[rid])

    def heartbeat(self, rid: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            self._reap_locked()
            it = self._items.get(rid)
            if it is None:
                return None
            if it["state"] == "recording":
                it["seen"] = self._clock()
            return self._public(it)

    def stop(self, rid: str, reason: str = "stopped") -> Optional[Dict[str, Any]]:
        with self._lock:
            it = self._items.get(rid)
            if it is None:
                return None
            self._end_locked(it, reason)
            return self._public(it)

    def reap(self) -> List[Dict[str, Any]]:
        """心跳逾時的停掉、斷流太久接不上的與到上限的標成 ended；回傳這次結束的，web_ui 拿去轉 mp4。"""
        with self._lock:
            return self._reap_locked()

    def due_reconnect(self) -> List[Dict[str, Any]]:
        """斷流中、該再試一次的（每場 RECONNECT_EVERY 秒一次）。"""
        with self._lock:
            self._reap_locked()
            now = self._clock()
            due = [it for it in self._items.values()
                   if it["state"] == "recording" and it["lost"] is not None and now - it["tried"] >= RECONNECT_EVERY]
            for it in due:
                it["tried"] = now
            return [self._public(it) for it in due]

    def seconds_left(self, rid: str) -> int:
        with self._lock:
            it = self._items.get(rid)
            return max(0, int(self.max_seconds - (self._clock() - it["started"]))) if it else 0

    def reconnected(self, rid: str, cmd: List[str], out: Path) -> bool:
        """接著錄到新的檔；這段時間已經被停掉的回 False、不起 ffmpeg。"""
        with self._lock:
            it = self._items.get(rid)
            if it is None or it["state"] != "recording" or it["lost"] is None:
                return False
            proc = self._spawn(cmd)
            self._segments.append({**self._public(it), "reason": "reconnected"})
            it.update(proc=proc, file=str(out), lost=None)
            return True

    def give_up(self, rid: str) -> Optional[Dict[str, Any]]:
        """確定關播了：不用再接。"""
        return self.stop(rid, "stream_ended")

    def active(self) -> List[Dict[str, Any]]:
        with self._lock:
            self._reap_locked()
            return [self._public(it) for it in self._items.values() if it["state"] == "recording"]

    def drain_finished(self) -> List[Dict[str, Any]]:
        """已結束、還沒交給轉檔的（只交一次），含斷流前的那幾段；結束超過 10 分鐘的紀錄移除。"""
        with self._lock:
            out, self._segments = self._segments, []
            now = self._clock()
            for rid, it in list(self._items.items()):
                if it["state"] != "recording" and not it.get("handed"):
                    it["handed"] = True
                    out.append(self._public(it))
                if it["state"] != "recording" and it["ended"] and now - it["ended"] > 600:
                    self._items.pop(rid, None)
            return out

    def proc_of(self, rid: str) -> Any:
        with self._lock:
            it = self._items.get(rid)
            return it["proc"] if it else None

    # ── internal ──
    def _end_locked(self, it: Dict[str, Any], reason: str) -> None:
        if it["state"] != "recording":
            return
        try:
            self._stop(it["proc"])
        except Exception:
            pass
        it["state"] = "ended"
        it["reason"] = reason
        it["ended"] = self._clock()

    def _reap_locked(self) -> List[Dict[str, Any]]:
        now = self._clock()
        ended = []
        for it in self._items.values():
            if it["state"] != "recording":
                continue
            if it["proc"].poll() is not None and it["lost"] is None and now - it["started"] < self.max_seconds - 5:
                it["lost"] = it["tried"] = now  # 斷流：先接回去（web_ui 的 watch loop）
            if it["proc"].poll() is not None and (it["lost"] is None or now - it["lost"] > self.reconnect_for):
                it["state"] = "ended"
                it["reason"] = "stream_ended"
                it["ended"] = now
                ended.append(self._public(it))
            elif now - it["seen"] > self.timeout:
                self._end_locked(it, "left")
                ended.append(self._public(it))
        return ended

    def _public(self, it: Dict[str, Any]) -> Dict[str, Any]:
        end = it["ended"] if it["ended"] else self._clock()
        return {"id": it["id"], "url": it["url"], "anchor": it["anchor"], "file": it["file"],
                "state": it["state"], "reason": it["reason"],
                "reconnecting": it["state"] == "recording" and it["lost"] is not None,
                "startedAt": datetime.fromtimestamp(it["started"]).isoformat(timespec="seconds"),
                "elapsedSec": int(max(0, end - it["started"]))}
