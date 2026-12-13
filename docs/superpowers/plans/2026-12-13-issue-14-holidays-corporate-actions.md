# Issue #14 Holidays & Corporate Actions Crawl Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline) to implement this plan task-by-task.

**Goal:** Crawl TWSE holidays and ex-dividend forecasts into `trading_calendar` / `corporate_actions`, and wire them into `run_daily` with idempotent MERGE.

**Architecture:** Extend `TwseClient` with rwd endpoints (same family as quotes/valuations). `fetch_holidays(year)` expands the holiday schedule into a full-year calendar. `fetch_corporate_actions(start, end)` parses TWT48U and filters by `ex_date`. `StockRepository` MERGE-upserts both tables; `run_daily` writes them each run.

**Tech Stack:** Python 3, requests, pymssql, pytest

**Spec:** GitHub Issue #14 + `docs/stock-screener-tech-design.md` §3 TwseClient / StockRepository + Day 13 learning-map

## Global Constraints

- No business-logic SQL in Python beyond MERGE upserts
- Parameterized queries only
- Idempotent re-runs (MERGE, no duplicate calendar/CA rows)
- `pay_date` left NULL — TWT48U does not publish pay date

## File Structure

- `crawler/config.toml` — `holidays`, `corporate_actions` datasets
- `crawler/database_define.py` — calendar / CA column constants
- `crawler/cleaners.py` — parse ex-date helpers if needed
- `crawler/twse_client.py` — `fetch_holidays`, `fetch_corporate_actions`
- `crawler/repository.py` — `upsert_calendar`, `upsert_corporate_actions`
- `crawler/run_daily.py` — call both and write
- `tests/test_twse_client.py` / `test_repository.py` / `test_run_daily.py` — unit + integration
- `notes/day13.md`, `docs/learning-map.md`

## Task 1: TwseClient fetch methods (TDD)

- [x] Config URLs: holidaySchedule (`date=YYYY`), exRight/TWT48U
- [x] `fetch_holidays`: non-weekend + not in closed set → `is_trading_day=1`; names containing `交易日` stay open
- [x] `fetch_corporate_actions`: parse 詳細資料 `code,YYYYMMDD`; skip pending HTML cash; zero stock ratio → NULL; filter `[start, end]`

## Task 2: Repository upserts (TDD)

- [x] `upsert_calendar` MERGE on `cal_date`
- [x] `upsert_corporate_actions` MERGE on `(stock_id, ex_date)`; caller ensures stocks exist (run_daily upserts stubs)

## Task 3: run_daily + docs + PR

- [x] Daily batch also upserts year calendar + CA window around `trade_date`
- [ ] notes/day13, learning-map; PR closes #14
