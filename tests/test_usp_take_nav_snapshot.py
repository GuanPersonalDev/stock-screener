"""usp_take_nav_snapshot（Issue #19）整合測試。

連 Docker SQL Server；連不上就 skip。驗證淨值公式與同日 MERGE 覆蓋。
"""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from crawler.repository import StockRepository

DDL_DIR = Path(__file__).resolve().parents[1] / "sql" / "ddl"
PROC_DIR = Path(__file__).resolve().parents[1] / "sql" / "procedures"
NAV_PROC = PROC_DIR / "usp_take_nav_snapshot.sql"

DDL_FILES = [
    "010_trading_calendar.sql",
    "011_tax_rates.sql",
    "012_corporate_actions.sql",
    "013_account.sql",
    "014_watchlist.sql",
    "015_orders.sql",
    "016_trades.sql",
    "017_cash_ledger.sql",
    "018_positions.sql",
    "019_nav_snapshots.sql",
    "020_vw_cash_balance.sql",
]

STOCK_A = "ZZN19"
STOCK_B = "ZZN19B"
SNAP = date(1999, 11, 10)
INITIAL = Decimal("1000000.00")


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


def _apply_sql(conn, path: Path) -> None:
    assert path.is_file(), f"缺少 {path}"
    with conn.cursor() as cur:
        for batch in _batches(path.read_text(encoding="utf-8")):
            cur.execute(batch)
    conn.commit()


def _purge(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM dbo.cash_ledger
            WHERE account_id IN (
                SELECT account_id FROM dbo.account WHERE account_name LIKE N'ZZTEST%'
            )
            """
        )
        cur.execute(
            """
            DELETE FROM dbo.trades
            WHERE account_id IN (
                SELECT account_id FROM dbo.account WHERE account_name LIKE N'ZZTEST%'
            )
            """
        )
        cur.execute(
            """
            DELETE FROM dbo.orders
            WHERE account_id IN (
                SELECT account_id FROM dbo.account WHERE account_name LIKE N'ZZTEST%'
            )
            """
        )
        cur.execute(
            """
            DELETE FROM dbo.positions
            WHERE account_id IN (
                SELECT account_id FROM dbo.account WHERE account_name LIKE N'ZZTEST%'
            )
            """
        )
        cur.execute(
            """
            DELETE FROM dbo.nav_snapshots
            WHERE account_id IN (
                SELECT account_id FROM dbo.account WHERE account_name LIKE N'ZZTEST%'
            )
            """
        )
        cur.execute("DELETE FROM dbo.account WHERE account_name LIKE N'ZZTEST%'")
        cur.execute(
            "DELETE FROM dbo.daily_prices WHERE stock_id IN (%s, %s)",
            (STOCK_A, STOCK_B),
        )
        cur.execute(
            "DELETE FROM dbo.stocks WHERE stock_id IN (%s, %s)",
            (STOCK_A, STOCK_B),
        )
    conn.commit()


def _seed_stocks(conn) -> None:
    with conn.cursor() as cur:
        for sid, name in ((STOCK_A, "淨值A"), (STOCK_B, "淨值B")):
            cur.execute(
                """
                INSERT INTO dbo.stocks (
                    stock_id, stock_name, industry, market, security_type, listing_status
                ) VALUES (%s, %s, N'測試', N'TWSE', N'STOCK', N'LISTED')
                """,
                (sid, name),
            )
    conn.commit()


def _seed_account(conn, *, name: str = "ZZTEST-19NAV") -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.account (
                account_name, initial_cash, fee_rate, fee_discount, min_fee, is_temporary
            ) VALUES (%s, %s, 0.001425, 1.0000, 20.00, 0)
            """,
            (name, INITIAL),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        account_id = int(cur.fetchone()[0])
    conn.commit()
    return account_id


def _seed_price(conn, stock_id: str, trade_date: date, close_price: Decimal) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.daily_prices (
                stock_id, trade_date, open_price, high_price, low_price,
                close_price, trade_volume, trade_value
            ) VALUES (%s, %s, %s, %s, %s, %s, 1000, 100000)
            """,
            (
                stock_id,
                trade_date,
                close_price,
                close_price,
                close_price,
                close_price,
            ),
        )
    conn.commit()


def _seed_position(
    conn,
    account_id: int,
    stock_id: str,
    *,
    shares: int,
    total_cost: Decimal,
) -> None:
    avg = (total_cost / Decimal(shares)).quantize(Decimal("0.0001"))
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.positions (
                account_id, stock_id, shares, total_cost, avg_cost, cumulative_dividend
            ) VALUES (%s, %s, %s, %s, %s, 0)
            """,
            (account_id, stock_id, shares, total_cost, avg),
        )
    conn.commit()


