"""usp_place_order / usp_cancel_order（Issue #15）整合測試。

連 Docker SQL Server；連不上就 skip。用 ZZTEST 帳戶與遠古交易日造可控資料。
"""
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

DDL_DIR = Path(__file__).resolve().parents[1] / "sql" / "ddl"
PROC_DIR = Path(__file__).resolve().parents[1] / "sql" / "procedures"
PLACE_PROC = PROC_DIR / "usp_place_order.sql"
CANCEL_PROC = PROC_DIR / "usp_cancel_order.sql"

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

STOCK_ID = "ZZT15"
TODAY = date(1999, 6, 1)
NEXT_DAY = date(1999, 6, 2)
CLOSE = Decimal("100.00")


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
        cur.execute("DELETE FROM dbo.daily_prices WHERE stock_id = %s", (STOCK_ID,))
        cur.execute("DELETE FROM dbo.stocks WHERE stock_id = %s", (STOCK_ID,))
        cur.execute(
            "DELETE FROM dbo.trading_calendar WHERE cal_date IN (%s, %s, %s)",
            (TODAY - timedelta(days=1), TODAY, NEXT_DAY),
        )
    conn.commit()


def _seed_market(conn) -> int:
    """建立股票、收盤、交易日曆、帳戶；回傳 account_id。"""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.stocks (
                stock_id, stock_name, industry, market, security_type, listing_status
            ) VALUES (%s, N'測試股15', N'測試', N'TWSE', N'STOCK', N'LISTED')
            """,
            (STOCK_ID,),
        )
        for d, is_td in (
            (TODAY - timedelta(days=1), 0),
            (TODAY, 1),
            (NEXT_DAY, 1),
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
        cur.execute(
            """
            INSERT INTO dbo.daily_prices (
                stock_id, trade_date, open_price, high_price, low_price,
                close_price, trade_volume, trade_value
            ) VALUES (%s, %s, %s, %s, %s, %s, 1000, 100000)
            """,
            (STOCK_ID, TODAY, CLOSE, CLOSE, CLOSE, CLOSE),
        )
        cur.execute(
            """
            INSERT INTO dbo.account (
                account_name, initial_cash, fee_rate, fee_discount, min_fee, is_temporary
            ) VALUES (N'ZZTEST-15', %s, 0.001425, 1.0000, 20.00, 0)
            """,
            (Decimal("1000000.00"),),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        account_id = int(cur.fetchone()[0])
    conn.commit()
    return account_id


def _exec_proc(conn, sql: str, params: tuple = ()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        try:
            row = cur.fetchone()
        except pymssql.OperationalError:
            row = None
        cols = [d[0] for d in (cur.description or [])]
    conn.commit()
    if row is None:
        return {}
    return dict(zip(cols, row))


def _available(conn, account_id: int) -> Decimal:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT initial_cash FROM dbo.account WHERE account_id = %s",
            (account_id,),
        )
        initial = Decimal(str(cur.fetchone()[0]))
        cur.execute(
            """
            SELECT
                COALESCE(SUM(CASE
                    WHEN entry_type IN (
                        N'SETTLEMENT', N'FEE_REBATE', N'CASH_DIVIDEND', N'NHI_SURCHARGE'
                    ) THEN amount END), 0),
                COALESCE(SUM(CASE WHEN entry_type = N'RESERVE' THEN amount END), 0)
                    - COALESCE(SUM(CASE
                        WHEN entry_type = N'RESERVE_RELEASE' THEN amount END), 0)
            FROM dbo.cash_ledger
            WHERE account_id = %s
            """,
            (account_id,),
        )
        settled_delta, net_reserve = cur.fetchone()
        cur.execute(
            """
            SELECT COALESCE(SUM(l.amount), 0)
            FROM dbo.cash_ledger AS l
            WHERE l.account_id = %s
              AND l.entry_type = N'SELL_RECEIVABLE'
              AND NOT EXISTS (
                    SELECT 1 FROM dbo.cash_ledger AS s
                    WHERE s.entry_type = N'SETTLEMENT'
                      AND s.related_trade_id = l.related_trade_id
              )
            """,
            (account_id,),
        )
        receivable = cur.fetchone()[0]
        cur.execute(
            """
            SELECT COALESCE(SUM(l.amount), 0)
            FROM dbo.cash_ledger AS l
            WHERE l.account_id = %s
              AND l.entry_type = N'BUY_PAYABLE'
              AND NOT EXISTS (
                    SELECT 1 FROM dbo.cash_ledger AS s
                    WHERE s.entry_type = N'SETTLEMENT'
                      AND s.related_trade_id = l.related_trade_id
              )
            """,
            (account_id,),
        )
        payable = cur.fetchone()[0]
    return (
        initial
        + Decimal(str(settled_delta))
        + Decimal(str(receivable))
        - Decimal(str(payable))
        - Decimal(str(net_reserve))
    )


@pytest.fixture
def conn():
    try:
        repo = StockRepository.from_env()
    except (pymssql.Error, KeyError) as exc:
        pytest.skip(f"無法連線資料庫：{type(exc).__name__}")
    connection = repo._conn
    for name in DDL_FILES:
        _apply_sql(connection, DDL_DIR / name)
    _purge(connection)
    yield connection
    _purge(connection)
    repo.close()


@pytest.fixture
def setup_procs(conn):
    _apply_sql(conn, PLACE_PROC)
    _apply_sql(conn, CANCEL_PROC)


@pytest.fixture
def account_id(conn, setup_procs):
    return _seed_market(conn)


def test_place_order_rejects_non_positive_lots(conn, account_id):
    result = _exec_proc(
        conn,
        "EXEC dbo.usp_place_order @stock_id=%s, @side=%s, @lots=%s",
        (STOCK_ID, "BUY", 0),
    )
    assert result.get("ok") in (0, False)
    assert result.get("order_id") is None
    assert result.get("reject_reason")

    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM dbo.orders WHERE account_id = %s",
            (account_id,),
        )
        assert cur.fetchone()[0] == 0


def test_place_order_rejects_insufficient_funds(conn, account_id):
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE dbo.account SET initial_cash = %s WHERE account_id = %s",
            (Decimal("100.00"), account_id),
        )
    conn.commit()

    result = _exec_proc(
        conn,
        "EXEC dbo.usp_place_order @stock_id=%s, @side=%s, @lots=%s",
        (STOCK_ID, "BUY", 1),
    )
    assert result.get("ok") in (0, False)
    assert "額度" in str(result.get("reject_reason") or "") or "資金" in str(
        result.get("reject_reason") or ""
    )

    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM dbo.orders WHERE account_id = %s",
            (account_id,),
        )
        assert cur.fetchone()[0] == 0
        cur.execute(
            "SELECT COUNT(*) FROM dbo.cash_ledger WHERE account_id = %s",
            (account_id,),
        )
        assert cur.fetchone()[0] == 0


def test_cancel_order_releases_reserve(conn, account_id):
    before = _available(conn, account_id)
    placed = _exec_proc(
        conn,
        "EXEC dbo.usp_place_order @stock_id=%s, @side=%s, @lots=%s",
        (STOCK_ID, "BUY", 1),
    )
    assert placed.get("ok") in (1, True)
    order_id = placed["order_id"]
    after_place = _available(conn, account_id)
    assert after_place < before

    cancelled = _exec_proc(
        conn,
        "EXEC dbo.usp_cancel_order @order_id=%s",
        (order_id,),
    )
    assert cancelled.get("ok") in (1, True)
    after_cancel = _available(conn, account_id)
    assert after_cancel == before

    with conn.cursor() as cur:
        cur.execute(
            "SELECT status FROM dbo.orders WHERE order_id = %s",
            (order_id,),
        )
        assert cur.fetchone()[0] == "CANCELLED"
        cur.execute(
            """
            SELECT entry_type, amount FROM dbo.cash_ledger
            WHERE related_order_id = %s
            ORDER BY ledger_id
            """,
            (order_id,),
        )
        rows = cur.fetchall()
        assert rows[0][0] == "RESERVE"
        assert rows[1][0] == "RESERVE_RELEASE"
        assert rows[0][1] == rows[1][1]


def test_place_order_rejects_day_trade_sell(conn, account_id):
    with conn.cursor() as cur:
        # 開盤前持有 0；今天剛買進 1000 股（已入 positions）
        cur.execute(
            """
            INSERT INTO dbo.positions (
                account_id, stock_id, shares, total_cost, avg_cost
            ) VALUES (%s, %s, 1000, 100000, 100)
            """,
            (account_id, STOCK_ID),
        )
        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status,
                placed_on, valid_for_date, reserve_amount, placed_at
            ) VALUES (
                %s, %s, N'BUY', 1, N'FILLED',
                %s, %s, NULL, SYSUTCDATETIME()
            )
            """,
            (account_id, STOCK_ID, TODAY - timedelta(days=1), TODAY),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        buy_order_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.trades (
                order_id, account_id, stock_id, side, trade_date,
                shares, price, proceeds, commission, tax
            ) VALUES (
                %s, %s, %s, N'BUY', %s,
                1000, 100, 100000, 142, 0
            )
            """,
            (buy_order_id, account_id, STOCK_ID, TODAY),
        )
    conn.commit()

    result = _exec_proc(
        conn,
        "EXEC dbo.usp_place_order @stock_id=%s, @side=%s, @lots=%s",
        (STOCK_ID, "SELL", 1),
    )
    assert result.get("ok") in (0, False)
    reason = str(result.get("reject_reason") or "")
    assert "當沖" in reason or "可賣" in reason


def test_place_order_rejects_invalid_side(conn, account_id):
    result = _exec_proc(
        conn,
        "EXEC dbo.usp_place_order @stock_id=%s, @side=%s, @lots=%s",
        (STOCK_ID, "HOLD", 1),
    )
    assert result.get("ok") in (0, False)
    assert result.get("order_id") is None
    assert "BUY" in str(result.get("reject_reason") or "")

    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM dbo.orders WHERE account_id = %s",
            (account_id,),
        )
        assert cur.fetchone()[0] == 0


def test_place_order_rejects_unknown_stock(conn, account_id):
    result = _exec_proc(
        conn,
        "EXEC dbo.usp_place_order @stock_id=%s, @side=%s, @lots=%s",
        ("NOPE9", "BUY", 1),
    )
    assert result.get("ok") in (0, False)
    assert result.get("order_id") is None
    assert "不存在" in str(result.get("reject_reason") or "")


def test_place_buy_order_success_reserves_exact_amount(conn, account_id):
    before = _available(conn, account_id)
    result = _exec_proc(
        conn,
        "EXEC dbo.usp_place_order @stock_id=%s, @side=%s, @lots=%s",
        (STOCK_ID, "BUY", 1),
    )
    assert result.get("ok") in (1, True)
    order_id = result["order_id"]

    # close(100) * 1.1 * 1000 = 110000 名目；手續費 floor(110000*0.001425)=156
    expected_reserve = Decimal("110156.00")

    with conn.cursor() as cur:
        cur.execute(
            "SELECT status, reserve_amount, lots, valid_for_date, placed_on "
            "FROM dbo.orders WHERE order_id = %s",
            (order_id,),
        )
        status, reserve_amount, lots, valid_for_date, placed_on = cur.fetchone()
        assert status == "PENDING"
        assert Decimal(str(reserve_amount)) == expected_reserve
        assert lots == 1
        # 委託掛在下一交易日，不是下單當日
        assert valid_for_date > placed_on

        cur.execute(
            "SELECT entry_type, amount FROM dbo.cash_ledger "
            "WHERE related_order_id = %s",
            (order_id,),
        )
        rows = cur.fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "RESERVE"
        assert Decimal(str(rows[0][1])) == expected_reserve

    after = _available(conn, account_id)
    assert before - after == expected_reserve


def test_place_sell_order_success_when_holding(conn, account_id):
    # 開盤前即持有 1000 股，今日未買進 → 可賣 1000，非當沖
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.positions (
                account_id, stock_id, shares, total_cost, avg_cost
            ) VALUES (%s, %s, 1000, 90000, 90)
            """,
            (account_id, STOCK_ID),
        )
    conn.commit()

    result = _exec_proc(
        conn,
        "EXEC dbo.usp_place_order @stock_id=%s, @side=%s, @lots=%s",
        (STOCK_ID, "SELL", 1),
    )
    assert result.get("ok") in (1, True)
    order_id = result["order_id"]

    with conn.cursor() as cur:
        cur.execute(
            "SELECT status, side, reserve_amount FROM dbo.orders WHERE order_id = %s",
            (order_id,),
        )
        status, side, reserve_amount = cur.fetchone()
        assert status == "PENDING"
        assert side == "SELL"
        assert reserve_amount is None
        # 賣單不圈存
        cur.execute(
            "SELECT COUNT(*) FROM dbo.cash_ledger WHERE related_order_id = %s",
            (order_id,),
        )
        assert cur.fetchone()[0] == 0


