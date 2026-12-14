# Issue #17 Settle + Cash Balance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement `usp_settle(@date)` to post SETTLEMENT ledger rows for due payables/receivables, and `vw_cash_balance` exposing settled cash, receivable, payable, reserve, and available.

**Architecture:** One `CREATE OR ALTER PROCEDURE` under `sql/procedures/` and one VIEW DDL under `sql/ddl/`. Settlement is append-only: for each unsettled `BUY_PAYABLE` / `SELL_RECEIVABLE` with `settle_date = @date`, insert a `SETTLEMENT` row keyed by `related_trade_id` (buy → negative amount, sell → positive). Idempotent by skipping trades that already have a `SETTLEMENT`. `vw_cash_balance` mirrors the inline formula already used in `usp_place_order` / `usp_fill_pending_orders`.

**Tech Stack:** SQL Server / T-SQL, pytest + pymssql

**Spec:** GitHub Issue #17 + `docs/stock-screener-tech-design.md` §2.3 / §2.4 / §2.5 / §6 + `docs/learning-map.md` Day 16

## Global Constraints

- Available = settled_balance + receivable − payable − net_reserve
- settled_balance = `initial_cash + SUM(SETTLEMENT + FEE_REBATE + CASH_DIVIDEND + NHI_SURCHARGE)`
- Net reserve = `SUM(RESERVE) − SUM(RESERVE_RELEASE)` (positive amounts)
- Unsettled payable/receivable = `BUY_PAYABLE` / `SELL_RECEIVABLE` with no matching `SETTLEMENT` on `related_trade_id`
- Buy SETTLEMENT amount = `−BUY_PAYABLE.amount`; sell SETTLEMENT amount = `+SELL_RECEIVABLE.amount`
- T+2 holiday skipping is already encoded in `settle_date` by `usp_fill_pending_orders`; `usp_settle` only matches `settle_date = @date`
- Single non-temporary account for the live sim; VIEW returns one row per `account`

## Review Focus

- Re-running settle same day must not double-post SETTLEMENT
- Settling must not change available (moves payable/receivable into settled)
- Holiday gap: fill on Fri → settle_date skips weekend → settle on that calendar date works
- VIEW formula must match place_order inline numbers on same fixtures

## File Structure

- `sql/ddl/020_vw_cash_balance.sql` — VIEW
- `sql/procedures/usp_settle.sql` — settle procedure
- `tests/test_usp_settle.py` — Issue #17 acceptance tests
- `notes/day16.md` — Day 16 notes
- `docs/learning-map.md` — Day 16 checkboxes + progress table

## Task 1: Failing acceptance tests

**Files:**
- Create: `tests/test_usp_settle.py`

**Interfaces:**
- Produces: tests calling `EXEC dbo.usp_settle @date` and `SELECT … FROM dbo.vw_cash_balance`

- [x] **Step 1: Write failing tests** covering:
  - `test_settle_posts_settlement_for_buy_payable`
  - `test_settle_is_idempotent`
  - `test_settle_skips_holidays_via_settle_date` (Fri fill → settle on T+2 trading day)
  - `test_vw_cash_balance_available_formula`
- [x] **Step 2: Run tests — expect fail** (procedure/view missing)

Run: `pytest tests/test_usp_settle.py -v`

## Task 2: vw_cash_balance

**Files:**
- Create: `sql/ddl/020_vw_cash_balance.sql`

**Interfaces:**
- Columns: `account_id`, `settled_balance`, `receivable`, `payable`, `net_reserve`, `available`

- [x] **Step 3: Implement VIEW**
- [x] **Step 4: Run formula test — expect pass** (settle tests may still fail)

## Task 3: usp_settle

**Files:**
- Create: `sql/procedures/usp_settle.sql`

**Interfaces:**
- `usp_settle(@date DATE)` — no result set required; posts SETTLEMENT rows for due unsettled AR/AP
- Idempotent: existing SETTLEMENT for `related_trade_id` → skip

- [x] **Step 5: Implement procedure** with TRY/CATCH + transaction
- [x] **Step 6: Run full test file — all green**

## Task 4: Notes + learning map + PR

- [x] **Step 7: Write `notes/day16.md`; tick Day 16 in `docs/learning-map.md`**
- [x] **Step 8: Commit, push, open PR closing #17** — https://github.com/GuanPersonalDev/stock-screener/pull/36
