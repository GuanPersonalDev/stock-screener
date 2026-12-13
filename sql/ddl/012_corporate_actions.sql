USE StockLab;
GO

IF OBJECT_ID(N'dbo.corporate_actions', N'U') IS NULL
CREATE TABLE dbo.corporate_actions(
    action_id INT IDENTITY(1, 1) NOT NULL,
    stock_id VARCHAR(10) NOT NULL,
    ex_date DATE NOT NULL,
    cash_dividend DECIMAL(12, 6) NULL,
    stock_dividend_ratio DECIMAL(12, 8) NULL,
    pay_date DATE NULL,
    CONSTRAINT PK_corporate_actions PRIMARY KEY (action_id),
    CONSTRAINT UQ_corporate_actions_stock_ex UNIQUE (stock_id, ex_date),
    CONSTRAINT FK_corporate_actions_stocks FOREIGN KEY (stock_id)
        REFERENCES dbo.stocks(stock_id),
    CONSTRAINT CK_corporate_actions_cash_dividend CHECK (
        cash_dividend IS NULL OR cash_dividend >= 0
    ),
    CONSTRAINT CK_corporate_actions_stock_dividend_ratio CHECK (
        stock_dividend_ratio IS NULL OR stock_dividend_ratio >= 0
    ),
    CONSTRAINT CK_corporate_actions_has_action CHECK (
        cash_dividend IS NOT NULL OR stock_dividend_ratio IS NOT NULL
    )
);
GO
