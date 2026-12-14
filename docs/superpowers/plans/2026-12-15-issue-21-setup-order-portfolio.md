# Issue #21 Setup / Order / Portfolio Pages Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship Streamlit setup, order, and portfolio pages that only talk to SQL via VIEW / procedures / thin table writes, with no business-logic SQL in the UI.

**Architecture:** Extend `app/db.py` so procedure calls and DML commit. Extract pure helpers for backfill date ranges and subprocess launch. Three new pages under `app/pages/` mirror Issue #12 patterns (thin UI → `query` / `execute_procedure`). Portfolio and orders are never cached; crawl progress may refresh via fragment.

**Tech Stack:** Python 3.13, pymssql, pandas, streamlit, pytest

**Spec:** GitHub Issue #21 + `docs/stock-screener-tech-design.md` §3 面板頁面、§4.2、§4.3

## Global Constraints

- `app/` must not import `crawler/` or `backtest/` (subprocess CLI only for backfill)
- No business-logic SQL in pages (available cash, fees, sellable shares stay in SP/VIEW)
- Portfolio / orders never use `st.cache_data`
- Prefer native Streamlit; NAV chart uses `st.line_chart` per tech design
- Do not use deprecated `use_container_width` in new code; pass `alt=` on dataframes/charts

## Review Focus

- `execute_procedure` must `commit` so place/cancel persist under pymssql autocommit=False
- Setup writes `backfill_requests` then starts `python -m crawler.run_backfill` in background (no import)
- Insufficient funds / cancel shows SP `reject_reason` and refreshed available cash
- Portfolio shows holdings table, cash balance, and NAV line chart as three distinct blocks

## File Structure

- `app/db.py` — add `execute` (DML + commit); commit after `execute_procedure`
- `app/backfill_ui.py` — pure helpers: date range from preset, insert request, launch subprocess
- `app/pages/setup.py` — backfill range form + crawl_status progress
- `app/pages/order.py` — place/cancel + pending orders + available cash
- `app/pages/portfolio.py` — vw_portfolio, vw_cash_balance, nav_snapshots chart
- `app/Home.py` — mention new pages; tip when crawl_status empty
- `tests/test_app_db.py` — commit + execute coverage
- `tests/test_app_pages.py` — helper unit tests

## Task 1: db commit + execute

**Files:** `app/db.py`, `tests/test_app_db.py`

- [x] Failing tests: `execute_procedure` calls `conn.commit()`; new `execute` runs SQL, commits, returns rowcount
- [x] Implement; update `__all__`
- [x] `uv run pytest tests/test_app_db.py -q`

## Task 2: backfill helpers

**Files:** `app/backfill_ui.py`, `tests/test_app_pages.py`

- [x] Failing tests for preset → (start, end) and command argv builder
- [x] Implement helpers (no streamlit import)
- [x] Tests green

## Task 3: setup / order / portfolio pages + Home

**Files:** `app/pages/setup.py`, `app/pages/order.py`, `app/pages/portfolio.py`, `app/Home.py`

- [x] Setup: presets 1w/1m/1y/3y/custom; insert PENDING; subprocess; progress from crawl_status; ensure single non-temp account exists (default 1_000_000 TWD) when missing
- [x] Order: stock/side/lots → usp_place_order; list PENDING; cancel → usp_cancel_order; show reject_reason + vw_cash_balance.available
- [x] Portfolio: three blocks — holdings, cash metrics, NAV `st.line_chart`
- [x] Home copy updated

## Task 4: Verify + PR

- [x] `uv run pytest tests/test_app_db.py tests/test_app_pages.py -q`
- [x] Smoke Streamlit agent API on Home + new pages if DB up
- [ ] Branch, push, `gh pr create` closing #21
