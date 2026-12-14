"""首次設定：補抓範圍 → backfill_requests → 背景 run_backfill；顯示 crawl_status 進度。"""
from __future__ import annotations

from datetime import date

import streamlit as st

from app.backfill_ui import (
    BACKFILL_PRESETS,
    DEFAULT_INITIAL_CASH,
    crawl_status_is_empty,
    ensure_default_account,
    insert_backfill_request,
    launch_backfill,
    resolve_backfill_range,
)
from app.db import query

st.title("首次設定")
st.caption(
    "補抓歷史行情。回測至少需要 1 年資料；3 年約需 2 小時。"
    " 已爬過的日期不會重爬。"
)

try:
    empty = crawl_status_is_empty()
except Exception as exc:  # noqa: BLE001
    st.error(f"無法讀取 crawl_status：{exc}", title="資料庫連線失敗")
    st.stop()

if empty:
    st.warning("目前尚無 crawl_status 資料，請先選擇補抓範圍送出。")
else:
    st.info("已有爬取紀錄。仍可隨時補抓更早的區間。")

st.subheader("模擬帳戶")
try:
    accounts = query(
        "SELECT account_id, account_name, initial_cash "
        "FROM dbo.account WHERE is_temporary = 0"
    )
except Exception as exc:  # noqa: BLE001
    st.error(f"無法讀取帳戶：{exc}")
    accounts = None

if accounts is not None and accounts.empty:
    st.caption(f"尚無模擬帳戶。送出補抓時會建立預設帳戶（初始資金 {DEFAULT_INITIAL_CASH:,.0f}）。")
elif accounts is not None:
    st.dataframe(accounts, alt="非暫時模擬帳戶列表", hide_index=True)

st.subheader("補抓範圍")
preset = st.segmented_control(
    "範圍",
    options=list(BACKFILL_PRESETS),
    default="1 週",
    required=True,
    key="setup_preset",
)
custom_start = None
if preset == "自訂起日":
    custom_start = st.date_input("起始日期", value=date.today().replace(year=date.today().year - 1))

if st.button("開始補抓", type="primary", key="setup_start_backfill"):
    try:
        start, end = resolve_backfill_range(
            preset or "1 週",
            custom_start=custom_start if preset == "自訂起日" else None,
        )
        ensure_default_account()
        insert_backfill_request(start, end)
        launch_backfill(start, end)
    except Exception as exc:  # noqa: BLE001
        st.error(f"無法啟動補抓：{exc}", title="補抓失敗")
    else:
        st.success(f"已寫入補抓請求並在背景啟動：{start} ～ {end}")

st.subheader("補抓進度")


@st.fragment(run_every=5)
def _progress():
    try:
        summary = query(
            "SELECT status, COUNT(*) AS n "
            "FROM dbo.crawl_status "
            "GROUP BY status "
            "ORDER BY status"
        )
        span = query(
            "SELECT MIN(trade_date) AS min_date, MAX(trade_date) AS max_date, "
            "COUNT(*) AS total_rows "
            "FROM dbo.crawl_status"
        )
        recent = query(
            "SELECT TOP (20) dataset, trade_date, status "
            "FROM dbo.crawl_status "
            "ORDER BY trade_date DESC, dataset"
        )
        requests = query(
            "SELECT TOP (10) id, start_date, end_date, status, created_time, finished_time "
            "FROM dbo.backfill_requests "
            "ORDER BY id DESC"
        )
    except Exception as exc:  # noqa: BLE001
        st.error(f"無法讀取進度：{exc}")
        return

    if span.empty or span.iloc[0]["total_rows"] in (0, None):
        st.caption("尚無進度資料。")
        return

    cols = st.columns(3)
    cols[0].metric("crawl_status 列數", int(span.iloc[0]["total_rows"]))
    cols[1].metric("最早交易日", str(span.iloc[0]["min_date"]))
    cols[2].metric("最新交易日", str(span.iloc[0]["max_date"]))
    st.dataframe(summary, alt="各 crawl_status 狀態筆數", hide_index=True)
    st.dataframe(recent, alt="最近 20 筆 crawl_status", hide_index=True)
    st.dataframe(requests, alt="最近補抓請求", hide_index=True)


_progress()
