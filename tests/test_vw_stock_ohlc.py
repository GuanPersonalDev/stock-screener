"""vw_stock_ohlc（Issue #12）整合測試。

連 Docker SQL Server；連不上就 skip。用 ZZTEST 代號與遠古交易日造可控資料，
驗證歷史 OHLC、不足天數時均線為 NULL、滿窗與手算一致。
"""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

LIKE = "ZZTEST%"
DDL_PATH = (
    Path(__file__).resolve().parents[1] / "sql" / "ddl" / "008_vw_stock_ohlc.sql"
)
BASE = date(1997, 6, 2)


def _purge(conn) -> None:
    with conn.cursor() as cur:
        for table in ("daily_prices", "stocks"):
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
    _purge(connection)
    yield connection
    _purge(connection)
    repo.close()


@pytest.fixture
def run(conn):
    def _run(sql: str, params: tuple = ()):
        with conn.cursor() as cur:
            cur.execute(sql, params)
            try:
                return cur.fetchall()
            except pymssql.OperationalError:
                return []

    return _run


@pytest.fixture
def apply_view(conn):
    assert DDL_PATH.is_file(), f"缺少 {DDL_PATH}"
    text = DDL_PATH.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        for batch in _batches(text):
            cur.execute(batch)
    conn.commit()


def _insert_stock(conn, stock_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.stocks "
            "(stock_id, stock_name, industry, market, security_type, listing_status) "
            "VALUES (%s, N'測試', N'半導體', 'TWSE', 'STOCK', 'LISTED')",
            (stock_id,),
        )
    conn.commit()


def _insert_ohlc(conn, stock_id: str, trade_date: date, close_price: Decimal) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.daily_prices "
            "(stock_id, trade_date, open_price, high_price, low_price, close_price, "
            "trade_volume, trade_value) "
            "VALUES (%s, %s, %s, %s, %s, %s, 1000, 0)",
            (
                stock_id,
                trade_date,
                close_price - Decimal("1"),
                close_price + Decimal("2"),
                close_price - Decimal("2"),
                close_price,
            ),
        )
    conn.commit()


def _avg(values: list[Decimal]) -> Decimal:
    total = sum(values, Decimal("0"))
    return (total / len(values)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def test_ddl_file_exists():
    assert DDL_PATH.is_file(), f"缺少 {DDL_PATH}"


def test_ma_null_when_history_short(conn, run, apply_view):
    """不足 5／20 日時對應均線為 NULL；歷史列數完整保留。"""
    sid = "ZZTESTO1"
    _insert_stock(conn, sid)
    closes = [Decimal(str(100 + i)) for i in range(10)]
    for i, close in enumerate(closes):
        _insert_ohlc(conn, sid, BASE + timedelta(days=i), close)

    rows = run(
        "SELECT trade_date, open_price, high_price, low_price, close_price, ma_5, ma_20 "
        "FROM dbo.vw_stock_ohlc WHERE stock_id = %s ORDER BY trade_date",
        (sid,),
    )
    assert len(rows) == 10
    # day index 0..3：ma_5 仍 NULL；day 4 起有 ma_5
    for i in range(4):
        assert rows[i][5] is None
        assert rows[i][6] is None
    assert rows[4][5] == _avg(closes[:5])
    assert rows[4][6] is None
    assert rows[9][5] == _avg(closes[-5:])
    assert rows[9][6] is None
    # OHLC 欄位有值
    assert rows[0][1] == Decimal("99.00")
    assert rows[0][2] == Decimal("102.00")
    assert rows[0][3] == Decimal("98.00")
    assert rows[0][4] == Decimal("100.00")


def test_ma_windows_isolated_per_stock(conn, run, apply_view):
    """PARTITION BY stock_id：A 股票的均線不應被 B 股票的收盤拉動。"""
    a, b = "ZZTESTP1", "ZZTESTP2"
    _insert_stock(conn, a)
    _insert_stock(conn, b)
    for i in range(5):
        _insert_ohlc(conn, a, BASE + timedelta(days=i), Decimal("100"))
        _insert_ohlc(conn, b, BASE + timedelta(days=i), Decimal("900"))

    a_rows = run(
        "SELECT ma_5 FROM dbo.vw_stock_ohlc WHERE stock_id = %s ORDER BY trade_date",
        (a,),
    )
    b_rows = run(
        "SELECT ma_5 FROM dbo.vw_stock_ohlc WHERE stock_id = %s ORDER BY trade_date",
        (b,),
    )
    # 滿窗那天各自等於自己的收盤均值，彼此不互相汙染
    assert a_rows[-1][0] == Decimal("100.00")
    assert b_rows[-1][0] == Decimal("900.00")


def test_ma5_ma20_match_hand_calc_on_full_window(conn, run, apply_view):
    sid = "ZZTESTO2"
    _insert_stock(conn, sid)
    closes = [Decimal(str(50 + i)) for i in range(20)]
    for i, close in enumerate(closes):
        _insert_ohlc(conn, sid, BASE + timedelta(days=i), close)

    rows = run(
        "SELECT close_price, ma_5, ma_20 FROM dbo.vw_stock_ohlc "
        "WHERE stock_id = %s ORDER BY trade_date",
        (sid,),
    )
    assert len(rows) == 20
    last = rows[-1]
    assert last[0] == Decimal("69.00")
    assert last[1] == _avg(closes[-5:])
    assert last[2] == _avg(closes)
