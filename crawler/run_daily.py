"""每日批次：抓 TWSE 資料 → 寫入 → M3 帳務預存程序 → 記 crawl_status 與 etl_log。"""
from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

from crawler.cleaners import classify_security_type
from crawler.database_define import (
    Col,
    CorporateActions,
    CrawlStatus,
    EtlStatus,
    Market,
)
from crawler.repository import StockRepository
from crawler.twse_client import TwseClient

DATASETS = ("daily_quotes", "daily_valuations")
# 除權息預告表涵蓋近期與即將發生的事件；每日批次抓前後各約一季
CA_LOOKBACK_DAYS = 90
CA_LOOKAHEAD_DAYS = 90


def run(
    trade_date: date,
    *,
    client: TwseClient | None = None,
    repo: StockRepository | None = None,
) -> None:
    """依序：抓並寫入當日資料、結算、除權息、成交、淨值快照、（月初）手續費月退、寫 etl_log。"""
    client = client or TwseClient()
    owns_repo = repo is None
    repo = repo or StockRepository.from_env()
    try:
        _run(trade_date, client=client, repo=repo)
    finally:
        if owns_repo:
            repo.close()


def _run(trade_date: date, *, client: TwseClient, repo: StockRepository) -> None:
    # HTTP 放在交易外；寫入才進 transaction
    quotes = client.fetch_daily_quotes(trade_date)
    valuations = client.fetch_daily_valuations(trade_date)
    calendar_rows = client.fetch_holidays(trade_date.year)
    ca_rows = client.fetch_corporate_actions(
        trade_date - timedelta(days=CA_LOOKBACK_DAYS),
        trade_date + timedelta(days=CA_LOOKAHEAD_DAYS),
    )

    if not quotes and not valuations:
        with repo.transaction():
            for dataset in DATASETS:
                repo.mark_crawl_status(dataset, trade_date, CrawlStatus.NO_DATA)
            repo.upsert_calendar(calendar_rows)
            _upsert_corporate_actions(repo, ca_rows)
            repo.write_etl_log(trade_date, EtlStatus.SKIPPED, 0, None)
        return

    try:
        with repo.transaction():
            stock_rows = [
                {
                    Col.STOCK_ID: row[Col.STOCK_ID],
                    Col.STOCK_NAME: row[Col.STOCK_NAME],
                    Col.MARKET: Market.TWSE,
                    Col.SECURITY_TYPE: classify_security_type(row[Col.STOCK_ID]),
                }
                for row in quotes
            ]
            repo.upsert_stocks(stock_rows)
            price_count = repo.upsert_daily_prices(quotes)
            valuation_count = repo.upsert_valuations(valuations)
            repo.upsert_calendar(calendar_rows)
            _upsert_corporate_actions(repo, ca_rows)
            repo.mark_crawl_status(
                "daily_quotes",
                trade_date,
                CrawlStatus.SUCCESS if quotes else CrawlStatus.NO_DATA,
            )
            repo.mark_crawl_status(
                "daily_valuations",
                trade_date,
                CrawlStatus.SUCCESS if valuations else CrawlStatus.NO_DATA,
            )
            load_count = price_count + valuation_count

        # 市場資料已提交後再跑帳務 SP（各自有交易）；成功才寫 etl_log
        repo.run_daily_procedures(trade_date)

        with repo.transaction():
            repo.write_etl_log(trade_date, EtlStatus.SUCCESS, load_count, None)
    except Exception as exc:
        # 失敗紀錄必須另開交易，否則會跟著 rollback 一起被撤回
        with repo.transaction():
            for dataset in DATASETS:
                repo.mark_crawl_status(dataset, trade_date, CrawlStatus.FAILED)
            repo.write_etl_log(trade_date, EtlStatus.FAILED, 0, str(exc))
        raise


def _upsert_corporate_actions(repo: StockRepository, ca_rows: list[dict]) -> int:
    """先寫入股票 stub（滿足 FK），再 MERGE 除權息列。"""
    if not ca_rows:
        return 0
    stock_rows = [
        {
            Col.STOCK_ID: row[Col.STOCK_ID],
            Col.STOCK_NAME: row[Col.STOCK_NAME],
            Col.MARKET: Market.TWSE,
            Col.SECURITY_TYPE: classify_security_type(row[Col.STOCK_ID]),
        }
        for row in ca_rows
    ]
    repo.upsert_stocks(stock_rows)
    action_rows = [
        {col: row[col] for col in CorporateActions.UPSERT_COLUMNS}
        for row in ca_rows
    ]
    return repo.upsert_corporate_actions(action_rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TWSE 每日批次寫入 StockLab")
    parser.add_argument(
        "--date",
        type=date.fromisoformat,
        default=date.today(),
        help="交易日 YYYY-MM-DD（預設今天）",
    )
    args = parser.parse_args(argv)
    run(args.date)
    return 0


if __name__ == "__main__":
    sys.exit(main())
