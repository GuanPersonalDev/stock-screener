USE StockLab;
GO

/* =============================================================================
   usp_fill_pending_orders（Issue #16 / Day 15）

   以 @trade_date 開盤價，依委託時間逐筆成交（WHILE；每筆一個交易）。
   - 無開盤價 → EXPIRED，釋放圈存
   - 買單成交價金+手續費 > 可用額度+該筆圈存 → REJECTED，釋放圈存
   - 成功 → FILLED：寫 trades、釋放圈存、記應付／應收（T+2）、更新 positions
   ============================================================================= */

CREATE OR ALTER PROCEDURE dbo.usp_fill_pending_orders
    @trade_date DATE
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    DECLARE @order_id        INT;
    DECLARE @account_id      INT;
    DECLARE @stock_id        VARCHAR(10);
    DECLARE @side            VARCHAR(4);
    DECLARE @lots            INT;
    DECLARE @reserve_amount  DECIMAL(18, 2);
    DECLARE @placed_at       DATETIME2(0);
    DECLARE @fee_rate        DECIMAL(8, 6);
    DECLARE @min_fee         DECIMAL(10, 2);
    DECLARE @security_type   VARCHAR(10);
    DECLARE @tax_rate        DECIMAL(8, 6);
    DECLARE @open_price      DECIMAL(10, 2);
    DECLARE @shares          INT;
    DECLARE @proceeds        DECIMAL(18, 2);
    DECLARE @commission      DECIMAL(18, 2);
    DECLARE @tax             DECIMAL(18, 2);
    DECLARE @settle_date     DATE;
    DECLARE @needed          DECIMAL(18, 2);
    DECLARE @available       DECIMAL(18, 2);
    DECLARE @initial_cash    DECIMAL(18, 2);
    DECLARE @settled_delta   DECIMAL(18, 2);
    DECLARE @receivable      DECIMAL(18, 2);
    DECLARE @payable         DECIMAL(18, 2);
    DECLARE @net_reserve     DECIMAL(18, 2);
    DECLARE @trade_id        INT;
    DECLARE @pos_shares      INT;
    DECLARE @pos_total_cost  DECIMAL(18, 2);
    DECLARE @pos_avg_cost    DECIMAL(18, 6);
    DECLARE @new_shares      INT;
    DECLARE @new_total_cost  DECIMAL(18, 2);
    DECLARE @reject_reason   NVARCHAR(200);
    DECLARE @tran_started    BIT;
    DECLARE @err_msg         NVARCHAR(4000);
    DECLARE @rel_acct        INT;
    DECLARE @rel_amt         DECIMAL(18, 2);

    IF @trade_date IS NULL
        RETURN;

    /* 逐筆：每次取最早一筆尚未處理的 PENDING */
    WHILE 1 = 1
    BEGIN
        SET @order_id = NULL;
        SET @account_id = NULL;
        SET @stock_id = NULL;
        SET @side = NULL;
        SET @lots = NULL;
        SET @reserve_amount = NULL;
        SET @open_price = NULL;
        SET @reject_reason = NULL;
        SET @settle_date = NULL;
        SET @trade_id = NULL;
        SET @tran_started = 0;

        SELECT TOP (1)
            @order_id = o.order_id,
            @account_id = o.account_id,
            @stock_id = o.stock_id,
            @side = o.side,
            @lots = o.lots,
            @reserve_amount = o.reserve_amount,
            @placed_at = o.placed_at
        FROM dbo.orders AS o
        WHERE o.status = N'PENDING'
          AND o.valid_for_date = @trade_date
        ORDER BY o.placed_at, o.order_id;

        IF @order_id IS NULL
            BREAK;

        BEGIN TRY
            SELECT @fee_rate = a.fee_rate,
                   @min_fee = a.min_fee
            FROM dbo.account AS a
            WHERE a.account_id = @account_id;

            SELECT @security_type = s.security_type
            FROM dbo.stocks AS s
            WHERE s.stock_id = @stock_id;

            SELECT @tax_rate = t.tax_rate
            FROM dbo.tax_rates AS t
            WHERE t.security_type = @security_type;

            SET @tax_rate = COALESCE(@tax_rate, 0);

            SELECT @open_price = p.open_price
            FROM dbo.daily_prices AS p
            WHERE p.stock_id = @stock_id
              AND p.trade_date = @trade_date;

            /* --- 停牌：無開盤價 → EXPIRED --- */
            IF @open_price IS NULL
            BEGIN
                BEGIN TRANSACTION;
                SET @tran_started = 1;

                UPDATE dbo.orders
                SET status = N'EXPIRED',
                    reject_reason = N'停牌或無開盤價，委託過期'
                WHERE order_id = @order_id
                  AND status = N'PENDING';

                IF @side = N'BUY'
                   AND @reserve_amount IS NOT NULL
                   AND @reserve_amount > 0
                   AND NOT EXISTS (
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
                        @account_id, N'RESERVE_RELEASE', @reserve_amount, @trade_date,
                        @order_id, N'停牌過期釋放圈存'
                    );
                END;

                COMMIT TRANSACTION;
                SET @tran_started = 0;
                CONTINUE;
            END;

            SET @shares = @lots * 1000;
            SET @proceeds = @open_price * @shares;
            SET @commission = CASE
                WHEN FLOOR(@proceeds * @fee_rate) < @min_fee THEN @min_fee
                ELSE FLOOR(@proceeds * @fee_rate)
            END;
            SET @tax = CASE
                WHEN @side = N'SELL' THEN FLOOR(@proceeds * @tax_rate)
                ELSE CAST(0 AS DECIMAL(18, 2))
            END;

            /* T+2 營業日 */
            ;WITH next_days AS (
                SELECT cal_date,
                       ROW_NUMBER() OVER (ORDER BY cal_date) AS rn
                FROM dbo.trading_calendar
                WHERE cal_date > @trade_date
                  AND is_trading_day = 1
            )
            SELECT @settle_date = cal_date
            FROM next_days
            WHERE rn = 2;

            IF @settle_date IS NULL
            BEGIN
                BEGIN TRANSACTION;
                SET @tran_started = 1;

                UPDATE dbo.orders
                SET status = N'REJECTED',
                    reject_reason = N'找不到 T+2 交割日（請先更新 trading_calendar）'
                WHERE order_id = @order_id
                  AND status = N'PENDING';

                IF @side = N'BUY'
                   AND @reserve_amount IS NOT NULL
                   AND @reserve_amount > 0
                   AND NOT EXISTS (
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
                        @account_id, N'RESERVE_RELEASE', @reserve_amount, @trade_date,
                        @order_id, N'成交失敗釋放圈存'
                    );
                END;

                COMMIT TRANSACTION;
                SET @tran_started = 0;
                CONTINUE;
            END;

            /* --- 買單：重新檢查可用額度 + 該筆圈存 --- */
            IF @side = N'BUY'
            BEGIN
                SET @needed = @proceeds + @commission;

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

                /* 成交時可動用：可用額度 + 本筆圈存（即將釋放） */
                IF @needed > (@available + COALESCE(@reserve_amount, 0))
                BEGIN
                    SET @reject_reason =
                        N'成交價金超過可用額度加圈存：需要 '
                        + CAST(@needed AS NVARCHAR(40))
                        + N'，可用+圈存 '
                        + CAST((@available + COALESCE(@reserve_amount, 0)) AS NVARCHAR(40));

                    BEGIN TRANSACTION;
                    SET @tran_started = 1;

                    UPDATE dbo.orders
                    SET status = N'REJECTED',
                        reject_reason = @reject_reason
                    WHERE order_id = @order_id
                      AND status = N'PENDING';

                    IF @reserve_amount IS NOT NULL
                       AND @reserve_amount > 0
                       AND NOT EXISTS (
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
                            @account_id, N'RESERVE_RELEASE', @reserve_amount, @trade_date,
                            @order_id, N'價金超額拒絕釋放圈存'
                        );
                    END;

                    COMMIT TRANSACTION;
                    SET @tran_started = 0;
                    CONTINUE;
                END;
            END;

            /* --- 成交 --- */
            BEGIN TRANSACTION;
            SET @tran_started = 1;

            UPDATE dbo.orders
            SET status = N'FILLED',
                reject_reason = NULL
            WHERE order_id = @order_id
              AND status = N'PENDING';

            IF @@ROWCOUNT = 0
            BEGIN
                ROLLBACK TRANSACTION;
                SET @tran_started = 0;
                CONTINUE;
            END;

            INSERT INTO dbo.trades (
                order_id, account_id, stock_id, side, trade_date,
                shares, price, proceeds, commission, tax
            ) VALUES (
                @order_id, @account_id, @stock_id, @side, @trade_date,
                @shares, @open_price, @proceeds, @commission, @tax
            );

            SET @trade_id = SCOPE_IDENTITY();

            IF @side = N'BUY'
               AND @reserve_amount IS NOT NULL
               AND @reserve_amount > 0
               AND NOT EXISTS (
                    SELECT 1
                    FROM dbo.cash_ledger
                    WHERE related_order_id = @order_id
                      AND entry_type = N'RESERVE_RELEASE'
               )
            BEGIN
                INSERT INTO dbo.cash_ledger (
                    account_id, entry_type, amount, entry_date,
                    related_order_id, related_trade_id, memo
                ) VALUES (
                    @account_id, N'RESERVE_RELEASE', @reserve_amount, @trade_date,
                    @order_id, @trade_id, N'成交釋放圈存'
                );
            END;

            IF @side = N'BUY'
            BEGIN
                INSERT INTO dbo.cash_ledger (
                    account_id, entry_type, amount, entry_date, settle_date,
                    related_order_id, related_trade_id, memo
                ) VALUES (
                    @account_id, N'BUY_PAYABLE', @proceeds + @commission, @trade_date,
                    @settle_date, @order_id, @trade_id, N'買進應付'
                );

                SELECT
                    @pos_shares = shares,
                    @pos_total_cost = total_cost,
                    @pos_avg_cost = avg_cost
                FROM dbo.positions
                WHERE account_id = @account_id
                  AND stock_id = @stock_id;

                IF @pos_shares IS NULL
                BEGIN
                    SET @new_shares = @shares;
                    SET @new_total_cost = @proceeds + @commission;
                    INSERT INTO dbo.positions (
                        account_id, stock_id, shares, total_cost, avg_cost,
                        cumulative_dividend, updated_at
                    ) VALUES (
                        @account_id, @stock_id, @new_shares, @new_total_cost,
                        @new_total_cost / @new_shares, 0, SYSUTCDATETIME()
                    );
                END
                ELSE
                BEGIN
                    SET @new_shares = @pos_shares + @shares;
                    SET @new_total_cost = @pos_total_cost + @proceeds + @commission;
                    UPDATE dbo.positions
                    SET shares = @new_shares,
                        total_cost = @new_total_cost,
                        avg_cost = @new_total_cost / @new_shares,
                        updated_at = SYSUTCDATETIME()
                    WHERE account_id = @account_id
                      AND stock_id = @stock_id;
                END;
            END
            ELSE
            BEGIN
                SELECT
                    @pos_shares = shares,
                    @pos_total_cost = total_cost,
                    @pos_avg_cost = avg_cost
                FROM dbo.positions
                WHERE account_id = @account_id
                  AND stock_id = @stock_id;

                IF @pos_shares IS NULL OR @pos_shares < @shares
                BEGIN
                    ROLLBACK TRANSACTION;
                    SET @tran_started = 0;

                    BEGIN TRANSACTION;
                    SET @tran_started = 1;

                    UPDATE dbo.orders
                    SET status = N'REJECTED',
                        reject_reason = N'持倉不足，無法成交賣單'
                    WHERE order_id = @order_id
                      AND status = N'PENDING';

                    COMMIT TRANSACTION;
                    SET @tran_started = 0;
                    CONTINUE;
                END;

                /* 賣出應收 = 價金 − 手續費 − 稅 */
                INSERT INTO dbo.cash_ledger (
                    account_id, entry_type, amount, entry_date, settle_date,
                    related_order_id, related_trade_id, memo
                ) VALUES (
                    @account_id, N'SELL_RECEIVABLE',
                    @proceeds - @commission - @tax, @trade_date,
                    @settle_date, @order_id, @trade_id, N'賣出應收'
                );

                /* 賣出：平均成本不變；總成本 = 均價 × 剩餘股數 */
                SET @new_shares = @pos_shares - @shares;
                SET @new_total_cost = @pos_avg_cost * @new_shares;

                UPDATE dbo.positions
                SET shares = @new_shares,
                    total_cost = @new_total_cost,
                    avg_cost = @pos_avg_cost,
                    updated_at = SYSUTCDATETIME()
                WHERE account_id = @account_id
                  AND stock_id = @stock_id;
            END;

            COMMIT TRANSACTION;
            SET @tran_started = 0;
        END TRY
        BEGIN CATCH
            IF @tran_started = 1 AND @@TRANCOUNT > 0
                ROLLBACK TRANSACTION;

            SET @err_msg = ERROR_MESSAGE();
            IF LEN(@err_msg) > 180
                SET @err_msg = LEFT(@err_msg, 180);

            BEGIN TRY
                BEGIN TRANSACTION;

                UPDATE dbo.orders
                SET status = N'REJECTED',
                    reject_reason = N'成交失敗：' + @err_msg
                WHERE order_id = @order_id
                  AND status = N'PENDING';

                IF EXISTS (
                    SELECT 1 FROM dbo.orders
                    WHERE order_id = @order_id AND side = N'BUY'
                )
                AND EXISTS (
                    SELECT 1 FROM dbo.orders
                    WHERE order_id = @order_id AND reserve_amount > 0
                )
                AND NOT EXISTS (
                    SELECT 1
                    FROM dbo.cash_ledger
                    WHERE related_order_id = @order_id
                      AND entry_type = N'RESERVE_RELEASE'
                )
                BEGIN
                    SELECT @rel_acct = account_id, @rel_amt = reserve_amount
                    FROM dbo.orders
                    WHERE order_id = @order_id;

                    INSERT INTO dbo.cash_ledger (
                        account_id, entry_type, amount, entry_date,
                        related_order_id, memo
                    ) VALUES (
                        @rel_acct, N'RESERVE_RELEASE', @rel_amt, @trade_date,
                        @order_id, N'成交例外釋放圈存'
                    );
                END;

                COMMIT TRANSACTION;
            END TRY
            BEGIN CATCH
                IF @@TRANCOUNT > 0
                    ROLLBACK TRANSACTION;
                /* 避免無限迴圈：強制標成 REJECTED（無交易） */
                UPDATE dbo.orders
                SET status = N'REJECTED',
                    reject_reason = N'成交失敗且無法寫入狀態'
                WHERE order_id = @order_id
                  AND status = N'PENDING';
            END CATCH
        END CATCH
    END
END
GO
