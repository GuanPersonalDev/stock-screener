"""vw_realized_pnl（Issue #20）整合測試。

連 Docker SQL Server；連不上就 skip。BUY→SELL 手算已實現損益。
"""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

DDL_DIR = Path(__file__).resolve().parents[1] / "sql" / "ddl"
VIEW_PATH = DDL_DIR / "022_vw_realized_pnl.sql"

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

STOCK = "ZZR20"
DAY_BUY = date(1999, 12, 2)
DAY_SELL = date(1999, 12, 3)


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
    _apply_sql(connection, VIEW_PATH)
    _purge(connection)
    yield connection
    _purge(connection)
    repo.close()


def _seed_buy_sell(conn) -> tuple[int, Decimal, Decimal, Decimal]:
    """買 1 張 @100（手續費 142），賣 1 張 @110（手續費 156、稅 330）。"""
    buy_proceeds = Decimal("100000.00")
    buy_comm = Decimal("142.00")
    sell_proceeds = Decimal("110000.00")
    sell_comm = Decimal("156.00")
    sell_tax = Decimal("330.00")
    avg_cost = (buy_proceeds + buy_comm) / 1000
    cost_basis = avg_cost * 1000
    realized = sell_proceeds - sell_comm - sell_tax - cost_basis

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.stocks
                (stock_id, stock_name, industry, market, security_type, listing_status)
            VALUES (%s, N'損益測', N'測試', 'TWSE', 'STOCK', 'LISTED')
            """,
            (STOCK,),
        )
        cur.execute(
            """
            INSERT INTO dbo.account (
                account_name, initial_cash, fee_rate, fee_discount, min_fee, is_temporary
            ) VALUES (N'ZZTEST-20R', 1000000, 0.001425, 1.0000, 20.00, 0)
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
            (account_id, STOCK, DAY_BUY, DAY_BUY),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        buy_order = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.trades (
                order_id, account_id, stock_id, side, trade_date,
                shares, price, proceeds, commission, tax
            ) VALUES (%s, %s, %s, N'BUY', %s, 1000, 100.00, %s, %s, 0)
            """,
            (buy_order, account_id, STOCK, DAY_BUY, buy_proceeds, buy_comm),
        )

        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status, placed_on, valid_for_date
            ) VALUES (%s, %s, N'SELL', 1, N'FILLED', %s, %s)
            """,
            (account_id, STOCK, DAY_SELL, DAY_SELL),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        sell_order = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.trades (
                order_id, account_id, stock_id, side, trade_date,
                shares, price, proceeds, commission, tax
            ) VALUES (%s, %s, %s, N'SELL', %s, 1000, 110.00, %s, %s, %s)
            """,
            (
                sell_order,
                account_id,
                STOCK,
                DAY_SELL,
                sell_proceeds,
                sell_comm,
                sell_tax,
            ),
        )
    conn.commit()
    return account_id, cost_basis, realized, sell_proceeds


def test_realized_pnl_matches_hand_calc(conn):
    account_id, cost_basis, realized, sell_proceeds = _seed_buy_sell(conn)

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT cost_basis, realized_pnl, proceeds, shares
            FROM dbo.vw_realized_pnl
            WHERE account_id = %s AND stock_id = %s
            """,
            (account_id, STOCK),
        )
        rows = cur.fetchall()

    assert len(rows) == 1
    assert Decimal(str(rows[0][0])) == cost_basis
    assert Decimal(str(rows[0][1])).quantize(Decimal("0.01")) == realized.quantize(
        Decimal("0.01")
    )
    assert Decimal(str(rows[0][2])) == sell_proceeds
    assert rows[0][3] == 1000
