USE StockLab;
GO

/* =============================================================================
   usp_place_order（Issue #15 / Day 14）

   下單並（買單）圈存。單一非暫時帳戶。
   回傳一列：ok / order_id / reject_reason（業務拒絕不靠 THROW，方便面板顯示）。
   ============================================================================= */

CREATE OR ALTER PROCEDURE dbo.usp_place_order
    @stock_id VARCHAR(10),
    @side     VARCHAR(4),
    @lots     INT
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @account_id      INT;
    DECLARE @placed_on       DATE = CAST(SYSUTCDATETIME() AS DATE);
    DECLARE @valid_for_date  DATE;
    DECLARE @close_price     DECIMAL(10, 2);
    DECLARE @shares          INT;
    DECLARE @fee_rate        DECIMAL(8, 6);
    DECLARE @min_fee         DECIMAL(10, 2);
    DECLARE @notional        DECIMAL(18, 2);
    DECLARE @est_fee         DECIMAL(18, 2);
    DECLARE @reserve_amount  DECIMAL(18, 2);
    DECLARE @available       DECIMAL(18, 2);
    DECLARE @held_shares     INT;
    DECLARE @bought_today    INT;
    DECLARE @sold_today      INT;
    DECLARE @pending_sell    INT;
    DECLARE @sellable        INT;
    DECLARE @order_id        INT;
    DECLARE @reject_reason   NVARCHAR(200);
    DECLARE @tran_started    BIT = 0;
    DECLARE @initial_cash    DECIMAL(18, 2);
    DECLARE @settled_delta   DECIMAL(18, 2);
    DECLARE @receivable      DECIMAL(18, 2);
    DECLARE @payable         DECIMAL(18, 2);
    DECLARE @net_reserve     DECIMAL(18, 2);

    BEGIN TRY
        /* --- 基本參數 --- */
        IF @lots IS NULL OR @lots <= 0
        BEGIN
            SELECT CAST(0 AS BIT) AS ok, CAST(NULL AS INT) AS order_id,
                   N'只接受整張：@lots 必須為正整數' AS reject_reason;
            RETURN;
        END;

        IF @side NOT IN (N'BUY', N'SELL')
        BEGIN
            SELECT CAST(0 AS BIT) AS ok, CAST(NULL AS INT) AS order_id,
                   N'side 必須為 BUY 或 SELL' AS reject_reason;
            RETURN;
        END;

        IF NOT EXISTS (SELECT 1 FROM dbo.stocks WHERE stock_id = @stock_id)
        BEGIN
            SELECT CAST(0 AS BIT) AS ok, CAST(NULL AS INT) AS order_id,
                   N'股票不存在' AS reject_reason;
            RETURN;
        END;

        SELECT @account_id = account_id,
               @fee_rate = fee_rate,
               @min_fee = min_fee
        FROM dbo.account
        WHERE is_temporary = 0;

        IF @account_id IS NULL
        BEGIN
            SELECT CAST(0 AS BIT) AS ok, CAST(NULL AS INT) AS order_id,
                   N'找不到非暫時帳戶' AS reject_reason;
            RETURN;
        END;

        IF (
            SELECT COUNT(*) FROM dbo.account WHERE is_temporary = 0
        ) > 1
        BEGIN
            SELECT CAST(0 AS BIT) AS ok, CAST(NULL AS INT) AS order_id,
                   N'非暫時帳戶超過一個（刻意簡化為單一帳戶）' AS reject_reason;
            RETURN;
        END;

        /* 測試／批次可覆寫「今天」：取帳戶備註不方便，改用最新有價日當作 placed_on
           的備援。正式環境以系統日為主；若系統日沒有對應收盤，改用該股最新收盤日。 */
        SELECT TOP (1)
            @close_price = close_price,
            @placed_on = trade_date
        FROM dbo.daily_prices
        WHERE stock_id = @stock_id
          AND close_price IS NOT NULL
          AND trade_date <= CAST(SYSUTCDATETIME() AS DATE)
        ORDER BY trade_date DESC;

        /* 若系統日本身有收盤，優先用系統日 */
        IF EXISTS (
            SELECT 1
            FROM dbo.daily_prices
            WHERE stock_id = @stock_id
              AND trade_date = CAST(SYSUTCDATETIME() AS DATE)
              AND close_price IS NOT NULL
        )
        BEGIN
            SET @placed_on = CAST(SYSUTCDATETIME() AS DATE);
            SELECT @close_price = close_price
            FROM dbo.daily_prices
            WHERE stock_id = @stock_id
              AND trade_date = @placed_on;
        END;

        IF @close_price IS NULL
        BEGIN
            SELECT CAST(0 AS BIT) AS ok, CAST(NULL AS INT) AS order_id,
                   N'找不到可用收盤價' AS reject_reason;
            RETURN;
        END;

        SELECT TOP (1) @valid_for_date = cal_date
        FROM dbo.trading_calendar
        WHERE cal_date > @placed_on
          AND is_trading_day = 1
        ORDER BY cal_date;

        IF @valid_for_date IS NULL
        BEGIN
            SELECT CAST(0 AS BIT) AS ok, CAST(NULL AS INT) AS order_id,
                   N'找不到下一交易日（請先更新 trading_calendar）' AS reject_reason;
            RETURN;
        END;

        SET @shares = @lots * 1000;

        IF @side = N'BUY'
        BEGIN
            SET @notional = @close_price * 1.1 * @shares;
            SET @est_fee = CASE
                WHEN FLOOR(@notional * @fee_rate) < @min_fee THEN @min_fee
                ELSE FLOOR(@notional * @fee_rate)
            END;
            SET @reserve_amount = @notional + @est_fee;

            /* 可用額度（與未來 vw_cash_balance 同公式；先拆變數避免巢狀聚合） */
            SELECT @initial_cash = initial_cash
            FROM dbo.account
            WHERE account_id = @account_id;

            SELECT
                @settled_delta = COALESCE(SUM(CASE
                    WHEN entry_type IN (
                        N'SETTLEMENT', N'FEE_REBATE', N'CASH_DIVIDEND', N'NHI_SURCHARGE'
                    ) THEN amount END), 0),
                @net_reserve = COALESCE(SUM(CASE
                    WHEN entry_type = N'RESERVE' THEN amount END), 0)
                    - COALESCE(SUM(CASE
                    WHEN entry_type = N'RESERVE_RELEASE' THEN amount END), 0)
            FROM dbo.cash_ledger
            WHERE account_id = @account_id;

            SELECT @receivable = COALESCE(SUM(l.amount), 0)
            FROM dbo.cash_ledger AS l
            WHERE l.account_id = @account_id
              AND l.entry_type = N'SELL_RECEIVABLE'
              AND NOT EXISTS (
                    SELECT 1
                    FROM dbo.cash_ledger AS s
                    WHERE s.entry_type = N'SETTLEMENT'
                      AND s.related_trade_id = l.related_trade_id
              );

            SELECT @payable = COALESCE(SUM(l.amount), 0)
            FROM dbo.cash_ledger AS l
            WHERE l.account_id = @account_id
              AND l.entry_type = N'BUY_PAYABLE'
              AND NOT EXISTS (
                    SELECT 1
                    FROM dbo.cash_ledger AS s
                    WHERE s.entry_type = N'SETTLEMENT'
                      AND s.related_trade_id = l.related_trade_id
              );

            SET @available =
                @initial_cash + @settled_delta + @receivable - @payable - @net_reserve;

            IF @reserve_amount > @available
            BEGIN
                SET @reject_reason =
                    N'可用額度不足：需要 '
                    + CAST(@reserve_amount AS NVARCHAR(40))
                    + N'，可用 '
                    + CAST(@available AS NVARCHAR(40));
                SELECT CAST(0 AS BIT) AS ok, CAST(NULL AS INT) AS order_id,
                       @reject_reason AS reject_reason;
                RETURN;
            END;
        END
        ELSE
        BEGIN
            /* 可賣 = 開盤前持股 − 未成交賣單 */
            SELECT @held_shares = COALESCE(shares, 0)
            FROM dbo.positions
            WHERE account_id = @account_id AND stock_id = @stock_id;

            SET @held_shares = COALESCE(@held_shares, 0);

            SELECT @bought_today = COALESCE(SUM(shares), 0)
            FROM dbo.trades
            WHERE account_id = @account_id
              AND stock_id = @stock_id
              AND side = N'BUY'
              AND trade_date = @placed_on;

            SELECT @sold_today = COALESCE(SUM(shares), 0)
            FROM dbo.trades
            WHERE account_id = @account_id
              AND stock_id = @stock_id
              AND side = N'SELL'
              AND trade_date = @placed_on;

            SELECT @pending_sell = COALESCE(SUM(lots), 0) * 1000
            FROM dbo.orders
            WHERE account_id = @account_id
              AND stock_id = @stock_id
              AND side = N'SELL'
              AND status = N'PENDING';

            SET @sellable =
                @held_shares - @bought_today + @sold_today - @pending_sell;

            IF @shares > @sellable
            BEGIN
                SET @reject_reason =
                    N'可賣股數不足（含不允許當沖）：可賣 '
                    + CAST(@sellable AS NVARCHAR(20))
                    + N'，委託 '
                    + CAST(@shares AS NVARCHAR(20));
                SELECT CAST(0 AS BIT) AS ok, CAST(NULL AS INT) AS order_id,
                       @reject_reason AS reject_reason;
                RETURN;
            END;

            SET @reserve_amount = NULL;
        END;

        IF @@TRANCOUNT = 0
        BEGIN
            BEGIN TRANSACTION;
            SET @tran_started = 1;
        END;

        INSERT INTO dbo.orders (
            account_id, stock_id, side, lots, status,
            placed_on, valid_for_date, reserve_amount, reject_reason
        ) VALUES (
            @account_id, @stock_id, @side, @lots, N'PENDING',
            @placed_on, @valid_for_date, @reserve_amount, NULL
        );

        SET @order_id = SCOPE_IDENTITY();

        IF @side = N'BUY'
        BEGIN
            INSERT INTO dbo.cash_ledger (
                account_id, entry_type, amount, entry_date,
                related_order_id, memo
            ) VALUES (
                @account_id, N'RESERVE', @reserve_amount, @placed_on,
                @order_id, N'買單圈存'
            );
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
