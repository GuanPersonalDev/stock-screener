"""選股條件轉換（無 Streamlit 依賴）。"""
from __future__ import annotations


def build_screen_params(
    max_pe: float | None,
    min_yield: float | None,
    above_ma20: bool | None,
    min_avg_volume: int | None,
) -> dict:
    """空白條件轉成 NULL（不篩該條件）。"""
    return {
        "max_pe": max_pe,
        "min_yield": min_yield,
        "above_ma20": None if above_ma20 is None else (1 if above_ma20 else 0),
        "min_avg_volume": min_avg_volume,
    }
