USE StockLab;
GO

/* =============================================================================
   vw_stock_ohlc（Issue #12）

   個股 K 線頁讀此 VIEW：每日開高低收 + 5／20 日均線。
   視窗框架與 vw_stock_latest_metrics 相同；列數不足時均線為 NULL。
   ============================================================================= */

CREATE OR ALTER VIEW dbo.vw_stock_ohlc
AS
WITH with_windows AS (
    SELECT
        p.stock_id,
        p.trade_date,
        p.open_price,
        p.high_price,
        p.low_price,
        p.close_price,
        CASE
            WHEN COUNT(p.close_price) OVER (
                PARTITION BY p.stock_id
                ORDER BY p.trade_date
                ROWS BETWEEN 4 PRECEDING AND CURRENT ROW
            ) = 5
            THEN AVG(p.close_price) OVER (
                PARTITION BY p.stock_id
                ORDER BY p.trade_date
                ROWS BETWEEN 4 PRECEDING AND CURRENT ROW
            )
        END AS ma_5,
        CASE
            WHEN COUNT(p.close_price) OVER (
                PARTITION BY p.stock_id
                ORDER BY p.trade_date
                ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
            ) = 20
            THEN AVG(p.close_price) OVER (
                PARTITION BY p.stock_id
                ORDER BY p.trade_date
                ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
            )
        END AS ma_20
    FROM dbo.daily_prices AS p
    WHERE p.close_price IS NOT NULL
)
SELECT
    s.stock_id,
    s.stock_name,
    w.trade_date,
    w.open_price,
    w.high_price,
    w.low_price,
    w.close_price,
    CAST(ROUND(w.ma_5, 2) AS DECIMAL(10, 2)) AS ma_5,
    CAST(ROUND(w.ma_20, 2) AS DECIMAL(10, 2)) AS ma_20
FROM with_windows AS w
INNER JOIN dbo.stocks AS s
    ON s.stock_id = w.stock_id;
GO
