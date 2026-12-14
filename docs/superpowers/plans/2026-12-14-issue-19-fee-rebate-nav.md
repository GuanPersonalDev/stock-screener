# Issue #19 Fee Rebate + NAV Snapshot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement `usp_monthly_fee_rebate` and `usp_take_nav_snapshot`, and wire all M3 daily procedures into `run_daily` in §4.1 order.

**Architecture:** Two `CREATE OR ALTER PROCEDURE` files under `sql/procedures/`. Rebate posts `FEE_REBATE` from prior-month `trades.commission × (1 − fee_discount)`, idempotent via memo. NAV uses MERGE on `(account_id, trade_date)` with cash = settled + receivable − payable and market value from positions × close. `StockRepository.run_daily_procedures` executes settle → corporate actions → fill → nav → (first trading day of month) rebate.

**Tech Stack:** SQL Server / T-SQL, Python pymssql, pytest

**Spec:** GitHub Issue #19 + `docs/stock-screener-tech-design.md` §2.4 / §2.5 / §4.1 + `docs/learning-map.md` Day 18

## Global Constraints

- Fee at fill is full rate; rebate = `ROUND(SUM(commission) * (1 - fee_discount), 2)`; skip insert when rebate = 0 (`amount <> 0`)
- `@month` is any date in the calendar month being rebated; filter trades by that year/month
- Idempotency memo: `FEE_REBATE:YYYY-MM` per account
- NAV cash_balance = `settled_balance + receivable − payable` (same as `available + net_reserve` from `vw_cash_balance`)
- market_value = `Σ(positions.shares × daily_prices.close_price)` for `@trade_date`; missing close → treat that stock as 0 for that day
- nav = cash_balance + market_value; MERGE overwrite on re-run
- Snapshot all accounts (including temporary)
- First trading day of month: no earlier `is_trading_day = 1` in same calendar month
- §4.1 order after market upserts: settle → corporate_actions → fill → nav → (月初) rebate → etl_log

## Review Focus

- Re-run same trade_date must leave one `nav_snapshots` row (MERGE)
- Re-run rebate must not double-post FEE_REBATE
- fee_discount = 1.0 → no FEE_REBATE row
- Missing close price must not abort whole snapshot
- run_daily calls procedures only on successful trading-day path, not SKIPPED/FAILED

## File Structure

- `sql/procedures/usp_monthly_fee_rebate.sql`
- `sql/procedures/usp_take_nav_snapshot.sql`
- `crawler/repository.py` — `run_daily_procedures`
- `crawler/run_daily.py` — call procedures per §4.1
- `tests/test_usp_monthly_fee_rebate.py`
- `tests/test_usp_take_nav_snapshot.py`
- `tests/test_run_daily.py` — assert procedure order
- `notes/day18.md`
- `docs/learning-map.md` — Day 18 checkboxes + progress

## Task 1: Failing acceptance tests (rebate + nav)

**Files:**
- Create: `tests/test_usp_monthly_fee_rebate.py`
- Create: `tests/test_usp_take_nav_snapshot.py`

**Interfaces:**
- Produces: tests calling `EXEC dbo.usp_monthly_fee_rebate @month` / `EXEC dbo.usp_take_nav_snapshot @trade_date`

- [x] **Step 1: Write failing tests**
  - rebate: hand-calc month commission × (1 − discount); idempotent; discount=1 → no row
  - nav: cash + MV formula; same-day re-run → single row with updated values
- [x] **Step 2: Run tests — expect fail** (procedures missing)

## Task 2: usp_monthly_fee_rebate

**Files:**
- Create: `sql/procedures/usp_monthly_fee_rebate.sql`

**Interfaces:**
- `usp_monthly_fee_rebate(@month DATE)` — TRY/CATCH + transaction; one FEE_REBATE per account/month

- [x] **Step 3: Implement procedure**
- [x] **Step 4: Run rebate tests — all green**

## Task 3: usp_take_nav_snapshot

**Files:**
- Create: `sql/procedures/usp_take_nav_snapshot.sql`

**Interfaces:**
- `usp_take_nav_snapshot(@trade_date DATE)` — MERGE into nav_snapshots

- [x] **Step 5: Implement procedure**
- [x] **Step 6: Run nav tests — all green**

## Task 4: Wire run_daily + repository

**Files:**
- Modify: `crawler/repository.py` — add `run_daily_procedures(trade_date)`
- Modify: `crawler/run_daily.py` — call after successful upserts, before SUCCESS etl_log; on first trading day of month pass prior month to rebate
- Modify: `tests/test_run_daily.py` — mock asserts order

**Interfaces:**
- `StockRepository.run_daily_procedures(self, trade_date: date) -> None`
  - EXEC settle, process_corporate_actions, fill_pending_orders, take_nav_snapshot
  - If first trading day of month: EXEC monthly_fee_rebate with first day of prior month
  - First-trading-day check via `trading_calendar` query

- [x] **Step 7: Implement + unit tests for call order**
- [x] **Step 8: Run `pytest tests/test_run_daily.py tests/test_usp_monthly_fee_rebate.py tests/test_usp_take_nav_snapshot.py -v`**

## Task 5: Notes + learning map + PR

- [x] **Step 9: Write `notes/day18.md`; tick Day 18 in `docs/learning-map.md`**
- [x] **Step 10: Commit, push, open PR closing #19** — https://github.com/GuanPersonalDev/stock-screener/pull/38
