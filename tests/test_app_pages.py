"""面板純函式單元測試（不啟動 Streamlit server）。"""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd

from app.backfill_ui import (
    BACKFILL_PRESETS,
    backfill_argv,
    resolve_backfill_range,
)
from app.charts import build_ohlc_figure
from app.screening_params import build_screen_params


def test_build_screen_params_empty_means_null():
    params = build_screen_params(None, None, None, None)
    assert params == {
        "max_pe": None,
        "min_yield": None,
        "above_ma20": None,
        "min_avg_volume": None,
    }


def test_build_screen_params_partial():
    params = build_screen_params(15.0, 4.0, True, None)
    assert params["max_pe"] == 15.0
    assert params["min_yield"] == 4.0
    assert params["above_ma20"] == 1
    assert params["min_avg_volume"] is None


def test_build_ohlc_figure_with_partial_ma():
    df = pd.DataFrame(
        {
            "trade_date": [date(2026, 1, i) for i in range(1, 6)],
            "open_price": [10, 11, 12, 13, 14],
            "high_price": [11, 12, 13, 14, 15],
            "low_price": [9, 10, 11, 12, 13],
            "close_price": [10.5, 11.5, 12.5, 13.5, 14.5],
            "ma_5": [None, None, None, None, Decimal("12.50")],
            "ma_20": [None, None, None, None, None],
        }
    )
    fig = build_ohlc_figure(df, title="ZZTEST")
    names = [trace.name for trace in fig.data]
    assert "OHLC" in names
    assert "MA5" in names
    assert "MA20" not in names


def test_build_ohlc_figure_no_ma_columns_ok():
    df = pd.DataFrame(
        {
            "trade_date": [date(2026, 1, 1)],
            "open_price": [10],
            "high_price": [11],
            "low_price": [9],
            "close_price": [10.5],
        }
    )
    fig = build_ohlc_figure(df, title="短歷史")
    assert len(fig.data) == 1
    assert fig.data[0].name == "OHLC"


def test_backfill_presets_cover_issue_options():
    assert set(BACKFILL_PRESETS) == {"1 週", "1 個月", "1 年", "3 年", "自訂起日"}


def test_resolve_backfill_range_week_and_custom():
    today = date(2026, 12, 15)
    start, end = resolve_backfill_range("1 週", today=today)
    assert end == today
    assert start == date(2026, 12, 8)

    start, end = resolve_backfill_range(
        "自訂起日", today=today, custom_start=date(2025, 1, 1)
    )
    assert start == date(2025, 1, 1)
    assert end == today


def test_resolve_backfill_range_rejects_bad_custom():
    today = date(2026, 12, 15)
    try:
        resolve_backfill_range("自訂起日", today=today, custom_start=None)
    except ValueError as exc:
        assert "自訂起日" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_backfill_argv_points_at_module():
    argv = backfill_argv(
        start=date(2026, 1, 1),
        end=date(2026, 1, 7),
        python_exe="/usr/bin/python",
    )
    assert argv[:4] == [
        "/usr/bin/python",
        "-m",
        "crawler.run_backfill",
        "--start",
    ]
    assert "2026-01-01" in argv and "2026-01-07" in argv
    assert Path(argv[0]).name  # non-empty executable
