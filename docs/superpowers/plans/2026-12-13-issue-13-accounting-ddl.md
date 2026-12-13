# Issue #13 Accounting DDL Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline) to implement this plan task-by-task.

**Goal:** Add M3 append-only accounting / market support tables with CHECK constraints so order status and ledger entry types are enforced, rebuildable from numbered DDL.

**Architecture:** New idempotent DDL files `010`–`019` (one table each). Do not edit `001_stocks.sql` — `security_type` already exists. Seed `tax_rates` for STOCK/ETF/BOND_ETF. Tests apply DDL then assert illegal order status is rejected.

**Tech Stack:** SQL Server / T-SQL, pytest + pymssql, notes/day12.md for ledger-type glossary

**Spec:** GitHub Issue #13 + `docs/learning-map.md` Day 12 + `docs/stock-screener-tech-design.md` §2.2 / §2.5

## File Structure

- `sql/ddl/010_trading_calendar.sql` … `019_nav_snapshots.sql` — new tables
- `tests/test_accounting_ddl.py` — tables exist; order status CHECK; ledger entry_type CHECK
- `notes/day12.md` — ledger entry type → business event map
- `docs/er-diagram.md` — extend Mermaid for M3 tables
- `docs/learning-map.md` — Day 12 checkboxes

## Task 1: Market support DDL

- [ ] `trading_calendar`, `tax_rates` (seed rates), `corporate_actions`

## Task 2: Accounting DDL

- [ ] `account`, `watchlist`, `orders` (status CHECK), `trades`, `cash_ledger` (entry_type CHECK + reverses_ledger_id), `positions`, `nav_snapshots`

## Task 3: Tests + docs + PR

- [ ] Integration tests; day12 notes; ER diagram; learning-map; open PR closes #13
