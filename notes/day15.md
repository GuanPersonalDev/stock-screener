# Day 15｜逐筆成交、手續費與稅

日期：2026-12-13　對應 Issue：#16

## 做了什麼

1. `usp_fill_pending_orders`：依 `valid_for_date` 開盤價 WHILE 逐筆成交，每筆獨立交易
2. 停牌無開盤 → `EXPIRED` 並釋放圈存；價金超可用+圈存 → `REJECTED`
3. 手續費 `max(min_fee, FLOOR(價金×費率))`；賣出證交稅查 `tax_rates`；T+2 交割日查 `trading_calendar`
4. 買進更新移動平均成本；賣出均價不變

| 檔案 | 內容 |
|---|---|
| `sql/procedures/usp_fill_pending_orders.sql` | 逐筆成交 |
| `tests/test_usp_fill_pending_orders.py` | Issue #16 驗收 |

## 語法筆記

- **`WHILE` + `TOP 1 … ORDER BY`**：集合一次處理不了「每筆獨立交易／失敗隔離」時，用迴圈逐筆取最早 PENDING。
- **`FLOOR` 與金額**：手續費、稅都先算價金再 `FLOOR`；最低手續費用 `CASE WHEN FLOOR(...) < min_fee`。
- **T+2**：`ROW_NUMBER()` 取 `@trade_date` 之後第 2 個 `is_trading_day = 1`，自然跳過休市。

## 踩到的坑

- 測試日曆若只舖到成交日，找不到 T+2 會整筆 `REJECTED`；整合測試要多準備兩個營業日。
- 成交時可用額度要加回「本筆圈存」（即將 `RESERVE_RELEASE`），否則正常漲停內買單也會被誤拒。
