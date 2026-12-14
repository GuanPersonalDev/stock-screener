USE StockLab;
GO

/* =============================================================================
   vw_cash_balance（Issue #17 / Day 16）

   交割餘額、未交割應收／應付、淨圈存、可用額度。
   公式與 usp_place_order／usp_fill_pending_orders 內嵌計算一致：
     available = settled_balance + receivable − payable − net_reserve
   ============================================================================= */

CREATE OR ALTER VIEW dbo.vw_cash_balance
AS
WITH settled AS (
    SELECT
        a.account_id,
        a.initial_cash
            + COALESCE(SUM(CASE
                WHEN l.entry_type IN (
                    N'SETTLEMENT', N'FEE_REBATE', N'CASH_DIVIDEND', N'NHI_SURCHARGE'
                ) THEN l.amount END), 0) AS settled_balance,
        COALESCE(SUM(CASE WHEN l.entry_type = N'RESERVE' THEN l.amount END), 0)
            - COALESCE(SUM(CASE WHEN l.entry_type = N'RESERVE_RELEASE' THEN l.amount END), 0)
            AS net_reserve
    FROM dbo.account AS a
    LEFT JOIN dbo.cash_ledger AS l
        ON l.account_id = a.account_id
    GROUP BY a.account_id, a.initial_cash
),
receivable AS (
    SELECT
        l.account_id,
        COALESCE(SUM(l.amount), 0) AS receivable
    FROM dbo.cash_ledger AS l
    WHERE l.entry_type = N'SELL_RECEIVABLE'
      AND NOT EXISTS (
            SELECT 1
            FROM dbo.cash_ledger AS s
            WHERE s.entry_type = N'SETTLEMENT'
              AND s.related_trade_id = l.related_trade_id
      )
    GROUP BY l.account_id
),
payable AS (
    SELECT
        l.account_id,
        COALESCE(SUM(l.amount), 0) AS payable
    FROM dbo.cash_ledger AS l
    WHERE l.entry_type = N'BUY_PAYABLE'
      AND NOT EXISTS (
            SELECT 1
            FROM dbo.cash_ledger AS s
            WHERE s.entry_type = N'SETTLEMENT'
              AND s.related_trade_id = l.related_trade_id
      )
    GROUP BY l.account_id
)
SELECT
    s.account_id,
    s.settled_balance,
    COALESCE(r.receivable, 0) AS receivable,
    COALESCE(p.payable, 0) AS payable,
    s.net_reserve,
    s.settled_balance
        + COALESCE(r.receivable, 0)
        - COALESCE(p.payable, 0)
        - s.net_reserve AS available
FROM settled AS s
LEFT JOIN receivable AS r ON r.account_id = s.account_id
LEFT JOIN payable AS p ON p.account_id = s.account_id;
GO
