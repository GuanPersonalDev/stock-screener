USE StockLab;
GO

/* =============================================================================
   usp_screen_stocks（Issue #10 / Day 10）

   依可選條件篩選 vw_stock_latest_metrics。
   參數為 NULL 代表不套用該條件：(@p IS NULL OR …)。

   OPTION (RECOMPILE)：避免 parameter sniffing——第一次呼叫的參數值會被快取進
   執行計畫，之後用很不同的參數時可能選到錯誤計畫而變慢；每次重編譯可依當次
   參數產生合適計畫（選股條件組合多變，值得用）。
   ============================================================================= */

CREATE OR ALTER PROCEDURE dbo.usp_screen_stocks
    @max_pe          DECIMAL(10, 2) = NULL,  -- 本益比上限
    @min_yield       DECIMAL(10, 2) = NULL,  -- 殖利率下限（%）
    @above_ma20      BIT           = NULL,  -- 1 = 收盤站上 20 日均線
    @min_avg_volume  BIGINT        = NULL   -- 近 20 日平均成交量下限
AS
BEGIN
    SET NOCOUNT ON;

    SELECT
        m.stock_id,
        m.stock_name,
        m.industry,
        m.market,
        m.trade_date,
        m.close_price,
        m.ma_5,
        m.ma_20,
        m.high_20,
        m.low_20,
        m.daily_return_pct,
        m.price_to_earnings_ratio,
        m.dividend_yield,
        m.price_to_book_ratio,
        CAST(ROUND(v.avg_volume, 0) AS BIGINT) AS avg_volume_20
    FROM dbo.vw_stock_latest_metrics AS m
    OUTER APPLY (
        SELECT AVG(CAST(p.trade_volume AS DECIMAL(18, 2))) AS avg_volume
        FROM (
            SELECT TOP (20)
                dp.trade_volume
            FROM dbo.daily_prices AS dp
            WHERE dp.stock_id = m.stock_id
              AND dp.trade_date <= m.trade_date
            ORDER BY dp.trade_date DESC
        ) AS p
    ) AS v
    WHERE (@max_pe IS NULL OR m.price_to_earnings_ratio <= @max_pe)
      AND (@min_yield IS NULL OR m.dividend_yield >= @min_yield)
      AND (
            @above_ma20 IS NULL
            OR @above_ma20 = 0
            OR (m.ma_20 IS NOT NULL AND m.close_price >= m.ma_20)
          )
      AND (@min_avg_volume IS NULL OR v.avg_volume >= @min_avg_volume)
    ORDER BY m.stock_id
    OPTION (RECOMPILE);
END
GO
