"""Streamlit 入口。執行：`uv run streamlit run app/Home.py`"""
import streamlit as st

st.set_page_config(page_title="StockLab 選股面板", layout="wide")
st.title("StockLab")
st.write(
    "台股選股與模擬交易面板。請從左側選擇「選股」或「個股」。"
)
st.markdown(
    """
- **選股**：呼叫 `usp_screen_stocks`，條件留空表示不篩
- **個股**：`vw_stock_ohlc` 的 K 線與 5／20 日均線
"""
)
