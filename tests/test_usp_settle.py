"""usp_settle + vw_cash_balance（Issue #17）整合測試。

連 Docker SQL Server；連不上就 skip。用 ZZTEST 帳戶與遠古交易日造可控資料。
"""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

DDL_DIR = Path(__file__).resolve().parents[1] / "sql" / "ddl"
PROC_DIR = Path(__file__).resolve().parents[1] / "sql" / "procedures"
SETTLE_PROC = PROC_DIR / "usp_settle.sql"
VIEW_DDL = DDL_DIR / "020_vw_cash_balance.sql"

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

STOCK_A = "ZZT17"
# Fri fill → weekend → Tue/Wed as T+1/T+2
FRI = date(1999, 8, 6)  # Friday
SAT = date(1999, 8, 7)
SUN = date(1999, 8, 8)
MON = date(1999, 8, 9)  # T+1
TUE = date(1999, 8, 10)  # T+2 settle_date
WED = date(1999, 8, 11)
INITIAL = Decimal("1000000.00")
PAYABLE = Decimal("100142.00")  # e.g. 100000 proceeds + 142 fee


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
        for d in (FRI, SAT, SUN, MON, TUE, WED):
            cur.execute("DELETE FROM dbo.trading_calendar WHERE cal_date = %s", (d,))
    conn.commit()


def _seed_calendar(conn) -> None:
    with conn.cursor() as cur:
        for d, is_td in (
            (FRI, 1),
            (SAT, 0),
            (SUN, 0),
            (MON, 1),
            (TUE, 1),
            (WED, 1),
        ):
            cur.execute(
                """
                IF NOT EXISTS (
                    SELECT 1 FROM dbo.trading_calendar WHERE cal_date = %s
                )
                INSERT INTO dbo.trading_calendar (cal_date, is_trading_day)
                VALUES (%s, %s)
                """,
                (d, d, is_td),
            )
    conn.commit()


def _seed_stock(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.stocks (
                stock_id, stock_name, industry, market, security_type, listing_status
            ) VALUES (%s, N'交割測試', N'測試', N'TWSE', N'STOCK', N'LISTED')
            """,
            (STOCK_A,),
        )
    conn.commit()


def _seed_account(conn, initial_cash: Decimal = INITIAL) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.account (
                account_name, initial_cash, fee_rate, fee_discount, min_fee, is_temporary
            ) VALUES (N'ZZTEST-17', %s, 0.001425, 1.0000, 20.00, 0)
            """,
            (initial_cash,),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        account_id = int(cur.fetchone()[0])
    conn.commit()
    return account_id


def _insert_filled_buy(
    conn,
    account_id: int,
    *,
    trade_date: date,
    settle_date: date,
    payable: Decimal = PAYABLE,
) -> int:
    """Insert FILLED buy order + trade + BUY_PAYABLE; return trade_id."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status,
                placed_on, valid_for_date, reserve_amount
            ) VALUES (
                %s, %s, N'BUY', 1, N'FILLED', %s, %s, %s
            )
            """,
            (account_id, STOCK_A, trade_date, trade_date, payable),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        order_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.trades (
                order_id, account_id, stock_id, side, trade_date,
                shares, price, proceeds, commission, tax
            ) VALUES (
                %s, %s, %s, N'BUY', %s, 1000, 100.00, 100000.00, 142.00, 0
            )
            """,
            (order_id, account_id, STOCK_A, trade_date),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        trade_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.cash_ledger (
                account_id, entry_type, amount, entry_date, settle_date,
                related_order_id, related_trade_id, memo
            ) VALUES (
                %s, N'BUY_PAYABLE', %s, %s, %s, %s, %s, N'買進應付'
            )
            """,
            (account_id, payable, trade_date, settle_date, order_id, trade_id),
        )
    conn.commit()
    return trade_id


