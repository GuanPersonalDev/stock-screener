# Day 18｜手續費月退、淨值快照

日期：2026-12-14　對應 Issue：#19

## 做了什麼

1. `usp_monthly_fee_rebate(@month)`：依帳戶 `fee_discount` 退回該月多收手續費
2. `usp_take_nav_snapshot(@trade_date)`：現金 + 市值寫入 `nav_snapshots`，同日 `MERGE` 覆蓋
3. `StockRepository.run_daily_procedures` + `run_daily` 依 §4.1 接上 M3 預存程序

| 檔案 | 內容 |
|---|---|
| `sql/procedures/usp_monthly_fee_rebate.sql` | 月退 |
| `sql/procedures/usp_take_nav_snapshot.sql` | 淨值快照 |
| `crawler/repository.py` | `run_daily_procedures` / `is_first_trading_day_of_month` |
| `crawler/run_daily.py` | 成功寫入後呼叫帳務 SP |
| `tests/test_usp_monthly_fee_rebate.py` 等 | 驗收與順序測試 |

## 設計重點

- **月退**：成交時收全額；`rebate = ROUND(SUM(commission) × (1 − fee_discount), 2)`；`memo = FEE_REBATE:YYYY-MM` 冪等；折扣 = 1 則不寫入（`amount <> 0`）
- **現金**：`settled + receivable − payable`（= `available + net_reserve`）
- **市值**：`Σ(shares × close)`；缺收盤當 0，不中斷整批
- **批次順序**：settle → corporate_actions → fill → nav →（當月第一個交易日）rebate(上月)

## 驗收自測

- [x] 同一天重跑，`nav_snapshots` 不新增重複列（MERGE 覆蓋）
- [x] 月退金額 = 該月手續費總額 × (1 − 折扣)，手算驗過
- [x] `run_daily` 預存程序順序與 §4.1 一致
