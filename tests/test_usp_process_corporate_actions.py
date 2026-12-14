"""usp_process_corporate_actions（Issue #18）整合測試。

連 Docker SQL Server；連不上就 skip。用 ZZTEST 帳戶與遠古除權息日造可控資料。
"""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from crawler.repository import StockRepository

DDL_DIR = Path(__file__).resolve().parents[1] / "sql" / "ddl"
PROC_DIR = Path(__file__).resolve().parents[1] / "sql" / "procedures"
CA_PROC = PROC_DIR / "usp_process_corporate_actions.sql"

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

STOCK_A = "ZZT18"
# Mon ex-date; Fri prior trading day
PREV = date(1999, 9, 3)  # Friday
SAT = date(1999, 9, 4)
SUN = date(1999, 9, 5)
EX = date(1999, 9, 6)  # Monday ex-date
PAY = date(1999, 9, 20)
INITIAL = Decimal("1000000.00")
NHI_RATE = Decimal("0.0211")
THRESHOLD = Decimal("20000.00")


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
        cur.execute("DELETE FROM dbo.corporate_actions WHERE stock_id = %s", (STOCK_A,))
        cur.execute("DELETE FROM dbo.daily_prices WHERE stock_id = %s", (STOCK_A,))
        cur.execute("DELETE FROM dbo.stocks WHERE stock_id = %s", (STOCK_A,))
        for d in (PREV, SAT, SUN, EX, PAY):
            cur.execute("DELETE FROM dbo.trading_calendar WHERE cal_date = %s", (d,))
    conn.commit()


def _seed_calendar(conn) -> None:
    with conn.cursor() as cur:
        for d, is_td in (
            (PREV, 1),
            (SAT, 0),
            (SUN, 0),
            (EX, 1),
            (PAY, 1),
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
            ) VALUES (%s, N'除權息測試', N'測試', N'TWSE', N'STOCK', N'LISTED')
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
            ) VALUES (N'ZZTEST-18', %s, 0.001425, 1.0000, 20.00, 0)
            """,
            (initial_cash,),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        account_id = int(cur.fetchone()[0])
    conn.commit()
    return account_id


def _seed_position(
    conn,
    account_id: int,
    *,
    shares: int,
    total_cost: Decimal,
) -> None:
    avg = (total_cost / Decimal(shares)).quantize(Decimal("0.000001"))
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.positions (
                account_id, stock_id, shares, total_cost, avg_cost, cumulative_dividend
            ) VALUES (%s, %s, %s, %s, %s, 0)
            """,
            (account_id, STOCK_A, shares, total_cost, avg),
        )
    conn.commit()


def _insert_action(
    conn,
    *,
    ex_date: date,
    cash_dividend: Decimal | None = None,
    stock_dividend_ratio: Decimal | None = None,
    pay_date: date | None = None,
) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.corporate_actions (
                stock_id, ex_date, cash_dividend, stock_dividend_ratio, pay_date
            ) VALUES (%s, %s, %s, %s, %s)
            """,
            (STOCK_A, ex_date, cash_dividend, stock_dividend_ratio, pay_date),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        action_id = int(cur.fetchone()[0])
    conn.commit()
    return action_id


def _exec_ca(conn, d: date) -> None:
    with conn.cursor() as cur:
        cur.execute("EXEC dbo.usp_process_corporate_actions @date = %s", (d,))
    conn.commit()


def _position(conn, account_id: int) -> dict:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT shares, total_cost, avg_cost, cumulative_dividend
            FROM dbo.positions
            WHERE account_id = %s AND stock_id = %s
            """,
            (account_id, STOCK_A),
        )
        row = cur.fetchone()
        cols = [d[0] for d in cur.description]
    assert row is not None
    out = {}
    for k, v in zip(cols, row):
        if k == "shares":
            out[k] = int(v)
        else:
            out[k] = Decimal(str(v))
    return out


def _ledger_rows(conn, account_id: int, entry_type: str) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT amount, entry_date, settle_date, memo
            FROM dbo.cash_ledger
            WHERE account_id = %s AND entry_type = %s
            ORDER BY ledger_id
            """,
            (account_id, entry_type),
        )
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
    result = []
    for row in rows:
        item = {}
        for k, v in zip(cols, row):
            if k == "amount":
                item[k] = Decimal(str(v))
            else:
                item[k] = v
        result.append(item)
    return result


def _cash_balance(conn, account_id: int) -> dict:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT settled_balance, receivable, payable, net_reserve, available
            FROM dbo.vw_cash_balance
            WHERE account_id = %s
            """,
            (account_id,),
        )
        row = cur.fetchone()
        cols = [d[0] for d in cur.description]
    assert row is not None
    return {k: Decimal(str(v)) for k, v in zip(cols, row)}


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
    if CA_PROC.is_file():
        _apply_sql(conn, CA_PROC)
    _seed_calendar(conn)
    _seed_stock(conn)
    yield
    _purge(conn)


def test_stock_dividend_keeps_total_cost(conn):
    account_id = _seed_account(conn)
    shares = 1000
    total_cost = Decimal("50000.00")
    _seed_position(conn, account_id, shares=shares, total_cost=total_cost)
    ratio = Decimal("0.10000000")  # 10% 配股
    _insert_action(conn, ex_date=EX, stock_dividend_ratio=ratio, cash_dividend=None)

    _exec_ca(conn, EX)

    pos = _position(conn, account_id)
    added = int(shares * float(ratio))  # FLOOR via int for this neat ratio
    assert pos["shares"] == shares + added
    assert pos["total_cost"] == total_cost
    assert pos["avg_cost"] == (total_cost / Decimal(pos["shares"])).quantize(
        Decimal("0.000001")
    )


