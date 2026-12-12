# Issue #11 Index Tuning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (inline) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure Day 8–10 query I/O, add indexes so at least one plan flips Scan→Seek, document numbers, finish M2 with README + `v0.2`.

**Architecture:** Keep PK clustered on `(stock_id, trade_date)`. Add nonclustered indexes whose leading key is `trade_date` (and covering INCLUDE columns) so date-filtered / date-partitioned access paths can Seek. Capture before/after with `SET STATISTICS IO ON` + actual plans via sqlcmd in Docker.

**Tech Stack:** SQL Server 2022, T-SQL DDL, pytest/pymssql for index existence + SARGable regression notes

**Spec:** GitHub Issue #11 + `docs/learning-map.md` Day 11 + `docs/stock-screener-tech-design.md` §2

## Global Constraints

- New indexes live in a new numbered DDL under `sql/ddl/` (idempotent `IF NOT EXISTS`)
- Do not change existing PK definitions
- Document real logical-read numbers from this StockLab instance
- Annotated tag `v0.2` for M2

## Review Focus

- At least one query truly Seek after the index (not just lower reads)
- Notes explain SARGable and call out any non-SARGable patterns in repo SQL
- README M2 section includes index before/after table

## File Structure

- `sql/ddl/009_indexes_m2.sql` — nonclustered indexes on prices/valuations
- `sql/queries/index_tuning_probes.sql` — repeatable probe queries for IO/plan capture
- `notes/day11.md` — before/after logical reads + Scan→Seek explanation
- `README.md` — M2 wrap-up + index tuning numbers
- `docs/learning-map.md` — Day 11 checkboxes
- `tests/test_indexes_m2.py` — indexes exist; optional probe runs without error

## Task 1: Baseline measurement + probe SQL

**Files:** `sql/queries/index_tuning_probes.sql`

- [ ] Add probes: single-day prices by `trade_date`, Day 8 latest-row style filter, valuations by date, SARGable vs non-SARGable demo
- [ ] Run with STATISTICS IO + SHOWPLAN_TEXT **before** indexes; record numbers
- [ ] Commit after notes capture (or with Task 2)

## Task 2: Indexes + remeasure

**Files:** `sql/ddl/009_indexes_m2.sql`, `tests/test_indexes_m2.py`

- [ ] Create `IX_daily_prices_trade_date` / `IX_daily_valuations_trade_date` with INCLUDE covering common columns
- [ ] Apply DDL; remeasure; confirm Scan→Seek on date probe
- [ ] Integration test: indexes present
- [ ] Commit

## Task 3: Docs + M2 tag + PR

**Files:** `notes/day11.md`, `README.md`, `docs/learning-map.md`

- [ ] Write day11 notes with before/after table and SARGable section
- [ ] README M2 section + index tuning data
- [ ] Learning-map Day 11 complete
- [ ] Annotated tag `v0.2`
- [ ] Push PR closing #11
