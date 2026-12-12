# Day 11｜索引與執行計畫，M2 收尾

日期：2026-12-12　對應 Issue：#11

## 做了什麼

1. 用 `SET STATISTICS IO ON` + `STATISTICS PROFILE` 量測 Day 8–10 相關查詢與 date-filter 探測查詢
2. 新增 `sql/ddl/009_indexes_m2.sql`：以 `trade_date` 為領先鍵的非叢集涵蓋索引
3. 把前後 logical reads / Scan→Seek 記在本檔，並更新 README M2 收尾
4. 探測腳本：`sql/queries/index_tuning_probes.sql`

| 檔案 | 內容 |
|---|---|
| `sql/ddl/009_indexes_m2.sql` | `IX_daily_prices_trade_date`、`IX_daily_valuations_trade_date` |
| `sql/queries/index_tuning_probes.sql` | 可重跑的 IO／計畫探測 |
| `tests/test_indexes_m2.py` | 索引存在性整合測試 |
| `README.md` | M2 索引調校數據 |

## 量測環境

- 資料：`daily_prices` 30,673 列、`daily_valuations` 23,916 列（與 M1 樣本同區間）
- 工具：Docker 內 `sqlcmd` + `SET STATISTICS IO ON` / `SET STATISTICS PROFILE ON`
- 探測日：`2026-12-11`（當日行情 1,399 列）

## 加索引前後對比

| 查詢 | 加索引前 | 加索引後 | 說明 |
|---|---|---|---|
| P1 當日行情 `WHERE trade_date = @d` | **Clustered Index Scan**，logical reads **402** | **Index Seek**（`IX_daily_prices_trade_date`），logical reads **15** | PK 領先鍵是 `stock_id`，純日期條件只能掃叢集；非叢集以 `trade_date` 領先後可 Seek |
| P3 當日估值 | Clustered Index Scan，**203** | Index Seek，**8** | 同理 |
| P4 日期範圍（SARGable） | Clustered Index Scan，**402** | Index Seek，**111** | `>=` / `<` 範圍可 Seek |
| P4 `YEAR()`/`MONTH()`（非 SARGable） | Clustered Index Scan，**402** | **Index Scan**（同一 NCI），**266** | 對欄位套函數無法 Seek；優化器最多改掃較窄的 NCI |
| P5 `WHERE stock_id = '2330'` | Clustered Index Seek，**3** | Clustered Index Seek，**3** | PK 領先鍵本來就能 Seek |
| Day 8「每檔最新一筆」（全表視窗） | Clustered Scan ~**402**（估計） | NCI covering Scan，**266** | 要看全部歷史，無法靠日期 Seek；涵蓋索引仍略減讀頁 |
| Day 10 `usp_screen_stocks @max_pe=15,@min_yield=4` | （加索引前未單列） | `daily_prices` **2808** / `daily_valuations` **391** | VIEW + OUTER APPLY 逐檔取量，仍以 stock_id 路徑為主 |

### Scan → Seek 為什麼成立

叢集索引鍵是 `(stock_id, trade_date)`。謂詞只有 `trade_date = @d` 時，引擎無法從 B-tree 根「跳」到目標日，只能 **Scan** 再 Residual Predicate 過濾。  
加上 `IX_*(trade_date) INCLUDE (...)` 後，領先鍵就是日期，計畫變成 **Index Seek**，且 INCLUDE 欄位涵蓋 SELECT 清單，不必回查叢集（covering）。

## SARGable

**SARGable（Search ARGument Able）**：謂詞寫成索引引擎能用來 Seek／範圍掃描的形式。

| 寫法 | 能否用 `trade_date` 索引 Seek |
|---|---|
| `trade_date >= '2026-12-01' AND trade_date < '2027-01-01'` | 能 |
| `YEAR(trade_date) = 2026 AND MONTH(trade_date) = 12` | 不能（對欄位套函數） |

### 程式碼裡有沒有違反？

目前正式查詢／程序（`sql/queries/window_functions.sql`、`data_quality.sql`、`usp_screen_stocks.sql`、crawler／app）**沒有**對 `trade_date` 使用 `YEAR()`／`MONTH()`。  
唯一刻意示範非 SARGable 的是 `sql/queries/index_tuning_probes.sql` 的 P4，用來對照計畫差異。

## 驗收

- [x] 至少一個查詢從 Index Scan 變成 Index Seek（P1、P3、P4 SARGable），並能解釋原因（見上）
- [x] 本檔有加索引前後 logical reads 數字對比
- [x] 能說明 SARGable，並指出正式程式碼未違反、探測檔刻意示範
- [x] tag `v0.2`（PR／發版時打上）
