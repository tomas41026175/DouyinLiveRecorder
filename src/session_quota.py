"""每位主播「最多錄幾場」的純邏輯（workbench#1015）。

使用者：「有些我只想錄幾場」。設定上限的那一刻記下 sessions_since，之後錄到的場次才算；
錄滿而且最後一場已經結束（不在錄、也過了重連的間隔）才停用監控，不會把正在錄的那場切掉。

「一場」：recording_sessions 一列是一次 ffmpeg 錄製，斷線重連會多出一列。前一列結束後
SHOW_GAP_SEC 內又開始的算同一場（同一場直播），不然網路抖一下就把場數吃掉。

不碰檔案、DB、設定檔：web_ui.py 讀好資料丟進來（AGENT.md §5 純邏輯與 IO 分離）。
"""
from datetime import datetime, timedelta

SHOW_GAP_SEC = 30 * 60
REASON = "max_sessions_reached"


def _parse(ts):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None


def count_shows(sessions, since, gap_sec=SHOW_GAP_SEC):
    """since 之後開始的場數。sessions：[(start_iso, end_iso 或 None), ...]，順序不拘。

    end 是 None＝還在錄；開始時間讀不到的略過。
    """
    since_dt = _parse(since)
    if since_dt is None:
        return 0
    rows = sorted(
        (s, _parse(e)) for s, e in ((_parse(a), b) for a, b in sessions)
        if s is not None and s >= since_dt
    )
    shows = 0
    last_end = None
    for start, end in rows:
        if last_end is None or start - last_end > timedelta(seconds=gap_sec):
            shows += 1
        # 還在錄的那列沒有結束時間：之後開始的都跟它算同一場
        last_end = datetime.max if end is None else max(end, last_end or end)
    return shows


def last_end_time(sessions, since):
    """since 之後最後一列的結束時間；有還在錄的回 None（代表沒結束）。沒有任何一列也回 None。"""
    since_dt = _parse(since)
    latest = None
    for a, b in sessions:
        start = _parse(a)
        if start is None or (since_dt is not None and start < since_dt):
            continue
        end = _parse(b)
        if end is None:
            return None
        latest = end if latest is None or end > latest else latest
    return latest


def should_disable(max_sessions, sessions, since, now, gap_sec=SHOW_GAP_SEC):
    """錄滿而且最後一場結束超過 gap_sec → True。沒設上限（None／0）永遠 False。"""
    if not max_sessions or int(max_sessions) <= 0:
        return False
    if count_shows(sessions, since, gap_sec) < int(max_sessions):
        return False
    end = last_end_time(sessions, since)
    return end is not None and (now - end).total_seconds() >= gap_sec


def apply_max_sessions(entry, value, now_iso):
    """回傳新的 limits entry（不改傳入的）。value：None＝不動；0／空／負數＝清除；正整數＝設定。

    第一次設定才記 sessions_since；改上限沿用原本的起點（改大就是「再多錄幾場」）。
    """
    out = dict(entry or {})
    if value is None:
        return out
    try:
        n = int(value) if str(value).strip() != "" else 0
    except (TypeError, ValueError):
        n = 0
    if n <= 0:
        out.pop("max_sessions", None)
        out.pop("sessions_since", None)
        return out
    out["max_sessions"] = n
    out.setdefault("sessions_since", now_iso)
    return out


def should_resume(state_reason, max_sessions, recorded):
    """被場數上限停用的，上限清掉或改成比已錄場數大 → 恢復監控。"""
    if state_reason != REASON:
        return False
    return not max_sessions or int(max_sessions) > int(recorded)
