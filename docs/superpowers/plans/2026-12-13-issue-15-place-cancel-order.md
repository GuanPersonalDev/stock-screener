# Issue #15 Place / Cancel Order Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement `usp_place_order` and `usp_cancel_order` with whole-lot checks, buy-side cash reserve, sell-side day-trade ban, and reserve release on cancel.

**Architecture:** Two `CREATE OR ALTER PROCEDURE` scripts under `sql/procedures/`. Single non-temporary `account` row. Business rejects return a one-row result set (`ok`, `order_id`, `reject_reason`) instead of only `THROW`, so Streamlit can show reasons. Available cash is computed inline (same formula as future `vw_cash_balance`) because Issue #17 has not landed yet.

**Tech Stack:** SQL Server / T-SQL, pytest + pymssql

**Spec:** GitHub Issue #15 + `docs/stock-screener-tech-design.md` §2.4 / §2.5 / §6 + `docs/learning-map.md` Day 14

## Global Constraints

- 1 lot = 1000 shares; lots must be > 0
- Buy reserve = `close × 1.1 × shares + max(min_fee, FLOOR(close × 1.1 × shares × fee_rate))`
- Available = settled + receivable − payable − net reserve
- Net reserve = `SUM(RESERVE) − SUM(RESERVE_RELEASE)` (positive amounts)
- Unsettled payable/receivable = `BUY_PAYABLE` / `SELL_RECEIVABLE` with no matching `SETTLEMENT` on `related_trade_id`
- Settled cash = `initial_cash + SUM(SETTLEMENT + FEE_REBATE + CASH_DIVIDEND + NHI_SURCHARGE)`
- Sellable shares = open-of-day holdings − pending sell shares; open-of-day = `positions.shares − today BUY fills + today SELL fills`
- `valid_for_date` = next trading day after `placed_on` from `trading_calendar`
- Orders target the single `account` where `is_temporary = 0` (error if none/ambiguous)

## Review Focus

- Missing latest close → reject with clear reason (no crash)
- Cancel non-PENDING → reject, no double release
- Sell with no position / oversell pending → reject
- Calendar gap (no next trading day) → reject

## File Structure

- `sql/procedures/usp_place_order.sql` — place BUY/SELL
- `sql/procedures/usp_cancel_order.sql` — cancel PENDING + release reserve
- `tests/test_usp_place_cancel_order.py` — Issue #15 acceptance tests
- `notes/day14.md` — THROW / TRY-CATCH / reserve notes
- `docs/learning-map.md` — Day 14 checkboxes

## Task 1: Failing acceptance tests

**Files:**
- Create: `tests/test_usp_place_cancel_order.py`

**Interfaces:**
- Produces: tests calling `EXEC dbo.usp_place_order @stock_id, @side, @lots` and `EXEC dbo.usp_cancel_order @order_id`

- [x] **Step 1: Write failing tests** covering:
  - `test_place_order_rejects_non_positive_lots`
  - `test_place_order_rejects_insufficient_funds`
  - `test_cancel_order_releases_reserve`
  - `test_place_order_rejects_day_trade_sell`
- [x] **Step 2: Run tests — expect fail** (procedure missing)

Run: `pytest tests/test_usp_place_cancel_order.py -v`

## Task 2: usp_place_order

**Files:**
- Create: `sql/procedures/usp_place_order.sql`

**Interfaces:**
- Produces: `usp_place_order(@stock_id VARCHAR(10), @side VARCHAR(4), @lots INT)` → result set `(ok BIT, order_id INT NULL, reject_reason NVARCHAR(200) NULL)`
- On BUY success: `orders` PENDING + `cash_ledger` RESERVE (+amount) + `orders.reserve_amount`
- On SELL success: `orders` PENDING, `reserve_amount` NULL
- On reject: no order row (or none committed); `ok=0` + reason

- [x] **Step 3: Implement procedure** with TRY/CATCH, transaction, THROW on unexpected errors
- [x] **Step 4: Run place-order tests — expect pass** (cancel may still fail)

## Task 3: usp_cancel_order

**Files:**
- Create: `sql/procedures/usp_cancel_order.sql`

**Interfaces:**
- Produces: `usp_cancel_order(@order_id INT)` → same result shape
- PENDING → CANCELLED; if BUY with reserve, insert `RESERVE_RELEASE` linked to order

- [x] **Step 5: Implement cancel procedure**
- [x] **Step 6: Run full test file — all green**

## Task 4: Notes + learning map + PR

- [x] **Step 7: Write `notes/day14.md`; tick Day 14 in `docs/learning-map.md`**
- [x] **Step 8: Commit, push, open PR closing #15** — https://github.com/GuanPersonalDev/stock-screener/pull/34
