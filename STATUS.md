# STATUS — DouyinLiveRecorder（個人客製 fork）

> 常駐型直播錄製：上游 DouyinLiveRecorder v4.0.7 + 時長追蹤、Web 控制台、健康監測、彈幕、回放、Discord。

| 欄位 | 值 |
|---|---|
| 狀態 | active |
| 部署位置 | Windows（安裝目錄 `F:\main\DouyinLiveRecorder_v4.0.7`；exe + web_ui） |
| 部署版本 | 待確認（exe 由 `build_main_exe.bat` 打包，web_ui 跑原始碼） |
| 最後驗證可用 | 2026-10-23（Healthchecks 心跳轉綠） |
| 資料位置 | 安裝目錄 `config\`（設定、recording_history.db、danmaku.db、marks.db） |
| 監控 | Healthchecks `douyin-live-recorder`（5 分鐘 / 寬限 10 分鐘，通知 Discord）；alerts.py 本機警報 |
| 相關 repo | 上游 `ihmily/DouyinLiveRecorder`（`sync.yml` 每日只檢查；`upstream-spider-sync.yml` 每日把 spider.py 以 PR 同步、checks 綠了自動合併）、`workbench`（總覽） |

## 目前進度

- 2027-01-02：網頁的「重啟錄影程式」不再跳出主控台視窗，錄影程式改在背景跑（`web_ui.py`）。只動 Web UI，重啟 web_ui 即生效
- 2027-01-02：臨時錄製（workbench 看直播的「錄製」）斷線會接回去：斷流後每 10 秒重新解析直播間，還在播就換一個檔接著錄，確定關播或 5 分鐘接不上才結束；心跳的寬限由 30 秒改成 5 分鐘（按停止、離開頁面照樣馬上停）。回應多 `reconnecting`，`state` 在接回去的期間仍是 `recording`，舊版 workbench 照常能用。只動 Web UI，重啟 web_ui 即生效
- 2026-12-25：抖音彈幕從 10-19 起沒有新資料、workbench 看直播一直「連線中」。兩個原因：設定檔的「抖音cookie」留空時，程式把下一行「快手cookie =」當成 cookie 去查直播間編號，抖音回空的；彈幕 websocket 沒帶 `ttwid`（訪客識別碼），抖音不升級連線。改成：留空就當沒設；查編號走 `/api/live/source` 同一條路（先帶 cookie、失敗再不帶）；cookie 沒有 `ttwid` 時跟抖音直播首頁拿一個訪客的，不用登入；查不到編號會寫進控制台「彈幕」分頁的狀態。只動 Web UI（`web_ui.py`、`src/danmaku_capture.py`），重啟 web_ui 即生效，不用重建 exe
- 2026-11-06：臨時錄製 API（workbench 看直播的「錄製」按鈕）：`POST /api/live/record/start`、`/<id>/heartbeat`、`/<id>/stop`、`GET /api/live/record`。錄現在看的這一場、不加入監控清單（不碰 URL_config.ini、不經過錄影 exe）；web_ui 直接起 ffmpeg `-c copy` 錄原畫 FLV，30 秒沒心跳（離開頁面、換主播）自動停，停止後轉 mp4 存到 `<直播保存路径>/手動錄製/<主播>/`；同時最多 3 場、每場最長 6 小時；ffmpeg 掛在 Job Object 上，web_ui 結束時一起結束。只動 Web UI
- 2026-11-05：主播名結尾逗號讓錄影程式讀錯 `URL_config.ini` 那一行、那位主播沒在錄（workbench#107，也是 #56「容量顯示 0」的原因）→ web_ui 存檔時把主播名的半形／全形逗號換成底線，主播管理對名稱含逗號的行標警告＋「改名」捷徑；現有那一行要在網頁改名（或直接按儲存）一次，並確認「啟用」打開（錄影程式讀錯時會在那行前面加 `#` 停用它）。只動 Web UI（`web_ui.py`、`web_static/index.html`、`src/url_config_line.py`），重啟 web_ui 即生效，不用重建 exe
- 2026-11-04：直播觀看修正：web_ui 帶設定檔的抖音 cookie 呼叫時抖音回不出直播間資料（不帶就正常，Windows 實測），所有直播間都顯示未開播 → `/api/live/source` 先帶 cookie、失敗再不帶；短網址（v.douyin.com）先不帶 cookie 拿 `owner.web_rid` 換成 `live.douyin.com/<web_rid>` 再走網頁版 API（錄影清單比對得到、加入錄影存正式網址）；沒開播的結果只快取 10 秒。只動 Web UI
- 2026-11-04：直播即時觀看 API `/api/live/source`、`/api/live/watch`、`/api/live/danmaku`（workbench `/rec/live` 用）：影片由抖音 CDN 直送瀏覽器、網址改寫成 https；觀看中的直播間併入彈幕擷取。只動 Web UI（`web_ui.py`、`src/live_view.py`），重啟 web_ui 即生效，不用重建 exe
- 2026-10-29：`.gitignore` 加 `config/*.db-wal`、`config/*.db-shm`（SQLite WAL／SHM），避免自動更新判定工作區不乾淨而跳過（workbench#52）；不動程式，不需重建 exe
- 2026-10-24：上游 spider.py 改走 fork PR：`upstream-spider-sync.yml` 每天 3-way merge `AUTO_UPDATE_FILES` 開 PR、checks 全綠自動合併；web_ui 背景檢查改成只檢查（`config/update_settings.json` 的 `auto_apply` 預設關），Windows 只靠 `git pull` 拿新 spider.py；拉到新版要重建 exe（exe 用打包進去的那份）
- 2026-10-24：`/api/streamers` 每位主播多回 `last_recorded_at`（`MAX(start_time)`，含正在錄的那場；總時長／場次仍只算已結束），純邏輯在 `src/streamer_stats.py`；只動 Web UI，重啟 web_ui 即生效
- 2026-10-24：修正主播硬碟容量顯示 0 B：`/api/streamers`、`/api/disk/share` 改由錄製紀錄的 `file_path` 反推主播資料夾（`src/anchor_folder.py`），只動 Web UI，重啟 web_ui 即生效
- 2026-10-24：補上 `CHANGELOG.md`、`docs/adr/0001-architecture.md` 與「回滾」段落
- 2026-10-24：上游同步改為只檢查（`sync.yml`）：有新 commit 時開／更新 issue 或寫執行摘要，不再自動併進 main
- 2026-10-23：Healthchecks 外部心跳（預設關閉）、unittest CI（#5）
- 2026-10-23：Windows 本機未提交的「各主播硬碟佔比」（`src/disk_share.py` + `/api/disk/share` + 儀表板）收進 main；Windows 原始碼資料夾改為追蹤 `myfork/main`
- 2026-10-23：Windows 拉到最新版，Healthchecks 心跳上線並串接 Discord
- 詳細功能進度見 `PROJECT_STATUS.md`，路線見 `ROADMAP.md`

