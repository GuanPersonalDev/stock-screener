"""usp_reconcile_positions（Issue #20）整合測試。

連 Docker SQL Server；連不上就 skip。改壞 positions 後應抓出差異。
"""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

DDL_DIR = Path(__file__).resolve().parents[1] / "sql" / "ddl"
PROC_DIR = Path(__file__).resolve().parents[1] / "sql" / "procedures"
PROC_PATH = PROC_DIR / "usp_reconcile_positions.sql"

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
]

STOCK = "ZZC20"
DAY = date(1999, 12, 4)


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
        cur.execute("DELETE FROM dbo.account WHERE account_name LIKE N'ZZTEST%'")
        cur.execute("DELETE FROM dbo.stocks WHERE stock_id = %s", (STOCK,))
    conn.commit()


@pytest.fixture
def conn():
    try:
        repo = StockRepository.from_env()
    except (pymssql.Error, KeyError) as exc:
        pytest.skip(f"無法連線資料庫：{type(exc).__name__}")
    connection = repo._conn
    for name in DDL_FILES:
        _apply_sql(connection, DDL_DIR / name)
    _apply_sql(connection, PROC_PATH)
    _purge(connection)
    yield connection
    _purge(connection)
    repo.close()


def _seed_matched(conn) -> int:
    proceeds = Decimal("100000.00")
    commission = Decimal("142.00")
    total_cost = proceeds + commission
    avg_cost = total_cost / 1000

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.stocks
                (stock_id, stock_name, industry, market, security_type, listing_status)
            VALUES (%s, N'對帳測', N'測試', 'TWSE', 'STOCK', 'LISTED')
            """,
            (STOCK,),
        )
        cur.execute(
            """
            INSERT INTO dbo.account (
                account_name, initial_cash, fee_rate, fee_discount, min_fee, is_temporary
            ) VALUES (N'ZZTEST-20C', 1000000, 0.001425, 1.0000, 20.00, 0)
            """
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        account_id = int(cur.fetchone()[0])

        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status, placed_on, valid_for_date
            ) VALUES (%s, %s, N'BUY', 1, N'FILLED', %s, %s)
            """,
            (account_id, STOCK, DAY, DAY),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        order_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.trades (
                order_id, account_id, stock_id, side, trade_date,
                shares, price, proceeds, commission, tax
            ) VALUES (%s, %s, %s, N'BUY', %s, 1000, 100.00, %s, %s, 0)
            """,
            (order_id, account_id, STOCK, DAY, proceeds, commission),
        )
        cur.execute(
            """
            INSERT INTO dbo.positions (
                account_id, stock_id, shares, total_cost, avg_cost, cumulative_dividend
            ) VALUES (%s, %s, 1000, %s, %s, 0)
            """,
            (account_id, STOCK, total_cost, avg_cost),
        )
    conn.commit()
    return account_id


def test_clean_positions_return_no_diff(conn):
    account_id = _seed_matched(conn)
    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_reconcile_positions")
        rows = cur.fetchall()
    ours = [r for r in rows if r[0] == account_id]
    assert ours == []


def test_corrupt_shares_detected(conn):
    account_id = _seed_matched(conn)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE dbo.positions SET shares = 2000 WHERE account_id = %s",
            (account_id,),
        )
    conn.commit()

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_reconcile_positions")
        rows = cur.fetchall()

    ours = [r for r in rows if r[0] == account_id and r[1] == STOCK]
    assert len(ours) == 1
    assert ours[0][2] == 2000  # pos_shares
    assert ours[0][3] == 1000  # rebuild_shares
    assert ours[0][8] == "value_mismatch"


def test_position_without_trades_only_in_positions(conn):
    account_id = _seed_matched(conn)
    orphan = "ZZC20O"
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.stocks
                (stock_id, stock_name, industry, market, security_type, listing_status)
            VALUES (%s, N'幽靈持倉', N'測試', 'TWSE', 'STOCK', 'LISTED')
            """,
            (orphan,),
        )
        cur.execute(
            """
            INSERT INTO dbo.positions (
                account_id, stock_id, shares, total_cost, avg_cost, cumulative_dividend
            ) VALUES (%s, %s, 1000, 50000, 50, 0)
            """,
            (account_id, orphan),
        )
    conn.commit()

    try:
        with conn.cursor() as cur:
            cur.execute("EXEC dbo.usp_reconcile_positions")
            rows = cur.fetchall()
        ours = [r for r in rows if r[0] == account_id and r[1] == orphan]
        assert len(ours) == 1
        assert ours[0][8] == "only_in_positions"
        assert ours[0][3] is None  # rebuild_shares
    finally:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM dbo.positions WHERE account_id = %s AND stock_id = %s",
                (account_id, orphan),
            )
            cur.execute("DELETE FROM dbo.stocks WHERE stock_id = %s", (orphan,))
        conn.commit()


def test_trades_without_position_only_in_rebuild(conn):
    account_id = _seed_matched(conn)
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM dbo.positions WHERE account_id = %s AND stock_id = %s",
            (account_id, STOCK),
        )
    conn.commit()

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_reconcile_positions")
        rows = cur.fetchall()

    ours = [r for r in rows if r[0] == account_id and r[1] == STOCK]
    assert len(ours) == 1
    assert ours[0][8] == "only_in_rebuild"
    assert ours[0][2] is None  # pos_shares
    assert ours[0][3] == 1000
