USE StockLab;
GO

/* =============================================================================
   usp_reconcile_positions（Issue #20 / Day 19）

   以 trades 依 trade_id 重算移動平均成本，FULL OUTER JOIN 比對 positions，
   回傳差異列（不自動修正）。股票股利不在 trades 內，見 notes/day19.md。
   ============================================================================= */

CREATE OR ALTER PROCEDURE dbo.usp_reconcile_positions
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;

    IF OBJECT_ID(N'tempdb..#rebuild') IS NOT NULL
        DROP TABLE #rebuild;

    CREATE TABLE #rebuild (
        account_id INT NOT NULL,
        stock_id VARCHAR(10) NOT NULL,
        shares INT NOT NULL,
        total_cost DECIMAL(18, 2) NOT NULL,
        avg_cost DECIMAL(18, 6) NOT NULL,
        CONSTRAINT PK_rebuild PRIMARY KEY (account_id, stock_id)
    );

    DECLARE @trade_id INT;
    DECLARE @account_id INT;
    DECLARE @stock_id VARCHAR(10);
    DECLARE @side NVARCHAR(4);
    DECLARE @shares INT;
    DECLARE @proceeds DECIMAL(18, 2);
    DECLARE @commission DECIMAL(18, 2);
    DECLARE @pos_shares INT;
    DECLARE @pos_total_cost DECIMAL(18, 2);
    DECLARE @pos_avg_cost DECIMAL(18, 6);
    DECLARE @new_shares INT;
    DECLARE @new_total_cost DECIMAL(18, 2);

    DECLARE trade_cur CURSOR LOCAL FAST_FORWARD FOR
        SELECT trade_id, account_id, stock_id, side, shares, proceeds, commission
        FROM dbo.trades
        ORDER BY trade_id;

    OPEN trade_cur;
    FETCH NEXT FROM trade_cur INTO
        @trade_id, @account_id, @stock_id, @side, @shares, @proceeds, @commission;

    WHILE @@FETCH_STATUS = 0
    BEGIN
        SELECT
            @pos_shares = shares,
            @pos_total_cost = total_cost,
            @pos_avg_cost = avg_cost
        FROM #rebuild
        WHERE account_id = @account_id
          AND stock_id = @stock_id;

        IF @@ROWCOUNT = 0
        BEGIN
            SET @pos_shares = NULL;
            SET @pos_total_cost = NULL;
            SET @pos_avg_cost = NULL;
        END;

        IF @side = N'BUY'
        BEGIN
            IF @pos_shares IS NULL
            BEGIN
                SET @new_shares = @shares;
                SET @new_total_cost = @proceeds + @commission;
                INSERT INTO #rebuild (account_id, stock_id, shares, total_cost, avg_cost)
                VALUES (
                    @account_id,
                    @stock_id,
                    @new_shares,
                    @new_total_cost,
                    @new_total_cost / @new_shares
                );
            END
            ELSE
            BEGIN
                SET @new_shares = @pos_shares + @shares;
                SET @new_total_cost = @pos_total_cost + @proceeds + @commission;
                UPDATE #rebuild
                SET shares = @new_shares,
                    total_cost = @new_total_cost,
                    avg_cost = @new_total_cost / @new_shares
                WHERE account_id = @account_id
                  AND stock_id = @stock_id;
            END;
        END
        ELSE IF @side = N'SELL'
        BEGIN
            IF @pos_shares IS NULL
            BEGIN
                /* 無對應買進：記成負股數以便 FULL OUTER JOIN 露出異常 */
                INSERT INTO #rebuild (account_id, stock_id, shares, total_cost, avg_cost)
                VALUES (@account_id, @stock_id, -@shares, 0, 0);
            END
            ELSE
            BEGIN
                SET @new_shares = @pos_shares - @shares;
                SET @new_total_cost = @pos_avg_cost * @new_shares;
                UPDATE #rebuild
                SET shares = @new_shares,
                    total_cost = @new_total_cost,
                    avg_cost = @pos_avg_cost
                WHERE account_id = @account_id
                  AND stock_id = @stock_id;
            END;
        END;

        FETCH NEXT FROM trade_cur INTO
            @trade_id, @account_id, @stock_id, @side, @shares, @proceeds, @commission;
    END;

    CLOSE trade_cur;
    DEALLOCATE trade_cur;

    SELECT
        COALESCE(p.account_id, r.account_id) AS account_id,
        COALESCE(p.stock_id, r.stock_id) AS stock_id,
        p.shares AS pos_shares,
        r.shares AS rebuild_shares,
        p.total_cost AS pos_total_cost,
        r.total_cost AS rebuild_total_cost,
        p.avg_cost AS pos_avg_cost,
        r.avg_cost AS rebuild_avg_cost,
        CASE
            WHEN p.account_id IS NULL THEN N'only_in_rebuild'
            WHEN r.account_id IS NULL THEN N'only_in_positions'
            ELSE N'value_mismatch'
        END AS diff_reason
    FROM dbo.positions AS p
    FULL OUTER JOIN #rebuild AS r
        ON r.account_id = p.account_id
       AND r.stock_id = p.stock_id
    WHERE p.account_id IS NULL
       OR r.account_id IS NULL
       OR p.shares <> r.shares
       OR p.total_cost <> r.total_cost
       OR p.avg_cost <> r.avg_cost;

    DROP TABLE #rebuild;
END;
GO
