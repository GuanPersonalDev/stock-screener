"""M2 索引（Issue #11 / sql/ddl/009_indexes_m2.sql）整合測試。

確認 date-leading 非叢集索引存在，並用可控 ZZTEST 資料驗證
依 trade_date 篩選可回傳正確列（Seek 路徑的功能正確性）。
"""
from datetime import date
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

LIKE = "ZZTEST%"
DDL_PATH = (
    Path(__file__).resolve().parents[1] / "sql" / "ddl" / "009_indexes_m2.sql"
)
D = date(1997, 3, 10)


def _purge(conn) -> None:
    with conn.cursor() as cur:
        for table in ("daily_prices", "daily_valuations", "stocks"):
            cur.execute(f"DELETE FROM dbo.{table} WHERE stock_id LIKE %s", (LIKE,))
    conn.commit()


def _batches(sql_text: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    for line in sql_text.splitlines():
        if line.strip().upper() == "GO":
            batch = "\n".join(buf).strip()
            if batch and not batch.upper().startswith("USE "):
                parts.append(batch)
            buf = []
        else:
            buf.append(line)
    batch = "\n".join(buf).strip()
    if batch and not batch.upper().startswith("USE "):
        parts.append(batch)
    return parts


@pytest.fixture
def conn():
    try:
        repo = StockRepository.from_env()
    except (pymssql.Error, KeyError) as exc:
        pytest.skip(f"無法連線資料庫：{type(exc).__name__}")
    connection = repo._conn
    for batch in _batches(DDL_PATH.read_text(encoding="utf-8")):
        with connection.cursor() as cur:
            cur.execute(batch)
    connection.commit()
    _purge(connection)
    yield connection
    _purge(connection)
    repo.close()


def test_m2_indexes_exist(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT i.name
            FROM sys.indexes AS i
            WHERE i.object_id IN (
                    OBJECT_ID(N'dbo.daily_prices'),
                    OBJECT_ID(N'dbo.daily_valuations')
                  )
              AND i.name IN (
                    N'IX_daily_prices_trade_date',
                    N'IX_daily_valuations_trade_date'
                  )
            ORDER BY i.name
            """
        )
        names = [row[0] for row in cur.fetchall()]
    assert names == [
        "IX_daily_prices_trade_date",
        "IX_daily_valuations_trade_date",
    ]


def test_date_filter_returns_expected_rows(conn):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.stocks "
            "(stock_id, stock_name, industry, market, security_type, listing_status) "
            "VALUES (%s, N'測試', N'測試', 'TWSE', 'STOCK', 'LISTED')",
            ("ZZTESTIDX",),
        )
        cur.execute(
            "INSERT INTO dbo.daily_prices "
            "(stock_id, trade_date, close_price, trade_volume, trade_value) "
            "VALUES (%s, %s, 100, 1, 100)",
            ("ZZTESTIDX", D),
        )
        cur.execute(
            "INSERT INTO dbo.daily_valuations "
            "(stock_id, trade_date, price_to_earnings_ratio, dividend_yield, "
            " price_to_book_ratio) "
            "VALUES (%s, %s, 10, 5, 1)",
            ("ZZTESTIDX", D),
        )
    conn.commit()

    with conn.cursor() as cur:
        cur.execute(
            "SELECT stock_id, close_price FROM dbo.daily_prices "
            "WHERE trade_date = %s AND stock_id LIKE %s",
            (D, LIKE),
        )
        prices = cur.fetchall()
        cur.execute(
            "SELECT stock_id, dividend_yield FROM dbo.daily_valuations "
            "WHERE trade_date = %s AND stock_id LIKE %s",
            (D, LIKE),
        )
        vals = cur.fetchall()

    assert prices == [("ZZTESTIDX", 100)]
    assert vals == [("ZZTESTIDX", 5)]
