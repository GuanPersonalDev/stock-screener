"""視窗函數查詢（Issue #8 / sql/queries/window_functions.sql）的整合測試。

連 Docker 裡的真實 SQL Server，連不上就 skip。用 ZZTEST 開頭的代號與遠古交易日
造出可控資料，驗證日報酬率（LAG）、最新一筆（ROW_NUMBER）、每日／產業排名。
setup／teardown 都會清掉 ZZTEST 資料，避免污染真實資料集。
"""
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pymssql
import pytest

from crawler.repository import StockRepository

D = [date(1999, 2, 1) + timedelta(days=i) for i in range(3)]  # 3 個連續日
LIKE = "ZZTEST%"
SQL_PATH = Path(__file__).resolve().parents[1] / "sql" / "queries" / "window_functions.sql"


def _purge(conn) -> None:
    with conn.cursor() as cur:
        for table in ("daily_prices", "daily_valuations", "stocks"):
            cur.execute(f"DELETE FROM dbo.{table} WHERE stock_id LIKE %s", (LIKE,))
    conn.commit()


@pytest.fixture
def conn():
    try:
        repo = StockRepository.from_env()
    except (pymssql.Error, KeyError) as exc:
        pytest.skip(f"無法連線資料庫：{type(exc).__name__}")
    connection = repo._conn
    _purge(connection)
    yield connection
    _purge(connection)
    repo.close()


@pytest.fixture
def run(conn):
    def _run(sql: str, params: tuple = ()):
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()

    return _run


def _insert_stock(conn, stock_id: str, industry: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.stocks "
            "(stock_id, stock_name, industry, market, security_type, listing_status) "
            "VALUES (%s, N'測試', %s, 'TWSE', 'STOCK', 'LISTED')",
            (stock_id, industry),
        )
    conn.commit()


def _insert_price(conn, stock_id: str, trade_date: date, close_price) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dbo.daily_prices "
            "(stock_id, trade_date, close_price, trade_volume, trade_value) "
            "VALUES (%s, %s, %s, 0, 0)",
            (stock_id, trade_date, close_price),
        )
    conn.commit()


@pytest.fixture
def seeded(conn):
    """三檔股票、兩個產業、三個交易日，手算報酬率可控。

    ZZTESTA 半導體：100 → 110（+10%）→ 121（+10%）
    ZZTESTB 半導體：200 → 190（-5%） → 209（+10%）
    ZZTESTC 金融：  50  → 55（+10%） → 44（-20%）
    """
    _insert_stock(conn, "ZZTESTA", "半導體")
    _insert_stock(conn, "ZZTESTB", "半導體")
    _insert_stock(conn, "ZZTESTC", "金融")
    prices = {
        "ZZTESTA": [Decimal("100.00"), Decimal("110.00"), Decimal("121.00")],
        "ZZTESTB": [Decimal("200.00"), Decimal("190.00"), Decimal("209.00")],
        "ZZTESTC": [Decimal("50.00"), Decimal("55.00"), Decimal("44.00")],
    }
    for sid, closes in prices.items():
        for trade_date, close in zip(D, closes):
            _insert_price(conn, sid, trade_date, close)


def test_window_functions_sql_file_exists():
    assert SQL_PATH.is_file(), f"缺少 {SQL_PATH}"


def test_daily_return_uses_lag_and_matches_hand_calc(run, seeded):
    rows = run(
        """
        WITH with_prev AS (
            SELECT
                stock_id,
                trade_date,
                close_price,
                LAG(close_price) OVER (
                    PARTITION BY stock_id ORDER BY trade_date
                ) AS prev_close
            FROM dbo.daily_prices
            WHERE stock_id LIKE %s
        )
        SELECT
            stock_id,
            trade_date,
            prev_close,
            close_price,
            CAST(
                ROUND(100.0 * (close_price - prev_close) / prev_close, 2)
                AS DECIMAL(10, 2)
            ) AS daily_return_pct
        FROM with_prev
        WHERE prev_close IS NOT NULL
        ORDER BY stock_id, trade_date
        """,
        (LIKE,),
    )
    by_key = {(r[0], r[1]): r for r in rows}
    assert by_key[("ZZTESTA", D[1])][4] == Decimal("10.00")
    assert by_key[("ZZTESTA", D[2])][4] == Decimal("10.00")
    assert by_key[("ZZTESTB", D[1])][4] == Decimal("-5.00")
    assert by_key[("ZZTESTB", D[2])][4] == Decimal("10.00")
    assert by_key[("ZZTESTC", D[1])][4] == Decimal("10.00")
    assert by_key[("ZZTESTC", D[2])][4] == Decimal("-20.00")
    # 第一個交易日沒有前一日，不應出現
    assert ("ZZTESTA", D[0]) not in by_key


def test_latest_row_uses_row_number_eq_1(run, seeded):
    rows = run(
        """
        WITH ranked AS (
            SELECT
                stock_id,
                trade_date,
                close_price,
                ROW_NUMBER() OVER (
                    PARTITION BY stock_id ORDER BY trade_date DESC
                ) AS rn
            FROM dbo.daily_prices
            WHERE stock_id LIKE %s
        )
        SELECT stock_id, trade_date, close_price
        FROM ranked
        WHERE rn = 1
        ORDER BY stock_id
        """,
        (LIKE,),
    )
    assert rows == [
        ("ZZTESTA", D[2], Decimal("121.00")),
        ("ZZTESTB", D[2], Decimal("209.00")),
        ("ZZTESTC", D[2], Decimal("44.00")),
    ]


