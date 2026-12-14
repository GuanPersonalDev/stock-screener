"""run_daily 單元測試：用假的 TwseClient / StockRepository，不連真實資料庫。"""
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from crawler.database_define import Col, CrawlStatus, EtlStatus, Market
from crawler import run_daily

TRADE_DATE = date(2026, 10, 29)
HOLIDAY = date(2026, 10, 25)


def _quote(stock_id: str = "2330", name: str = "台積電") -> dict:
    return {
        Col.STOCK_ID: stock_id,
        Col.STOCK_NAME: name,
        Col.TRADE_DATE: TRADE_DATE,
        Col.OPEN_PRICE: Decimal("1450"),
        Col.HIGH_PRICE: Decimal("1465"),
        Col.LOW_PRICE: Decimal("1440"),
        Col.CLOSE_PRICE: Decimal("1460"),
        Col.TRADE_VOLUME: 1000,
        Col.TRADE_VALUE: 1460000,
    }


def _valuation(stock_id: str = "2330") -> dict:
    return {
        Col.STOCK_ID: stock_id,
        Col.TRADE_DATE: TRADE_DATE,
        Col.PRICE_TO_EARNINGS_RATIO: Decimal("20"),
        Col.DIVIDEND_YIELD: Decimal("2.5"),
        Col.PRICE_TO_BOOK_RATIO: Decimal("5"),
    }


def _repo() -> MagicMock:
    repo = MagicMock()
    # transaction() 當 context manager 用
    repo.transaction.return_value.__enter__ = MagicMock(return_value=None)
    repo.transaction.return_value.__exit__ = MagicMock(return_value=False)
    repo.upsert_stocks.return_value = 1
    repo.upsert_daily_prices.return_value = 1
    repo.upsert_valuations.return_value = 1
    repo.upsert_calendar.return_value = 365
    repo.upsert_corporate_actions.return_value = 1
    return repo


def _calendar_row() -> dict:
    return {Col.CAL_DATE: TRADE_DATE, Col.IS_TRADING_DAY: True}


def _ca_row() -> dict:
    return {
        Col.STOCK_ID: "2330",
        Col.STOCK_NAME: "台積電",
        Col.EX_DATE: TRADE_DATE,
        Col.CASH_DIVIDEND: Decimal("5"),
        Col.STOCK_DIVIDEND_RATIO: None,
        Col.PAY_DATE: None,
    }


def test_run_daily_skips_non_trading_day():
    client = MagicMock()
    client.fetch_daily_quotes.return_value = []
    client.fetch_daily_valuations.return_value = []
    client.fetch_holidays.return_value = [_calendar_row()]
    client.fetch_corporate_actions.return_value = []
    repo = _repo()

    run_daily.run(HOLIDAY, client=client, repo=repo)

    client.fetch_daily_quotes.assert_called_once_with(HOLIDAY)
    client.fetch_daily_valuations.assert_called_once_with(HOLIDAY)
    client.fetch_holidays.assert_called_once_with(HOLIDAY.year)
    repo.upsert_calendar.assert_called_once()
    repo.upsert_daily_prices.assert_not_called()
    repo.upsert_valuations.assert_not_called()
    repo.mark_crawl_status.assert_any_call("daily_quotes", HOLIDAY, CrawlStatus.NO_DATA)
    repo.mark_crawl_status.assert_any_call("daily_valuations", HOLIDAY, CrawlStatus.NO_DATA)
    repo.write_etl_log.assert_called_once_with(HOLIDAY, EtlStatus.SKIPPED, 0, None)
    repo.run_daily_procedures.assert_not_called()


def test_run_daily_writes_quotes_and_valuations_in_one_transaction():
    client = MagicMock()
    client.fetch_daily_quotes.return_value = [_quote()]
    client.fetch_daily_valuations.return_value = [_valuation()]
    client.fetch_holidays.return_value = [_calendar_row()]
    client.fetch_corporate_actions.return_value = [_ca_row()]
    repo = _repo()

    run_daily.run(TRADE_DATE, client=client, repo=repo)

    repo.upsert_stocks.assert_called()
    stock_rows = repo.upsert_stocks.call_args_list[0].args[0]
    assert stock_rows[0][Col.STOCK_ID] == "2330"
    assert stock_rows[0][Col.MARKET] == Market.TWSE
    assert stock_rows[0][Col.SECURITY_TYPE] == "STOCK"

    repo.upsert_daily_prices.assert_called_once_with([_quote()])
    repo.upsert_valuations.assert_called_once_with([_valuation()])
    repo.upsert_calendar.assert_called_once_with([_calendar_row()])
    repo.upsert_corporate_actions.assert_called_once()
    ca_rows = repo.upsert_corporate_actions.call_args.args[0]
    assert ca_rows[0][Col.STOCK_ID] == "2330"
    assert Col.STOCK_NAME not in ca_rows[0]
    repo.mark_crawl_status.assert_any_call("daily_quotes", TRADE_DATE, CrawlStatus.SUCCESS)
    repo.mark_crawl_status.assert_any_call("daily_valuations", TRADE_DATE, CrawlStatus.SUCCESS)
    repo.run_daily_procedures.assert_called_once_with(TRADE_DATE)
    repo.write_etl_log.assert_called_once_with(TRADE_DATE, EtlStatus.SUCCESS, 2, None)
    # 市場寫入一筆交易 + SUCCESS etl_log 一筆
    assert repo.transaction.call_count == 2


def test_run_daily_marks_failed_in_separate_transaction_after_error():
    client = MagicMock()
    client.fetch_daily_quotes.return_value = [_quote()]
    client.fetch_daily_valuations.return_value = [_valuation()]
    client.fetch_holidays.return_value = []
    client.fetch_corporate_actions.return_value = []
    repo = _repo()
    repo.upsert_daily_prices.side_effect = RuntimeError("db down")

    with pytest.raises(RuntimeError, match="db down"):
        run_daily.run(TRADE_DATE, client=client, repo=repo)

    # 一次成功路徑交易失敗 rollback；另開一次寫 FAILED
    assert repo.transaction.call_count == 2
    repo.run_daily_procedures.assert_not_called()
    repo.mark_crawl_status.assert_any_call("daily_quotes", TRADE_DATE, CrawlStatus.FAILED)
    repo.mark_crawl_status.assert_any_call("daily_valuations", TRADE_DATE, CrawlStatus.FAILED)
    repo.write_etl_log.assert_called_with(TRADE_DATE, EtlStatus.FAILED, 0, "db down")
