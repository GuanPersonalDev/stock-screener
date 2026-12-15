"""持倉頁：vw_portfolio、vw_cash_balance、nav_snapshots 淨值曲線。"""
from __future__ import annotations

import streamlit as st

from app.db import query

st.title("持倉")
st.caption("持倉、現金與淨值曲線。資料不快取，每次進入頁面重新查詢。")

try:
    cash = query(
        "SELECT c.account_id, c.settled_balance, c.receivable, c.payable, "
        "c.net_reserve, c.available "
        "FROM dbo.vw_cash_balance AS c "
        "INNER JOIN dbo.account AS a ON a.account_id = c.account_id "
        "WHERE a.is_temporary = 0"
    )
    holdings = query(
        "SELECT p.stock_id, p.shares, p.avg_cost, p.total_cost, "
        "p.last_close, p.market_value, p.est_sell_commission, p.est_sell_tax, "
        "p.unrealized_pnl, p.cumulative_dividend "
        "FROM dbo.vw_portfolio AS p "
        "INNER JOIN dbo.account AS a ON a.account_id = p.account_id "
        "WHERE a.is_temporary = 0 "
        "ORDER BY p.stock_id"
    )
    nav = query(
        "SELECT n.trade_date, n.nav, n.cash_balance, n.market_value "
        "FROM dbo.nav_snapshots AS n "
        "INNER JOIN dbo.account AS a ON a.account_id = n.account_id "
        "WHERE a.is_temporary = 0 "
        "ORDER BY n.trade_date"
    )
except Exception as exc:  # noqa: BLE001
    st.error(f"無法載入持倉資料：{exc}", title="資料庫錯誤")
    st.stop()

if cash.empty:
    st.warning("尚無模擬帳戶。請先到「首次設定」建立帳戶。")
    st.stop()

account_id = int(cash.iloc[0]["account_id"])
st.caption(f"帳戶 #{account_id}")

st.subheader("現金餘額")
c1, c2, c3, c4 = st.columns(4)
c1.metric("可用額度", f"{float(cash.iloc[0]['available']):,.2f}")
c2.metric("交割餘額", f"{float(cash.iloc[0]['settled_balance']):,.2f}")
c3.metric("應收", f"{float(cash.iloc[0]['receivable']):,.2f}")
c4.metric("應付", f"{float(cash.iloc[0]['payable']):,.2f}")
st.dataframe(cash, alt="現金餘額明細", hide_index=True)

st.subheader("持倉")
if holdings.empty:
    st.caption("目前沒有持股。")
else:
    st.dataframe(holdings, alt="持倉市值與未實現損益", hide_index=True)

st.subheader("淨值曲線")
if nav.empty:
    st.caption("尚無淨值快照。每日批次會呼叫 usp_take_nav_snapshot。")
else:
    st.line_chart(
        nav,
        x="trade_date",
        y="nav",
        x_label="日期",
        y_label="淨值",
        alt="模擬帳戶淨值隨交易日變化",
    )
    st.dataframe(nav, alt="淨值快照明細", hide_index=True)
