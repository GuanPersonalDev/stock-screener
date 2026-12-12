"""補抓：只抓 crawl_status 尚未 SUCCESS／NO_DATA 的日期；--force 才全部重抓。"""
from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from datetime import date, timedelta

from crawler.database_define import CrawlStatus
from crawler.repository import StockRepository
from crawler.run_daily import run as run_daily
from crawler.twse_client import TwseClient

# 以行情資料集為準判斷某日是否已完成（與 valuations 同日寫入）
PRIMARY_DATASET = "daily_quotes"
DONE_STATUSES = frozenset({CrawlStatus.SUCCESS, CrawlStatus.NO_DATA})


def run(
    start: date,
    end: date,
    force: bool = False,
    *,
    client: TwseClient | None = None,
    repo: StockRepository | None = None,
    daily_runner: Callable[..., None] | None = None,
) -> None:
    if end < start:
        raise ValueError(f"end {end} 早於 start {start}")

    owns_repo = repo is None
    repo = repo or StockRepository.from_env()
    daily = daily_runner or run_daily
    try:
        status = {} if force else repo.get_crawl_status(PRIMARY_DATASET, start, end)
        current = start
        while current <= end:
            if force or status.get(current) not in DONE_STATUSES:
                daily(current, client=client, repo=repo)
            current += timedelta(days=1)
    finally:
        if owns_repo:
            repo.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="補抓缺漏的 TWSE 日期區間")
    parser.add_argument("--start", type=date.fromisoformat, required=True, help="起日 YYYY-MM-DD")
    parser.add_argument("--end", type=date.fromisoformat, required=True, help="迄日 YYYY-MM-DD")
    parser.add_argument(
        "--force",
        action="store_true",
        help="忽略 crawl_status，區間內全部重抓",
    )
    args = parser.parse_args(argv)
    run(args.start, args.end, force=args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