## 下一步

1. `build_main_exe.bat` + `deploy.bat`，讓錄影 exe 用上 09-24 之後的修正（孤兒 ffmpeg 等）
2. ROADMAP P1-3 首次設定精靈
3. （待決）桌面 widget 已棄用，是否刪檔

## 已知問題

- upstream-spider-sync 沒設 `SPIDER_SYNC_TOKEN` 時，workflow_dispatch 觸發的 checks 能否滿足 branch protection 未實測；第一次跑完看執行摘要
- 2026-09-24 ~ 10-23 Windows 原始碼資料夾沒有追蹤遠端，PR #1–#6 是手動複製或未部署；已修正追蹤，之後一律 `git pull`

- 「直播保存路径」留空時，web_ui 讀到的是下一行「保存文件夹是否以作者区分 = 是」（跟彈幕那次同一種讀法）：手動錄製因此存到原始碼資料夾底下同名的資料夾（7 個檔、771 MB），「清理舊錄影」也只看得到那裡；錄影程式本身存對地方、不受影響（2026-12-25 發現，未修）
- `resolve_all_segments()` 抓不到已壓縮分段檔（`tests/test_library.py` 以 expectedFailure 釘住）

## 回滾

在 Windows 原始碼資料夾 `F:\main\DouyinLiveRecorder_v4.0.7\source_with_duration_tracker\`（追蹤 `myfork/main`）：

1. `git log --oneline` 找到要回去的 commit，`git checkout <commit>`（或 `git revert <壞的 commit>` 後 `git pull`）。
2. 只動到 Web UI 側（`web_ui.py`、`web_static\`、web 用的 `src\*`）：重啟 web_ui（`start_console.bat`）即可。
3. 動到 recorder（`main.py`、`src\spider.py`、`src\stream.py`、`src\duration_tracker.py` 等）：`build_main_exe.bat` 重建 → `deploy.bat`
   （會先停程式、把 `config\` 備份到安裝目錄 `config_backup_<時間>`，再覆蓋 exe 與 `_internal\` 並重啟）。
4. 設定壞掉：從安裝目錄最近的 `config_backup_<時間>\` 複製回 `config\`（錄影檔不受影響）。
5. 只想先停外部心跳：關掉 heartbeat 設定（預設關閉），Healthchecks 會在寬限後轉紅，屬預期。

待確認：`recording_history.db`、`danmaku.db`、`marks.db` 的 schema 若被新版改過，舊版是否能讀（目前沒有降版測試）。

## 決策紀錄

- 2026-10-24 spider.py 改由 fork PR 同步：web_ui 直接覆蓋 `src/spider.py` 讓 Windows 工作區常態 dirty、自動更新一直跳過，且會蓋掉 fork 的修改。改成 GitHub Action 3-way merge 進 fork（基準 `.github/upstream-sync.json`），Windows 只 `git pull`。GITHUB_TOKEN 開的 PR 不觸發 pull_request，建議設 `SPIDER_SYNC_TOKEN`；沒設時退回 workflow_dispatch 觸發 checks（GitHub 文件說可能不算 required check，合併被擋就留 PR）
- 2026-10-24 上游同步只檢查不合併：原 `aormsby/Fork-Sync-With-Upstream-action` 每天把上游自動併進 main，2026-10-24 在同步步驟 exit 128 失敗（當時上游落後 0、本 fork 領先 22）。本 fork 大量客製且 Windows 依 main 部署，自動合併等於未審查上線；改為每天比較、由人決定是否手動合併（`git merge upstream/main` → 測試 → PR）
- 架構彙整：`docs/adr/0001-architecture.md`；變更紀錄：`CHANGELOG.md`
- `PROJECT_STATUS.md`、`ROADMAP.md`、`UIUX_SPEC.md`
