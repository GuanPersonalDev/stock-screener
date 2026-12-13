"""M3 帳務 DDL（Issue #13 / sql/ddl/010–019）整合測試。

確認資料表可重建、委託狀態與分錄類型 CHECK 會擋下非法值，
以及 stocks.security_type 已存在（Issue 清單「補上證券類別」）。
"""
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

DDL_DIR = Path(__file__).resolve().parents[1] / "sql" / "ddl"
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

EXPECTED_TABLES = [
    "trading_calendar",
    "tax_rates",
    "corporate_actions",
    "account",
    "watchlist",
    "orders",
    "trades",
    "cash_ledger",
    "positions",
    "nav_snapshots",
]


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


def _apply_ddl(conn) -> None:
    for name in DDL_FILES:
        for batch in _batches((DDL_DIR / name).read_text(encoding="utf-8")):
            with conn.cursor() as cur:
                cur.execute(batch)
    conn.commit()


def _purge_test_rows(conn) -> None:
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
            DELETE FROM dbo.watchlist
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
        cur.execute("DELETE FROM dbo.stocks WHERE stock_id LIKE N'ZZT%'")
    conn.commit()


@pytest.fixture
def conn():
    try:
        repo = StockRepository.from_env()
    except (pymssql.Error, KeyError) as exc:
        pytest.skip(f"無法連線資料庫：{type(exc).__name__}")
    connection = repo._conn
    _apply_ddl(connection)
    _purge_test_rows(connection)
    yield connection
    _purge_test_rows(connection)
    repo.close()


def test_m3_tables_exist(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT t.name
            FROM sys.tables AS t
            WHERE t.schema_id = SCHEMA_ID(N'dbo')
              AND t.name IN (
                    N'trading_calendar', N'tax_rates', N'corporate_actions',
                    N'account', N'watchlist', N'orders', N'trades',
                    N'cash_ledger', N'positions', N'nav_snapshots'
              )
            ORDER BY t.name
            """
        )
        names = [row[0] for row in cur.fetchall()]
    assert names == sorted(EXPECTED_TABLES)


def test_stocks_has_security_type(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT 1
            FROM sys.columns
            WHERE object_id = OBJECT_ID(N'dbo.stocks')
              AND name = N'security_type'
            """
        )
        assert cur.fetchone() is not None


def test_tax_rates_seeded(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT security_type, tax_rate
            FROM dbo.tax_rates
            ORDER BY security_type
            """
        )
        rows = {(r[0], float(r[1])) for r in cur.fetchall()}
    assert ("STOCK", 0.003) in rows
    assert ("ETF", 0.001) in rows
    assert ("BOND_ETF", 0.001) in rows


def test_order_status_check_rejects_illegal_value(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.account (account_name, initial_cash)
            OUTPUT INSERTED.account_id
            VALUES (N'ZZTEST-orders', 1000000)
            """
        )
        account_id = cur.fetchone()[0]
        cur.execute(
            """
            IF NOT EXISTS (SELECT 1 FROM dbo.stocks WHERE stock_id = N'ZZT01')
            INSERT INTO dbo.stocks (
                stock_id, stock_name, industry, market, security_type, listing_status
            ) VALUES (N'ZZT01', N'測試股', N'測試', N'TWSE', N'STOCK', N'LISTED')
            """
        )
    conn.commit()

    with pytest.raises(pymssql.Error):
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO dbo.orders (
                    account_id, stock_id, side, lots, status, placed_on, valid_for_date
                ) VALUES (%s, N'ZZT01', N'BUY', 1, N'OPEN', '2026-12-11', '2026-12-12')
                """,
                (account_id,),
            )
        conn.commit()
    conn.rollback()

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status, placed_on, valid_for_date
            ) VALUES (%s, N'ZZT01', N'BUY', 1, N'PENDING', '2026-12-11', '2026-12-12')
            """,
            (account_id,),
        )
    conn.commit()


