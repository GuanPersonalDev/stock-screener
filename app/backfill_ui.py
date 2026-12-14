"""首次設定頁的純函式：補抓區間與背景啟動 CLI（不 import crawler）。"""
from __future__ import annotations

import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from app.db import execute, query

__all__ = [
    "BACKFILL_PRESETS",
    "DEFAULT_INITIAL_CASH",
    "backfill_argv",
    "crawl_status_is_empty",
    "ensure_default_account",
    "insert_backfill_request",
    "launch_backfill",
    "resolve_backfill_range",
]

BACKFILL_PRESETS = ("1 週", "1 個月", "1 年", "3 年", "自訂起日")
DEFAULT_INITIAL_CASH = 1_000_000.00
_REPO_ROOT = Path(__file__).resolve().parents[1]


def resolve_backfill_range(
    preset: str,
    *,
    today: date | None = None,
    custom_start: date | None = None,
) -> tuple[date, date]:
    """依預設選項算出 [start, end]；end 為 today。"""
    end = today or date.today()
    if preset == "1 週":
        return end - timedelta(days=7), end
    if preset == "1 個月":
        return end - timedelta(days=30), end
    if preset == "1 年":
        return end - timedelta(days=365), end
    if preset == "3 年":
        return end - timedelta(days=365 * 3), end
    if preset == "自訂起日":
        if custom_start is None:
            raise ValueError("自訂起日必須指定起始日期")
        if custom_start > end:
            raise ValueError("自訂起日不可晚於今天")
        return custom_start, end
    raise ValueError(f"未知的補抓範圍: {preset!r}")


def backfill_argv(
    *,
    start: date,
    end: date,
    force: bool = False,
    python_exe: str | None = None,
) -> list[str]:
    argv = [
        python_exe or sys.executable,
        "-m",
        "crawler.run_backfill",
        "--start",
        start.isoformat(),
        "--end",
        end.isoformat(),
    ]
    if force:
        argv.append("--force")
    return argv


def crawl_status_is_empty() -> bool:
    df = query("SELECT TOP (1) 1 AS x FROM dbo.crawl_status")
    return df.empty


def insert_backfill_request(start: date, end: date, *, force: bool = False) -> None:
    execute(
        "INSERT INTO dbo.backfill_requests "
        "(start_date, end_date, is_force_backfill, status) "
        "VALUES (%s, %s, %s, %s)",
        (start.isoformat(), end.isoformat(), 1 if force else 0, "PENDING"),
    )


def launch_backfill(start: date, end: date, *, force: bool = False) -> subprocess.Popen:
    """以 subprocess 背景啟動補抓；不 import crawler。"""
    return subprocess.Popen(
        backfill_argv(start=start, end=end, force=force),
        cwd=str(_REPO_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def ensure_default_account(
    *,
    account_name: str = "模擬帳戶",
    initial_cash: float = DEFAULT_INITIAL_CASH,
) -> int | None:
    """若尚無非暫時帳戶則建立一筆，回傳 account_id；已存在則回傳既有 id。"""
    existing = query(
        "SELECT account_id FROM dbo.account WHERE is_temporary = 0"
    )
    if not existing.empty:
        return int(existing.iloc[0]["account_id"])

    execute(
        "INSERT INTO dbo.account (account_name, initial_cash, is_temporary) "
        "VALUES (%s, %s, 0)",
        (account_name, initial_cash),
    )
    created = query(
        "SELECT TOP (1) account_id FROM dbo.account "
        "WHERE is_temporary = 0 ORDER BY account_id DESC"
    )
    if created.empty:
        return None
    return int(created.iloc[0]["account_id"])
