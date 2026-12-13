USE StockLab;
GO

IF OBJECT_ID(N'dbo.tax_rates', N'U') IS NULL
CREATE TABLE dbo.tax_rates(
    security_type VARCHAR(10) NOT NULL,
    tax_rate DECIMAL(8, 6) NOT NULL,
    note NVARCHAR(100) NULL,
    CONSTRAINT PK_tax_rates PRIMARY KEY (security_type),
    CONSTRAINT CK_tax_rates_security_type CHECK (security_type IN ('STOCK', 'ETF', 'BOND_ETF')),
    CONSTRAINT CK_tax_rates_tax_rate CHECK (tax_rate >= 0 AND tax_rate < 1)
);
GO

-- Seed default TWSE securities-transaction tax rates (idempotent).
MERGE dbo.tax_rates AS t
USING (VALUES
    ('STOCK',    CAST(0.003000 AS DECIMAL(8, 6)), N'普通股證交稅 0.3%'),
    ('ETF',      CAST(0.001000 AS DECIMAL(8, 6)), N'ETF 證交稅 0.1%'),
    ('BOND_ETF', CAST(0.001000 AS DECIMAL(8, 6)), N'債券 ETF 依公告；預設 0.1%，日後可調整')
) AS s(security_type, tax_rate, note)
ON t.security_type = s.security_type
WHEN NOT MATCHED THEN
    INSERT (security_type, tax_rate, note)
    VALUES (s.security_type, s.tax_rate, s.note);
GO
