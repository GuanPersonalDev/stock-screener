USE StockLab;
GO

IF OBJECT_ID(N'dbo.account', N'U') IS NULL
CREATE TABLE dbo.account(
    account_id INT IDENTITY(1, 1) NOT NULL,
    account_name NVARCHAR(50) NOT NULL,
    initial_cash DECIMAL(18, 2) NOT NULL,
    fee_rate DECIMAL(8, 6) NOT NULL
        CONSTRAINT DF_account_fee_rate DEFAULT (0.001425),
    fee_discount DECIMAL(5, 4) NOT NULL
        CONSTRAINT DF_account_fee_discount DEFAULT (1.0000),
    min_fee DECIMAL(10, 2) NOT NULL
        CONSTRAINT DF_account_min_fee DEFAULT (20.00),
    is_temporary BIT NOT NULL
        CONSTRAINT DF_account_is_temporary DEFAULT (0),
    created_at DATETIME2(0) NOT NULL
        CONSTRAINT DF_account_created_at DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_account PRIMARY KEY (account_id),
    CONSTRAINT CK_account_initial_cash CHECK (initial_cash >= 0),
    CONSTRAINT CK_account_fee_rate CHECK (fee_rate >= 0 AND fee_rate < 1),
    CONSTRAINT CK_account_fee_discount CHECK (fee_discount > 0 AND fee_discount <= 1),
    CONSTRAINT CK_account_min_fee CHECK (min_fee >= 0)
);
GO
