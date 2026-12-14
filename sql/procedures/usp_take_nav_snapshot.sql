USE StockLab;
GO

/* =============================================================================
   usp_take_nav_snapshot（Issue #19 / Day 18）

   淨值 = 現金 + Σ(持股 × 收盤)
   現金 = settled_balance + receivable − payable（= available + net_reserve）
   同日重跑以 MERGE 覆蓋 (account_id, trade_date)
   ============================================================================= */

CREATE OR ALTER PROCEDURE dbo.usp_take_nav_snapshot
    @trade_date DATE
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        BEGIN TRANSACTION;

        ;WITH settled AS (
            SELECT
                a.account_id,
                a.initial_cash
                    + COALESCE(SUM(CASE
                        WHEN l.entry_type IN (
                            N'SETTLEMENT', N'FEE_REBATE', N'CASH_DIVIDEND', N'NHI_SURCHARGE'
                        ) THEN l.amount END), 0) AS settled_balance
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
        ),
        market AS (
            SELECT
                p.account_id,
                COALESCE(SUM(
                    CAST(p.shares AS DECIMAL(18, 2))
                    * COALESCE(dp.close_price, 0)
                ), 0) AS market_value
            FROM dbo.positions AS p
            LEFT JOIN dbo.daily_prices AS dp
                ON dp.stock_id = p.stock_id
               AND dp.trade_date = @trade_date
            GROUP BY p.account_id
        ),
        src AS (
            SELECT
                s.account_id,
                s.settled_balance
                    + COALESCE(r.receivable, 0)
                    - COALESCE(p.payable, 0) AS cash_balance,
                COALESCE(m.market_value, 0) AS market_value,
                s.settled_balance
                    + COALESCE(r.receivable, 0)
                    - COALESCE(p.payable, 0)
                    + COALESCE(m.market_value, 0) AS nav
            FROM settled AS s
            LEFT JOIN receivable AS r ON r.account_id = s.account_id
            LEFT JOIN payable AS p ON p.account_id = s.account_id
            LEFT JOIN market AS m ON m.account_id = s.account_id
        )
        MERGE dbo.nav_snapshots AS t
        USING src AS s
            ON t.account_id = s.account_id
           AND t.trade_date = @trade_date
        WHEN MATCHED THEN
            UPDATE SET
                cash_balance = s.cash_balance,
                market_value = s.market_value,
                nav = s.nav,
                created_at = SYSUTCDATETIME()
        WHEN NOT MATCHED BY TARGET THEN
            INSERT (account_id, trade_date, cash_balance, market_value, nav)
            VALUES (s.account_id, @trade_date, s.cash_balance, s.market_value, s.nav);

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO
