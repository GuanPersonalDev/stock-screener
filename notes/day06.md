# Day 6｜每日批次與補抓

日期：2026-12-12　對應 Issue：#6

## 做了什麼

1. 寫 `crawler/run_daily.py`：抓行情與估值 → 同一交易寫入 → 記 `crawl_status` / `etl_log`
2. 寫 `crawler/run_backfill.py`：依 `crawl_status` 只補缺漏日；`--force` 才全部重抓
3. `HttpFetcher` 預設快取改以專案根目錄為準（launchd 任意 cwd 仍找得到）
4. 提供 `crawler/launchd/com.guan.stocklab.run-daily.plist`（每天 18:00）
5. 單元測試：`tests/test_run_daily.py`、`tests/test_run_backfill.py`

| 檔案 | 內容 |
|---|---|
| `crawler/run_daily.py` | 每日批次串接；CLI：`python -m crawler.run_daily [--date YYYY-MM-DD]` |
| `crawler/run_backfill.py` | 補抓；CLI：`python -m crawler.run_backfill --start … --end … [--force]` |
| `crawler/launchd/…plist` | macOS 排程範本 |
| `tests/test_run_daily.py` | 休市 SKIPPED、成功寫入、失敗另開交易記 FAILED |
| `tests/test_run_backfill.py` | 跳過 SUCCESS／NO_DATA、force、重試 FAILED |

## 流程重點

- **HTTP 在交易外**：先 `fetch_*`，成功後才 `transaction()` 寫庫。
- **一天一筆交易**：stocks → prices → valuations → `crawl_status` → `etl_log`。
- **失敗另開交易**：rollback 後再寫 `FAILED`，否則狀態會跟著被撤回。
- **非交易日**：兩邊都空 → 兩個 dataset 記 `NO_DATA`，`etl_log` 記 `SKIPPED`，不跑成交（M3 預存程序尚未接上）。
- **補抓**：以 `daily_quotes` 的 `crawl_status` 為準；只有缺紀錄或 `FAILED` 才重跑；中斷後重跑會跳過已完成日。

## 排程

```bash
mkdir -p data/logs
cp crawler/launchd/com.guan.stocklab.run-daily.plist ~/Library/LaunchAgents/
# 確認 plist 內路徑正確後
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.guan.stocklab.run-daily.plist
launchctl kickstart -k gui/$(id -u)/com.guan.stocklab.run-daily
# 看 log：data/logs/run_daily.out.log / .err.log
```

## 驗收

- [x] 非交易日 `etl_log` 為 `SKIPPED`（單元測試）
- [x] 重跑同一天靠 MERGE 冪等（沿用 Day 5 repository）
- [x] 補抓跳過已完成日、可重試 FAILED（單元測試）
- [x] launchd 已 `bootstrap` + `kickstart`（`runs = 1`）；log 在 `data/logs/`（當下 Docker 未開，連線失敗屬預期）
- [ ] 補抓最近 1 個月：需先 `docker compose up -d`，再執行
  `uv run python -m crawler.run_backfill --start $(date -v-1m +%F) --end $(date +%F)`
