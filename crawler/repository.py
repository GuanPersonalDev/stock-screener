from contextlib import contextmanager
import os
from datetime import date
from typing import Self

import pymssql
from dotenv import load_dotenv

from crawler.database_define import (
    Col,
    CorporateActions,
    CrawlStatusTable,
    DailyPrices,
    DailyValuations,
    EtlLog,
    Stocks,
    TradingCalendar,
)

CREATE_STAGING_SQL = """
DROP TABLE IF EXISTS #staging;
SELECT TOP 0 {columns} INTO #staging FROM {table};
"""

MERGE_STOCK_SQL = """
MERGE dbo.stocks AS t
USING #staging AS s
    ON t.stock_id = s.stock_id
WHEN MATCHED AND EXISTS(
        SELECT s.stock_name, s.security_type
        EXCEPT
        SELECT t.stock_name, t.security_type)
    THEN UPDATE SET stock_name = s.stock_name,
        security_type = s.security_type
WHEN NOT MATCHED BY TARGET 
    THEN INSERT (stock_id, stock_name, market, security_type)
    VALUES (s.stock_id, s.stock_name, s.market, s.security_type);
"""

MERGE_DAILY_PRICE_SQL = """
MERGE dbo.daily_prices AS t
USING #staging AS s
    ON t.stock_id = s.stock_id AND t.trade_date = s.trade_date
WHEN MATCHED AND EXISTS (
    SELECT s.open_price, s.high_price, s.low_price, s.close_price, s.trade_volume, s.trade_value
    EXCEPT 
    SELECT t.open_price, t.high_price, t.low_price, t.close_price, t.trade_volume, t.trade_value)
THEN UPDATE SET open_price = s.open_price, high_price = s.high_price, low_price = s.low_price, close_price = s.close_price, trade_volume = s.trade_volume, trade_value = s.trade_value
WHEN NOT MATCHED BY TARGET
    THEN INSERT (stock_id, trade_date, open_price, high_price, low_price, close_price, trade_volume, trade_value)
    VALUES (s.stock_id, s.trade_date, s.open_price, s.high_price, s.low_price, s.close_price, s.trade_volume, s.trade_value);
"""

MERGE_VALUATIONS_SQL = """
MERGE dbo.daily_valuations AS t
USING #staging AS s
   ON t.stock_id = s.stock_id AND t.trade_date = s.trade_date
WHEN MATCHED AND EXISTS (
        SELECT s.price_to_earnings_ratio, s.dividend_yield, s.price_to_book_ratio
        EXCEPT
        SELECT t.price_to_earnings_ratio, t.dividend_yield, t.price_to_book_ratio)
    THEN UPDATE SET price_to_earnings_ratio = s.price_to_earnings_ratio,
                    dividend_yield = s.dividend_yield,
                    price_to_book_ratio = s.price_to_book_ratio
WHEN NOT MATCHED BY TARGET
    THEN INSERT (stock_id, trade_date, price_to_earnings_ratio, dividend_yield, price_to_book_ratio)
         VALUES (s.stock_id, s.trade_date, s.price_to_earnings_ratio, s.dividend_yield, s.price_to_book_ratio);
"""

MERGE_CRAW_STATUS_SQL = """
MERGE dbo.crawl_status AS t
USING (VALUES (%s, %s, %s)) AS s(dataset, trade_date, status)
    ON t.dataset = s.dataset AND t.trade_date = s.trade_date
WHEN MATCHED AND t.status <> s.status
    THEN UPDATE SET status = s.status
WHEN NOT MATCHED BY TARGET
    THEN INSERT (dataset, trade_date, status) VALUES (s.dataset, s.trade_date, s.status);
"""

MERGE_CALENDAR_SQL = """
MERGE dbo.trading_calendar AS t
USING #staging AS s
    ON t.cal_date = s.cal_date
WHEN MATCHED AND t.is_trading_day <> s.is_trading_day
    THEN UPDATE SET is_trading_day = s.is_trading_day
WHEN NOT MATCHED BY TARGET
    THEN INSERT (cal_date, is_trading_day)
         VALUES (s.cal_date, s.is_trading_day);
"""

MERGE_CORPORATE_ACTIONS_SQL = """
MERGE dbo.corporate_actions AS t
USING #staging AS s
    ON t.stock_id = s.stock_id AND t.ex_date = s.ex_date
WHEN MATCHED AND EXISTS (
        SELECT s.cash_dividend, s.stock_dividend_ratio, s.pay_date
        EXCEPT
        SELECT t.cash_dividend, t.stock_dividend_ratio, t.pay_date)
    THEN UPDATE SET cash_dividend = s.cash_dividend,
                    stock_dividend_ratio = s.stock_dividend_ratio,
                    pay_date = s.pay_date
WHEN NOT MATCHED BY TARGET
    THEN INSERT (stock_id, ex_date, cash_dividend, stock_dividend_ratio, pay_date)
         VALUES (s.stock_id, s.ex_date, s.cash_dividend, s.stock_dividend_ratio, s.pay_date);
"""

