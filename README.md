# sql-stock-screener

21 天 SQL 學習專案：爬取台股每日行情、估值與除權息資料，寫入 MS SQL Server，
以視窗函數與預存程序實作選股、模擬交易（隔日開盤成交、T+2 交割）與持倉損益，
最後用 Streamlit 做成網頁面板。

> **M1（v0.1）**：資料表、爬蟲、每日批次／補抓、資料品質檢查已完成。  
> 學習計畫見 [docs/learning-map.md](docs/learning-map.md)。

## 架構

```
TWSE 公開資料 ──► crawler/（Python 爬蟲與清理）
                      │  參數化查詢、交易、upsert
                      ▼
               SQL Server：StockLab
               ├─ 資料表   sql/ddl/
               ├─ VIEW     sql/ddl/
               └─ 預存程序 sql/procedures/
                      │
                      ▼
               app/（Streamlit 選股面板）
```

## ER 圖（M1）

完整說明見 [docs/er-diagram.md](docs/er-diagram.md)。

```mermaid
erDiagram
    stocks ||--o{ daily_prices : "stock_id"
    stocks ||--o{ daily_valuations : "stock_id"

    stocks {
        varchar stock_id PK
        nvarchar stock_name
        nvarchar industry
        nvarchar market
        varchar security_type
        varchar listing_status
    }

    daily_prices {
        varchar stock_id PK
        date trade_date PK
        decimal close_price
        bigint trade_volume
    }

    daily_valuations {
        varchar stock_id PK
        date trade_date PK
        decimal price_to_earnings_ratio
        decimal dividend_yield
        decimal price_to_book_ratio
    }

    crawl_status {
        varchar dataset PK
        date trade_date PK
        varchar status
    }

    etl_log {
        int id PK
        date trade_date
        varchar status
        int load_count
    }
```

## 資料品質檢查結果（M1）

查詢腳本：[sql/queries/data_quality.sql](sql/queries/data_quality.sql)  
樣本區間：`2026-11-12`～`2026-12-11`（22 個交易日；`daily_prices` 30,673 列、`daily_valuations` 23,916 列、`stocks` 1,402 檔）。

### 1. 有行情、沒有估值（三種對帳寫法）

| 寫法 | 筆數 |
|---|---:|
| `LEFT JOIN … IS NULL` | 6,757 |
| `NOT EXISTS` | 6,757 |
| `EXCEPT` | 6,757 |

三種寫法筆數一致。多數差集來自債券／特別股等沒有估值檔的代號（例如 `00400A`）。

> **`NOT IN` 陷阱**：子查詢若含 `NULL`，`NOT IN` 整段變成 UNKNOWN，列會被全部濾掉，看起來像「沒有差異」。對帳請用 `NOT EXISTS`／`LEFT JOIN IS NULL`／`EXCEPT`。

### 2. 某交易日缺漏的股票（`2026-12-11`）

`listing_status = LISTED` 但當日無 `daily_prices`：**3** 檔。

| stock_id | stock_name | security_type | market |
|---|---|---|---|
| 2431 | 聯昌 | STOCK | TWSE |
| 6108 | 競國 | STOCK | TWSE |
| 6141 | 柏承 | STOCK | TWSE |

### 3. 異常價格（單日漲跌 > 10%，排除樣本內前 5 個交易日）

共 **47** 筆。漲幅最大／跌幅最大各舉一例：

| stock_id | trade_date | prev_close | close_price | pct_change |
|---|---|---:|---:|---:|
| 0053 | 2026-12-08 | 214.75 | 24.96 | -88.38 |
| 009828 | 2026-11-24 | 6.28 | 8.05 | 28.18 |

`0053` 這類極端值值得人工複核（可能是來源欄位錯位或特殊事件），正是品質查詢要抓出來的訊號。

## 目錄

| 路徑 | 內容 |
|---|---|
| `docs/` | 學習地圖、環境建置、銀行 SQL 需求對照、ER 圖 |
| `sql/ddl/` | 建表、VIEW、索引，依編號順序執行 |
| `sql/queries/` | 每日練習與資料品質查詢 |
| `sql/procedures/` | 預存程序 |
| `crawler/` | 爬蟲、寫入、每日批次與補抓 |
| `app/` | Streamlit 面板 |
| `notes/` | 每日學習筆記 |

## 啟動

見 [docs/setup.md](docs/setup.md)。

每日批次：

```bash
uv run python -m crawler.run_daily
uv run python -m crawler.run_backfill --start 2026-11-12 --end 2026-12-12
```

選股面板（需已套用 `sql/ddl/008_vw_stock_ohlc.sql` 與 `usp_screen_stocks`）：

```bash
uv run streamlit run app/Home.py
```