def test_cancel_rejects_unknown_order(conn, account_id):
    result = _exec_proc(
        conn,
        "EXEC dbo.usp_cancel_order @order_id=%s",
        (987654321,),
    )
    assert result.get("ok") in (0, False)
    assert "不存在" in str(result.get("reject_reason") or "")


def test_cancel_twice_does_not_double_release(conn, account_id):
    before = _available(conn, account_id)
    placed = _exec_proc(
        conn,
        "EXEC dbo.usp_place_order @stock_id=%s, @side=%s, @lots=%s",
        (STOCK_ID, "BUY", 1),
    )
    order_id = placed["order_id"]

    first = _exec_proc(
        conn, "EXEC dbo.usp_cancel_order @order_id=%s", (order_id,)
    )
    assert first.get("ok") in (1, True)

    second = _exec_proc(
        conn, "EXEC dbo.usp_cancel_order @order_id=%s", (order_id,)
    )
    assert second.get("ok") in (0, False)
    assert "PENDING" in str(second.get("reject_reason") or "")

    # 只釋放一次，可用額度剛好回到原點
    assert _available(conn, account_id) == before
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM dbo.cash_ledger "
            "WHERE related_order_id = %s AND entry_type = N'RESERVE_RELEASE'",
            (order_id,),
        )
        assert cur.fetchone()[0] == 1
