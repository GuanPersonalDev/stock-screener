# Day 12｜帳務資料表設計

日期：2026-12-13　對應 Issue：#13

## 做了什麼

1. 新增 `sql/ddl/010`–`019`：交易日曆、稅率、除權息、帳戶與帳務表
2. 委託 `status`、流水帳 `entry_type` 以 `CHECK` 約束
3. 整合測試驗證非法狀態／分錄類型會被擋下
4. `stocks.security_type` 已在 `001_stocks.sql`（STOCK／ETF／BOND_ETF），本 Issue 不再改舊 DDL

| 檔案 | 內容 |
|---|---|
| `sql/ddl/010_trading_calendar.sql`～`019_nav_snapshots.sql` | M3 資料表 |
| `tests/test_accounting_ddl.py` | 表存在、CHECK、稅率 seed |
| `docs/er-diagram.md` | 補上 M3 關聯 |

## 設計原則

- **只新增的帳**：`trades`、`cash_ledger` 不 UPDATE／DELETE；記錯用沖正列（`reverses_ledger_id` + 反向 `amount`）
- **狀態機**：`PENDING → FILLED / REJECTED / CANCELLED / EXPIRED`
- **account_id**：畫面單一帳戶；回測用 `is_temporary = 1` 的暫時帳戶

## cash_ledger 分錄類型 ↔ 業務事件

| entry_type | 業務事件 |
|---|---|
| `BUY_PAYABLE` | 買單成交後記應付（交割日 T+2，見 `settle_date`） |
| `SELL_RECEIVABLE` | 賣單成交後記應收（交割日 T+2） |
| `SETTLEMENT` | `usp_settle` 把當日到期的應付／應收轉為已交割現金 |
| `RESERVE` | `usp_place_order` 買單圈存（收盤×1.1＋預估手續費） |
| `RESERVE_RELEASE` | 取消／成交／過期／拒絕時釋放圈存 |
| `FEE_REBATE` | 月初依帳戶折扣退回手續費差額 |
| `CASH_DIVIDEND` | 除息應收／發放日入帳 |
| `NHI_SURCHARGE` | 單次現金股利 ≥ 20,000 元扣二代健保 2.11% |

## 驗收自測

- [x] 委託狀態只能是規定值（`CK_orders_status`；測試插入 `OPEN` 失敗）
- [x] 能說出每個 `cash_ledger` 分錄類型對應的業務事件（上表）
- [x] 編號 DDL 可從頭重建（`IF OBJECT_ID … IS NULL`）
