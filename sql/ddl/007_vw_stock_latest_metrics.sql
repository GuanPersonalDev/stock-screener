USE StockLab;
GO

/* =============================================================================
   vw_stock_latest_metrics（Issue #9 / Day 9）

   面板與選股預存程序讀此 VIEW，不直接查 daily_prices／daily_valuations。

   視窗框架：
   - 5 日：ROWS BETWEEN 4 PRECEDING AND CURRENT ROW（共 5 列）
   - 20 日：ROWS BETWEEN 19 PRECEDING AND CURRENT ROW（共 20 列）
   框架內列數不足時，對應均線／高低點回傳 NULL（不用不足天數硬算）。
   ============================================================================= */

CREATE OR ALTER VIEW dbo.vw_stock_latest_metrics
AS
WITH with_windows AS (
    SELECT
        p.stock_id,
        p.trade_date,
        p.close_price,
        p.high_price,
        p.low_price,
        LAG(p.close_price) OVER (
            PARTITION BY p.stock_id ORDER BY p.trade_date
        ) AS prev_close,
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
        END AS ma_20,
        CASE
            WHEN COUNT(p.close_price) OVER (
                PARTITION BY p.stock_id
                ORDER BY p.trade_date
                ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
            ) = 20
            THEN MAX(COALESCE(p.high_price, p.close_price)) OVER (
                PARTITION BY p.stock_id
                ORDER BY p.trade_date
                ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
            )
        END AS high_20,
        CASE
            WHEN COUNT(p.close_price) OVER (
                PARTITION BY p.stock_id
                ORDER BY p.trade_date
                ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
            ) = 20
            THEN MIN(COALESCE(p.low_price, p.close_price)) OVER (
                PARTITION BY p.stock_id
                ORDER BY p.trade_date
                ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
            )
        END AS low_20,
        ROW_NUMBER() OVER (
            PARTITION BY p.stock_id ORDER BY p.trade_date DESC
        ) AS rn
    FROM dbo.daily_prices AS p
    WHERE p.close_price IS NOT NULL
),
latest AS (
    SELECT *
    FROM with_windows
    WHERE rn = 1
)
SELECT
    s.stock_id,
    s.stock_name,
    s.industry,
    s.market,
    l.trade_date,
    l.close_price,
    CAST(ROUND(l.ma_5, 2) AS DECIMAL(10, 2)) AS ma_5,
    CAST(ROUND(l.ma_20, 2) AS DECIMAL(10, 2)) AS ma_20,
    CAST(l.high_20 AS DECIMAL(10, 2)) AS high_20,
    CAST(l.low_20 AS DECIMAL(10, 2)) AS low_20,
    CAST(
        ROUND(
            100.0 * (l.close_price - l.prev_close) / NULLIF(l.prev_close, 0),
            2
        ) AS DECIMAL(10, 2)
    ) AS daily_return_pct,
    v.price_to_earnings_ratio,
    v.dividend_yield,
    v.price_to_book_ratio
FROM latest AS l
INNER JOIN dbo.stocks AS s
    ON s.stock_id = l.stock_id
LEFT JOIN dbo.daily_valuations AS v
    ON v.stock_id = l.stock_id
   AND v.trade_date = l.trade_date;
GO
