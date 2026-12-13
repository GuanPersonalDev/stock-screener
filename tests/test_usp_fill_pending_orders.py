"""usp_fill_pending_orders（Issue #16）整合測試。

連 Docker SQL Server；連不上就 skip。用 ZZTEST 帳戶與遠古交易日造可控資料。
"""
from datetime import date
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

DDL_DIR = Path(__file__).resolve().parents[1] / "sql" / "ddl"
PROC_DIR = Path(__file__).resolve().parents[1] / "sql" / "procedures"
PLACE_PROC = PROC_DIR / "usp_place_order.sql"
FILL_PROC = PROC_DIR / "usp_fill_pending_orders.sql"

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

STOCK_A = "ZZT16"
STOCK_B = "ZZT16B"
# placed_on / fill day / T+1 / T+2
DAY0 = date(1999, 7, 1)
DAY1 = date(1999, 7, 2)  # valid_for / trade_date
DAY2 = date(1999, 7, 5)  # next trading day after weekend gap
DAY3 = date(1999, 7, 6)  # T+2 from DAY1
DAY4 = date(1999, 7, 7)  # T+2 from DAY2
DAY5 = date(1999, 7, 8)  # T+2 from DAY3
CLOSE = Decimal("100.00")
OPEN = Decimal("100.00")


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
        for sid in (STOCK_A, STOCK_B):
            cur.execute("DELETE FROM dbo.daily_prices WHERE stock_id = %s", (sid,))
            cur.execute("DELETE FROM dbo.stocks WHERE stock_id = %s", (sid,))
        for d in (
            DAY0,
            DAY1,
            DAY2,
            DAY3,
            DAY4,
            DAY5,
            date(1999, 7, 3),
            date(1999, 7, 4),
        ):
            cur.execute("DELETE FROM dbo.trading_calendar WHERE cal_date = %s", (d,))
    conn.commit()


