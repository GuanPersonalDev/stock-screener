# Issue #20 Portfolio Views + Reconcile Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `vw_portfolio`, `vw_realized_pnl`, and `usp_reconcile_positions`, then finish M3 (notes, README simplifications, tag `v0.3`).

**Architecture:** Two `CREATE OR ALTER VIEW` DDL files and one procedure. Portfolio joins `positions` to latest close + account fee/tax for estimated sell costs. Realized PnL walks sells with a running move-average cost rebuilt from `trades` (trade_id order). Reconcile rebuilds the same cost path into a temp table and `FULL OUTER JOIN`s `positions` to return diffs.

**Tech Stack:** SQL Server / T-SQL, Python pymssql, pytest

**Spec:** GitHub Issue #20 + `docs/stock-screener-tech-design.md` §2.3 / §2.4 / §2.5 + `docs/learning-map.md` Day 19

## Global Constraints

- Unrealized PnL = `market_value − est_sell_commission − est_sell_tax − total_cost`
- Est. sell commission = `CASE WHEN FLOOR(MV * fee_rate) < min_fee THEN min_fee ELSE FLOOR(MV * fee_rate) END` (account fee settings)
- Est. sell tax = `FLOOR(MV * tax_rate)` from `tax_rates` via `stocks.security_type` (missing rate → 0)
- Latest close = most recent `daily_prices.close_price IS NOT NULL` per stock; missing close → no market_value / leave MV NULL and skip fee/tax estimates (or treat as 0 — prefer NULL so UI can show “無報價”)
- Buy cost path matches fill: `total_cost += proceeds + commission`; `avg_cost = total_cost / shares`
- Sell path: realized = `(proceeds − commission − tax) − avg_cost * shares`; remaining `total_cost = avg_cost * remaining_shares`; avg_cost unchanged
- Reconcile rebuilds **from trades only** (per issue); stock-dividend share bumps are out of scope for rebuild (document in notes). Compare `shares`, `total_cost`, `avg_cost`; report rows where any side is missing or values differ
- Procedure returns a result set of diffs (does not auto-fix positions)

## Review Focus

- Corrupt `positions.shares` → reconcile returns a row for that key
- Extra position with no trades → appears as diff (only in positions)
- Orphan rebuild row (trade stock deleted from positions) → appears as diff
- Unrealized hand-calc: MV − fee − tax − total_cost
- Realized hand-calc on one BUY then SELL with known avg_cost

## File Structure

- `sql/ddl/021_vw_portfolio.sql`
- `sql/ddl/022_vw_realized_pnl.sql`
- `sql/procedures/usp_reconcile_positions.sql`
- `tests/test_vw_portfolio.py`
- `tests/test_vw_realized_pnl.py`
- `tests/test_usp_reconcile_positions.py`
- `notes/day19.md`
- `docs/learning-map.md` — Day 19 checkboxes + progress
- `README.md` — M3 blurb + 刻意簡化清單

## Task 1: vw_portfolio

**Files:**
- Create: `sql/ddl/021_vw_portfolio.sql`
- Create: `tests/test_vw_portfolio.py`

**Interfaces:**
- View columns: `account_id`, `stock_id`, `shares`, `avg_cost`, `total_cost`, `cumulative_dividend`, `last_close`, `market_value`, `est_sell_commission`, `est_sell_tax`, `unrealized_pnl`
- Consumes: `positions`, `account`, `stocks`, `tax_rates`, latest `daily_prices`

- [x] **Step 1: Write failing test** — seed buy position + close; assert unrealized = MV − fee − tax − total_cost
- [x] **Step 2: Implement view**
- [x] **Step 3: Run test — green**

## Task 2: vw_realized_pnl

**Files:**
- Create: `sql/ddl/022_vw_realized_pnl.sql`
- Create: `tests/test_vw_realized_pnl.py`

**Interfaces:**
- One row per `SELL` trade: `account_id`, `stock_id`, `trade_id`, `trade_date`, `shares`, `proceeds`, `commission`, `tax`, `cost_basis`, `realized_pnl`
- `cost_basis` / `realized_pnl` from running avg after prior trades (same account+stock)

- [x] **Step 4: Failing test** — BUY then SELL; hand-calc realized
- [x] **Step 5: Implement view** (recursive CTE or numbered running state)
- [x] **Step 6: Tests green**

## Task 3: usp_reconcile_positions

**Files:**
- Create: `sql/procedures/usp_reconcile_positions.sql`
- Create: `tests/test_usp_reconcile_positions.py`

**Interfaces:**
- `usp_reconcile_positions` — no params; result set columns include `account_id`, `stock_id`, `pos_shares`, `rebuild_shares`, `pos_total_cost`, `rebuild_total_cost`, `pos_avg_cost`, `rebuild_avg_cost`, `diff_reason`

- [x] **Step 7: Failing tests** — corrupt shares → diff; clean state → empty
- [x] **Step 8: Implement procedure** (temp table + trade loop + FULL OUTER JOIN)
- [x] **Step 9: Tests green**

## Task 4: M3 wrap-up + PR

- [x] **Step 10:** `notes/day19.md`; tick Day 19 in learning-map; README M3 + 刻意簡化
- [ ] **Step 11:** Commit, push, open PR closing #20; note tag `v0.3` after merge (or annotate on merge)
