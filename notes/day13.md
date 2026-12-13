# Day 13｜休市日與除權息爬取

日期：2026-12-13　對應 Issue：#14

## 做了什麼

1. `TwseClient.fetch_holidays`：抓年度休市日公告，展開成全年 `trading_calendar`
2. `TwseClient.fetch_corporate_actions`：解析 TWT48U 除權息預告，依區間過濾
3. `StockRepository.upsert_calendar` / `upsert_corporate_actions`：MERGE 冪等寫入
4. `run_daily` 每日一併更新日曆與除權息（滿足 FK 時先 upsert 股票 stub）

| 檔案 | 內容 |
|---|---|
| `crawler/config.toml` | holidays、corporate_actions 端點 |
| `crawler/twse_client.py` | fetch_holidays / fetch_corporate_actions |
| `crawler/repository.py` | upsert_calendar / upsert_corporate_actions |
| `crawler/run_daily.py` | 寫入交易日曆與除權息 |
| `tests/test_twse_client.py` 等 | 解析、冪等、run_daily 串接 |

## 端點選擇

- 休市日：`/rwd/zh/holidaySchedule/holidaySchedule?date=YYYY`（與行情同屬 rwd）
- 除權息：`/rwd/zh/exRight/TWT48U`（預告表；`pay_date` API 無提供，存 NULL）

## 交易日判定

- 週末 → 非交易日
- 公告列名稱含「交易日」（開始／最後交易日）→ 交易日
- 其餘公告列（放假、無交易僅交割）→ 非交易日
- 未列在公告的平日 → 交易日

## 踩到的坑

- 休市日 API 的 `stat` 是小寫 `"ok"`，行情是 `"OK"`——比對時要忽略大小寫
- TWT48U 現金股利可能是「待公告」HTML，不能丟進 `parse_number`
- `corporate_actions` 有 FK 到 `stocks`，寫入前要先有股票列

## 驗收自測

- [x] 能用 `trading_calendar` 查出任一天的「下兩個交易日」（整合測試）
- [x] 重跑同一天，日曆與除權息不重複（MERGE 第二次 affected = 0）
