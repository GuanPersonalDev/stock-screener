USE StockLab;
GO

IF OBJECT_ID(N'dbo.nav_snapshots', N'U') IS NULL
CREATE TABLE dbo.nav_snapshots(
    account_id INT NOT NULL,
    trade_date DATE NOT NULL,
    cash_balance DECIMAL(18, 2) NOT NULL,
    market_value DECIMAL(18, 2) NOT NULL,
    nav DECIMAL(18, 2) NOT NULL,
    created_at DATETIME2(0) NOT NULL
        CONSTRAINT DF_nav_snapshots_created_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_nav_snapshots PRIMARY KEY (account_id, trade_date),
    CONSTRAINT FK_nav_snapshots_account FOREIGN KEY (account_id)
        REFERENCES dbo.account(account_id),
    CONSTRAINT CK_nav_snapshots_cash_balance CHECK (cash_balance IS NOT NULL),
    CONSTRAINT CK_nav_snapshots_market_value CHECK (market_value >= 0)
);
GO