def _seed_calendar(conn) -> None:
    with conn.cursor() as cur:
        for d, is_td in (
            (DAY0, 1),
            (DAY1, 1),
            (date(1999, 7, 3), 0),  # Sat
            (date(1999, 7, 4), 0),  # Sun
            (DAY2, 1),
            (DAY3, 1),
            (DAY4, 1),
            (DAY5, 1),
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


def _seed_stock(conn, stock_id: str, name: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.stocks (
                stock_id, stock_name, industry, market, security_type, listing_status
            ) VALUES (%s, %s, N'測試', N'TWSE', N'STOCK', N'LISTED')
            """,
            (stock_id, name),
        )
        cur.execute(
            """
            INSERT INTO dbo.daily_prices (
                stock_id, trade_date, open_price, high_price, low_price,
                close_price, trade_volume, trade_value
            ) VALUES (%s, %s, %s, %s, %s, %s, 1000, 100000)
            """,
            (stock_id, DAY0, CLOSE, CLOSE, CLOSE, CLOSE),
        )
    conn.commit()


def _seed_account(conn, initial_cash: Decimal = Decimal("1000000.00")) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO dbo.account (
                account_name, initial_cash, fee_rate, fee_discount, min_fee, is_temporary
            ) VALUES (N'ZZTEST-16', %s, 0.001425, 1.0000, 20.00, 0)
            """,
            (initial_cash,),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        account_id = int(cur.fetchone()[0])
    conn.commit()
    return account_id


def _insert_open(conn, stock_id: str, trade_date: date, open_price: Decimal) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            IF EXISTS (
                SELECT 1 FROM dbo.daily_prices
                WHERE stock_id = %s AND trade_date = %s
            )
                UPDATE dbo.daily_prices
                SET open_price = %s, high_price = %s, low_price = %s, close_price = %s
                WHERE stock_id = %s AND trade_date = %s
            ELSE
                INSERT INTO dbo.daily_prices (
                    stock_id, trade_date, open_price, high_price, low_price,
                    close_price, trade_volume, trade_value
                ) VALUES (%s, %s, %s, %s, %s, %s, 1000, 100000)
            """,
            (
                stock_id,
                trade_date,
                open_price,
                open_price,
                open_price,
                open_price,
                stock_id,
                trade_date,
                stock_id,
                trade_date,
                open_price,
                open_price,
                open_price,
                open_price,
            ),
        )
    conn.commit()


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


def _place_buy(conn, stock_id: str, lots: int = 1) -> int:
    result = _exec_proc(
        conn,
        "EXEC dbo.usp_place_order @stock_id=%s, @side=%s, @lots=%s",
        (stock_id, "BUY", lots),
    )
    assert result.get("ok") in (1, True), result
    return int(result["order_id"])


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
    _apply_sql(conn, FILL_PROC)


@pytest.fixture
def account_id(conn, setup_procs):
    _seed_calendar(conn)
    _seed_stock(conn, STOCK_A, "測試股16A")
    return _seed_account(conn)


def test_fee_and_tax_floor_buy_and_sell(conn, account_id):
    """手續費與證交稅取 floor；買一手 / 賣一手手算對齊。"""
    # 先建立持股：直接灌 positions，再開賣單（避免依賴成交鏈）
    buy_id = _place_buy(conn, STOCK_A, 1)
    _insert_open(conn, STOCK_A, DAY1, OPEN)
    _exec_proc(conn, "EXEC dbo.usp_fill_pending_orders @trade_date=%s", (DAY1,))

    # 買：價金 100000；手續費 floor(100000*0.001425)=142；稅 0
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT shares, price, proceeds, commission, tax, side
            FROM dbo.trades WHERE order_id = %s
            """,
            (buy_id,),
        )
        shares, price, proceeds, commission, tax, side = cur.fetchone()
        assert side == "BUY"
        assert shares == 1000
        assert Decimal(str(price)) == OPEN
        assert Decimal(str(proceeds)) == Decimal("100000.00")
        assert Decimal(str(commission)) == Decimal("142.00")
        assert Decimal(str(tax)) == Decimal("0.00")

        cur.execute(
            """
            SELECT entry_type, amount, settle_date
            FROM dbo.cash_ledger
            WHERE related_trade_id = (
                SELECT trade_id FROM dbo.trades WHERE order_id = %s
            )
            ORDER BY ledger_id
            """,
            (buy_id,),
        )
        ledger = cur.fetchall()
        types = [r[0] for r in ledger]
        assert "BUY_PAYABLE" in types
        payable = next(r for r in ledger if r[0] == "BUY_PAYABLE")
        assert Decimal(str(payable[1])) == Decimal("100142.00")
        assert payable[2] == DAY3  # T+2 營業日（跳過週末）

        cur.execute(
            "SELECT shares, total_cost, avg_cost FROM dbo.positions "
            "WHERE account_id = %s AND stock_id = %s",
            (account_id, STOCK_A),
        )
        pos_shares, total_cost, avg_cost = cur.fetchone()
        assert pos_shares == 1000
        assert Decimal(str(total_cost)) == Decimal("100142.00")
        assert Decimal(str(avg_cost)) == Decimal("100.142000")

    # 賣單：開盤前持股已在，下賣單 → 成交
    with conn.cursor() as cur:
        # place_order 用最新收盤日當 placed_on；補 DAY1 收盤讓 valid_for=DAY2
        cur.execute(
            """
            UPDATE dbo.daily_prices
            SET close_price = %s
            WHERE stock_id = %s AND trade_date = %s
            """,
            (OPEN, STOCK_A, DAY1),
        )
        # 讓下一交易日為 DAY2
        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status,
                placed_on, valid_for_date, reserve_amount, placed_at
            ) VALUES (
                %s, %s, N'SELL', 1, N'PENDING',
                %s, %s, NULL, DATEADD(SECOND, 1, SYSUTCDATETIME())
            )
            """,
            (account_id, STOCK_A, DAY1, DAY2),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        sell_id = int(cur.fetchone()[0])
    conn.commit()

    _insert_open(conn, STOCK_A, DAY2, OPEN)
    _exec_proc(conn, "EXEC dbo.usp_fill_pending_orders @trade_date=%s", (DAY2,))

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT shares, proceeds, commission, tax, side
            FROM dbo.trades WHERE order_id = %s
            """,
            (sell_id,),
        )
        shares, proceeds, commission, tax, side = cur.fetchone()
        assert side == "SELL"
        assert shares == 1000
        assert Decimal(str(proceeds)) == Decimal("100000.00")
        assert Decimal(str(commission)) == Decimal("142.00")
        # 證交稅 floor(100000 * 0.003) = 300
        assert Decimal(str(tax)) == Decimal("300.00")

        cur.execute(
            """
            SELECT entry_type, amount FROM dbo.cash_ledger
            WHERE related_trade_id = (
                SELECT trade_id FROM dbo.trades WHERE order_id = %s
            )
            """,
            (sell_id,),
        )
        rows = cur.fetchall()
        assert any(r[0] == "SELL_RECEIVABLE" for r in rows)
        recv = next(r for r in rows if r[0] == "SELL_RECEIVABLE")
        # 100000 - 142 - 300 = 99558
        assert Decimal(str(recv[1])) == Decimal("99558.00")


