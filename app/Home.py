"""Streamlit 入口。執行：`uv run streamlit run app/Home.py`"""
import streamlit as st

from app.backfill_ui import crawl_status_is_empty

st.set_page_config(page_title="StockLab 選股面板", layout="wide")
st.title("StockLab")
st.write("台股選股與模擬交易面板。請從左側選擇頁面。")

try:
    if crawl_status_is_empty():
        st.warning(
            "尚未有爬取紀錄。請先開啟「首次設定」選擇補抓範圍。",
            icon=":material/warning:",
        )
except Exception:  # noqa: BLE001 — 首頁仍可導覽，連線問題交給各頁處理
    st.info("無法確認 crawl_status（資料庫可能尚未啟動）。")

st.markdown(
    """
- **首次設定**：補抓歷史資料、建立模擬帳戶
- **選股**：呼叫 `usp_screen_stocks`，條件留空表示不篩
- **個股**：`vw_stock_ohlc` 的 K 線與 5／20 日均線
- **下單**：`usp_place_order`／`usp_cancel_order`
- **持倉**：`vw_portfolio`、`vw_cash_balance`、淨值曲線
"""
)
