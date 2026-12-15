"""首次設定流程（app.backfill_ui）對 Docker SQL Server 的整合測試。

連不上就 skip。測試自我清理：不留下任何非暫時帳戶或測試 backfill 列，
以免污染共用 DB 而破壞「單一非暫時帳戶」的預存程序測試。
"""
from datetime import date

import pymssql
import pytest

from app import backfill_ui, db

TEST_ACCOUNT_NAME = "ZZTEST-SETUP"
TEST_START = date(1990, 1, 1)
TEST_END = date(1990, 1, 7)


def _cleanup() -> None:
    conn = db._connect()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM dbo.account WHERE account_name = %s", (TEST_ACCOUNT_NAME,)
            )
            cur.execute(
                "DELETE FROM dbo.backfill_requests "
                "WHERE start_date = %s AND end_date = %s",
                (TEST_START.isoformat(), TEST_END.isoformat()),
            )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
def clean_db():
    try:
        conn = db._connect()
    except (pymssql.Error, KeyError) as exc:
        pytest.skip(f"無法連線資料庫：{type(exc).__name__}")
    conn.close()
    _cleanup()
    yield
    _cleanup()


def test_insert_backfill_request_persists_pending_row(clean_db):
    backfill_ui.insert_backfill_request(TEST_START, TEST_END, force=True)

    rows = db.query(
        "SELECT start_date, end_date, is_force_backfill, status "
        "FROM dbo.backfill_requests "
        "WHERE start_date = %(s)s AND end_date = %(e)s",
        {"s": TEST_START.isoformat(), "e": TEST_END.isoformat()},
    )
    assert len(rows) == 1
    row = rows.iloc[0]
    assert str(row["status"]) == "PENDING"
    assert int(row["is_force_backfill"]) == 1


def test_ensure_default_account_is_idempotent(clean_db):
    """無非暫時帳戶時建立一筆；再次呼叫回傳同一 id、不重複建立。"""
    existing = db.query(
        "SELECT account_id FROM dbo.account WHERE is_temporary = 0"
    )
    if not existing.empty:
        # 共用 DB 已有真實非暫時帳戶：只驗證「回傳既有、不新增」且不破壞資料。
        before = len(existing)
        got = backfill_ui.ensure_default_account(account_name=TEST_ACCOUNT_NAME)
        after = db.query("SELECT account_id FROM dbo.account WHERE is_temporary = 0")
        assert got in set(int(x) for x in existing["account_id"])
        assert len(after) == before
        return

    first = backfill_ui.ensure_default_account(account_name=TEST_ACCOUNT_NAME)
    second = backfill_ui.ensure_default_account(account_name=TEST_ACCOUNT_NAME)
    assert first is not None
    assert first == second

    non_temp = db.query(
        "SELECT account_id, is_temporary FROM dbo.account WHERE is_temporary = 0"
    )
    assert len(non_temp) == 1  # 單一非暫時帳戶的刻意簡化
    assert int(non_temp.iloc[0]["account_id"]) == first
