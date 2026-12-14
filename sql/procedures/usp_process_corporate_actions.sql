USE StockLab;
GO

/* =============================================================================
   usp_process_corporate_actions（Issue #18 / Day 17）

   權利以呼叫當下 positions 持股判定（每日批次在成交前執行，等同前一交易日收盤）。
   - 股票股利：ex_date 增加股數，總成本不變，平均成本下降
   - 現金股利：於 COALESCE(pay_date, ex_date) 入帳；單次 ≥ 20000 扣 NHI 2.11%
   冪等：cash_ledger.memo = CA:{action_id}:CASH / :NHI / :STOCK
   ============================================================================= */

CREATE OR ALTER PROCEDURE dbo.usp_process_corporate_actions
    @date DATE
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    BEGIN TRY
        BEGIN TRANSACTION;

        /* 先現金、後配股：兩者都以「除權息前持股」計算，避免配股後股數灌進現金股利。 */
        DECLARE
            @action_id INT,
            @stock_id VARCHAR(10),
            @cash_dividend DECIMAL(12, 6),
            @stock_ratio DECIMAL(12, 8),
            @pay_date DATE,
            @account_id INT,
            @shares INT,
            @total_cost DECIMAL(18, 2),
            @added INT,
            @new_shares INT,
            @cash_amount DECIMAL(18, 2),
            @nhi_amount DECIMAL(18, 2),
            @memo_stock NVARCHAR(200),
            @memo_cash NVARCHAR(200),
            @memo_nhi NVARCHAR(200),
            @ex_date DATE;

        /* ----- 現金股利（COALESCE(pay_date, ex_date) = @date）----- */
        DECLARE cash_cur CURSOR LOCAL FAST_FORWARD FOR
            SELECT
                ca.action_id,
                ca.stock_id,
                ca.cash_dividend,
                ca.ex_date,
                ca.pay_date
            FROM dbo.corporate_actions AS ca
            WHERE ca.cash_dividend IS NOT NULL
              AND ca.cash_dividend > 0
              AND COALESCE(ca.pay_date, ca.ex_date) = @date;

        OPEN cash_cur;
        FETCH NEXT FROM cash_cur INTO
            @action_id, @stock_id, @cash_dividend, @ex_date, @pay_date;

        WHILE @@FETCH_STATUS = 0
        BEGIN
            SET @memo_cash = N'CA:' + CAST(@action_id AS NVARCHAR(20)) + N':CASH';
            SET @memo_nhi = N'CA:' + CAST(@action_id AS NVARCHAR(20)) + N':NHI';

            DECLARE cash_pos_cur CURSOR LOCAL FAST_FORWARD FOR
                SELECT p.account_id, p.shares
                FROM dbo.positions AS p
                WHERE p.stock_id = @stock_id
                  AND p.shares > 0
                  AND NOT EXISTS (
                        SELECT 1
                        FROM dbo.cash_ledger AS l
                        WHERE l.account_id = p.account_id
                          AND l.memo = @memo_cash
                  );

            OPEN cash_pos_cur;
            FETCH NEXT FROM cash_pos_cur INTO @account_id, @shares;

            WHILE @@FETCH_STATUS = 0
            BEGIN
                SET @cash_amount = ROUND(@shares * @cash_dividend, 2);

                IF @cash_amount > 0
                BEGIN
                    INSERT INTO dbo.cash_ledger (
                        account_id, entry_type, amount, entry_date, settle_date, memo
                    ) VALUES (
                        @account_id, N'CASH_DIVIDEND', @cash_amount, @date, @date, @memo_cash
                    );

                    UPDATE dbo.positions
                    SET cumulative_dividend = cumulative_dividend + @cash_amount,
                        updated_at = SYSUTCDATETIME()
                    WHERE account_id = @account_id
                      AND stock_id = @stock_id;

                    IF @cash_amount >= 20000
                    BEGIN
                        SET @nhi_amount = ROUND(@cash_amount * 0.0211, 2);
                        IF @nhi_amount > 0
                           AND NOT EXISTS (
                                SELECT 1
                                FROM dbo.cash_ledger AS l
                                WHERE l.account_id = @account_id
                                  AND l.memo = @memo_nhi
                           )
                        BEGIN
                            INSERT INTO dbo.cash_ledger (
                                account_id, entry_type, amount, entry_date, settle_date, memo
                            ) VALUES (
                                @account_id, N'NHI_SURCHARGE', -@nhi_amount, @date, @date, @memo_nhi
                            );
                        END;
                    END;
                END;

                FETCH NEXT FROM cash_pos_cur INTO @account_id, @shares;
            END;

            CLOSE cash_pos_cur;
            DEALLOCATE cash_pos_cur;

            FETCH NEXT FROM cash_cur INTO
                @action_id, @stock_id, @cash_dividend, @ex_date, @pay_date;
        END;

        CLOSE cash_cur;
        DEALLOCATE cash_cur;

        /* ----- 股票股利（ex_date = @date）----- */
        DECLARE stock_cur CURSOR LOCAL FAST_FORWARD FOR
            SELECT ca.action_id, ca.stock_id, ca.stock_dividend_ratio
            FROM dbo.corporate_actions AS ca
            WHERE ca.ex_date = @date
              AND ca.stock_dividend_ratio IS NOT NULL
              AND ca.stock_dividend_ratio > 0;

        OPEN stock_cur;
        FETCH NEXT FROM stock_cur INTO @action_id, @stock_id, @stock_ratio;

        WHILE @@FETCH_STATUS = 0
        BEGIN
            SET @memo_stock = N'CA:' + CAST(@action_id AS NVARCHAR(20)) + N':STOCK';

            DECLARE pos_cur CURSOR LOCAL FAST_FORWARD FOR
                SELECT p.account_id, p.shares, p.total_cost
                FROM dbo.positions AS p
                WHERE p.stock_id = @stock_id
                  AND p.shares > 0
                  AND NOT EXISTS (
                        SELECT 1
                        FROM dbo.cash_ledger AS l
                        WHERE l.account_id = p.account_id
                          AND l.memo = @memo_stock
                  );

            OPEN pos_cur;
            FETCH NEXT FROM pos_cur INTO @account_id, @shares, @total_cost;

            WHILE @@FETCH_STATUS = 0
            BEGIN
                SET @added = CAST(FLOOR(@shares * @stock_ratio) AS INT);
                IF @added > 0
                BEGIN
                    SET @new_shares = @shares + @added;
                    UPDATE dbo.positions
                    SET shares = @new_shares,
                        avg_cost = @total_cost / @new_shares,
                        updated_at = SYSUTCDATETIME()
                    WHERE account_id = @account_id
                      AND stock_id = @stock_id;

                    /* 淨圈存為 0 的標記，供冪等（不影響 settled_balance） */
                    INSERT INTO dbo.cash_ledger (
                        account_id, entry_type, amount, entry_date, memo
                    ) VALUES (
                        @account_id, N'RESERVE', 0.01, @date, @memo_stock
                    );
                    INSERT INTO dbo.cash_ledger (
                        account_id, entry_type, amount, entry_date, memo
                    ) VALUES (
                        @account_id, N'RESERVE_RELEASE', 0.01, @date, @memo_stock
                    );
                END;

                FETCH NEXT FROM pos_cur INTO @account_id, @shares, @total_cost;
            END;

            CLOSE pos_cur;
            DEALLOCATE pos_cur;

            FETCH NEXT FROM stock_cur INTO @action_id, @stock_id, @stock_ratio;
        END;

        CLOSE stock_cur;
        DEALLOCATE stock_cur;

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0
            ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO
