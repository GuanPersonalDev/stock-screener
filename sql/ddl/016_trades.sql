USE StockLab;
GO

-- Append-only fill details. Corrections are never UPDATEd/DELETEd here;
-- fix cash via cash_ledger reversing entries and re-reconcile positions.
IF OBJECT_ID(N'dbo.trades', N'U') IS NULL
CREATE TABLE dbo.trades(
    trade_id INT IDENTITY(1, 1) NOT NULL,
    order_id INT NOT NULL,
    account_id INT NOT NULL,
    stock_id VARCHAR(10) NOT NULL,
    side VARCHAR(4) NOT NULL,
    trade_date DATE NOT NULL,
    shares INT NOT NULL,
    price DECIMAL(10, 2) NOT NULL,
    proceeds DECIMAL(18, 2) NOT NULL,
    commission DECIMAL(18, 2) NOT NULL,
    tax DECIMAL(18, 2) NOT NULL
        CONSTRAINT DF_trades_tax DEFAULT (0),
    created_at DATETIME2(0) NOT NULL
        CONSTRAINT DF_trades_created_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_trades PRIMARY KEY (trade_id),
    CONSTRAINT FK_trades_orders FOREIGN KEY (order_id)
        REFERENCES dbo.orders(order_id),
    CONSTRAINT FK_trades_account FOREIGN KEY (account_id)
        REFERENCES dbo.account(account_id),
    CONSTRAINT FK_trades_stocks FOREIGN KEY (stock_id)
        REFERENCES dbo.stocks(stock_id),
    CONSTRAINT CK_trades_side CHECK (side IN ('BUY', 'SELL')),
    CONSTRAINT CK_trades_shares CHECK (shares > 0 AND shares % 1000 = 0),
    CONSTRAINT CK_trades_price CHECK (price > 0),
    CONSTRAINT CK_trades_proceeds CHECK (proceeds >= 0),
    CONSTRAINT CK_trades_commission CHECK (commission >= 0),
    CONSTRAINT CK_trades_tax CHECK (tax >= 0)
);
GO