def _post_settlement(conn, account_id: int, amount: Decimal) -> None:
    """Negative amount = cash outflow already settled."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.cash_ledger (
                account_id, entry_type, amount, entry_date, memo
            ) VALUES (%s, N'SETTLEMENT', %s, %s, N'test settle')
            """,
            (account_id, amount, SNAP),
        )
    conn.commit()


def _post_payable(conn, account_id: int, amount: Decimal) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status,
                placed_on, valid_for_date
            ) VALUES (%s, %s, N'BUY', 1, N'FILLED', %s, %s)
            """,
            (account_id, STOCK_A, SNAP, SNAP),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        order_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.trades (
                order_id, account_id, stock_id, side, trade_date,
                shares, price, proceeds, commission, tax
            ) VALUES (%s, %s, %s, N'BUY', %s, 1000, 100.00, 100000.00, 20.00, 0)
            """,
            (order_id, account_id, STOCK_A, SNAP),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        trade_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.cash_ledger (
                account_id, entry_type, amount, entry_date, settle_date,
                related_order_id, related_trade_id, memo
            ) VALUES (%s, N'BUY_PAYABLE', %s, %s, %s, %s, %s, N'test payable')
            """,
            (account_id, amount, SNAP, SNAP, order_id, trade_id),
        )
    conn.commit()


def _nav_rows(conn, account_id: int) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT trade_date, cash_balance, market_value, nav
            FROM dbo.nav_snapshots
            WHERE account_id = %s
            ORDER BY trade_date, created_at
            """,
            (account_id,),
        )
        cols = [d[0] for d in cur.description]
        return [
            {
                k: (Decimal(str(v)) if k != "trade_date" else v)
                for k, v in zip(cols, row)
            }
            for row in cur.fetchall()
        ]


@pytest.fixture(scope="module")
def conn():
    try:
        c = StockRepository.from_env()._conn  # noqa: SLF001
        c.cursor().execute("SELECT 1")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"SQL Server 不可用: {exc}")
    yield c


@pytest.fixture(autouse=True)
def _reset(conn):
    _purge(conn)
    for name in DDL_FILES:
        _apply_sql(conn, DDL_DIR / name)
    if NAV_PROC.is_file():
        _apply_sql(conn, NAV_PROC)
    _seed_stocks(conn)
    yield
    _purge(conn)


def test_nav_equals_cash_plus_market_value(conn):
    """現金 = settled + receivable − payable；市值 = Σ(股數 × 收盤)。"""
    account_id = _seed_account(conn)
    # Settled cash: 1_000_000 − 50_000 = 950_000
    _post_settlement(conn, account_id, Decimal("-50000.00"))
    # Unsettled payable 10_000 → cash_balance = 950_000 − 10_000 = 940_000
    _post_payable(conn, account_id, Decimal("10000.00"))

    _seed_position(conn, account_id, STOCK_A, shares=1000, total_cost=Decimal("100000"))
    _seed_position(conn, account_id, STOCK_B, shares=2000, total_cost=Decimal("80000"))
    _seed_price(conn, STOCK_A, SNAP, Decimal("120.00"))
    _seed_price(conn, STOCK_B, SNAP, Decimal("50.00"))

    expected_cash = Decimal("940000.00")
    expected_mv = Decimal("120.00") * 1000 + Decimal("50.00") * 2000  # 220_000
    expected_nav = expected_cash + expected_mv

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_take_nav_snapshot @trade_date = %s", (SNAP,))
    conn.commit()

    rows = _nav_rows(conn, account_id)
    assert len(rows) == 1
    assert rows[0]["cash_balance"] == expected_cash
    assert rows[0]["market_value"] == expected_mv
    assert rows[0]["nav"] == expected_nav


def test_nav_snapshot_merge_overwrites_same_day(conn):
    account_id = _seed_account(conn)
    _seed_position(conn, account_id, STOCK_A, shares=1000, total_cost=Decimal("100000"))
    _seed_price(conn, STOCK_A, SNAP, Decimal("100.00"))

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_take_nav_snapshot @trade_date = %s", (SNAP,))
    conn.commit()

    first = _nav_rows(conn, account_id)
    assert len(first) == 1
    assert first[0]["market_value"] == Decimal("100000.00")

    # Price changes; re-run must MERGE overwrite, not insert duplicate
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE dbo.daily_prices
            SET close_price = 150.00, open_price = 150.00,
                high_price = 150.00, low_price = 150.00
            WHERE stock_id = %s AND trade_date = %s
            """,
            (STOCK_A, SNAP),
        )
    conn.commit()

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_take_nav_snapshot @trade_date = %s", (SNAP,))
    conn.commit()

    rows = _nav_rows(conn, account_id)
    assert len(rows) == 1
    assert rows[0]["market_value"] == Decimal("150000.00")
    assert rows[0]["nav"] == INITIAL + Decimal("150000.00")
