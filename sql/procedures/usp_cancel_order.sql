USE StockLab;
GO

/* =============================================================================
   usp_cancel_order（Issue #15 / Day 14）

   取消 PENDING 委託；買單釋放圈存（RESERVE_RELEASE）。
   ============================================================================= */

CREATE OR ALTER PROCEDURE dbo.usp_cancel_order
    @order_id INT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @account_id     INT;
    DECLARE @side           VARCHAR(4);
    DECLARE @status         VARCHAR(10);
    DECLARE @reserve_amount DECIMAL(18, 2);
    DECLARE @placed_on      DATE;
    DECLARE @tran_started   BIT = 0;

    BEGIN TRY
        SELECT
            @account_id = account_id,
            @side = side,
            @status = status,
            @reserve_amount = reserve_amount,
            @placed_on = placed_on
        FROM dbo.orders
        WHERE order_id = @order_id;

        IF @account_id IS NULL
        BEGIN
            SELECT CAST(0 AS BIT) AS ok, CAST(NULL AS INT) AS order_id,
                   N'委託不存在' AS reject_reason;
            RETURN;
        END;

        IF @status <> N'PENDING'
        BEGIN
            SELECT CAST(0 AS BIT) AS ok, @order_id AS order_id,
                   N'只能取消 PENDING 委託' AS reject_reason;
            RETURN;
        END;

        IF @@TRANCOUNT = 0
        BEGIN
            BEGIN TRANSACTION;
            SET @tran_started = 1;
        END;

        UPDATE dbo.orders
        SET status = N'CANCELLED'
        WHERE order_id = @order_id
          AND status = N'PENDING';

        IF @@ROWCOUNT = 0
        BEGIN
            IF @tran_started = 1
                ROLLBACK TRANSACTION;
            SELECT CAST(0 AS BIT) AS ok, @order_id AS order_id,
                   N'委託狀態已變更，無法取消' AS reject_reason;
            RETURN;
        END;

        IF @side = N'BUY' AND @reserve_amount IS NOT NULL AND @reserve_amount > 0
        BEGIN
            /* 避免重複釋放 */
            IF NOT EXISTS (
                SELECT 1
                FROM dbo.cash_ledger
                WHERE related_order_id = @order_id
                  AND entry_type = N'RESERVE_RELEASE'
            )
            BEGIN
                INSERT INTO dbo.cash_ledger (
                    account_id, entry_type, amount, entry_date,
                    related_order_id, memo
                ) VALUES (
                    @account_id, N'RESERVE_RELEASE', @reserve_amount, @placed_on,
                    @order_id, N'取消委託釋放圈存'
                );
            END;
        END;

        IF @tran_started = 1
            COMMIT TRANSACTION;

        SELECT CAST(1 AS BIT) AS ok, @order_id AS order_id,
               CAST(NULL AS NVARCHAR(200)) AS reject_reason;
    END TRY
    BEGIN CATCH
        IF @tran_started = 1 AND @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END
GO
