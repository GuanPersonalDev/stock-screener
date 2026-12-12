USE StockLab;
GO

/* =============================================================================
   視窗函數練習（Issue #8 / Day 8）

   視窗函數 vs GROUP BY：
   - GROUP BY 會把多列收成一列（聚合後列數變少）
   - 視窗函數在每一列上算「該分群／該順序」的值，列數不變

   ROW_NUMBER / RANK / DENSE_RANK 同分時：
   - ROW_NUMBER：一定給唯一序（1,2,3…），平手靠 ORDER BY 次要鍵打破
   - RANK：同分同名次，下一個名次跳號（1,1,3）
   - DENSE_RANK：同分同名次，下一個名次不跳號（1,1,2）
   ============================================================================= */


/* -----------------------------------------------------------------------------
   1) 每檔股票的日報酬率（LAG）
   ----------------------------------------------------------------------------- */

WITH with_prev AS (
    SELECT
        stock_id,
        trade_date,
        close_price,
        LAG(close_price) OVER (
            PARTITION BY stock_id ORDER BY trade_date
        ) AS prev_close
    FROM dbo.daily_prices
    WHERE close_price IS NOT NULL
)
SELECT
    stock_id,
    trade_date,
    prev_close,
    close_price,
    CAST(
        ROUND(100.0 * (close_price - prev_close) / prev_close, 2)
        AS DECIMAL(10, 2)
    ) AS daily_return_pct
FROM with_prev
WHERE prev_close IS NOT NULL
  AND prev_close > 0
ORDER BY stock_id, trade_date;
GO


/* -----------------------------------------------------------------------------
   2) 每檔股票「最新一筆」（ROW_NUMBER = 1）
   銀行常用：取客戶最新帳戶狀態、最新一筆交易。
   ----------------------------------------------------------------------------- */

WITH ranked AS (
    SELECT
        stock_id,
        trade_date,
        open_price,
        high_price,
        low_price,
        close_price,
        trade_volume,
        trade_value,
        ROW_NUMBER() OVER (
            PARTITION BY stock_id ORDER BY trade_date DESC
        ) AS rn
    FROM dbo.daily_prices
)
SELECT
    stock_id,
    trade_date,
    open_price,
    high_price,
    low_price,
    close_price,
    trade_volume,
    trade_value
FROM ranked
WHERE rn = 1
ORDER BY stock_id;
GO


/* -----------------------------------------------------------------------------
   3a) 每天漲幅前 10 名
   PARTITION BY trade_date → 每個交易日各自排名。
   ----------------------------------------------------------------------------- */

WITH with_ret AS (
    SELECT
        p.stock_id,
        p.trade_date,
        s.stock_name,
        s.industry,
        p.close_price,
        LAG(p.close_price) OVER (
            PARTITION BY p.stock_id ORDER BY p.trade_date
        ) AS prev_close
    FROM dbo.daily_prices AS p
    INNER JOIN dbo.stocks AS s
        ON s.stock_id = p.stock_id
    WHERE p.close_price IS NOT NULL
),
ranked AS (
    SELECT
        stock_id,
        trade_date,
        stock_name,
        industry,
        close_price,
        prev_close,
        CAST(
            ROUND(100.0 * (close_price - prev_close) / prev_close, 2)
            AS DECIMAL(10, 2)
        ) AS daily_return_pct,
        ROW_NUMBER() OVER (
            PARTITION BY trade_date
            ORDER BY (close_price - prev_close) / prev_close DESC, stock_id
        ) AS gain_rank
    FROM with_ret
    WHERE prev_close IS NOT NULL
      AND prev_close > 0
)
SELECT
    trade_date,
    gain_rank,
    stock_id,
    stock_name,
    industry,
    prev_close,
    close_price,
    daily_return_pct
FROM ranked
WHERE gain_rank <= 10
ORDER BY trade_date, gain_rank;
GO


/* -----------------------------------------------------------------------------
   3b) 每個產業、每個交易日的漲幅第一名
   PARTITION BY trade_date, industry → 每個「日 × 產業」獨立排名。
   ----------------------------------------------------------------------------- */

WITH with_ret AS (
    SELECT
        p.stock_id,
        p.trade_date,
        s.stock_name,
        s.industry,
        p.close_price,
        LAG(p.close_price) OVER (
            PARTITION BY p.stock_id ORDER BY p.trade_date
        ) AS prev_close
    FROM dbo.daily_prices AS p
    INNER JOIN dbo.stocks AS s
        ON s.stock_id = p.stock_id
    WHERE p.close_price IS NOT NULL
      AND s.industry IS NOT NULL
),
ranked AS (
    SELECT
        stock_id,
        trade_date,
        stock_name,
        industry,
        close_price,
        prev_close,
        CAST(
            ROUND(100.0 * (close_price - prev_close) / prev_close, 2)
            AS DECIMAL(10, 2)
        ) AS daily_return_pct,
        ROW_NUMBER() OVER (
            PARTITION BY trade_date, industry
            ORDER BY (close_price - prev_close) / prev_close DESC, stock_id
        ) AS industry_rank
    FROM with_ret
    WHERE prev_close IS NOT NULL
      AND prev_close > 0
)
SELECT
    trade_date,
    industry,
    stock_id,
    stock_name,
    prev_close,
    close_price,
    daily_return_pct
FROM ranked
WHERE industry_rank = 1
ORDER BY trade_date, industry;
GO


/* -----------------------------------------------------------------------------
   4) 同分示範：ROW_NUMBER / RANK / DENSE_RANK（可選，用來對照概念）
   取單一交易日，依日報酬率排名。
   ----------------------------------------------------------------------------- */

WITH with_ret AS (
    SELECT
        p.stock_id,
        p.trade_date,
        CAST(
            ROUND(
                100.0 * (
                    p.close_price
                    - LAG(p.close_price) OVER (
                        PARTITION BY p.stock_id ORDER BY p.trade_date
                    )
                ) / NULLIF(
                    LAG(p.close_price) OVER (
                        PARTITION BY p.stock_id ORDER BY p.trade_date
                    ),
                    0
                ),
                2
            ) AS DECIMAL(10, 2)
        ) AS daily_return_pct
    FROM dbo.daily_prices AS p
),
one_day AS (
    SELECT *
    FROM with_ret
    WHERE daily_return_pct IS NOT NULL
      AND trade_date = (SELECT MAX(trade_date) FROM with_ret WHERE daily_return_pct IS NOT NULL)
)
SELECT
    stock_id,
    trade_date,
    daily_return_pct,
    ROW_NUMBER() OVER (ORDER BY daily_return_pct DESC, stock_id) AS row_num,
    RANK() OVER (ORDER BY daily_return_pct DESC) AS rank_num,
    DENSE_RANK() OVER (ORDER BY daily_return_pct DESC) AS dense_rank_num
FROM one_day
ORDER BY daily_return_pct DESC, stock_id;
GO
