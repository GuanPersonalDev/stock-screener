USE StockLab;
GO

/* =============================================================================
   索引調校探測查詢（Issue #11 / Day 11）

   用途：加索引前後各跑一次，搭配
     SET STATISTICS IO ON;
     SET STATISTICS TIME ON;
   與「實際執行計畫」比對 logical reads / Scan vs Seek。

   叢集 PK 為 (stock_id, trade_date) 時，純以 trade_date 篩選無法 Seek PK，
   需非叢集索引以 trade_date 為領先鍵。
   ============================================================================= */


/* -----------------------------------------------------------------------------
   P1) 單一交易日行情（預期：加 IX(trade_date) 後由 Scan → Seek）
   ----------------------------------------------------------------------------- */
DECLARE @d DATE = (SELECT MAX(trade_date) FROM dbo.daily_prices);

SELECT stock_id, trade_date, close_price, trade_volume
FROM dbo.daily_prices
WHERE trade_date = @d
ORDER BY stock_id;
GO


/* -----------------------------------------------------------------------------
   P2) Day 8 風格：取「最新一筆」——先找全域最大日再篩（date equality）
   ----------------------------------------------------------------------------- */
DECLARE @latest DATE = (SELECT MAX(trade_date) FROM dbo.daily_prices);

SELECT stock_id, trade_date, close_price
FROM dbo.daily_prices
WHERE trade_date = @latest;
GO


/* -----------------------------------------------------------------------------
   P3) 單一交易日估值
   ----------------------------------------------------------------------------- */
DECLARE @d DATE = (SELECT MAX(trade_date) FROM dbo.daily_valuations);

SELECT stock_id, trade_date, price_to_earnings_ratio, dividend_yield
FROM dbo.daily_valuations
WHERE trade_date = @d
ORDER BY stock_id;
GO


/* -----------------------------------------------------------------------------
   P4) SARGable 對照：日期範圍（可用索引）vs YEAR()（不可用索引）
   ----------------------------------------------------------------------------- */
-- SARGable
SELECT COUNT(*) AS sargable_cnt
FROM dbo.daily_prices
WHERE trade_date >= '2026-12-01'
  AND trade_date <  '2027-01-01';

-- Non-SARGable：對欄位套函數 → 無法 Seek 該欄位索引
SELECT COUNT(*) AS non_sargable_cnt
FROM dbo.daily_prices
WHERE YEAR(trade_date) = 2026
  AND MONTH(trade_date) = 12;
GO


/* -----------------------------------------------------------------------------
   P5) 依 stock_id 取近期（PK 領先鍵，叢集 Seek；對照用）
   ----------------------------------------------------------------------------- */
SELECT TOP (20)
    trade_date, close_price, trade_volume
FROM dbo.daily_prices
WHERE stock_id = '2330'
ORDER BY trade_date DESC;
GO
