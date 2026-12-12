# Issue #12 Screening Pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship Streamlit `app/db.py`, screening page, and stock-detail K-line page that only talk to SQL via `query` / `execute_procedure`.

**Architecture:** Thin `app/db.py` owns pymssql + `.env` (no crawler imports). Pages call `usp_screen_stocks` and a new `vw_stock_ohlc` VIEW for OHLC + framed MA5/MA20. Market reads use `st.cache_data(ttl=3600)`.

**Tech Stack:** Python 3.13, pymssql, pandas, streamlit, plotly, pytest

**Spec:** GitHub Issue #12 + `docs/stock-screener-tech-design.md` § db / 面板頁面

## Global Constraints

- `app/` must not import `crawler/` or `backtest/`
- Public surface of `app/db.py` is only `query` and `execute_procedure`
- No business-logic SQL inside `db.py`
- Market data cached 3600s; portfolio/orders never cached (N/A this issue)

## Review Focus

- NULL filter params correctly become SQL NULL for `usp_screen_stocks`
- OHLC chart survives stocks with &lt;20 days (MA columns empty, no crash)
- Named/dict params do not leak into raw SQL string concatenation

## File Structure

- `sql/ddl/008_vw_stock_ohlc.sql` — history OHLC + framed MA5/MA20 for charts
- `app/db.py` — connection + `query` / `execute_procedure`
- `app/Home.py` — Streamlit entry
- `app/pages/screening.py` — filter form → procedure → table
- `app/pages/stock_detail.py` — stock picker → plotly candlestick + MAs
- `tests/test_app_db.py` — unit tests with mocked connection
- `tests/test_vw_stock_ohlc.py` — integration tests (skip if DB down)
- `pyproject.toml` — add pandas, streamlit, plotly

## Task 1: vw_stock_ohlc VIEW

**Files:** `sql/ddl/008_vw_stock_ohlc.sql`, `tests/test_vw_stock_ohlc.py`

- [ ] Write failing integration test: &lt;5 days → `ma_5` NULL; &lt;20 → `ma_20` NULL; full window matches hand calc
- [ ] Implement VIEW (same framed window pattern as `007_vw_stock_latest_metrics`)
- [ ] Run test green
- [ ] Commit

## Task 2: app/db.py

**Files:** `app/db.py`, `tests/test_app_db.py`, `pyproject.toml`

- [ ] Add pandas (and later streamlit/plotly) via uv
- [ ] Write failing unit tests for `query` / `execute_procedure` (mock pymssql)
- [ ] Implement minimal `db.py`
- [ ] Run tests green
- [ ] Commit

## Task 3: Streamlit pages

**Files:** `app/Home.py`, `app/pages/screening.py`, `app/pages/stock_detail.py`

- [ ] Screening: optional number inputs → `execute_procedure("usp_screen_stocks", …)` → dataframe; empty inputs → all NULL params
- [ ] Stock detail: pick stock_id → `query` VIEW → plotly OHLC + ma_5/ma_20 overlays; empty MA skipped
- [ ] Wrap market fetches in `@st.cache_data(ttl=3600)`
- [ ] Smoke-import pages / run unit-level helpers if extracted
- [ ] Commit

## Task 4: Verify + PR

- [ ] `uv run pytest tests/test_app_db.py tests/test_vw_stock_ohlc.py -q`
- [ ] Push branch and open PR closing #12
