USE StockLab;
GO

/* =============================================================================
   usp_settle（Issue #17 / Day 16）

   把 settle_date = @date 且尚未交割的 BUY_PAYABLE／SELL_RECEIVABLE
   轉為 SETTLEMENT（只新增、冪等）。
   買進交割金額為負（現金流出）；賣出交割金額為正（現金流入）。
   ============================================================================= */

CREATE OR ALTER PROCEDURE dbo.usp_settle
    @date DATE
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        BEGIN TRANSACTION;

        /* 買進應付 → SETTLEMENT（負數） */
        INSERT INTO dbo.cash_ledger (
            account_id, entry_type, amount, entry_date, settle_date,
            related_order_id, related_trade_id, memo
        )
        SELECT
            l.account_id,
            N'SETTLEMENT',
            -l.amount,
            @date,
            l.settle_date,
            l.related_order_id,
            l.related_trade_id,
            N'買進交割'
        FROM dbo.cash_ledger AS l
        WHERE l.entry_type = N'BUY_PAYABLE'
          AND l.settle_date = @date
          AND l.related_trade_id IS NOT NULL
          AND NOT EXISTS (
                SELECT 1
                FROM dbo.cash_ledger AS s
                WHERE s.entry_type = N'SETTLEMENT'
                  AND s.related_trade_id = l.related_trade_id
          );

        /* 賣出應收 → SETTLEMENT（正數） */
        INSERT INTO dbo.cash_ledger (
            account_id, entry_type, amount, entry_date, settle_date,
            related_order_id, related_trade_id, memo
        )
        SELECT
            l.account_id,
            N'SETTLEMENT',
            l.amount,
            @date,
            l.settle_date,
            l.related_order_id,
            l.related_trade_id,
            N'賣出交割'
        FROM dbo.cash_ledger AS l
        WHERE l.entry_type = N'SELL_RECEIVABLE'
          AND l.settle_date = @date
          AND l.related_trade_id IS NOT NULL
          AND NOT EXISTS (
                SELECT 1
                FROM dbo.cash_ledger AS s
                WHERE s.entry_type = N'SETTLEMENT'
                  AND s.related_trade_id = l.related_trade_id
          );

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO
