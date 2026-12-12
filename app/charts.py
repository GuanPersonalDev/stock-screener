"""個股圖表建構（無 Streamlit 依賴）。"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go


def build_ohlc_figure(df: pd.DataFrame, title: str) -> go.Figure:
    """用 OHLC 畫 K 線；ma_5／ma_20 有值才疊加，不足天數不報錯。"""
    fig = go.Figure(
        data=[
            go.Candlestick(
                x=df["trade_date"],
                open=df["open_price"],
                high=df["high_price"],
                low=df["low_price"],
                close=df["close_price"],
                name="OHLC",
            )
        ]
    )
    if "ma_5" in df.columns and df["ma_5"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=df["trade_date"],
                y=df["ma_5"],
                mode="lines",
                name="MA5",
                line={"width": 1.5},
            )
        )
    if "ma_20" in df.columns and df["ma_20"].notna().any():
        fig.add_trace(
            go.Scatter(
                x=df["trade_date"],
                y=df["ma_20"],
                mode="lines",
                name="MA20",
                line={"width": 1.5},
            )
        )
    fig.update_layout(
        title=title,
        xaxis_title="日期",
        yaxis_title="價格",
        xaxis_rangeslider_visible=False,
        legend={"orientation": "h"},
        margin={"l": 40, "r": 20, "t": 50, "b": 40},
    )
    return fig
