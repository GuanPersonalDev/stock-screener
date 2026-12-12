USE StockLab;
GO

/* =============================================================================
   資料品質檢查（Issue #7 / Day 7）

   對帳目標：找出「A 有、B 沒有」的列。銀行對帳最常見需求之一。
   三種寫法結果應一致；優先用 NOT EXISTS（語意清楚、通常較不易膨脹）。

   NOT IN 陷阱（必記）：
   若子查詢結果含 NULL，整段 NOT IN 會變成 UNKNOWN，列全部被濾掉，
   看起來像「沒有差異」但其實是邏輯錯了。對帳請用 NOT EXISTS / LEFT JOIN IS NULL / EXCEPT。
   ============================================================================= */


/* -----------------------------------------------------------------------------
   1) 有行情、沒有估值 — 三種對帳寫法（結果應一致）
   ----------------------------------------------------------------------------- */

-- 1a. LEFT JOIN … IS NULL
SELECT p.stock_id, p.trade_date
FROM dbo.daily_prices AS p
LEFT JOIN dbo.daily_valuations AS v
    ON v.stock_id = p.stock_id
   AND v.trade_date = p.trade_date
WHERE v.stock_id IS NULL
ORDER BY p.trade_date, p.stock_id;

-- 1b. NOT EXISTS
SELECT p.stock_id, p.trade_date
FROM dbo.daily_prices AS p
WHERE NOT EXISTS (
    SELECT 1
    FROM dbo.daily_valuations AS v
    WHERE v.stock_id = p.stock_id
      AND v.trade_date = p.trade_date
)
ORDER BY p.trade_date, p.stock_id;

-- 1c. EXCEPT（兩邊 SELECT 欄位型別與順序要對齊）
SELECT stock_id, trade_date
FROM dbo.daily_prices
EXCEPT
SELECT stock_id, trade_date
FROM dbo.daily_valuations
ORDER BY trade_date, stock_id;

-- 三種寫法筆數應相同（快速對帳）
SELECT
    (SELECT COUNT(*)
     FROM dbo.daily_prices AS p
     LEFT JOIN dbo.daily_valuations AS v
         ON v.stock_id = p.stock_id AND v.trade_date = p.trade_date
     WHERE v.stock_id IS NULL) AS left_join_null_count,
    (SELECT COUNT(*)
     FROM dbo.daily_prices AS p
     WHERE NOT EXISTS (
         SELECT 1
         FROM dbo.daily_valuations AS v
         WHERE v.stock_id = p.stock_id AND v.trade_date = p.trade_date
     )) AS not_exists_count,
    (SELECT COUNT(*)
     FROM (
         SELECT stock_id, trade_date FROM dbo.daily_prices
         EXCEPT
         SELECT stock_id, trade_date FROM dbo.daily_valuations
     ) AS x) AS except_count;


/* -----------------------------------------------------------------------------
   2) 某交易日缺漏的股票
   定義：stocks 裡仍為 LISTED，但該日 daily_prices 沒有列。
   把 @trade_date 改成要檢查的交易日。
   ----------------------------------------------------------------------------- */

DECLARE @trade_date DATE = '2026-12-11';

SELECT s.stock_id, s.stock_name, s.security_type, s.market
FROM dbo.stocks AS s
WHERE s.listing_status = 'LISTED'
  AND NOT EXISTS (
      SELECT 1
      FROM dbo.daily_prices AS p
      WHERE p.stock_id = s.stock_id
        AND p.trade_date = @trade_date
  )
ORDER BY s.stock_id;


/* -----------------------------------------------------------------------------
   3) 異常價格：單日漲跌超過 10%
   新上市（或樣本內前 5 個交易日）無漲跌幅限制，排除之。
   本專案 stocks 尚無上市日欄位，改以該股在 daily_prices 的前 5 個交易日近似。
   ----------------------------------------------------------------------------- */

WITH ordered_prices AS (
    SELECT
        stock_id,
        trade_date,
        close_price,
        LAG(close_price) OVER (
            PARTITION BY stock_id ORDER BY trade_date
        ) AS prev_close,
        ROW_NUMBER() OVER (
            PARTITION BY stock_id ORDER BY trade_date
        ) AS trade_day_seq
    FROM dbo.daily_prices
    WHERE close_price IS NOT NULL
)
SELECT
    stock_id,
    trade_date,
    prev_close,
    close_price,
    CAST(
        ROUND(100.0 * (close_price - prev_close) / prev_close, 2)
        AS DECIMAL(10, 2)
    ) AS pct_change
FROM ordered_prices
WHERE prev_close IS NOT NULL
  AND prev_close > 0
  AND trade_day_seq > 5          -- 排除樣本內前 5 個交易日
  AND ABS(close_price - prev_close) / prev_close > 0.10
ORDER BY ABS(100.0 * (close_price - prev_close) / prev_close) DESC, trade_date, stock_id;
GO