def test_fill_order_expired_when_no_open_price(conn, account_id):
    """停牌無開盤價 → EXPIRED，圈存釋放。"""
    before = _available(conn, account_id)
    order_id = _place_buy(conn, STOCK_A, 1)
    after_place = _available(conn, account_id)
    assert after_place < before

    # 故意不寫 DAY1 開盤價
    _exec_proc(conn, "EXEC dbo.usp_fill_pending_orders @trade_date=%s", (DAY1,))

    with conn.cursor() as cur:
        cur.execute(
            "SELECT status, reject_reason FROM dbo.orders WHERE order_id = %s",
            (order_id,),
        )
        status, reason = cur.fetchone()
        assert status == "EXPIRED"
        assert reason

        cur.execute(
            "SELECT COUNT(*) FROM dbo.trades WHERE order_id = %s",
            (order_id,),
        )
        assert cur.fetchone()[0] == 0

        cur.execute(
            """
            SELECT entry_type FROM dbo.cash_ledger
            WHERE related_order_id = %s
            ORDER BY ledger_id
            """,
            (order_id,),
        )
        types = [r[0] for r in cur.fetchall()]
        assert types == ["RESERVE", "RESERVE_RELEASE"]

    assert _available(conn, account_id) == before


def test_fill_rejects_when_notional_exceeds_available_plus_reserve(conn, account_id):
    """開盤價遠高於圈存（無漲跌幅限制情境）→ REJECTED 並釋放圈存。"""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE dbo.account SET initial_cash = %s WHERE account_id = %s",
            (Decimal("120000.00"), account_id),
        )
    conn.commit()

    before = _available(conn, account_id)
    order_id = _place_buy(conn, STOCK_A, 1)

    # 開盤 150 → 價金+手續費 ≈ 150213 > 可用+圈存(=120000)
    _insert_open(conn, STOCK_A, DAY1, Decimal("150.00"))
    _exec_proc(conn, "EXEC dbo.usp_fill_pending_orders @trade_date=%s", (DAY1,))

    with conn.cursor() as cur:
        cur.execute(
            "SELECT status, reject_reason FROM dbo.orders WHERE order_id = %s",
            (order_id,),
        )
        status, reason = cur.fetchone()
        assert status == "REJECTED"
        assert reason
        cur.execute(
            "SELECT COUNT(*) FROM dbo.trades WHERE order_id = %s",
            (order_id,),
        )
        assert cur.fetchone()[0] == 0
        cur.execute(
            """
            SELECT COUNT(*) FROM dbo.cash_ledger
            WHERE related_order_id = %s AND entry_type = N'RESERVE_RELEASE'
            """,
            (order_id,),
        )
        assert cur.fetchone()[0] == 1

    assert _available(conn, account_id) == before


