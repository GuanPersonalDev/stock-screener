USE StockLab;
GO

IF OBJECT_ID(N'dbo.orders', N'U') IS NULL
CREATE TABLE dbo.orders(
    order_id INT IDENTITY(1, 1) NOT NULL,
    account_id INT NOT NULL,
    stock_id VARCHAR(10) NOT NULL,
    side VARCHAR(4) NOT NULL,
    lots INT NOT NULL,
    status VARCHAR(10) NOT NULL,
    placed_on DATE NOT NULL,
    valid_for_date DATE NOT NULL,
    reserve_amount DECIMAL(18, 2) NULL,
    reject_reason NVARCHAR(200) NULL,
    placed_at DATETIME2(0) NOT NULL
        CONSTRAINT DF_orders_placed_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_orders PRIMARY KEY (order_id),
    CONSTRAINT FK_orders_account FOREIGN KEY (account_id)
        REFERENCES dbo.account(account_id),
    CONSTRAINT FK_orders_stocks FOREIGN KEY (stock_id)
        REFERENCES dbo.stocks(stock_id),
    CONSTRAINT CK_orders_side CHECK (side IN ('BUY', 'SELL')),
    CONSTRAINT CK_orders_lots CHECK (lots > 0),
    CONSTRAINT CK_orders_status CHECK (
        status IN ('PENDING', 'FILLED', 'REJECTED', 'CANCELLED', 'EXPIRED')
    ),
    CONSTRAINT CK_orders_reserve_amount CHECK (
        reserve_amount IS NULL OR reserve_amount >= 0
    )
);
GO