def test_cash_ledger_entry_type_check_rejects_illegal_value(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.account (account_name, initial_cash)
            OUTPUT INSERTED.account_id
            VALUES (N'ZZTEST-ledger', 1000000)
            """
        )
        account_id = cur.fetchone()[0]
    conn.commit()

    with pytest.raises(pymssql.Error):
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO dbo.cash_ledger (
                    account_id, entry_type, amount, entry_date
                ) VALUES (%s, N'DEBIT', 100, '2026-12-12')
                """,
                (account_id,),
            )
        conn.commit()
    conn.rollback()

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.cash_ledger (
                account_id, entry_type, amount, entry_date, memo
            ) VALUES (%s, N'RESERVE', 1000, '2026-12-12', N'test reserve')
            """,
            (account_id,),
        )
    conn.commit()


def _seed_account_and_stock(conn, account_name: str) -> int:
    """建立 ZZTEST 帳戶與測試股，回傳 account_id。"""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.account (account_name, initial_cash)
            OUTPUT INSERTED.account_id
            VALUES (%s, 1000000)
            """,
            (account_name,),
        )
        account_id = cur.fetchone()[0]
        cur.execute(
            """
            IF NOT EXISTS (SELECT 1 FROM dbo.stocks WHERE stock_id = N'ZZT01')
            INSERT INTO dbo.stocks (
                stock_id, stock_name, industry, market, security_type, listing_status
            ) VALUES (N'ZZT01', N'測試股', N'測試', N'TWSE', N'STOCK', N'LISTED')
            """
        )
    conn.commit()
    return account_id


def test_trades_shares_must_be_whole_lots(conn):
    """CK_trades_shares：張數須為正且為 1000 股整數倍（台股整股規則）。"""
    account_id = _seed_account_and_stock(conn, "ZZTEST-trades")
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status, placed_on, valid_for_date
            )
            OUTPUT INSERTED.order_id
            VALUES (%s, N'ZZT01', N'BUY', 1, N'FILLED', '2026-12-11', '2026-12-12')
            """,
            (account_id,),
        )
        order_id = cur.fetchone()[0]
    conn.commit()

    # 非整股（1500 股）應被 CHECK 擋下
    with pytest.raises(pymssql.Error):
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO dbo.trades (
                    order_id, account_id, stock_id, side, trade_date,
                    shares, price, proceeds, commission
                ) VALUES (%s, %s, N'ZZT01', N'BUY', '2026-12-12', 1500, 10, 15000, 20)
                """,
                (order_id, account_id),
            )
        conn.commit()
    conn.rollback()

    # 整股（1000 股）可成功寫入
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.trades (
                order_id, account_id, stock_id, side, trade_date,
                shares, price, proceeds, commission
            ) VALUES (%s, %s, N'ZZT01', N'BUY', '2026-12-12', 1000, 10, 10000, 20)
            """,
            (order_id, account_id),
        )
    conn.commit()


def test_cash_ledger_reversal_offsets_to_zero(conn):
    """只新增的帳：記錯用沖正列（reverses_ledger_id + 反向 amount）抵銷，淨額歸零。"""
    account_id = _seed_account_and_stock(conn, "ZZTEST-reversal")

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.cash_ledger (account_id, entry_type, amount, entry_date, memo)
            OUTPUT INSERTED.ledger_id
            VALUES (%s, N'RESERVE', 1000, '2026-12-12', N'original reserve')
            """,
            (account_id,),
        )
        original_id = cur.fetchone()[0]
    conn.commit()

    # 沖正列：反向金額，透過 reverses_ledger_id 指向原列（自參考 FK）
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.cash_ledger (
                account_id, entry_type, amount, entry_date, reverses_ledger_id, memo
            ) VALUES (%s, N'RESERVE', -1000, '2026-12-12', %s, N'reversing entry')
            """,
            (account_id, original_id),
        )
    conn.commit()

    with conn.cursor() as cur:
        cur.execute(
            "SELECT SUM(amount) FROM dbo.cash_ledger WHERE account_id = %s",
            (account_id,),
        )
        net = cur.fetchone()[0]
    assert float(net) == 0.0


def test_ddl_reapply_is_idempotent(conn):
    """換機器可從頭重建：IF OBJECT_ID … IS NULL 與 MERGE seed 重跑不報錯、不重複。"""
    # conn fixture 已套用一次，這裡再套用一次應無例外
    _apply_ddl(conn)

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM dbo.tax_rates")
        assert cur.fetchone()[0] == 3  # seed 不因重跑而重複