def _insert_filled_sell(
    conn,
    account_id: int,
    *,
    trade_date: date,
    settle_date: date,
    receivable: Decimal = PAYABLE,
) -> int:
    """Insert FILLED sell order + trade + SELL_RECEIVABLE; return trade_id."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status,
                placed_on, valid_for_date
            ) VALUES (%s, %s, N'SELL', 1, N'FILLED', %s, %s)
            """,
            (account_id, STOCK_A, trade_date, trade_date),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        order_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.trades (
                order_id, account_id, stock_id, side, trade_date,
                shares, price, proceeds, commission, tax
            ) VALUES (
                %s, %s, %s, N'SELL', %s, 1000, 100.00, 100000.00, 142.00, 300.00
            )
            """,
            (order_id, account_id, STOCK_A, trade_date),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        trade_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.cash_ledger (
                account_id, entry_type, amount, entry_date, settle_date,
                related_order_id, related_trade_id, memo
            ) VALUES (
                %s, N'SELL_RECEIVABLE', %s, %s, %s, %s, %s, N'賣出應收'
            )
            """,
            (account_id, receivable, trade_date, settle_date, order_id, trade_id),
        )
    conn.commit()
    return trade_id


def _settlement_count(conn, trade_id: int) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT COUNT(*)
            FROM dbo.cash_ledger
            WHERE entry_type = N'SETTLEMENT'
              AND related_trade_id = %s
            """,
            (trade_id,),
        )
        return int(cur.fetchone()[0])


def _settlement_amount(conn, trade_id: int) -> Decimal | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT amount
            FROM dbo.cash_ledger
            WHERE entry_type = N'SETTLEMENT'
              AND related_trade_id = %s
            """,
            (trade_id,),
        )
        row = cur.fetchone()
    if row is None:
        return None
    return Decimal(str(row[0]))


