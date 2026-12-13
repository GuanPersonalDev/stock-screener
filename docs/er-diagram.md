# StockLab ER Diagram

依目前 `sql/ddl/` 的結構繪製。`daily_prices` 與 `daily_valuations` 的主鍵為 `(stock_id, trade_date)`，`stock_id` 同時外鍵參照 `stocks`。`crawl_status`、`backfill_requests`、`etl_log` 彼此無外鍵。

M3 帳務表以 `account` 為中心；`trades`／`cash_ledger` 為只新增的帳。

```mermaid
erDiagram
    stocks ||--o{ daily_prices : "stock_id"
    stocks ||--o{ daily_valuations : "stock_id"
    stocks ||--o{ corporate_actions : "stock_id"
    stocks ||--o{ watchlist : "stock_id"
    stocks ||--o{ orders : "stock_id"
    stocks ||--o{ trades : "stock_id"
    stocks ||--o{ positions : "stock_id"
    tax_rates ||--o| stocks : "security_type"
    account ||--o{ watchlist : "account_id"
    account ||--o{ orders : "account_id"
    account ||--o{ trades : "account_id"
    account ||--o{ cash_ledger : "account_id"
    account ||--o{ positions : "account_id"
    account ||--o{ nav_snapshots : "account_id"
    orders ||--o{ trades : "order_id"
    cash_ledger ||--o| cash_ledger : "reverses_ledger_id"

    stocks {
        varchar stock_id PK
        nvarchar stock_name
        nvarchar industry
        nvarchar market
        varchar security_type
        varchar listing_status
    }

    daily_prices {
        varchar stock_id PK "FK"
        date trade_date PK
        decimal open_price
        decimal high_price
        decimal low_price
        decimal close_price
        bigint trade_volume
        bigint trade_value
    }

    daily_valuations {
        varchar stock_id PK "FK"
        date trade_date PK
        decimal price_to_earnings_ratio
        decimal dividend_yield
        decimal price_to_book_ratio
    }

    trading_calendar {
        date cal_date PK
        bit is_trading_day
    }

    tax_rates {
        varchar security_type PK
        decimal tax_rate
        nvarchar note
    }

    corporate_actions {
        int action_id PK
        varchar stock_id FK
        date ex_date
        decimal cash_dividend
        decimal stock_dividend_ratio
        date pay_date
    }

    crawl_status {
        varchar dataset PK
        date trade_date PK
        varchar status
    }

    backfill_requests {
        int id PK
        date start_date
        date end_date
        bit is_force_backfill
        varchar status
        datetime2 created_time
        datetime2 finished_time
    }

    etl_log {
        int id PK
        date trade_date
        varchar status
        int load_count
        nvarchar error_message
        datetime2 created_time
    }

    account {
        int account_id PK
        nvarchar account_name
        decimal initial_cash
        decimal fee_rate
        decimal fee_discount
        decimal min_fee
        bit is_temporary
    }

    watchlist {
        int account_id PK "FK"
        varchar stock_id PK "FK"
        datetime2 added_at
    }

    orders {
        int order_id PK
        int account_id FK
        varchar stock_id FK
        varchar side
        int lots
        varchar status
        date placed_on
        date valid_for_date
        decimal reserve_amount
    }

    trades {
        int trade_id PK
        int order_id FK
        int account_id FK
        varchar stock_id FK
        varchar side
        date trade_date
        int shares
        decimal price
        decimal proceeds
        decimal commission
        decimal tax
    }

    cash_ledger {
        int ledger_id PK
        int account_id FK
        varchar entry_type
        decimal amount
        date entry_date
        date settle_date
        int reverses_ledger_id FK
    }

    positions {
        int account_id PK "FK"
        varchar stock_id PK "FK"
        int shares
        decimal total_cost
        decimal avg_cost
        decimal cumulative_dividend
    }

    nav_snapshots {
        int account_id PK "FK"
        date trade_date PK
        decimal cash_balance
        decimal market_value
        decimal nav
    }
```