def test_one_failure_does_not_block_other_orders(conn, account_id):
    """單筆失敗不影響同日其他委託成交。"""
    _seed_stock(conn, STOCK_B, "測試股16B")

    # A：有開盤 → 應成交；B：無開盤 → EXPIRED
    order_a = _place_buy(conn, STOCK_A, 1)
    order_b = _place_buy(conn, STOCK_B, 1)
    _insert_open(conn, STOCK_A, DAY1, OPEN)
    # STOCK_B 不寫開盤

    _exec_proc(conn, "EXEC dbo.usp_fill_pending_orders @trade_date=%s", (DAY1,))

    with conn.cursor() as cur:
        cur.execute(
            "SELECT status FROM dbo.orders WHERE order_id = %s",
            (order_a,),
        )
        assert cur.fetchone()[0] == "FILLED"
        cur.execute(
            "SELECT status FROM dbo.orders WHERE order_id = %s",
            (order_b,),
        )
        assert cur.fetchone()[0] == "EXPIRED"
        cur.execute(
            "SELECT COUNT(*) FROM dbo.trades WHERE order_id = %s",
            (order_a,),
        )
        assert cur.fetchone()[0] == 1
        cur.execute(
            "SELECT COUNT(*) FROM dbo.trades WHERE order_id = %s",
            (order_b,),
        )
        assert cur.fetchone()[0] == 0


