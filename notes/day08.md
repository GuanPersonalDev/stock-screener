# Day 8｜CTE、視窗函數 I

日期：2026-12-12　對應 Issue：#8

## 做了什麼

1. 寫 `sql/queries/window_functions.sql`：日報酬率、最新一筆、每日前 10、產業第一名
2. 整合測試驗證手算報酬率、`ROW_NUMBER = 1`、以及同分時三種排名差異
3. 更新 `docs/learning-map.md` Day 8 進度

| 檔案 | 內容 |
|---|---|
| `sql/queries/window_functions.sql` | LAG／ROW_NUMBER／PARTITION BY 排名 |
| `tests/test_window_functions.py` | ZZTEST 可控資料的整合測試 |
| `docs/learning-map.md` | Day 8 進度 |

## CTE

`WITH … AS` 把複雜查詢拆成有名字的步驟，後面的 CTE／主查詢可以引用前面的結果。本檔常用「先算 `prev_close`／報酬率，再排名」。

## 視窗函數 vs `GROUP BY`

- `GROUP BY`：多列收成一列，列數變少
- 視窗函數：每一列都留下，額外掛上「該分群／該順序」算出的值

## `ROW_NUMBER` / `RANK` / `DENSE_RANK` 同分

假設漲幅：A +10%、C +10%、B −5%

| 函數 | 結果（A, C, B） | 直覺 |
|---|---|---|
| `ROW_NUMBER` | 1, 2, 3 | 一定唯一序；平手靠次要 `ORDER BY`（如 `stock_id`） |
| `RANK` | 1, 1, 3 | 同分同名次，下一個**跳號** |
| `DENSE_RANK` | 1, 1, 2 | 同分同名次，下一個**不跳號** |

## `LAG` 日報酬率

```sql
LAG(close_price) OVER (PARTITION BY stock_id ORDER BY trade_date) AS prev_close
-- daily_return_pct = 100 * (close - prev_close) / prev_close
```

第一個交易日沒有前一日 → `prev_close` 為 NULL，過濾掉。

## 最新一筆

```sql
ROW_NUMBER() OVER (PARTITION BY stock_id ORDER BY trade_date DESC) AS rn
-- WHERE rn = 1
```

銀行場景：取客戶最新帳戶狀態、最新一筆交易。

## 排名與 `PARTITION BY`

- 每天漲幅前 10：`PARTITION BY trade_date`
- 每個產業第一名：`PARTITION BY trade_date, industry`

## 驗收

- [x] 能解釋同分時 `ROW_NUMBER` / `RANK` / `DENSE_RANK` 的差別
- [x] 日報酬率用 `LAG`，結果與手算一致（測試覆蓋）
- [x] 最新一筆用 `ROW_NUMBER() … = 1`
- [x] 排名查詢正確使用 `PARTITION BY`
