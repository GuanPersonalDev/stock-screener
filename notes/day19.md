# Day 19｜持倉、損益與對帳，M3 收尾

日期：2026-12-14　對應 Issue：#20

## 做了什麼

1. `vw_portfolio`：市值、預估賣出手續費／證交稅、未實現損益、累計股利
2. `vw_realized_pnl`：每筆 SELL 一列，依 trades 重播移動平均成本算已實現損益
3. `usp_reconcile_positions`：以 trades 依 `trade_id` 重算，`FULL OUTER JOIN` 回報與 `positions` 的差異
4. M3 README：刻意簡化清單；學習地圖 Day 19 打勾

| 檔案 | 內容 |
|---|---|
| `sql/ddl/021_vw_portfolio.sql` | 持倉＋現價 |
| `sql/ddl/022_vw_realized_pnl.sql` | 已實現損益 |
| `sql/procedures/usp_reconcile_positions.sql` | 對帳（只回報、不修正） |
| `tests/test_vw_portfolio.py` 等 | 手算驗收 |

## 設計重點

- **未實現損益** = 市值 − 預估賣出手續費 − 預估證交稅 − 總成本（§2.5）
- **手續費／稅估計**：與成交相同，`FLOOR` + `min_fee`；稅率查 `tax_rates`
- **已實現**：遞迴 CTE 依同帳戶同股票 `trade_id` 走均價；賣出成本 = 賣出前均價 × 股數。VIEW 受預設 `MAXRECURSION 100` 限制（無法在 VIEW 內加 hint）；單檔超過 100 筆成交需改 TVF／查詢端加 `OPTION`
- **對帳**：rebuild 只吃 `trades`。股票股利改 `positions.shares` 但不寫 trade，會被當成差異——刻意依 Issue 規格；除權息後若要对齊需另擴充

## 一輪帳務自測（下單 → 成交 → 交割 → 持倉）

整合測試與既有 M3 SP 已覆蓋路徑；手動可：

```sql
-- 假設帳戶／股票已存在，交易日在 trading_calendar
EXEC dbo.usp_place_order @account_id=?, @stock_id=?, @side=N'BUY', @lots=1;
EXEC dbo.usp_fill_pending_orders @trade_date=?;  -- valid_for 當日
EXEC dbo.usp_settle @date=?;                     -- T+2
SELECT * FROM dbo.vw_portfolio WHERE account_id = ?;
SELECT * FROM dbo.vw_cash_balance WHERE account_id = ?;
-- 改壞股數後：
UPDATE dbo.positions SET shares = shares + 1000 WHERE …;
EXEC dbo.usp_reconcile_positions;  -- 應出現 value_mismatch
```

持倉頁截圖留待 Issue #21（Streamlit）；本 Issue 以 VIEW／SP 與 pytest 驗收。

## 驗收自測

- [x] 手動改壞 `positions.shares`，`usp_reconcile_positions` 抓出差異
- [x] `vw_portfolio` 未實現損益與手算一致
- [x] `vw_realized_pnl` 一筆賣出與手算一致
- [x] tag `v0.3`（annotated，指向本 Issue 功能 commit）