class StockRepository:
    """
    爬蟲寫入資料庫的入口, 負責將清理好的資料寫進 SQL Server, 也記錄批次狀態
    """
    def __init__(self, conn: pymssql.Connection):
        self._conn = conn

    @classmethod
    def from_env(cls) -> Self:
        load_dotenv()
        conn = pymssql.connect(
            server=os.environ["MSSQL_HOST"],
            port=os.environ["MSSQL_PORT"],
            user="sa",
            password=os.environ["MSSQL_SA_PASSWORD"],
            database=os.environ["MSSQL_DATABASE"],
            autocommit=False,
        )
        return cls(conn)

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def transaction(self):
        try:
            yield
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    def _merge_via_staging(self, table: str, columns: list[str], rows: list[dict], merge_sql: str) -> int:
        if not rows:
            return 0
        cols = ", ".join(columns)
        placeholder = ", ".join(["%s"] * len(columns))
        with self._conn.cursor() as cur:
            cur.execute(CREATE_STAGING_SQL.format(table=table, columns=cols))
            cur.executemany(f"INSERT INTO #staging ({cols}) VALUES ({placeholder})", [tuple(r[c] for c in columns) for r in rows])
            cur.execute(merge_sql)
            return cur.rowcount

    def upsert_stocks(self, rows: list[dict]) -> int:
        return self._merge_via_staging(
            Stocks.TABLE, Stocks.UPSERT_COLUMNS, rows, MERGE_STOCK_SQL
        )

    def upsert_daily_prices(self, rows: list[dict]) -> int:
        return self._merge_via_staging(
            DailyPrices.TABLE, DailyPrices.UPSERT_COLUMNS, rows, MERGE_DAILY_PRICE_SQL
        )

    def upsert_valuations(self, rows: list[dict]) -> int:
        return self._merge_via_staging(
            DailyValuations.TABLE, DailyValuations.UPSERT_COLUMNS, rows, MERGE_VALUATIONS_SQL
        )

    def upsert_calendar(self, rows: list[dict]) -> int:
        return self._merge_via_staging(
            TradingCalendar.TABLE, TradingCalendar.UPSERT_COLUMNS, rows, MERGE_CALENDAR_SQL
        )

    def upsert_corporate_actions(self, rows: list[dict]) -> int:
        return self._merge_via_staging(
            CorporateActions.TABLE,
            CorporateActions.UPSERT_COLUMNS,
            rows,
            MERGE_CORPORATE_ACTIONS_SQL,
        )

    def mark_crawl_status(self, dataset: str, trade_date: date, status: str) -> None:
        with self._conn.cursor() as cur:
            cur.execute(MERGE_CRAW_STATUS_SQL, (dataset, trade_date, status))

    def get_crawl_status(self, dataset: str, start: date, end: date) -> dict[date, str]:
        with self._conn.cursor() as cur:
            cur.execute(
                f"SELECT {Col.TRADE_DATE}, {Col.STATUS} FROM {CrawlStatusTable.TABLE} "
                f"WHERE {Col.DATASET} = %s AND {Col.TRADE_DATE} BETWEEN %s AND %s",
                (dataset, start, end),
            )
            return {d: s for d, s in cur.fetchall()}

    def write_etl_log(self, trade_date: date, status: str, rows: int, error: str | None = None) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO {EtlLog.TABLE} "
                f"({Col.TRADE_DATE}, {Col.STATUS}, {Col.LOAD_COUNT}, {Col.ERROR_MESSAGE}) "
                f"VALUES (%s, %s, %s, %s)",
                (trade_date, status, rows, error),
            )

    def is_first_trading_day_of_month(self, trade_date: date) -> bool:
        """當月是否尚無更早的交易日（亦即今日為月初第一個交易日）。"""
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT CASE
                    WHEN EXISTS (
                        SELECT 1
                        FROM dbo.trading_calendar
                        WHERE cal_date < %s
                          AND cal_date >= DATEFROMPARTS(YEAR(%s), MONTH(%s), 1)
                          AND is_trading_day = 1
                    ) THEN 0
                    ELSE 1
                END
                """,
                (trade_date, trade_date, trade_date),
            )
            return bool(cur.fetchone()[0])

    def run_daily_procedures(self, trade_date: date) -> None:
        """依技術文件 §4.1：settle → 除權息 → 成交 → 淨值 →（月初）月退。"""
        rebate_month: date | None = None
        if self.is_first_trading_day_of_month(trade_date):
            if trade_date.month == 1:
                rebate_month = date(trade_date.year - 1, 12, 1)
            else:
                rebate_month = date(trade_date.year, trade_date.month - 1, 1)

        with self._conn.cursor() as cur:
            cur.execute("EXEC dbo.usp_settle @date = %s", (trade_date,))
            cur.execute(
                "EXEC dbo.usp_process_corporate_actions @date = %s",
                (trade_date,),
            )
            cur.execute(
                "EXEC dbo.usp_fill_pending_orders @trade_date = %s",
                (trade_date,),
            )
            cur.execute(
                "EXEC dbo.usp_take_nav_snapshot @trade_date = %s",
                (trade_date,),
            )
            if rebate_month is not None:
                cur.execute(
                    "EXEC dbo.usp_monthly_fee_rebate @month = %s",
                    (rebate_month,),
                )
        self._conn.commit()
