USE StockLab;
GO

-- Append-only cash journal. Mistakes are offset by a reversing row
-- (same entry_type, opposite signed amount, reverses_ledger_id set).
IF OBJECT_ID(N'dbo.cash_ledger', N'U') IS NULL
CREATE TABLE dbo.cash_ledger(
    ledger_id INT IDENTITY(1, 1) NOT NULL,
    account_id INT NOT NULL,
    entry_type VARCHAR(20) NOT NULL,
    amount DECIMAL(18, 2) NOT NULL,
    entry_date DATE NOT NULL,
    settle_date DATE NULL,
    related_order_id INT NULL,
    related_trade_id INT NULL,
    reverses_ledger_id INT NULL,
    memo NVARCHAR(200) NULL,
    created_at DATETIME2(0) NOT NULL
        CONSTRAINT DF_cash_ledger_created_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_cash_ledger PRIMARY KEY (ledger_id),
    CONSTRAINT FK_cash_ledger_account FOREIGN KEY (account_id)
        REFERENCES dbo.account(account_id),
    CONSTRAINT FK_cash_ledger_orders FOREIGN KEY (related_order_id)
        REFERENCES dbo.orders(order_id),
    CONSTRAINT FK_cash_ledger_trades FOREIGN KEY (related_trade_id)
        REFERENCES dbo.trades(trade_id),
    CONSTRAINT FK_cash_ledger_reverses FOREIGN KEY (reverses_ledger_id)
        REFERENCES dbo.cash_ledger(ledger_id),
    CONSTRAINT CK_cash_ledger_entry_type CHECK (
        entry_type IN (
            'BUY_PAYABLE',
            'SELL_RECEIVABLE',
            'SETTLEMENT',
            'RESERVE',
            'RESERVE_RELEASE',
            'FEE_REBATE',
            'CASH_DIVIDEND',
            'NHI_SURCHARGE'
        )
    ),
    CONSTRAINT CK_cash_ledger_amount CHECK (amount <> 0)
);
GO
