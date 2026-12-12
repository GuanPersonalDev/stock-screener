# Day 7｜JOIN、對帳、資料品質，M1 收尾

日期：2026-12-12　對應 Issue：#7

## 做了什麼

1. 寫 `sql/queries/data_quality.sql`：三種對帳寫法、缺漏股票、異常漲跌
2. 對 StockLab 實跑查詢，把結果寫進 README（M1 收尾）
3. README 附上 ER 圖（mermaid）與品質查詢摘要
4. 打 tag `v0.1`

| 檔案 | 內容 |
|---|---|
| `sql/queries/data_quality.sql` | 對帳／缺漏／異常價 |
| `README.md` | M1 狀態、ER 圖、品質查詢結果 |
| `docs/learning-map.md` | Day 7 進度 |

## 對帳三種寫法

目標：`daily_prices` 有、`daily_valuations` 沒有的 `(stock_id, trade_date)`。

| 寫法 | 直覺 |
|---|---|
| `LEFT JOIN … IS NULL` | 先全部接上，右邊接不到的留下 |
| `NOT EXISTS` | 對每一列問「估值表有沒有對應列」 |
| `EXCEPT` | 把兩邊當成集合做差集（欄位型別／順序要對齊） |

實跑筆數皆為 **6,757**，結果一致。

## `NOT IN` 陷阱

```sql
-- 危險：子查詢若出現 NULL，NOT IN 會讓整段變成 UNKNOWN
SELECT … WHERE stock_id NOT IN (SELECT stock_id FROM …);  -- 可能「看起來沒差異」
```

對帳請用 `NOT EXISTS`、`LEFT JOIN … IS NULL` 或 `EXCEPT`。

## 異常漲跌

以 `LAG(close_price)` 算前一日收盤；`ROW_NUMBER()` 排除該股在樣本內的前 5 個交易日（近似「新上市前 5 日無漲跌幅限制」——目前 `stocks` 尚無上市日欄位）。

## 驗收

- [x] 三種對帳寫法筆數一致（6,757）
- [x] 能說明 `NOT IN` + NULL 會整段濾掉列
- [x] README 有 ER 圖與品質查詢結果
- [x] tag `v0.1`
