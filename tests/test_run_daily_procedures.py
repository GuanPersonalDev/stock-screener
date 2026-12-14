"""StockRepository.run_daily_procedures 單元測試：驗證 §4.1 呼叫順序。"""
from datetime import date
from unittest.mock import MagicMock, call, patch

from crawler.repository import StockRepository


def test_run_daily_procedures_order_without_rebate():
    conn = MagicMock()
    cur = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    conn.cursor.return_value.__exit__.return_value = False

    repo = StockRepository(conn)
    trade_date = date(2026, 10, 29)

    with patch.object(repo, "is_first_trading_day_of_month", return_value=False):
        repo.run_daily_procedures(trade_date)

    assert cur.execute.call_args_list == [
        call("EXEC dbo.usp_settle @date = %s", (trade_date,)),
        call("EXEC dbo.usp_process_corporate_actions @date = %s", (trade_date,)),
        call("EXEC dbo.usp_fill_pending_orders @trade_date = %s", (trade_date,)),
        call("EXEC dbo.usp_take_nav_snapshot @trade_date = %s", (trade_date,)),
    ]
    conn.commit.assert_called_once()


def test_run_daily_procedures_runs_rebate_on_first_trading_day():
    conn = MagicMock()
    cur = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    conn.cursor.return_value.__exit__.return_value = False

    repo = StockRepository(conn)
    trade_date = date(2026, 11, 2)  # assume first trading day of November
    prior = date(2026, 10, 1)

    with patch.object(repo, "is_first_trading_day_of_month", return_value=True):
        repo.run_daily_procedures(trade_date)

    assert cur.execute.call_args_list[-1] == call(
        "EXEC dbo.usp_monthly_fee_rebate @month = %s",
        (prior,),
    )