def test_daily_top10_gainers_partition_by_trade_date(run, seeded):
    """每天依漲幅排名；同分時 ROW_NUMBER 仍給唯一序，RANK 會跳號。"""
    rows = run(
        """
        WITH with_ret AS (
            SELECT
                p.stock_id,
                p.trade_date,
                s.industry,
                CAST(
                    ROUND(
                        100.0 * (
                            p.close_price
                            - LAG(p.close_price) OVER (
                                PARTITION BY p.stock_id ORDER BY p.trade_date
                            )
                        ) / LAG(p.close_price) OVER (
                            PARTITION BY p.stock_id ORDER BY p.trade_date
                        ),
                        2
                    ) AS DECIMAL(10, 2)
                ) AS daily_return_pct
            FROM dbo.daily_prices AS p
            INNER JOIN dbo.stocks AS s ON s.stock_id = p.stock_id
            WHERE p.stock_id LIKE %s
        ),
        ranked AS (
            SELECT
                *,
                ROW_NUMBER() OVER (
                    PARTITION BY trade_date
                    ORDER BY daily_return_pct DESC, stock_id
                ) AS gain_rank
            FROM with_ret
            WHERE daily_return_pct IS NOT NULL
        )
        SELECT stock_id, trade_date, daily_return_pct, gain_rank
        FROM ranked
        WHERE gain_rank <= 10
        ORDER BY trade_date, gain_rank
        """,
        (LIKE,),
    )
    day1 = [r for r in rows if r[1] == D[1]]
    day2 = [r for r in rows if r[1] == D[2]]
    # D[1]：A +10%、C +10%、B -5% → A、C 並列最高（stock_id 打破平手）
    assert day1[0][0] == "ZZTESTA" and day1[0][2] == Decimal("10.00")
    assert day1[1][0] == "ZZTESTC" and day1[1][2] == Decimal("10.00")
    assert day1[2][0] == "ZZTESTB" and day1[2][2] == Decimal("-5.00")
    # D[2]：A/B +10%、C -20%
    assert day2[0][0] == "ZZTESTA"
    assert day2[1][0] == "ZZTESTB"
    assert day2[2][0] == "ZZTESTC" and day2[2][2] == Decimal("-20.00")


def test_industry_top_gainer_partition_by_date_and_industry(run, seeded):
    rows = run(
        """
        WITH with_ret AS (
            SELECT
                p.stock_id,
                p.trade_date,
                s.industry,
                CAST(
                    ROUND(
                        100.0 * (
                            p.close_price
                            - LAG(p.close_price) OVER (
                                PARTITION BY p.stock_id ORDER BY p.trade_date
                            )
                        ) / LAG(p.close_price) OVER (
                            PARTITION BY p.stock_id ORDER BY p.trade_date
                        ),
                        2
                    ) AS DECIMAL(10, 2)
                ) AS daily_return_pct
            FROM dbo.daily_prices AS p
            INNER JOIN dbo.stocks AS s ON s.stock_id = p.stock_id
            WHERE p.stock_id LIKE %s
        ),
        ranked AS (
            SELECT
                *,
                ROW_NUMBER() OVER (
                    PARTITION BY trade_date, industry
                    ORDER BY daily_return_pct DESC, stock_id
                ) AS industry_rank
            FROM with_ret
            WHERE daily_return_pct IS NOT NULL
        )
        SELECT stock_id, trade_date, industry, daily_return_pct
        FROM ranked
        WHERE industry_rank = 1
        ORDER BY trade_date, industry
        """,
        (LIKE,),
    )
    assert rows == [
        ("ZZTESTA", D[1], "半導體", Decimal("10.00")),
        ("ZZTESTC", D[1], "金融", Decimal("10.00")),
        ("ZZTESTA", D[2], "半導體", Decimal("10.00")),
        ("ZZTESTC", D[2], "金融", Decimal("-20.00")),
    ]


def test_rank_vs_dense_rank_vs_row_number_on_ties(run, seeded):
    """同分時：ROW_NUMBER 唯一序、RANK 跳號、DENSE_RANK 不跳號。"""
    rows = run(
        """
        WITH with_ret AS (
            SELECT
                p.stock_id,
                p.trade_date,
                CAST(
                    ROUND(
                        100.0 * (
                            p.close_price
                            - LAG(p.close_price) OVER (
                                PARTITION BY p.stock_id ORDER BY p.trade_date
                            )
                        ) / NULLIF(
                            LAG(p.close_price) OVER (
                                PARTITION BY p.stock_id ORDER BY p.trade_date
                            ),
                            0
                        ),
                        2
                    ) AS DECIMAL(10, 2)
                ) AS daily_return_pct
            FROM dbo.daily_prices AS p
            WHERE p.stock_id LIKE %s
        )
        SELECT
            stock_id,
            daily_return_pct,
            ROW_NUMBER() OVER (ORDER BY daily_return_pct DESC, stock_id) AS rn,
            RANK() OVER (ORDER BY daily_return_pct DESC) AS rk,
            DENSE_RANK() OVER (ORDER BY daily_return_pct DESC) AS dr
        FROM with_ret
        WHERE daily_return_pct IS NOT NULL
          AND trade_date = %s
        ORDER BY daily_return_pct DESC, stock_id
        """,
        (LIKE, D[1]),
    )
    # A、C 皆 +10%；B -5%
    assert rows[0][0] == "ZZTESTA" and rows[0][2:] == (1, 1, 1)
    assert rows[1][0] == "ZZTESTC" and rows[1][2:] == (2, 1, 1)  # RANK 同分同名次
    assert rows[2][0] == "ZZTESTB" and rows[2][2:] == (3, 3, 2)  # RANK 跳到 3；DENSE 為 2