def _vw_row(conn, account_id: int) -> dict:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT account_id, settled_balance, receivable, payable,
                   net_reserve, available
            FROM dbo.vw_cash_balance
            WHERE account_id = %s
            """,
            (account_id,),
        )
        row = cur.fetchone()
        cols = [d[0] for d in cur.description]
    assert row is not None, "vw_cash_balance 沒有該帳戶列"
    return {k: (Decimal(str(v)) if k != "account_id" else int(v)) for k, v in zip(cols, row)}


@pytest.fixture(scope="module")
def conn():
    try:
        c = StockRepository.from_env()._conn  # noqa: SLF001 — 測試共用連線
        c.cursor().execute("SELECT 1")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"SQL Server 不可用: {exc}")
    yield c


@pytest.fixture(autouse=True)
def _reset(conn):
    _purge(conn)
    for name in DDL_FILES:
        _apply_sql(conn, DDL_DIR / name)
    if VIEW_DDL.is_file():
        _apply_sql(conn, VIEW_DDL)
    if SETTLE_PROC.is_file():
        _apply_sql(conn, SETTLE_PROC)
    _seed_calendar(conn)
    _seed_stock(conn)
    yield
    _purge(conn)


def test_settle_posts_settlement_for_buy_payable(conn):
    account_id = _seed_account(conn)
    trade_id = _insert_filled_buy(
        conn, account_id, trade_date=FRI, settle_date=TUE, payable=PAYABLE
    )

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_settle @date = %s", (TUE,))
    conn.commit()

    assert _settlement_count(conn, trade_id) == 1
    assert _settlement_amount(conn, trade_id) == -PAYABLE


def test_settle_is_idempotent(conn):
    account_id = _seed_account(conn)
    trade_id = _insert_filled_buy(
        conn, account_id, trade_date=FRI, settle_date=TUE, payable=PAYABLE
    )

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_settle @date = %s", (TUE,))
        cur.execute("EXEC dbo.usp_settle @date = %s", (TUE,))
    conn.commit()

    assert _settlement_count(conn, trade_id) == 1


def test_settle_skips_holidays_via_settle_date(conn):
    """Fri 成交 → settle_date 為周二（跳過六日）；周一不交割，周二才交割。"""
    account_id = _seed_account(conn)
    trade_id = _insert_filled_buy(
        conn, account_id, trade_date=FRI, settle_date=TUE, payable=PAYABLE
    )

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_settle @date = %s", (MON,))
    conn.commit()
    assert _settlement_count(conn, trade_id) == 0

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_settle @date = %s", (SAT,))
    conn.commit()
    assert _settlement_count(conn, trade_id) == 0

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_settle @date = %s", (TUE,))
    conn.commit()
    assert _settlement_count(conn, trade_id) == 1


def test_settle_posts_positive_settlement_for_sell_receivable(conn):
    """賣出應收交割後，SETTLEMENT 金額為正（現金流入）。"""
    account_id = _seed_account(conn)
    receivable = Decimal("99558.00")  # 100000 proceeds - 142 fee - 300 tax
    trade_id = _insert_filled_sell(
        conn, account_id, trade_date=FRI, settle_date=TUE, receivable=receivable
    )

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_settle @date = %s", (TUE,))
    conn.commit()

    assert _settlement_count(conn, trade_id) == 1
    assert _settlement_amount(conn, trade_id) == receivable


def test_settle_handles_mixed_buy_and_sell_same_date(conn):
    """同一交割日的買應付與賣應收各自入帳一筆，符號相反。"""
    account_id = _seed_account(conn)
    receivable = Decimal("99558.00")
    buy_trade = _insert_filled_buy(
        conn, account_id, trade_date=FRI, settle_date=TUE, payable=PAYABLE
    )
    sell_trade = _insert_filled_sell(
        conn, account_id, trade_date=FRI, settle_date=TUE, receivable=receivable
    )

    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_settle @date = %s", (TUE,))
    conn.commit()

    assert _settlement_count(conn, buy_trade) == 1
    assert _settlement_count(conn, sell_trade) == 1
    assert _settlement_amount(conn, buy_trade) == -PAYABLE
    assert _settlement_amount(conn, sell_trade) == receivable


def test_vw_cash_balance_available_formula(conn):
    account_id = _seed_account(conn)
    reserve = Decimal("50000.00")
    receivable = Decimal("20000.00")

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.cash_ledger (
                account_id, entry_type, amount, entry_date, memo
            ) VALUES
                (%s, N'RESERVE', %s, %s, N'圈存'),
                (%s, N'RESERVE_RELEASE', %s, %s, N'釋放一半')
            """,
            (
                account_id,
                reserve,
                FRI,
                account_id,
                Decimal("10000.00"),
                FRI,
            ),
        )
        # Unsettled receivable (fake trade_id via minimal trade)
        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status,
                placed_on, valid_for_date
            ) VALUES (%s, %s, N'SELL', 1, N'FILLED', %s, %s)
            """,
            (account_id, STOCK_A, FRI, FRI),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        order_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.trades (
                order_id, account_id, stock_id, side, trade_date,
                shares, price, proceeds, commission, tax
            ) VALUES (%s, %s, %s, N'SELL', %s, 1000, 100, 100000, 142, 300)
            """,
            (order_id, account_id, STOCK_A, FRI),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        trade_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.cash_ledger (
                account_id, entry_type, amount, entry_date, settle_date,
                related_order_id, related_trade_id, memo
            ) VALUES (%s, N'SELL_RECEIVABLE', %s, %s, %s, %s, %s, N'賣出應收')
            """,
            (account_id, receivable, FRI, TUE, order_id, trade_id),
        )
    conn.commit()

    _insert_filled_buy(
        conn, account_id, trade_date=FRI, settle_date=TUE, payable=PAYABLE
    )

    bal = _vw_row(conn, account_id)
    net_reserve = reserve - Decimal("10000.00")
    expected_available = INITIAL + receivable - PAYABLE - net_reserve

    assert bal["settled_balance"] == INITIAL
    assert bal["receivable"] == receivable
    assert bal["payable"] == PAYABLE
    assert bal["net_reserve"] == net_reserve
    assert bal["available"] == expected_available

    # After settle: payable/receivable clear into settled; available unchanged
    before = bal["available"]
    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_settle @date = %s", (TUE,))
    conn.commit()

    after = _vw_row(conn, account_id)
    assert after["payable"] == Decimal("0")
    assert after["receivable"] == Decimal("0")
    assert after["settled_balance"] == INITIAL + receivable - PAYABLE
    assert after["available"] == before
