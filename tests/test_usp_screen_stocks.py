"""usp_screen_stocks（Issue #10）整合測試。

連 Docker SQL Server；連不上就 skip。用 ZZTEST 代號與遠古交易日造可控資料，
驗證可選篩選參數、全 NULL 回全部、以及 OPTION (RECOMPILE)。
"""
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

LIKE = "ZZTEST%"
VIEW_DDL = (
    Path(__file__).resolve().parents[1]
    / "sql"
    / "ddl"
    / "007_vw_stock_latest_metrics.sql"
)
PROC_PATH = (
    Path(__file__).resolve().parents[1]
    / "sql"
    / "procedures"
    / "usp_screen_stocks.sql"
)
BASE = date(1998, 5, 4)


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
def apply_sql(conn):
    def _apply(path: Path) -> None:
        assert path.is_file(), f"缺少 {path}"
        text = path.read_text(encoding="utf-8")
        with conn.cursor() as cur:
            for batch in _batches(text):
                cur.execute(batch)
        conn.commit()

    return _apply


@pytest.fixture
def setup_proc(apply_sql):
    apply_sql(VIEW_DDL)
    apply_sql(PROC_PATH)


def _insert_stock(conn, stock_id: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.stocks "
            "(stock_id, stock_name, industry, market, security_type, listing_status) "
            "VALUES (%s, N'測試', N'測試業', 'TWSE', 'STOCK', 'LISTED')",
            (stock_id,),
        )
    conn.commit()


def _insert_price(
    conn,
    stock_id: str,
    trade_date: date,
    close_price,
    trade_volume: int = 1000,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.daily_prices "
            "(stock_id, trade_date, high_price, low_price, close_price, "
            "trade_volume, trade_value) "
            "VALUES (%s, %s, %s, %s, %s, %s, 0)",
            (
                stock_id,
                trade_date,
                close_price,
                close_price,
                close_price,
                trade_volume,
            ),
        )
    conn.commit()


def _insert_valuation(conn, stock_id: str, trade_date: date, pe, dy) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.daily_valuations "
            "(stock_id, trade_date, price_to_earnings_ratio, "
            "dividend_yield, price_to_book_ratio) "
            "VALUES (%s, %s, %s, %s, %s)",
            (stock_id, trade_date, pe, dy, Decimal("1.00")),
        )
    conn.commit()


def _seed_stock(
    conn,
    stock_id: str,
    *,
    n_days: int,
    last_close: Decimal,
    pe: Decimal,
    dy: Decimal,
    volume: int = 1000,
    rising: bool = True,
) -> None:
    """造 n_days 根 K；rising=True 時收盤遞增，最後一天站上 ma_20。"""
    _insert_stock(conn, stock_id)
    for i in range(n_days):
        if rising:
            close = last_close - (n_days - 1 - i)
        else:
            close = last_close + (n_days - 1 - i)
        _insert_price(
            conn,
            stock_id,
            BASE + timedelta(days=i),
            close,
            trade_volume=volume,
        )
    _insert_valuation(conn, stock_id, BASE + timedelta(days=n_days - 1), pe, dy)


def test_proc_file_exists():
    assert PROC_PATH.is_file(), f"缺少 {PROC_PATH}"


def test_proc_source_has_recompile():
    text = PROC_PATH.read_text(encoding="utf-8")
    assert "OPTION (RECOMPILE)" in text.upper().replace("  ", " ") or (
        "OPTION" in text.upper() and "RECOMPILE" in text.upper()
    )


def test_all_null_returns_all_stocks(conn, run, setup_proc):
    _seed_stock(
        conn, "ZZTEST1", n_days=20, last_close=Decimal("120"),
        pe=Decimal("10"), dy=Decimal("5"),
    )
    _seed_stock(
        conn, "ZZTEST2", n_days=20, last_close=Decimal("80"),
        pe=Decimal("30"), dy=Decimal("1"),
    )

    rows = run(
        "EXEC dbo.usp_screen_stocks "
        "@max_pe = NULL, @min_yield = NULL, "
        "@above_ma20 = NULL, @min_avg_volume = NULL"
    )
    ids = sorted(r[0] for r in rows if str(r[0]).startswith("ZZTEST"))
    assert ids == ["ZZTEST1", "ZZTEST2"]


def test_max_pe_and_min_yield(conn, run, setup_proc):
    """EXEC @max_pe=15, @min_yield=4 只留下符合條件的股票。"""
    _seed_stock(
        conn, "ZZTESTA", n_days=20, last_close=Decimal("100"),
        pe=Decimal("12"), dy=Decimal("5"),  # 通過
    )
    _seed_stock(
        conn, "ZZTESTB", n_days=20, last_close=Decimal("100"),
        pe=Decimal("20"), dy=Decimal("5"),  # PE 過高
    )
    _seed_stock(
        conn, "ZZTESTC", n_days=20, last_close=Decimal("100"),
        pe=Decimal("10"), dy=Decimal("2"),  # 殖利率過低
    )

    rows = run(
        "EXEC dbo.usp_screen_stocks @max_pe = %s, @min_yield = %s",
        (Decimal("15"), Decimal("4")),
    )
    ids = sorted(r[0] for r in rows if str(r[0]).startswith("ZZTEST"))
    assert ids == ["ZZTESTA"]


def test_partial_params_do_not_apply_missing_filters(conn, run, setup_proc):
    """只傳 @max_pe 時，殖利率再差也會留下。"""
    _seed_stock(
        conn, "ZZTESTD", n_days=20, last_close=Decimal("100"),
        pe=Decimal("8"), dy=Decimal("0.5"),
    )
    _seed_stock(
        conn, "ZZTESTE", n_days=20, last_close=Decimal("100"),
        pe=Decimal("40"), dy=Decimal("8"),
    )

    rows = run("EXEC dbo.usp_screen_stocks @max_pe = %s", (Decimal("15"),))
    ids = sorted(r[0] for r in rows if str(r[0]).startswith("ZZTEST"))
    assert ids == ["ZZTESTD"]


def test_above_ma20_filter(conn, run, setup_proc):
    _seed_stock(
        conn, "ZZTESTF", n_days=20, last_close=Decimal("120"),
        pe=Decimal("10"), dy=Decimal("5"), rising=True,  # 站上均線
    )
    _seed_stock(
        conn, "ZZTESTG", n_days=20, last_close=Decimal("80"),
        pe=Decimal("10"), dy=Decimal("5"), rising=False,  # 跌破均線
    )

    rows = run("EXEC dbo.usp_screen_stocks @above_ma20 = 1")
    ids = sorted(r[0] for r in rows if str(r[0]).startswith("ZZTEST"))
    assert ids == ["ZZTESTF"]


def test_min_avg_volume_filter(conn, run, setup_proc):
    _seed_stock(
        conn, "ZZTESTH", n_days=20, last_close=Decimal("100"),
        pe=Decimal("10"), dy=Decimal("5"), volume=5000,
    )
    _seed_stock(
        conn, "ZZTESTI", n_days=20, last_close=Decimal("100"),
        pe=Decimal("10"), dy=Decimal("5"), volume=500,
    )

    rows = run("EXEC dbo.usp_screen_stocks @min_avg_volume = %s", (2000,))
    ids = sorted(r[0] for r in rows if str(r[0]).startswith("ZZTEST"))
    assert ids == ["ZZTESTH"]
