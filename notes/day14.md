# Day 14｜下單與圈存

日期：2026-12-13　對應 Issue：#15

## 做了什麼

1. `usp_place_order`：整張檢查、買單圈存、賣單可賣股數（含不允許當沖）
2. `usp_cancel_order`：取消 PENDING 並寫 `RESERVE_RELEASE`
3. 整合測試覆蓋額度不足、取消釋放、當沖賣單、非正整張

| 檔案 | 內容 |
|---|---|
| `sql/procedures/usp_place_order.sql` | 下單＋圈存 |
| `sql/procedures/usp_cancel_order.sql` | 取消＋釋放 |
| `tests/test_usp_place_cancel_order.py` | Issue #15 驗收 |

## 語法筆記

- **`THROW`**：在 `CATCH` 裡重新丟出，保留原錯誤號與堆疊；不要用 `RAISERROR` 吞掉原錯誤。
- **`TRY … CATCH` + `@@TRANCOUNT`**：只在本程序自己 `BEGIN TRAN` 時才 `ROLLBACK`，避免誤滾外層交易。
- **`XACT_ABORT ON`**：執行時期錯誤自動中止批次，搭配交易較不容易留下半完成狀態。

## 圈存怎麼算

- 圈存金額 = `收盤 × 1.1 × 股數 + max(最低手續費, FLOOR(收盤×1.1×股數×手續費率))`
- 可用額度 = 交割餘額 + 應收 − 應付 −（`RESERVE` − `RESERVE_RELEASE`）
- 取消／成交／過期時寫 `RESERVE_RELEASE`（正數），不要 UPDATE／DELETE 原 `RESERVE` 列

## 踩到的坑

- 可用額度若寫成 `SUM(CASE … NOT EXISTS (…))`，SQL Server 會報「聚合裡不能再有聚合／子查詢」；要拆成多段變數再加減。
