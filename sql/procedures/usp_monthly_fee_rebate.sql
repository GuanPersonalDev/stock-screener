USE StockLab;
GO

/* =============================================================================
   usp_monthly_fee_rebate（Issue #19 / Day 18）

   成交時收全額手續費；每月初依帳戶 fee_discount 把差額退回 cash_ledger。
   月退 = ROUND(該月 SUM(commission) × (1 − fee_discount), 2)
   冪等：memo = FEE_REBATE:YYYY-MM
   ============================================================================= */

CREATE OR ALTER PROCEDURE dbo.usp_monthly_fee_rebate
    @month DATE
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        BEGIN TRANSACTION;

        DECLARE
            @month_start DATE = DATEFROMPARTS(YEAR(@month), MONTH(@month), 1),
            @month_end DATE = EOMONTH(@month),
            @memo NVARCHAR(200) = N'FEE_REBATE:' + CONVERT(CHAR(7), @month, 126);

        INSERT INTO dbo.cash_ledger (
            account_id, entry_type, amount, entry_date, settle_date, memo
        )
        SELECT
            a.account_id,
            N'FEE_REBATE',
            ROUND(SUM(t.commission) * (1 - a.fee_discount), 2),
            @month_start,
            @month_start,
            @memo
        FROM dbo.account AS a
        INNER JOIN dbo.trades AS t
            ON t.account_id = a.account_id
           AND t.trade_date >= @month_start
           AND t.trade_date <= @month_end
        WHERE NOT EXISTS (
                SELECT 1
                FROM dbo.cash_ledger AS l
                WHERE l.account_id = a.account_id
                  AND l.entry_type = N'FEE_REBATE'
                  AND l.memo = @memo
          )
        GROUP BY a.account_id, a.fee_discount
        HAVING ROUND(SUM(t.commission) * (1 - a.fee_discount), 2) <> 0;

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO
