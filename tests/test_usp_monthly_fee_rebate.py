"""usp_monthly_fee_rebate（Issue #19）整合測試。

連 Docker SQL Server；連不上就 skip。用 ZZTEST 帳戶與可控 trades 驗證月退。
"""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pytest

from crawler.repository import StockRepository

DDL_DIR = Path(__file__).resolve().parents[1] / "sql" / "ddl"
PROC_DIR = Path(__file__).resolve().parents[1] / "sql" / "procedures"
REBATE_PROC = PROC_DIR / "usp_monthly_fee_rebate.sql"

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

STOCK_A = "ZZT19"
MONTH = date(1999, 10, 1)  # any day in October 1999
TRADE1 = date(1999, 10, 5)
TRADE2 = date(1999, 10, 20)
OUTSIDE = date(1999, 9, 15)
INITIAL = Decimal("1000000.00")
DISCOUNT = Decimal("0.6000")  # keep 60%; rebate 40%
FEE_RATE = Decimal("0.001425")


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
        cur.execute("DELETE FROM dbo.daily_prices WHERE stock_id = %s", (STOCK_A,))
        cur.execute("DELETE FROM dbo.stocks WHERE stock_id = %s", (STOCK_A,))
    conn.commit()


def _seed_stock(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.stocks (
                stock_id, stock_name, industry, market, security_type, listing_status
            ) VALUES (%s, N'月退測試', N'測試', N'TWSE', N'STOCK', N'LISTED')
            """,
            (STOCK_A,),
        )
    conn.commit()


def _seed_account(
    conn,
    *,
    name: str = "ZZTEST-19",
    fee_discount: Decimal = DISCOUNT,
) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.account (
                account_name, initial_cash, fee_rate, fee_discount, min_fee, is_temporary
            ) VALUES (%s, %s, %s, %s, 20.00, 0)
            """,
            (name, INITIAL, FEE_RATE, fee_discount),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        account_id = int(cur.fetchone()[0])
    conn.commit()
    return account_id


def _insert_trade(
    conn,
    account_id: int,
    *,
    trade_date: date,
    commission: Decimal,
    side: str = "BUY",
) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status,
                placed_on, valid_for_date
            ) VALUES (%s, %s, %s, 1, N'FILLED', %s, %s)
            """,
            (account_id, STOCK_A, side, trade_date, trade_date),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        order_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.trades (
                order_id, account_id, stock_id, side, trade_date,
                shares, price, proceeds, commission, tax
            ) VALUES (%s, %s, %s, %s, %s, 1000, 100.00, 100000.00, %s, 0)
            """,
            (order_id, account_id, STOCK_A, side, trade_date, commission),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        trade_id = int(cur.fetchone()[0])
    conn.commit()
    return trade_id


def _rebate_rows(conn, account_id: int) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT amount, entry_date, memo
            FROM dbo.cash_ledger
            WHERE account_id = %s AND entry_type = N'FEE_REBATE'
            ORDER BY ledger_id
            """,
            (account_id,),
        )
        cols = [d[0] for d in cur.description]
        return [
            {
                k: (Decimal(str(v)) if k == "amount" else v)
                for k, v in zip(cols, row)
            }
            for row in cur.fetchall()
        ]


def _money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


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
    if REBATE_PROC.is_file():
        _apply_sql(conn, REBATE_PROC)
    _seed_stock(conn)
    yield
    _purge(conn)


def test_rebate_matches_hand_calc(conn):
    """月退 = 該月手續費總額 × (1 − 折扣)。"""
    account_id = _seed_account(conn)
    c1 = Decimal("142.00")
    c2 = Decimal("20.00")
    _insert_trade(conn, account_id, trade_date=TRADE1, commission=c1)
    _insert_trade(conn, account_id, trade_date=TRADE2, commission=c2)
    # Outside month must be ignored
    _insert_trade(conn, account_id, trade_date=OUTSIDE, commission=Decimal("999.00"))

    expected = _money((c1 + c2) * (Decimal("1") - DISCOUNT))

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_monthly_fee_rebate @month = %s", (MONTH,))
    conn.commit()

    rows = _rebate_rows(conn, account_id)
    assert len(rows) == 1
    assert rows[0]["amount"] == expected
    assert rows[0]["memo"] == "FEE_REBATE:1999-10"


def test_rebate_skipped_when_discount_is_one(conn):
    account_id = _seed_account(conn, fee_discount=Decimal("1.0000"))
    _insert_trade(conn, account_id, trade_date=TRADE1, commission=Decimal("142.00"))

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_monthly_fee_rebate @month = %s", (MONTH,))
    conn.commit()

    assert _rebate_rows(conn, account_id) == []


def test_rebate_is_idempotent(conn):
    account_id = _seed_account(conn)
    _insert_trade(conn, account_id, trade_date=TRADE1, commission=Decimal("100.00"))

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_monthly_fee_rebate @month = %s", (MONTH,))
        cur.execute("EXEC dbo.usp_monthly_fee_rebate @month = %s", (MONTH,))
    conn.commit()

    rows = _rebate_rows(conn, account_id)
    assert len(rows) == 1
    assert rows[0]["amount"] == _money(Decimal("100.00") * (Decimal("1") - DISCOUNT))
