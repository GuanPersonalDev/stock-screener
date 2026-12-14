"""app.db 單元測試：mock pymssql，不需 Docker。"""
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest


def test_query_returns_dataframe_with_column_names():
    from app import db

    cursor = MagicMock()
    cursor.description = (("stock_id",), ("close_price",))
    cursor.fetchall.return_value = [("2330", 100.0), ("2317", 50.0)]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    conn.cursor.return_value.__exit__.return_value = False

    with patch.object(db, "_connect", return_value=conn):
        result = db.query(
            "SELECT stock_id, close_price FROM dbo.vw_stock_latest_metrics"
        )

    assert isinstance(result, pd.DataFrame)
    assert list(result.columns) == ["stock_id", "close_price"]
    assert result.shape == (2, 2)
    cursor.execute.assert_called_once()
    conn.close.assert_called_once()


def test_query_passes_dict_params():
    from app import db

    cursor = MagicMock()
    cursor.description = (("stock_id",),)
    cursor.fetchall.return_value = [("2330",)]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    conn.cursor.return_value.__exit__.return_value = False

    with patch.object(db, "_connect", return_value=conn):
        db.query(
            "SELECT stock_id FROM dbo.vw_stock_ohlc WHERE stock_id = %(stock_id)s",
            {"stock_id": "2330"},
        )

    args, _kwargs = cursor.execute.call_args
    assert args[0].startswith("SELECT")
    assert args[1] == {"stock_id": "2330"}


def test_execute_procedure_builds_exec_and_returns_dataframe():
    from app import db

    cursor = MagicMock()
    cursor.description = (("stock_id",), ("dividend_yield",))
    cursor.fetchall.return_value = [("2330", 4.5)]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    conn.cursor.return_value.__exit__.return_value = False

    with patch.object(db, "_connect", return_value=conn):
        result = db.execute_procedure(
            "usp_screen_stocks",
            {
                "max_pe": 15,
                "min_yield": 4,
                "above_ma20": None,
                "min_avg_volume": None,
            },
        )

    assert isinstance(result, pd.DataFrame)
    assert list(result.columns) == ["stock_id", "dividend_yield"]
    sql, params = cursor.execute.call_args[0]
    assert "EXEC dbo.usp_screen_stocks" in sql
    assert "@max_pe" in sql and "@min_yield" in sql
    assert params == (15, 4, None, None)


def test_public_api_is_query_execute_procedure_and_execute():
    from app import db

    assert set(db.__all__) == {"query", "execute_procedure", "execute"}


def test_execute_procedure_commits():
    """pymssql 預設非 autocommit；寫入型 SP 需 conn.commit 才會持久化。"""
    from app import db

    cursor = MagicMock()
    cursor.description = (("ok",),)
    cursor.fetchall.return_value = [(1,)]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    conn.cursor.return_value.__exit__.return_value = False

    with patch.object(db, "_connect", return_value=conn):
        db.execute_procedure("usp_place_order", {"stock_id": "2330", "side": "BUY", "lots": 1})

    conn.commit.assert_called_once()
    conn.close.assert_called_once()


def test_execute_runs_sql_commits_and_returns_rowcount():
    from app import db

    cursor = MagicMock()
    cursor.rowcount = 1
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    conn.cursor.return_value.__exit__.return_value = False

    with patch.object(db, "_connect", return_value=conn):
        n = db.execute(
            "INSERT INTO dbo.backfill_requests "
            "(start_date, end_date, status) VALUES (%s, %s, %s)",
            ("2026-01-01", "2026-01-07", "PENDING"),
        )

    assert n == 1
    args, _kwargs = cursor.execute.call_args
    assert "INSERT INTO dbo.backfill_requests" in args[0]
    assert args[1] == ("2026-01-01", "2026-01-07", "PENDING")
    conn.commit.assert_called_once()
    conn.close.assert_called_once()


def test_query_empty_result_has_columns():
    from app import db

    cursor = MagicMock()
    cursor.description = (("stock_id",), ("ma_5",))
    cursor.fetchall.return_value = []
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    conn.cursor.return_value.__exit__.return_value = False

    with patch.object(db, "_connect", return_value=conn):
        result = db.query("SELECT stock_id, ma_5 FROM dbo.vw_stock_ohlc WHERE 1=0")

    assert list(result.columns) == ["stock_id", "ma_5"]
    assert result.empty


@pytest.mark.parametrize(
    "bad_name",
    ["usp_screen_stocks; DROP TABLE stocks", "dbo.usp_x", "usp x", "usp-screen"],
)
def test_execute_procedure_rejects_illegal_name(bad_name):
    """程序名只允許英數與底線，阻擋夾帶 SQL／跨 schema。"""
    from app import db

    # 連線不應被建立就先被擋下
    with patch.object(db, "_connect", side_effect=AssertionError("不該連線")):
        with pytest.raises(ValueError):
            db.execute_procedure(bad_name, {"max_pe": 15})


def test_execute_procedure_empty_params_has_no_trailing_space():
    """無參數時 EXEC 不留尾端空白。"""
    from app import db

    cursor = MagicMock()
    cursor.description = (("ok",),)
    cursor.fetchall.return_value = [(1,)]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cursor
    conn.cursor.return_value.__exit__.return_value = False

    with patch.object(db, "_connect", return_value=conn):
        db.execute_procedure("usp_take_nav_snapshot", {})

    sql, params = cursor.execute.call_args[0]
    assert sql == "EXEC dbo.usp_take_nav_snapshot"
    assert params == ()
    conn.close.assert_called_once()
