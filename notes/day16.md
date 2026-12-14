# Day 16｜T+2 交割與可用額度

日期：2026-12-14　對應 Issue：#17

## 做了什麼

1. `usp_settle(@date)`：對 `settle_date = @date` 且尚未有 `SETTLEMENT` 的應付／應收寫入交割分錄（買進負數、賣出正數）
2. `vw_cash_balance`：交割餘額、應收、應付、淨圈存、可用額度（與下單／成交內嵌公式一致）
3. 冪等：同一天重跑不重複交割；交割前後可用額度不變（只是應收應付轉入已交割）

| 檔案 | 內容 |
|---|---|
| `sql/procedures/usp_settle.sql` | T+2 交割 |
| `sql/ddl/020_vw_cash_balance.sql` | 可用額度 VIEW |
| `tests/test_usp_settle.py` | Issue #17 驗收 |

## 語法筆記

- **只新增的帳**：交割不 `UPDATE` 應付／應收列，而是另插 `SETTLEMENT`，用 `NOT EXISTS` 判斷是否已交割。
- **可用額度** = `settled_balance + receivable − payable − net_reserve`；`settled_balance` = `initial_cash + Σ(SETTLEMENT/FEE_REBATE/CASH_DIVIDEND/NHI_SURCHARGE)`。
- **休市日**：`usp_settle` 不自己算 T+2；交割日已由成交程序寫進 `settle_date`（查 `trading_calendar` 第 2 個營業日）。

## 踩到的坑

- `SETTLEMENT` 買進必須是**負數**，否則 `settled_balance` 會越交割越大。
- 測試若在 `orders` 塞不存在的 `shares` 欄會直接炸；股數只在 `trades`／`positions`。
