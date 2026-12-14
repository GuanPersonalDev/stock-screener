USE StockLab;
GO

/* =============================================================================
   vw_realized_pnl（Issue #20 / Day 19）

   每筆 SELL 一列。以同帳戶同股票的 trades 依 trade_id 重播移動平均成本，
   已實現損益 = (價金 − 手續費 − 稅) − 賣出前均價 × 股數（§2.5）。
   ============================================================================= */

CREATE OR ALTER VIEW dbo.vw_realized_pnl
AS
WITH numbered AS (
    SELECT
        t.trade_id,
        t.account_id,
        t.stock_id,
        t.side,
        t.trade_date,
        t.shares,
        t.proceeds,
        t.commission,
        t.tax,
        ROW_NUMBER() OVER (
            PARTITION BY t.account_id, t.stock_id
            ORDER BY t.trade_id
        ) AS seq
    FROM dbo.trades AS t
),
walk AS (
    SELECT
        n.trade_id,
        n.account_id,
        n.stock_id,
        n.side,
        n.trade_date,
        n.shares,
        n.proceeds,
        n.commission,
        n.tax,
        n.seq,
        CAST(
            CASE WHEN n.side = N'BUY' THEN n.shares ELSE 0 END
            AS INT
        ) AS pos_shares,
        CAST(
            CASE
                WHEN n.side = N'BUY' THEN n.proceeds + n.commission
                ELSE CAST(0 AS DECIMAL(18, 2))
            END AS DECIMAL(18, 2)
        ) AS pos_total_cost,
        CAST(
            CASE
                WHEN n.side = N'BUY' THEN (n.proceeds + n.commission) / n.shares
                ELSE CAST(0 AS DECIMAL(18, 6))
            END AS DECIMAL(18, 6)
        ) AS pos_avg_cost,
        CAST(
            CASE
                WHEN n.side = N'SELL' THEN CAST(0 AS DECIMAL(18, 2))
                ELSE NULL
            END AS DECIMAL(18, 2)
        ) AS cost_basis,
        CAST(
            CASE
                WHEN n.side = N'SELL'
                    THEN n.proceeds - n.commission - n.tax
                ELSE NULL
            END AS DECIMAL(18, 2)
        ) AS realized_pnl
    FROM numbered AS n
    WHERE n.seq = 1

    UNION ALL

    SELECT
        n.trade_id,
        n.account_id,
        n.stock_id,
        n.side,
        n.trade_date,
        n.shares,
        n.proceeds,
        n.commission,
        n.tax,
        n.seq,
        CAST(
            CASE
                WHEN n.side = N'BUY' THEN w.pos_shares + n.shares
                ELSE w.pos_shares - n.shares
            END AS INT
        ) AS pos_shares,
        CAST(
            CASE
                WHEN n.side = N'BUY'
                    THEN w.pos_total_cost + n.proceeds + n.commission
                ELSE w.pos_avg_cost * (w.pos_shares - n.shares)
            END AS DECIMAL(18, 2)
        ) AS pos_total_cost,
        CAST(
            CASE
                WHEN n.side = N'BUY'
                    THEN (w.pos_total_cost + n.proceeds + n.commission)
                         / (w.pos_shares + n.shares)
                ELSE w.pos_avg_cost
            END AS DECIMAL(18, 6)
        ) AS pos_avg_cost,
        CAST(
            CASE
                WHEN n.side = N'SELL' THEN w.pos_avg_cost * n.shares
                ELSE NULL
            END AS DECIMAL(18, 2)
        ) AS cost_basis,
        CAST(
            CASE
                WHEN n.side = N'SELL'
                    THEN (n.proceeds - n.commission - n.tax)
                         - (w.pos_avg_cost * n.shares)
                ELSE NULL
            END AS DECIMAL(18, 2)
        ) AS realized_pnl
    FROM walk AS w
    INNER JOIN numbered AS n
        ON n.account_id = w.account_id
       AND n.stock_id = w.stock_id
       AND n.seq = w.seq + 1
)
SELECT
    account_id,
    stock_id,
    trade_id,
    trade_date,
    shares,
    proceeds,
    commission,
    tax,
    cost_basis,
    realized_pnl
FROM walk
WHERE side = N'SELL';
GO
