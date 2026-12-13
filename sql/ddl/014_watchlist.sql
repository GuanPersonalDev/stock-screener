USE StockLab;
GO

IF OBJECT_ID(N'dbo.watchlist', N'U') IS NULL
CREATE TABLE dbo.watchlist(
    account_id INT NOT NULL,
    stock_id VARCHAR(10) NOT NULL,
    added_at DATETIME2(0) NOT NULL
        CONSTRAINT DF_watchlist_added_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_watchlist PRIMARY KEY (account_id, stock_id),
    CONSTRAINT FK_watchlist_account FOREIGN KEY (account_id)
        REFERENCES dbo.account(account_id),
    CONSTRAINT FK_watchlist_stocks FOREIGN KEY (stock_id)
        REFERENCES dbo.stocks(stock_id)
);
GO
