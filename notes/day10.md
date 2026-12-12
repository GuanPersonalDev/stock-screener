# Day 10｜預存程序：選股

日期：2026-12-12　對應 Issue：#10

## 做了什麼

1. 新增 `sql/procedures/usp_screen_stocks.sql`：可選條件篩選 `vw_stock_latest_metrics`
2. 整合測試覆蓋全 NULL、本益比／殖利率、站上均線、平均量、部分參數
3. 更新 `docs/learning-map.md` Day 10 進度

| 檔案 | 內容 |
|---|---|
| `sql/procedures/usp_screen_stocks.sql` | 選股預存程序 |
| `tests/test_usp_screen_stocks.py` | ZZTEST 可控資料整合測試 |
| `docs/learning-map.md` | Day 10 進度 |

## 參數為 NULL 不篩

```sql
WHERE (@max_pe IS NULL OR price_to_earnings_ratio <= @max_pe)
  AND (@min_yield IS NULL OR dividend_yield >= @min_yield)
```

這是選股／報表常見寫法：同一支程序應付多種條件組合，呼叫端只傳有填的參數。

## parameter sniffing 與 RECOMPILE

SQL Server 會把第一次執行時的參數值「嗅」進執行計畫。若第一次傳很嚴的條件（結果很少），計畫可能偏向 Seek；之後改傳全 NULL（結果很多）卻仍沿用舊計畫，就可能變慢。

`OPTION (RECOMPILE)` 讓每次呼叫依當次參數重編譯。選股條件組合多變，值得用；高頻、參數分佈穩定的程序則要權衡重編譯成本。

## 平均成交量

VIEW 沒有成交量欄位，程序用 `OUTER APPLY` + `TOP (20)` 取該檔最新日往前最多 20 筆的 `AVG(trade_volume)`，對應 `@min_avg_volume`。

## 驗收

- [x] `EXEC usp_screen_stocks @max_pe = 15, @min_yield = 4;` 結果正確（測試）
- [x] 所有參數傳 NULL 時回傳全部股票（測試）
- [x] 只傳部分參數時，沒傳的條件不影響結果（測試）
- [x] 程序內有 `OPTION (RECOMPILE)`，並能說出原因（見上）
