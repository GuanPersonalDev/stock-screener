"""資料品質查詢（Issue #7 / sql/queries/data_quality.sql）的整合測試。

連 Docker 裡的真實 SQL Server，連不上就 skip。用 ZZTEST 開頭的代號與遠古交易日
造出可控資料，驗證三種對帳寫法結果一致、NOT IN 遇 NULL 的陷阱、缺漏股票與異常漲跌。
setup／teardown 都會清掉 ZZTEST 資料，避免污染真實資料集。
"""
from datetime import date, timedelta
from decimal import Decimal

import pymssql
import pytest

from crawler.repository import StockRepository

D = [date(1999, 1, 4) + timedelta(days=i) for i in range(7)]  # 7 個連續交易日
LIKE = "ZZTEST%"


def _purge(conn) -> None:
    with conn.cursor() as cur:
        for table in ("daily_prices", "daily_valuations", "stocks"):
            cur.execute(f"DELETE FROM dbo.{table} WHERE stock_id LIKE %s", (LIKE,))
    conn.commit()


@pytest.fixture
def conn():
    try:
        repo = StockRepository.from_env()
    except (pymssql.Error, KeyError) as exc:
        pytest.skip(f"無法連線資料庫：{type(exc).__name__}")
    connection = repo._conn
    _purge(connection)
    yield connection
    _purge(connection)
    repo.close()


@pytest.fixture
def run(conn):
    def _run(sql: str, params: tuple = ()):
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    return _run


def _insert_stock(conn, stock_id: str, listing_status: str = "LISTED") -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.stocks (stock_id, stock_name, market, security_type, listing_status) "
            "VALUES (%s, N'測試', 'TWSE', 'STOCK', %s)",
            (stock_id, listing_status),
        )
    conn.commit()


def _insert_price(conn, stock_id: str, trade_date: date, close_price) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.daily_prices (stock_id, trade_date, close_price, trade_volume, trade_value) "
            "VALUES (%s, %s, %s, 0, 0)",
            (stock_id, trade_date, close_price),
        )
    conn.commit()


def _insert_valuation(conn, stock_id: str, trade_date: date) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.daily_valuations (stock_id, trade_date, price_to_earnings_ratio) "
            "VALUES (%s, %s, 15.0)",
            (stock_id, trade_date),
        )
    conn.commit()


# --- 1) 三種對帳寫法結果一致 + NOT IN 陷阱 --------------------------------------

@pytest.fixture
def reconcile_seed(conn):
    """ZZTEST1、ZZTEST2 當日都有行情，只有 ZZTEST1 有估值。
    「有行情、沒估值」的差集應只有 (ZZTEST2, D[0])。"""
    for sid in ("ZZTEST1", "ZZTEST2"):
        _insert_stock(conn, sid)
        _insert_price(conn, sid, D[0], Decimal("100.00"))
    _insert_valuation(conn, "ZZTEST1", D[0])


def test_three_reconciliation_methods_return_identical_rows(run, reconcile_seed):
    left_join = run(
        "SELECT p.stock_id, p.trade_date FROM dbo.daily_prices p "
        "LEFT JOIN dbo.daily_valuations v ON v.stock_id = p.stock_id AND v.trade_date = p.trade_date "
        "WHERE p.stock_id LIKE %s AND v.stock_id IS NULL "
        "ORDER BY p.trade_date, p.stock_id",
        (LIKE,),
    )
    not_exists = run(
        "SELECT p.stock_id, p.trade_date FROM dbo.daily_prices p "
        "WHERE p.stock_id LIKE %s AND NOT EXISTS ("
        "  SELECT 1 FROM dbo.daily_valuations v WHERE v.stock_id = p.stock_id AND v.trade_date = p.trade_date) "
        "ORDER BY p.trade_date, p.stock_id",
        (LIKE,),
    )
    except_ = run(
        "SELECT stock_id, trade_date FROM dbo.daily_prices WHERE stock_id LIKE %s "
        "EXCEPT "
        "SELECT stock_id, trade_date FROM dbo.daily_valuations WHERE stock_id LIKE %s "
        "ORDER BY trade_date, stock_id",
        (LIKE, LIKE),
    )

    expected = [("ZZTEST2", D[0])]
    assert left_join == expected
    assert not_exists == expected
    assert except_ == expected


