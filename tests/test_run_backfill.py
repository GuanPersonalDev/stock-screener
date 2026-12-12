"""run_backfill 單元測試：已完成日期不重抓，force 才重抓。"""
from datetime import date
from unittest.mock import MagicMock, call

from crawler.database_define import CrawlStatus
from crawler import run_backfill

START = date(2026, 10, 27)
END = date(2026, 10, 29)


def _repo_with_status(status_map: dict[date, str]) -> MagicMock:
    repo = MagicMock()

    def get_crawl_status(dataset: str, start: date, end: date) -> dict[date, str]:
        return {d: s for d, s in status_map.items() if start <= d <= end}

    repo.get_crawl_status.side_effect = get_crawl_status
    return repo


def test_run_backfill_skips_done_dates():
    repo = _repo_with_status(
        {
            date(2026, 10, 27): CrawlStatus.SUCCESS,
            date(2026, 10, 28): CrawlStatus.NO_DATA,
            # 10-29 沒有紀錄 → 要抓
        }
    )
    daily = MagicMock()

    run_backfill.run(START, END, force=False, repo=repo, daily_runner=daily)

    daily.assert_called_once_with(date(2026, 10, 29), client=None, repo=repo)


def test_run_backfill_force_reruns_all_dates():
    repo = _repo_with_status(
        {
            date(2026, 10, 27): CrawlStatus.SUCCESS,
            date(2026, 10, 28): CrawlStatus.NO_DATA,
            date(2026, 10, 29): CrawlStatus.SUCCESS,
        }
    )
    daily = MagicMock()

    run_backfill.run(START, END, force=True, repo=repo, daily_runner=daily)

    assert daily.call_args_list == [
        call(date(2026, 10, 27), client=None, repo=repo),
        call(date(2026, 10, 28), client=None, repo=repo),
        call(date(2026, 10, 29), client=None, repo=repo),
    ]


def test_run_backfill_retries_failed_dates():
    repo = _repo_with_status({date(2026, 10, 29): CrawlStatus.FAILED})
    daily = MagicMock()

    run_backfill.run(date(2026, 10, 29), date(2026, 10, 29), force=False, repo=repo, daily_runner=daily)

    daily.assert_called_once_with(date(2026, 10, 29), client=None, repo=repo)
