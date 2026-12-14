"""vw_portfolio（Issue #20）整合測試。

連 Docker SQL Server；連不上就 skip。手算未實現損益公式。
"""
from datetime import date
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

DDL_DIR = Path(__file__).resolve().parents[1] / "sql" / "ddl"
VIEW_PATH = DDL_DIR / "021_vw_portfolio.sql"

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

STOCK = "ZZP20"
CLOSE = Decimal("100.00")
SHARES = 1000
TOTAL_COST = Decimal("100142.00")  # 價金 100000 + 手續費 142
FEE_RATE = Decimal("0.001425")
MIN_FEE = Decimal("20.00")
TAX_RATE = Decimal("0.003000")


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
            DELETE FROM dbo.positions
            WHERE account_id IN (
                SELECT account_id FROM dbo.account WHERE account_name LIKE N'ZZTEST%'
            )
            """
        )
        cur.execute("DELETE FROM dbo.account WHERE account_name LIKE N'ZZTEST%'")
        cur.execute("DELETE FROM dbo.daily_prices WHERE stock_id = %s", (STOCK,))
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


def _seed(conn) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.stocks
                (stock_id, stock_name, industry, market, security_type, listing_status)
            VALUES (%s, N'持倉測', N'測試', 'TWSE', 'STOCK', 'LISTED')
            """,
            (STOCK,),
        )
        cur.execute(
            """
            INSERT INTO dbo.daily_prices (
                stock_id, trade_date, open_price, high_price, low_price,
                close_price, trade_volume, trade_value
            ) VALUES (%s, %s, %s, %s, %s, %s, 1000, 100000)
            """,
            (STOCK, date(1999, 12, 1), CLOSE, CLOSE, CLOSE, CLOSE),
        )
        cur.execute(
            """
            INSERT INTO dbo.account (
                account_name, initial_cash, fee_rate, fee_discount, min_fee, is_temporary
            ) VALUES (N'ZZTEST-20P', 1000000, 0.001425, 1.0000, 20.00, 0)
            """
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        account_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.positions (
                account_id, stock_id, shares, total_cost, avg_cost, cumulative_dividend
            ) VALUES (%s, %s, %s, %s, %s, 50.00)
            """,
            (
                account_id,
                STOCK,
                SHARES,
                TOTAL_COST,
                TOTAL_COST / SHARES,
            ),
        )
    conn.commit()
    return account_id


def test_unrealized_pnl_matches_hand_calc(conn):
    account_id = _seed(conn)
    mv = CLOSE * SHARES
    raw_fee = (mv * FEE_RATE).to_integral_value(rounding=ROUND_DOWN)
    est_fee = MIN_FEE if raw_fee < MIN_FEE else raw_fee
    est_tax = (mv * TAX_RATE).to_integral_value(rounding=ROUND_DOWN)
    expected = mv - est_fee - est_tax - TOTAL_COST

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT market_value, est_sell_commission, est_sell_tax,
                   unrealized_pnl, cumulative_dividend, last_close
            FROM dbo.vw_portfolio
            WHERE account_id = %s AND stock_id = %s
            """,
            (account_id, STOCK),
        )
        row = cur.fetchone()

    assert row is not None
    assert Decimal(str(row[0])) == mv
    assert Decimal(str(row[1])) == est_fee
    assert Decimal(str(row[2])) == est_tax
    assert Decimal(str(row[3])) == expected
    assert Decimal(str(row[4])) == Decimal("50.00")
    assert Decimal(str(row[5])) == CLOSE


def test_zero_shares_excluded(conn):
    account_id = _seed(conn)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE dbo.positions SET shares = 0 WHERE account_id = %s",
            (account_id,),
        )
    conn.commit()

    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM dbo.vw_portfolio WHERE account_id = %s",
            (account_id,),
        )
        assert cur.fetchone()[0] == 0