def test_moving_avg_cost_buy_updates_sell_unchanged(conn, account_id):
    """買進更新移動平均；賣出後平均成本不變。"""
    order_buy = _place_buy(conn, STOCK_A, 1)
    _insert_open(conn, STOCK_A, DAY1, OPEN)
    _exec_proc(conn, "EXEC dbo.usp_fill_pending_orders @trade_date=%s", (DAY1,))

    with conn.cursor() as cur:
        cur.execute(
            "SELECT avg_cost, shares, total_cost FROM dbo.positions "
            "WHERE account_id = %s AND stock_id = %s",
            (account_id, STOCK_A),
        )
        avg_after_buy, shares_buy, total_buy = cur.fetchone()
        avg_after_buy = Decimal(str(avg_after_buy))
        assert shares_buy == 1000
        assert Decimal(str(total_buy)) == Decimal("100142.00")
        assert avg_after_buy == Decimal("100.142000")

        # 再買 1 張：開盤 110，valid_for DAY2
        reserve_notional = Decimal("110") * Decimal("1.1") * 1000
        est_fee = max(
            Decimal("20"),
            (reserve_notional * Decimal("0.001425")).to_integral_value(
                rounding=ROUND_DOWN
            ),
        )
        reserve_amt = reserve_notional + est_fee
        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status,
                placed_on, valid_for_date, reserve_amount, placed_at
            ) VALUES (
                %s, %s, N'BUY', 1, N'PENDING',
                %s, %s, %s, DATEADD(SECOND, 1, SYSUTCDATETIME())
            )
            """,
            (account_id, STOCK_A, DAY1, DAY2, reserve_amt),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        buy2_id = int(cur.fetchone()[0])
        cur.execute(
            """
            INSERT INTO dbo.cash_ledger (
                account_id, entry_type, amount, entry_date, related_order_id, memo
            ) VALUES (%s, N'RESERVE', %s, %s, %s, N'測試圈存')
            """,
            (account_id, reserve_amt, DAY1, buy2_id),
        )
    conn.commit()

    _insert_open(conn, STOCK_A, DAY2, Decimal("110.00"))
    _exec_proc(conn, "EXEC dbo.usp_fill_pending_orders @trade_date=%s", (DAY2,))

    with conn.cursor() as cur:
        cur.execute(
            "SELECT shares, total_cost, avg_cost FROM dbo.positions "
            "WHERE account_id = %s AND stock_id = %s",
            (account_id, STOCK_A),
        )
        shares, total_cost, avg_cost = cur.fetchone()
        # 第二筆：價金 110000 + floor(110000*0.001425)=156 → 110156
        assert shares == 2000
        assert Decimal(str(total_cost)) == Decimal("210298.00")
        assert Decimal(str(avg_cost)) == Decimal("105.149000")
        avg_before_sell = Decimal(str(avg_cost))

        # 賣 1 張 @ 105
        cur.execute(
            """
            INSERT INTO dbo.orders (
                account_id, stock_id, side, lots, status,
                placed_on, valid_for_date, reserve_amount, placed_at
            ) VALUES (
                %s, %s, N'SELL', 1, N'PENDING',
                %s, %s, NULL, DATEADD(SECOND, 2, SYSUTCDATETIME())
            )
            """,
            (account_id, STOCK_A, DAY2, DAY3),
        )
        cur.execute("SELECT SCOPE_IDENTITY()")
        sell_id = int(cur.fetchone()[0])
    conn.commit()

    _insert_open(conn, STOCK_A, DAY3, Decimal("105.00"))
    _exec_proc(conn, "EXEC dbo.usp_fill_pending_orders @trade_date=%s", (DAY3,))

    with conn.cursor() as cur:
        cur.execute(
            "SELECT status FROM dbo.orders WHERE order_id = %s",
            (sell_id,),
        )
        assert cur.fetchone()[0] == "FILLED"
        cur.execute(
            "SELECT shares, total_cost, avg_cost FROM dbo.positions "
            "WHERE account_id = %s AND stock_id = %s",
            (account_id, STOCK_A),
        )
        shares, total_cost, avg_cost = cur.fetchone()
        assert shares == 1000
        assert Decimal(str(avg_cost)) == avg_before_sell
        assert Decimal(str(total_cost)) == avg_before_sell * 1000


def test_min_fee_applied_on_small_notional(conn, account_id):
    """價金夠小時手續費落在最低 20 元。"""
    with conn.cursor() as cur:
        # close 很低以便圈存成功；fill 開盤也低
        cur.execute(
            """
            UPDATE dbo.daily_prices
            SET open_price = 1, high_price = 1, low_price = 1, close_price = 1
            WHERE stock_id = %s AND trade_date = %s
            """,
            (STOCK_A, DAY0),
        )
    conn.commit()

    order_id = _place_buy(conn, STOCK_A, 1)
    _insert_open(conn, STOCK_A, DAY1, Decimal("1.00"))
    _exec_proc(conn, "EXEC dbo.usp_fill_pending_orders @trade_date=%s", (DAY1,))

    with conn.cursor() as cur:
        cur.execute(
            "SELECT proceeds, commission FROM dbo.trades WHERE order_id = %s",
            (order_id,),
        )
        proceeds, commission = cur.fetchone()
        assert Decimal(str(proceeds)) == Decimal("1000.00")
        # floor(1000*0.001425)=1 < 20 → min_fee
        assert Decimal(str(commission)) == Decimal("20.00")


def test_rerun_same_day_is_idempotent(conn, account_id):
    """同一天重跑：已 FILLED 不再重複成交。"""
    order_id = _place_buy(conn, STOCK_A, 1)
    _insert_open(conn, STOCK_A, DAY1, OPEN)
    _exec_proc(conn, "EXEC dbo.usp_fill_pending_orders @trade_date=%s", (DAY1,))
    _exec_proc(conn, "EXEC dbo.usp_fill_pending_orders @trade_date=%s", (DAY1,))

    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM dbo.trades WHERE order_id = %s",
            (order_id,),
        )
        assert cur.fetchone()[0] == 1
        cur.execute(
            """
            SELECT COUNT(*) FROM dbo.cash_ledger
            WHERE related_order_id = %s AND entry_type = N'RESERVE_RELEASE'
            """,
            (order_id,),
        )
        assert cur.fetchone()[0] == 1
