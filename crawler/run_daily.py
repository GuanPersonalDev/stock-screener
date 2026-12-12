"""每日批次：抓 TWSE 資料 → 寫入 → 記 crawl_status 與 etl_log。

帳務預存程序（成交、交割等）到 M3 再接上。
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from crawler.cleaners import classify_security_type
from crawler.database_define import (
    Col,
    CrawlStatus,
    EtlStatus,
    Market,
)
from crawler.repository import StockRepository
from crawler.twse_client import TwseClient

DATASETS = ("daily_quotes", "daily_valuations")


def run(
    trade_date: date,
    *,
    client: TwseClient | None = None,
    repo: StockRepository | None = None,
) -> None:
    """抓並寫入當日市場資料；非交易日記 SKIPPED，不執行成交。"""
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

    if not quotes and not valuations:
        with repo.transaction():
            for dataset in DATASETS:
                repo.mark_crawl_status(dataset, trade_date, CrawlStatus.NO_DATA)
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
            repo.write_etl_log(
                trade_date,
                EtlStatus.SUCCESS,
                price_count + valuation_count,
                None,
            )
    except Exception as exc:
        # 失敗紀錄必須另開交易，否則會跟著 rollback 一起被撤回
        with repo.transaction():
            for dataset in DATASETS:
                repo.mark_crawl_status(dataset, trade_date, CrawlStatus.FAILED)
            repo.write_etl_log(trade_date, EtlStatus.FAILED, 0, str(exc))
        raise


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
