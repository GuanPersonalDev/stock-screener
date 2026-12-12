"""選股頁：條件輸入 → usp_screen_stocks → 表格。"""
from __future__ import annotations

import streamlit as st

from app.db import execute_procedure
from app.screening_params import build_screen_params

MARKET_CACHE_TTL = 3600


@st.cache_data(ttl=MARKET_CACHE_TTL)
def _screen_stocks(
    max_pe: float | None,
    min_yield: float | None,
    above_ma20: bool | None,
    min_avg_volume: int | None,
):
    params = build_screen_params(max_pe, min_yield, above_ma20, min_avg_volume)
    return execute_procedure("usp_screen_stocks", params)


st.title("選股")
st.caption("條件留空表示不篩選該項；全部留空則回傳全部股票。")

col1, col2, col3, col4 = st.columns(4)
with col1:
    max_pe_raw = st.number_input(
        "本益比上限 (max_pe)",
        min_value=0.0,
        value=None,
        step=0.5,
        placeholder="不限",
    )
with col2:
    min_yield_raw = st.number_input(
        "殖利率下限 % (min_yield)",
        min_value=0.0,
        value=None,
        step=0.1,
        placeholder="不限",
    )
with col3:
    above_choice = st.selectbox(
        "收盤站上 MA20",
        options=("不限", "是", "否"),
        index=0,
    )
with col4:
    min_vol_raw = st.number_input(
        "近 20 日均量下限",
        min_value=0,
        value=None,
        step=1000,
        placeholder="不限",
    )

above_ma20: bool | None
if above_choice == "不限":
    above_ma20 = None
elif above_choice == "是":
    above_ma20 = True
else:
    above_ma20 = False

if st.button("篩選", type="primary"):
    try:
        df = _screen_stocks(max_pe_raw, min_yield_raw, above_ma20, min_vol_raw)
    except Exception as exc:  # noqa: BLE001 — 面板顯示連線／程序錯誤
        st.error(f"選股失敗：{exc}")
    else:
        st.dataframe(df, use_container_width=True)
        st.caption(f"共 {len(df)} 筆")
else:
    st.info("設定條件後按「篩選」。全部留空可列出全部股票。")
