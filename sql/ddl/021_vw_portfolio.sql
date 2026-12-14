USE StockLab;
GO

/* =============================================================================
   vw_portfolio（Issue #20 / Day 19）

   持倉 × 最新收盤 → 市值、預估賣出成本、未實現損益、累計股利。
   未實現損益 = 市值 − 預估賣出手續費 − 預估證交稅 − 總成本（§2.5）。
   無有效收盤時 last_close／市值／費用／未實現為 NULL。
   ============================================================================= */

CREATE OR ALTER VIEW dbo.vw_portfolio
AS
WITH latest_close AS (
    SELECT
        p.stock_id,
        p.close_price,
        ROW_NUMBER() OVER (
            PARTITION BY p.stock_id
            ORDER BY p.trade_date DESC
        ) AS rn
    FROM dbo.daily_prices AS p
    WHERE p.close_price IS NOT NULL
)
SELECT
    pos.account_id,
    pos.stock_id,
    pos.shares,
    pos.avg_cost,
    pos.total_cost,
    pos.cumulative_dividend,
    lc.close_price AS last_close,
    CAST(pos.shares * lc.close_price AS DECIMAL(18, 2)) AS market_value,
    CASE
        WHEN lc.close_price IS NULL THEN NULL
        WHEN FLOOR(pos.shares * lc.close_price * a.fee_rate) < a.min_fee
            THEN a.min_fee
        ELSE CAST(FLOOR(pos.shares * lc.close_price * a.fee_rate) AS DECIMAL(18, 2))
    END AS est_sell_commission,
    CASE
        WHEN lc.close_price IS NULL THEN NULL
        ELSE CAST(
            FLOOR(pos.shares * lc.close_price * COALESCE(tr.tax_rate, 0))
            AS DECIMAL(18, 2)
        )
    END AS est_sell_tax,
    CASE
        WHEN lc.close_price IS NULL THEN NULL
        ELSE CAST(pos.shares * lc.close_price AS DECIMAL(18, 2))
            - CASE
                WHEN FLOOR(pos.shares * lc.close_price * a.fee_rate) < a.min_fee
                    THEN a.min_fee
                ELSE CAST(FLOOR(pos.shares * lc.close_price * a.fee_rate) AS DECIMAL(18, 2))
              END
            - CAST(
                FLOOR(pos.shares * lc.close_price * COALESCE(tr.tax_rate, 0))
                AS DECIMAL(18, 2)
              )
            - pos.total_cost
    END AS unrealized_pnl
FROM dbo.positions AS pos
INNER JOIN dbo.account AS a
    ON a.account_id = pos.account_id
LEFT JOIN latest_close AS lc
    ON lc.stock_id = pos.stock_id
   AND lc.rn = 1
LEFT JOIN dbo.stocks AS s
    ON s.stock_id = pos.stock_id
LEFT JOIN dbo.tax_rates AS tr
    ON tr.security_type = s.security_type
WHERE pos.shares > 0;
GO
