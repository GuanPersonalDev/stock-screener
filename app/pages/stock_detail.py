"""個股頁：plotly K 線 + 5／20 日均線。"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from app.charts import build_ohlc_figure
from app.db import query

MARKET_CACHE_TTL = 3600


@st.cache_data(ttl=MARKET_CACHE_TTL)
def _list_stocks() -> pd.DataFrame:
    return query(
        "SELECT DISTINCT stock_id, stock_name "
        "FROM dbo.vw_stock_ohlc "
        "ORDER BY stock_id"
    )


@st.cache_data(ttl=MARKET_CACHE_TTL)
def _load_ohlc(stock_id: str) -> pd.DataFrame:
    return query(
        "SELECT trade_date, open_price, high_price, low_price, close_price, "
        "ma_5, ma_20, stock_name "
        "FROM dbo.vw_stock_ohlc "
        "WHERE stock_id = %(stock_id)s "
        "ORDER BY trade_date",
        {"stock_id": stock_id},
    )


st.title("個股")
st.caption("K 線為開高低收；5／20 日均線資料不足時不顯示該線。")

try:
    stocks = _list_stocks()
except Exception as exc:  # noqa: BLE001
    st.error(f"無法載入股票清單：{exc}")
    st.stop()

if stocks.empty:
    st.warning("尚無行情資料。請先完成資料補抓。")
    st.stop()

labels = [
    f"{row.stock_id} {row.stock_name}" for row in stocks.itertuples(index=False)
]
choice = st.selectbox("股票", options=labels)
stock_id = choice.split(" ", 1)[0]

try:
    ohlc = _load_ohlc(stock_id)
except Exception as exc:  # noqa: BLE001
    st.error(f"無法載入行情：{exc}")
    st.stop()

if ohlc.empty:
    st.warning("此股票沒有可繪製的行情。")
else:
    name = ohlc["stock_name"].iloc[0]
    fig = build_ohlc_figure(ohlc, title=f"{stock_id} {name}")
    st.plotly_chart(fig, use_container_width=True)