def test_not_in_with_null_in_subquery_drops_all_rows(run, reconcile_seed):
    """子查詢含 NULL 時 NOT IN 整段變 UNKNOWN、列全被濾掉——這正是 PR 文件警告的陷阱。
    對照 NOT EXISTS 仍正確回傳 (ZZTEST2, D[0])。"""
    not_exists = run(
        "SELECT p.stock_id, p.trade_date FROM dbo.daily_prices p "
        "WHERE p.stock_id LIKE %s AND NOT EXISTS ("
        "  SELECT 1 FROM dbo.daily_valuations v WHERE v.stock_id = p.stock_id AND v.trade_date = p.trade_date)",
        (LIKE,),
    )
    not_in_with_null = run(
        "SELECT p.stock_id, p.trade_date FROM dbo.daily_prices p "
        "WHERE p.stock_id LIKE %s AND p.stock_id NOT IN ("
        "  SELECT v.stock_id FROM dbo.daily_valuations v WHERE v.stock_id LIKE %s "
        "  UNION ALL SELECT NULL)",
        (LIKE, LIKE),
    )

    assert not_exists == [("ZZTEST2", D[0])]
    assert not_in_with_null == []  # NULL 讓整段 UNKNOWN，看起來「沒有差異」卻是錯的


# --- 2) 某交易日缺漏的股票 -----------------------------------------------------

def test_missing_listed_stocks_on_date(conn, run):
    """當日有行情的 LISTED 不算缺漏；無行情的 LISTED 才算；DELISTED 一律不算。"""
    _insert_stock(conn, "ZZTEST1", "LISTED")
    _insert_stock(conn, "ZZTEST2", "LISTED")
    _insert_stock(conn, "ZZTEST3", "DELISTED")
    _insert_price(conn, "ZZTEST1", D[0], Decimal("100.00"))  # 只有 ZZTEST1 當日有行情

    missing = run(
        "SELECT s.stock_id FROM dbo.stocks s "
        "WHERE s.stock_id LIKE %s AND s.listing_status = 'LISTED' AND NOT EXISTS ("
        "  SELECT 1 FROM dbo.daily_prices p WHERE p.stock_id = s.stock_id AND p.trade_date = %s) "
        "ORDER BY s.stock_id",
        (LIKE, D[0]),
    )

    assert missing == [("ZZTEST2",)]


# --- 3) 異常價格：單日漲跌 > 10%，排除前 5 個交易日 ------------------------------

def test_abnormal_move_flagged_only_after_first_five_days(conn, run):
    """ZZTEST1 連續 7 日：day3 爆漲（在前 5 日內，不應被抓），day7 +30%（seq>5，應被抓）。"""
    _insert_stock(conn, "ZZTEST1", "LISTED")
    closes = [
        Decimal("100.00"),  # D0 seq=1
        Decimal("100.00"),  # D1 seq=2
        Decimal("150.00"),  # D2 seq=3  +50% 但在前 5 日內，排除
        Decimal("100.00"),  # D3 seq=4
        Decimal("100.00"),  # D4 seq=5
        Decimal("100.00"),  # D5 seq=6
        Decimal("130.00"),  # D6 seq=7  +30%，應被抓
    ]
    for trade_date, close in zip(D, closes):
        _insert_price(conn, "ZZTEST1", trade_date, close)

    abnormal = run(
        "WITH op AS ("
        "  SELECT stock_id, trade_date, close_price,"
        "    LAG(close_price) OVER (PARTITION BY stock_id ORDER BY trade_date) AS prev_close,"
        "    ROW_NUMBER() OVER (PARTITION BY stock_id ORDER BY trade_date) AS seq"
        "  FROM dbo.daily_prices WHERE stock_id LIKE %s AND close_price IS NOT NULL) "
        "SELECT stock_id, trade_date FROM op "
        "WHERE prev_close IS NOT NULL AND prev_close > 0 AND seq > 5 "
        "  AND ABS(close_price - prev_close) / prev_close > 0.10 "
        "ORDER BY trade_date",
        (LIKE,),
    )

    assert abnormal == [("ZZTEST1", D[6])]  # 只有 day7 被抓，day3 的爆漲被前 5 日規則排除


# --- 4) 真實資料自洽性：三種對帳寫法的筆數一致（不綁定魔術數字） ------------------

def test_real_data_three_methods_agree_on_count(run):
    """對真實資料跑 data_quality.sql 的三種對帳 COUNT，三者必須相等（自洽性，不綁 6757）。"""
    left_join, not_exists, except_ = run(
        "SELECT "
        "(SELECT COUNT(*) FROM dbo.daily_prices p LEFT JOIN dbo.daily_valuations v "
        "   ON v.stock_id = p.stock_id AND v.trade_date = p.trade_date WHERE v.stock_id IS NULL),"
        "(SELECT COUNT(*) FROM dbo.daily_prices p WHERE NOT EXISTS("
        "   SELECT 1 FROM dbo.daily_valuations v WHERE v.stock_id = p.stock_id AND v.trade_date = p.trade_date)),"
        "(SELECT COUNT(*) FROM (SELECT stock_id, trade_date FROM dbo.daily_prices "
        "   EXCEPT SELECT stock_id, trade_date FROM dbo.daily_valuations) x)"
    )[0]

    assert left_join == not_exists == except_
