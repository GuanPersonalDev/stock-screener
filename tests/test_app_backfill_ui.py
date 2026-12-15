"""app.backfill_ui 觸及 DB 的函式單元測試：mock query／execute／Popen，不需 Docker。"""
from datetime import date
from unittest.mock import MagicMock, patch

import pandas as pd

from app import backfill_ui


def _df(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows)


def test_crawl_status_is_empty_true_when_no_rows():
    with patch.object(backfill_ui, "query", return_value=_df([])):
        assert backfill_ui.crawl_status_is_empty() is True


def test_crawl_status_is_empty_false_when_rows_exist():
    with patch.object(backfill_ui, "query", return_value=_df([{"x": 1}])):
        assert backfill_ui.crawl_status_is_empty() is False


def test_insert_backfill_request_writes_pending_with_flag():
    with patch.object(backfill_ui, "execute") as execute:
        backfill_ui.insert_backfill_request(
            date(2026, 1, 1), date(2026, 1, 7), force=True
        )

    sql, params = execute.call_args[0]
    assert "INSERT INTO dbo.backfill_requests" in sql
    assert "is_force_backfill" in sql and "status" in sql
    # (start, end, is_force_backfill=1, status='PENDING')
    assert params == ("2026-01-01", "2026-01-07", 1, "PENDING")


def test_insert_backfill_request_default_not_force():
    with patch.object(backfill_ui, "execute") as execute:
        backfill_ui.insert_backfill_request(date(2026, 1, 1), date(2026, 1, 7))

    _sql, params = execute.call_args[0]
    assert params == ("2026-01-01", "2026-01-07", 0, "PENDING")


def test_ensure_default_account_returns_existing_without_insert():
    """已有非暫時帳戶時，回傳既有 id 且不得再 INSERT（否則違反單一帳戶簡化）。"""
    existing = _df([{"account_id": 7}])
    with patch.object(backfill_ui, "query", return_value=existing) as query, \
            patch.object(backfill_ui, "execute") as execute:
        result = backfill_ui.ensure_default_account()

    assert result == 7
    execute.assert_not_called()
    query.assert_called_once()  # 只查既有，不做建立後的回查


def test_ensure_default_account_creates_when_none_exists():
    # 第一次查：無帳戶；INSERT 後第二次查：回新 id
    query = MagicMock(side_effect=[_df([]), _df([{"account_id": 42}])])
    with patch.object(backfill_ui, "query", query), \
            patch.object(backfill_ui, "execute") as execute:
        result = backfill_ui.ensure_default_account(
            account_name="模擬帳戶", initial_cash=1_000_000.0
        )

    assert result == 42
    execute.assert_called_once()
    sql, params = execute.call_args[0]
    assert "INSERT INTO dbo.account" in sql
    assert "is_temporary" in sql
    assert params == ("模擬帳戶", 1_000_000.0)


def test_ensure_default_account_returns_none_when_insert_not_visible():
    query = MagicMock(side_effect=[_df([]), _df([])])
    with patch.object(backfill_ui, "query", query), \
            patch.object(backfill_ui, "execute"):
        assert backfill_ui.ensure_default_account() is None


def test_launch_backfill_spawns_detached_subprocess_with_argv():
    fake_proc = MagicMock()
    with patch.object(backfill_ui.subprocess, "Popen", return_value=fake_proc) as popen:
        proc = backfill_ui.launch_backfill(date(2026, 1, 1), date(2026, 1, 7))

    assert proc is fake_proc
    argv = popen.call_args[0][0]
    assert argv[1:5] == ["-m", "crawler.run_backfill", "--start", "2026-01-01"]
    assert "2026-01-07" in argv
    assert "--force" not in argv
    kwargs = popen.call_args[1]
    assert kwargs["start_new_session"] is True  # 背景、脫離父行程
