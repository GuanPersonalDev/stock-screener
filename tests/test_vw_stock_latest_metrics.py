"""vw_stock_latest_metrics（Issue #9）整合測試。

連 Docker SQL Server；連不上就 skip。用 ZZTEST 代號與遠古交易日造可控資料，
驗證 5／20 日均線手算、不足 20 天時 ma_20 為 NULL、以及每檔一列。
"""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

LIKE = "ZZTEST%"
DDL_PATH = (
    Path(__file__).resolve().parents[1]
    / "sql"
    / "ddl"
    / "007_vw_stock_latest_metrics.sql"
)
# 遠古連續日，避開真實行情
BASE = date(1998, 3, 2)


def _purge(conn) -> None:
    with conn.cursor() as cur:
        for table in ("daily_prices", "daily_valuations", "stocks"):
            cur.execute(f"DELETE FROM dbo.{table} WHERE stock_id LIKE %s", (LIKE,))
    conn.commit()


def _batches(sql_text: str) -> list[str]:
    """依 GO 切開批次，略過 USE／空批次。"""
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


def _insert_stock(conn, stock_id: str, industry: str = "半導體") -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.stocks "
            "(stock_id, stock_name, industry, market, security_type, listing_status) "
            "VALUES (%s, N'測試', %s, 'TWSE', 'STOCK', 'LISTED')",
            (stock_id, industry),
        )
    conn.commit()


def _insert_price(
    conn,
    stock_id: str,
    trade_date: date,
    close_price,
    high_price=None,
    low_price=None,
) -> None:
    high = close_price if high_price is None else high_price
    low = close_price if low_price is None else low_price
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.daily_prices "
            "(stock_id, trade_date, high_price, low_price, close_price, "
            "trade_volume, trade_value) "
            "VALUES (%s, %s, %s, %s, %s, 1000, 0)",
            (stock_id, trade_date, high, low, close_price),
        )
    conn.commit()


def _insert_valuation(
    conn,
    stock_id: str,
    trade_date: date,
    pe=Decimal("12.50"),
    dy=Decimal("3.20"),
    pb=Decimal("1.80"),
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.daily_valuations "
            "(stock_id, trade_date, price_to_earnings_ratio, "
            "dividend_yield, price_to_book_ratio) "
            "VALUES (%s, %s, %s, %s, %s)",
            (stock_id, trade_date, pe, dy, pb),
        )
    conn.commit()


def _avg(values: list[Decimal]) -> Decimal:
    total = sum(values, Decimal("0"))
    return (total / len(values)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def test_ddl_file_exists():
    assert DDL_PATH.is_file(), f"缺少 {DDL_PATH}"


def test_ma_null_when_less_than_20_days(conn, run, apply_view):
    """不足 20 個交易日時，ma_20／近 20 日高低為 NULL；滿 5 日仍可算 ma_5。"""
    sid = "ZZTESTA"
    _insert_stock(conn, sid)
    closes = [Decimal(str(100 + i)) for i in range(10)]  # 10 天
    for i, close in enumerate(closes):
        d = BASE + timedelta(days=i)
        _insert_price(conn, sid, d, close, high_price=close + 1, low_price=close - 1)
    _insert_valuation(conn, sid, BASE + timedelta(days=9))

    rows = run(
        "SELECT stock_id, trade_date, close_price, ma_5, ma_20, "
        "high_20, low_20, daily_return_pct, "
        "price_to_earnings_ratio, dividend_yield, price_to_book_ratio "
        "FROM dbo.vw_stock_latest_metrics WHERE stock_id = %s",
        (sid,),
    )
    assert len(rows) == 1
    row = rows[0]
    assert row[0] == sid
    assert row[1] == BASE + timedelta(days=9)
    assert row[2] == Decimal("109.00")
    assert row[3] == _avg(closes[-5:])  # ma_5 手算
    assert row[4] is None  # ma_20
    assert row[5] is None  # high_20
    assert row[6] is None  # low_20
    # 109 vs 108 → +0.93%（約）
    assert row[7] == Decimal("0.93")
    assert row[8] == Decimal("12.50")
    assert row[9] == Decimal("3.20")
    assert row[10] == Decimal("1.80")


def test_ma5_and_ma20_match_hand_calc(conn, run, apply_view):
    """滿 20 天時，5／20 日均線與近 20 日高低與手算一致。"""
    sid = "ZZTESTB"
    _insert_stock(conn, sid)
    closes = [Decimal(str(50 + i)) for i in range(20)]  # 50..69
    highs = [c + Decimal("2") for c in closes]
    lows = [c - Decimal("2") for c in closes]
    for i, (close, high, low) in enumerate(zip(closes, highs, lows)):
        _insert_price(
            conn, sid, BASE + timedelta(days=i), close, high_price=high, low_price=low
        )
    _insert_valuation(
        conn,
        sid,
        BASE + timedelta(days=19),
        pe=Decimal("8.00"),
        dy=Decimal("5.00"),
        pb=Decimal("1.10"),
    )

    rows = run(
        "SELECT ma_5, ma_20, high_20, low_20, close_price, daily_return_pct "
        "FROM dbo.vw_stock_latest_metrics WHERE stock_id = %s",
        (sid,),
    )
    assert len(rows) == 1
    ma_5, ma_20, high_20, low_20, close_price, daily_return_pct = rows[0]
    assert close_price == Decimal("69.00")
    assert ma_5 == _avg(closes[-5:])
    assert ma_20 == _avg(closes)
    assert high_20 == max(highs)
    assert low_20 == min(lows)
    # 69 vs 68 → 1.47%
    assert daily_return_pct == Decimal("1.47")


def test_one_row_per_stock(conn, run, apply_view):
    """SELECT * FROM vw_stock_latest_metrics 對每檔股票只回一列（最新日）。"""
    for sid, n_days, start_close in (
        ("ZZTESTC", 5, Decimal("10")),
        ("ZZTESTD", 22, Decimal("200")),
    ):
        _insert_stock(conn, sid)
        for i in range(n_days):
            close = start_close + i
            _insert_price(conn, sid, BASE + timedelta(days=i), close)

    rows = run(
        "SELECT stock_id, trade_date FROM dbo.vw_stock_latest_metrics "
        "WHERE stock_id LIKE %s ORDER BY stock_id",
        (LIKE,),
    )
    assert rows == [
        ("ZZTESTC", BASE + timedelta(days=4)),
        ("ZZTESTD", BASE + timedelta(days=21)),
    ]