def test_dividend_nhi_threshold(conn):
    """單次現金股利 ≥ 20,000 元才扣 2.11%。"""
    account_id = _seed_account(conn)
    shares = 10000
    # 2.5 * 10000 = 25000 ≥ 20000
    _seed_position(conn, account_id, shares=shares, total_cost=Decimal("800000.00"))
    _insert_action(
        conn,
        ex_date=EX,
        cash_dividend=Decimal("2.500000"),
        pay_date=None,
    )

    _exec_ca(conn, EX)

    cash_rows = _ledger_rows(conn, account_id, "CASH_DIVIDEND")
    nhi_rows = _ledger_rows(conn, account_id, "NHI_SURCHARGE")
    assert len(cash_rows) == 1
    assert cash_rows[0]["amount"] == Decimal("25000.00")
    assert len(nhi_rows) == 1
    expected_nhi = (Decimal("25000.00") * NHI_RATE).quantize(Decimal("0.01"))
    assert nhi_rows[0]["amount"] == -expected_nhi
    pos = _position(conn, account_id)
    assert pos["cumulative_dividend"] == Decimal("25000.00")


def test_cash_dividend_exactly_threshold_has_nhi(conn):
    """邊界：單次現金股利剛好 == 20,000 元仍扣補充保費（>= 閾值）。"""
    account_id = _seed_account(conn)
    shares = 10000
    # 2.0 * 10000 = 20000 == threshold
    _seed_position(conn, account_id, shares=shares, total_cost=Decimal("500000.00"))
    _insert_action(
        conn,
        ex_date=EX,
        cash_dividend=Decimal("2.000000"),
        pay_date=None,
    )

    _exec_ca(conn, EX)

    cash_rows = _ledger_rows(conn, account_id, "CASH_DIVIDEND")
    nhi_rows = _ledger_rows(conn, account_id, "NHI_SURCHARGE")
    assert len(cash_rows) == 1
    assert cash_rows[0]["amount"] == Decimal("20000.00")
    assert len(nhi_rows) == 1
    expected_nhi = (Decimal("20000.00") * NHI_RATE).quantize(Decimal("0.01"))
    assert nhi_rows[0]["amount"] == -expected_nhi


def test_stock_only_dividend_leaves_cash_balance_unchanged(conn):
    """股票股利不得影響交割餘額或可用現金（RESERVE/RESERVE_RELEASE 淨額為 0）。"""
    account_id = _seed_account(conn)
    _seed_position(conn, account_id, shares=1000, total_cost=Decimal("50000.00"))
    _insert_action(
        conn,
        ex_date=EX,
        stock_dividend_ratio=Decimal("0.10000000"),
        cash_dividend=None,
    )

    before = _cash_balance(conn, account_id)
    _exec_ca(conn, EX)
    after = _cash_balance(conn, account_id)

    assert after["settled_balance"] == before["settled_balance"]
    assert after["net_reserve"] == before["net_reserve"] == Decimal("0.00")
    assert after["available"] == before["available"]


def test_cash_dividend_below_threshold_no_nhi(conn):
    account_id = _seed_account(conn)
    shares = 1000
    # 5 * 1000 = 5000 < 20000
    _seed_position(conn, account_id, shares=shares, total_cost=Decimal("60000.00"))
    _insert_action(
        conn,
        ex_date=EX,
        cash_dividend=Decimal("5.000000"),
        pay_date=None,
    )

    _exec_ca(conn, EX)

    cash_rows = _ledger_rows(conn, account_id, "CASH_DIVIDEND")
    nhi_rows = _ledger_rows(conn, account_id, "NHI_SURCHARGE")
    assert len(cash_rows) == 1
    assert cash_rows[0]["amount"] == Decimal("5000.00")
    assert nhi_rows == []
    pos = _position(conn, account_id)
    assert pos["cumulative_dividend"] == Decimal("5000.00")


def test_process_corporate_actions_is_idempotent(conn):
    account_id = _seed_account(conn)
    shares = 1000
    total_cost = Decimal("40000.00")
    _seed_position(conn, account_id, shares=shares, total_cost=total_cost)
    _insert_action(
        conn,
        ex_date=EX,
        cash_dividend=Decimal("3.000000"),
        stock_dividend_ratio=Decimal("0.05000000"),
        pay_date=None,
    )

    _exec_ca(conn, EX)
    pos1 = _position(conn, account_id)
    cash1 = _ledger_rows(conn, account_id, "CASH_DIVIDEND")
    nhi1 = _ledger_rows(conn, account_id, "NHI_SURCHARGE")

    _exec_ca(conn, EX)
    pos2 = _position(conn, account_id)
    cash2 = _ledger_rows(conn, account_id, "CASH_DIVIDEND")
    nhi2 = _ledger_rows(conn, account_id, "NHI_SURCHARGE")

    assert pos2 == pos1
    assert cash2 == cash1
    assert nhi2 == nhi1
    assert pos1["shares"] == shares + 50
    assert pos1["total_cost"] == total_cost
    assert len(cash1) == 1
    assert cash1[0]["amount"] == Decimal("3000.00")
    assert nhi1 == []  # 3000 < 20000
