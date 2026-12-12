USE StockLab;
GO

/* =============================================================================
   M2 索引（Issue #11 / Day 11）

   叢集 PK 已是 (stock_id, trade_date)：依股票查歷史可 Seek。
   依「交易日」篩選（當日行情、當日估值、補抓／品質查詢）則只能 Scan PK，
   因此加以 trade_date 為領先鍵的非叢集索引，並 INCLUDE 常用投影欄位做成涵蓋索引。
   ============================================================================= */

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.daily_prices')
      AND name = N'IX_daily_prices_trade_date'
)
CREATE NONCLUSTERED INDEX IX_daily_prices_trade_date
    ON dbo.daily_prices (trade_date)
    INCLUDE (close_price, open_price, high_price, low_price, trade_volume, trade_value);
GO

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE object_id = OBJECT_ID(N'dbo.daily_valuations')
      AND name = N'IX_daily_valuations_trade_date'
)
CREATE NONCLUSTERED INDEX IX_daily_valuations_trade_date
    ON dbo.daily_valuations (trade_date)
    INCLUDE (price_to_earnings_ratio, dividend_yield, price_to_book_ratio);
GO
