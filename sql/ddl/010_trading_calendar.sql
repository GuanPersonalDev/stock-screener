USE StockLab;
GO

IF OBJECT_ID(N'dbo.trading_calendar', N'U') IS NULL
CREATE TABLE dbo.trading_calendar(
    cal_date DATE NOT NULL,
    is_trading_day BIT NOT NULL,
    CONSTRAINT PK_trading_calendar PRIMARY KEY (cal_date)
);
GO
