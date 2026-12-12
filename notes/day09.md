# Day 9｜視窗函數 II、VIEW

日期：2026-12-12　對應 Issue：#9

## 做了什麼

1. 新增 `sql/ddl/007_vw_stock_latest_metrics.sql`：每檔最新一列，含收盤、5／20 日均線、近 20 日高低、日報酬率、估值
2. 整合測試驗證不足 20 天時 `ma_20` 為 NULL，以及均線與手算一致
3. 更新 `docs/learning-map.md` Day 9 進度

| 檔案 | 內容 |
|---|---|
| `sql/ddl/007_vw_stock_latest_metrics.sql` | VIEW 定義 |
| `tests/test_vw_stock_latest_metrics.py` | ZZTEST 可控資料整合測試 |
| `docs/learning-map.md` | Day 9 進度 |

## 視窗框架

```sql
AVG(close_price) OVER (
    PARTITION BY stock_id
    ORDER BY trade_date
    ROWS BETWEEN 19 PRECEDING AND CURRENT ROW  -- 含當日共 20 列
)
```

`ROWS BETWEEN` 在開頭幾天會「不夠列」。若不檢查列數，`AVG` 會用不足天數硬算。本 VIEW 用 `COUNT(...) = 20`（或 `= 5`）包一層 `CASE`，不夠就回 `NULL`。

## VIEW 用途

面板與後續 `usp_screen_stocks` 都讀 VIEW，不直接查 `daily_prices`／`daily_valuations`。一檔股票一列（`ROW_NUMBER() … ORDER BY trade_date DESC` 取最新）。

## 欄位

| 欄位 | 來源 |
|---|---|
| `close_price` | 最新收盤 |
| `ma_5`／`ma_20` | 收盤均線；天數不足為 NULL |
| `high_20`／`low_20` | 近 20 日最高／最低（缺 OHLC 時退回 close） |
| `daily_return_pct` | `LAG` 日報酬率（%） |
| `price_to_earnings_ratio` 等 | 同日估值 `LEFT JOIN` |

## 驗收

- [x] 不足 20 天時 `ma_20`（與近 20 日高低）為 NULL
- [x] 5／20 日均線與手算一致（測試覆蓋）
- [x] `SELECT * FROM vw_stock_latest_metrics` 每檔一列
