# Day 17｜除權息

日期：2026-12-14　對應 Issue：#18

## 做了什麼

1. `usp_process_corporate_actions(@date)`：現金股利入帳（含二代健保閾值）與股票股利調持股
2. 權利以呼叫當下 `positions` 判定（每日批次在成交前跑，等同前一交易日收盤）
3. 冪等：`cash_ledger.memo` 鍵 `CA:{action_id}:CASH`／`:NHI`／`:STOCK`

| 檔案 | 內容 |
|---|---|
| `sql/procedures/usp_process_corporate_actions.sql` | 除權息預存程序 |
| `tests/test_usp_process_corporate_actions.py` | Issue #18 驗收 |

## 語法筆記

- **現金股利**：`ROUND(股數 × 每股現金股利, 2)` 記 `CASH_DIVIDEND`；入帳日 = `COALESCE(pay_date, ex_date)`（爬蟲常無發放日，故多半在除息日入帳）。
- **二代健保**：單次現金股利 ≥ 20,000 才記負數 `NHI_SURCHARGE`（2.11%）。
- **股票股利**：`FLOOR(股數 × 配股率)` 增加股數；`total_cost` 不動，`avg_cost = total_cost / 新股數`。
- **先現金、後配股**：同一除權息日兩者並存時，都以除權息前持股算，避免配股後股數灌進現金股利。
- **配股冪等標記**：`RESERVE` + `RESERVE_RELEASE` 各 0.01、同 memo，淨圈存不變、也不進 `settled_balance`。

## 踩到的坑

- 若先配股再算現金，同日現金股利會用到已增加的股數，金額偏高。
- `pay_date` 晚於 `ex_date` 時，發放日入帳仍讀「當下」持股（無歷史持倉表）；實務上 TWT48U 的 `pay_date` 多為 NULL，與除息日同日入帳。
