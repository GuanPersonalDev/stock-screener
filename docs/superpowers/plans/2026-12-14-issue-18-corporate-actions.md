# Issue #18 Corporate Actions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement `usp_process_corporate_actions(@date)` for cash dividends (with NHI surcharge threshold) and stock dividends (shares up, total cost unchanged).

**Architecture:** One `CREATE OR ALTER PROCEDURE` under `sql/procedures/`. Rights use `positions` as of call time (batch runs this before same-day fills, so holdings match prior close). Cash ledger posts on `@date = COALESCE(pay_date, ex_date)`; stock dividend applies on `ex_date`. Idempotency via `cash_ledger.memo` keys `CA:{action_id}:CASH` / `:NHI` / `:STOCK` (stock-only uses paired RESERVE + RESERVE_RELEASE of 0.01 so settled cash is unchanged).

**Tech Stack:** SQL Server / T-SQL, pytest + pymssql

**Spec:** GitHub Issue #18 + `docs/stock-screener-tech-design.md` §2.4 / §2.5 / §6 + `docs/learning-map.md` Day 17

## Global Constraints

- Eligible shares = `positions.shares` for that account/stock when the procedure runs (no historical positions table)
- Cash dividend amount = `ROUND(eligible_shares * cash_dividend, 2)`; positive `CASH_DIVIDEND`
- NHI only when that cash amount ≥ 20000: `ROUND(amount * 0.0211, 2)` as negative `NHI_SURCHARGE`
- Stock dividend: `added = FLOOR(eligible_shares * stock_dividend_ratio)`; `shares += added`; `total_cost` unchanged; `avg_cost = total_cost / shares`
- Cash posts when `@date = COALESCE(pay_date, ex_date)`; stock when `@date = ex_date`
- `cumulative_dividend` increases by cash amount when cash is posted
- Re-run same `@date` must not double-post (memo guards)

## Review Focus

- Re-run same day must not double shares or double cash/NHI
- Cash &lt; 20000 must leave zero `NHI_SURCHARGE` rows
- Stock-only action must not change settled cash (marker net reserve 0)
- `pay_date` later than `ex_date`: stock on ex, cash on pay

## File Structure

- `sql/procedures/usp_process_corporate_actions.sql` — procedure
- `tests/test_usp_process_corporate_actions.py` — Issue #18 acceptance tests
- `notes/day17.md` — Day 17 notes
- `docs/learning-map.md` — Day 17 checkboxes + progress table

## Task 1: Failing acceptance tests

**Files:**
- Create: `tests/test_usp_process_corporate_actions.py`

**Interfaces:**
- Produces: tests calling `EXEC dbo.usp_process_corporate_actions @date`

- [x] **Step 1: Write failing tests** covering:
  - `test_stock_dividend_keeps_total_cost`
  - `test_dividend_nhi_threshold` (≥ 20000 deducts 2.11%; below does not)
  - `test_cash_dividend_below_threshold_no_nhi`
  - `test_process_corporate_actions_is_idempotent`
- [x] **Step 2: Run tests — expect fail** (procedure missing)

Run: `pytest tests/test_usp_process_corporate_actions.py -v`

## Task 2: usp_process_corporate_actions

**Files:**
- Create: `sql/procedures/usp_process_corporate_actions.sql`

**Interfaces:**
- `usp_process_corporate_actions(@date DATE)` — no result set; TRY/CATCH + transaction
- Idempotent via memo keys above

- [x] **Step 3: Implement procedure**
- [x] **Step 4: Run full test file — all green**

## Task 3: Notes + learning map + PR

- [x] **Step 5: Write `notes/day17.md`; tick Day 17 in `docs/learning-map.md`**
- [x] **Step 6: Commit, push, open PR closing #18** — https://github.com/GuanPersonalDev/stock-screener/pull/37
