USE StockLab;
GO

IF OBJECT_ID(N'dbo.positions', N'U') IS NULL
CREATE TABLE dbo.positions(
    account_id INT NOT NULL,
    stock_id VARCHAR(10) NOT NULL,
    shares INT NOT NULL,
    total_cost DECIMAL(18, 2) NOT NULL,
    avg_cost DECIMAL(18, 6) NOT NULL,
    cumulative_dividend DECIMAL(18, 2) NOT NULL
        CONSTRAINT DF_positions_cumulative_dividend DEFAULT (0),
    updated_at DATETIME2(0) NOT NULL
        CONSTRAINT DF_positions_updated_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_positions PRIMARY KEY (account_id, stock_id),
    CONSTRAINT FK_positions_account FOREIGN KEY (account_id)
        REFERENCES dbo.account(account_id),
    CONSTRAINT FK_positions_stocks FOREIGN KEY (stock_id)
        REFERENCES dbo.stocks(stock_id),
    CONSTRAINT CK_positions_shares CHECK (shares >= 0),
    CONSTRAINT CK_positions_total_cost CHECK (total_cost >= 0),
    CONSTRAINT CK_positions_avg_cost CHECK (avg_cost >= 0),
    CONSTRAINT CK_positions_cumulative_dividend CHECK (cumulative_dividend >= 0)
);
GO
