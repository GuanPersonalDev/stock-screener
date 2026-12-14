# sql-stock-screener

21 天 SQL 學習專案：爬取台股每日行情、估值與除權息資料，寫入 MS SQL Server，
以視窗函數與預存程序實作選股、模擬交易（隔日開盤成交、T+2 交割）與持倉損益，
最後用 Streamlit 做成網頁面板。

> **M1（v0.1）**：資料表、爬蟲、每日批次／補抓、資料品質檢查已完成。  
> **M2（v0.2）**：視窗函數、選股 VIEW／預存程序、索引調校、Streamlit 選股／個股頁已完成。  
> **M3（v0.3）**：模擬交易帳務（下單／成交／T+2／除權息／月退／淨值）、持倉與損益 VIEW、對帳 SP，以及首次設定／下單／持倉 Streamlit 頁已完成。  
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

## M2 選股面板與索引調校（v0.2）

選股／個股頁（Issue #12）：`uv run streamlit run app/Home.py`  
探測腳本：[sql/queries/index_tuning_probes.sql](sql/queries/index_tuning_probes.sql)  
索引 DDL：[sql/ddl/009_indexes_m2.sql](sql/ddl/009_indexes_m2.sql)  
量測細節：[notes/day11.md](notes/day11.md)

### 索引調校（`SET STATISTICS IO` + 實際執行計畫）

樣本：`daily_prices` 30,673 列。探測：`WHERE trade_date = 2026-12-11`。

| 查詢 | 加索引前 | 加索引後 |
|---|---|---|
| 當日行情（P1） | Clustered **Index Scan**，logical reads **402** | **Index Seek**（`IX_daily_prices_trade_date`），**15** |
| 當日估值（P3） | Clustered Index Scan，**203** | Index Seek，**8** |
| 12 月日期範圍（SARGable） | Clustered Index Scan，**402** | Index Seek，**111** |
| `YEAR`/`MONTH`（非 SARGable） | Clustered Index Scan，**402** | Index **Scan**（同一 NCI），**266** |
| 依 `stock_id`（PK 領先鍵） | Clustered Index Seek，**3** | 不變 Seek，**3** |

PK 是 `(stock_id, trade_date)`，純日期條件本來只能掃叢集；加上以 `trade_date` 領先並 `INCLUDE` 常用欄位的非叢集索引後，當日／日期範圍查詢改為 Seek，讀頁數下降一個數量級。

**SARGable**：不要對索引欄位套 `YEAR()`／`MONTH()`；改寫成日期範圍才能 Seek。正式查詢與程序沒有此反模式；探測檔 P4 刻意對照。

### 選股頁操作摘要

1. 側欄開啟 **選股**，可選本益比上限、殖利率下限、站上 MA20、平均量
2. 呼叫 `usp_screen_stocks`（`OPTION (RECOMPILE)` 避免 parameter sniffing）
3. **個股**頁讀 `vw_stock_ohlc` 畫 K 線與 MA5／MA20

## M3 模擬交易與持倉（v0.3）

帳務預存程序與 VIEW（Issue #13–#20）：下單圈存、隔日開盤成交、T+2 交割、除權息、手續費月退、淨值快照、持倉／已實現損益、對帳。

| 物件 | 用途 |
|---|---|
| `usp_place_order` / `usp_cancel_order` | 整張委託、買單圈存、取消釋放 |
| `usp_fill_pending_orders` | 開盤價逐筆成交、手續費／稅、更新 positions |
| `usp_settle` / `vw_cash_balance` | T+2 交割與可用額度 |
| `usp_process_corporate_actions` | 現金／股票股利、二代健保 |
| `usp_monthly_fee_rebate` / `usp_take_nav_snapshot` | 月退、淨值 |
| `vw_portfolio` / `vw_realized_pnl` | 未實現／已實現損益 |
| `usp_reconcile_positions` | 以 trades 重算均價，回報與 positions 差異 |

細節：[notes/day19.md](notes/day19.md)、[docs/stock-screener-tech-design.md](docs/stock-screener-tech-design.md) §2.5。

### 刻意簡化

- 不允許當沖（同日買賣同一檔）。
- 只交易整張，不支援零股。
- 委託只在下一交易日有效。
- 用圈存模擬「不會違約交割」的帳戶（實務多用下單額度）。
- 單一帳戶（面板／回測暫時帳戶另計）。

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
