-- Apply as database administrator ONLY in a dedicated DataTrustDemo database.
-- SQL Server 2022 Developer; synthetic portfolio data only.
IF DB_NAME() <> N'DataTrustDemo' THROW 51000, 'Expected DataTrustDemo database.', 1;
IF SCHEMA_ID(N'datatrust') IS NULL EXEC(N'CREATE SCHEMA datatrust AUTHORIZATION dbo');
GO
IF OBJECT_ID(N'datatrust.schema_version', N'U') IS NULL
BEGIN
    CREATE TABLE datatrust.schema_version (version int NOT NULL PRIMARY KEY CHECK (version = 1));
    INSERT datatrust.schema_version VALUES (1);
END;
IF NOT EXISTS (SELECT 1 FROM datatrust.schema_version WHERE version = 1)
    THROW 51001, 'Unexpected DataTrust schema version.', 1;
GO
IF OBJECT_ID(N'datatrust.batches', N'U') IS NULL
CREATE TABLE datatrust.batches (
    batch_id char(64) COLLATE Latin1_General_100_BIN2 NOT NULL PRIMARY KEY,
    engine_version nvarchar(64) NOT NULL,
    rule_version nvarchar(64) NOT NULL,
    rule_sha256 char(64) NOT NULL,
    rule_json nvarchar(max) NOT NULL CHECK (ISJSON(rule_json) = 1),
    source_count int NOT NULL CHECK (source_count >= 0),
    row_count int NOT NULL CHECK (row_count >= 0),
    completed_at nvarchar(40) NOT NULL,
    loaded_at datetime2(6) NOT NULL DEFAULT SYSUTCDATETIME()
);
IF OBJECT_ID(N'datatrust.source_files', N'U') IS NULL
CREATE TABLE datatrust.source_files (
    batch_id char(64) COLLATE Latin1_General_100_BIN2 NOT NULL REFERENCES datatrust.batches(batch_id),
    file_name nvarchar(255) COLLATE Latin1_General_100_BIN2 NOT NULL,
    sha256 char(64) NOT NULL,
    raw_bytes varbinary(max) NOT NULL,
    PRIMARY KEY (batch_id,file_name)
);
IF OBJECT_ID(N'datatrust.decisions', N'U') IS NULL
CREATE TABLE datatrust.decisions (
    batch_id char(64) COLLATE Latin1_General_100_BIN2 NOT NULL,
    file_name nvarchar(255) COLLATE Latin1_General_100_BIN2 NOT NULL,
    record_no int NOT NULL CHECK (record_no > 0),
    raw_json nvarchar(max) NOT NULL CHECK (ISJSON(raw_json) = 1),
    business_key nvarchar(64) COLLATE Latin1_General_100_BIN2 NULL,
    candidate_json nvarchar(max) NULL CHECK (ISJSON(candidate_json) = 1),
    decision varchar(11) COLLATE Latin1_General_100_BIN2 NOT NULL CHECK (decision IN ('accepted','corrected','duplicate','quarantined')),
    reasons_json nvarchar(max) NOT NULL CHECK (ISJSON(reasons_json) = 1),
    winner_file nvarchar(255) COLLATE Latin1_General_100_BIN2 NULL,
    winner_record int NULL,
    PRIMARY KEY (batch_id,file_name,record_no),
    FOREIGN KEY (batch_id,file_name) REFERENCES datatrust.source_files(batch_id,file_name),
    FOREIGN KEY (batch_id,winner_file,winner_record) REFERENCES datatrust.decisions(batch_id,file_name,record_no),
    CHECK ((decision = 'duplicate' AND winner_file IS NOT NULL AND winner_record IS NOT NULL)
        OR (decision <> 'duplicate' AND winner_file IS NULL AND winner_record IS NULL))
);
IF OBJECT_ID(N'datatrust.verified_records', N'U') IS NULL
CREATE TABLE datatrust.verified_records (
    batch_id char(64) COLLATE Latin1_General_100_BIN2 NOT NULL,
    business_key nvarchar(64) COLLATE Latin1_General_100_BIN2 NOT NULL,
    order_id nvarchar(32) NOT NULL,
    line_no int NOT NULL CHECK (line_no > 0),
    sku nvarchar(128) NOT NULL,
    quantity int NOT NULL CHECK (quantity > 0),
    unit_price_cents bigint NOT NULL CHECK (unit_price_cents >= 0),
    currency nvarchar(16) NOT NULL,
    status nvarchar(16) NOT NULL CHECK (status IN ('OPEN','SHIPPED','CANCELLED')),
    order_date date NOT NULL,
    source_file nvarchar(255) COLLATE Latin1_General_100_BIN2 NOT NULL,
    source_record int NOT NULL,
    PRIMARY KEY (batch_id,business_key),
    FOREIGN KEY (batch_id,source_file,source_record) REFERENCES datatrust.decisions(batch_id,file_name,record_no)
);
IF OBJECT_ID(N'datatrust.correction_audit', N'U') IS NULL
CREATE TABLE datatrust.correction_audit (
    batch_id char(64) COLLATE Latin1_General_100_BIN2 NOT NULL,
    file_name nvarchar(255) COLLATE Latin1_General_100_BIN2 NOT NULL,
    record_no int NOT NULL,
    field nvarchar(64) COLLATE Latin1_General_100_BIN2 NOT NULL,
    rule_id nvarchar(64) NOT NULL,
    before_value nvarchar(max) NOT NULL,
    after_value nvarchar(max) NOT NULL,
    PRIMARY KEY (batch_id,file_name,record_no,field),
    FOREIGN KEY (batch_id,file_name,record_no) REFERENCES datatrust.decisions(batch_id,file_name,record_no)
);
GO
CREATE OR ALTER VIEW datatrust.exception_queue AS
SELECT batch_id,file_name,record_no,business_key,raw_json,reasons_json
FROM datatrust.decisions WHERE decision = 'quarantined';
GO
CREATE OR ALTER VIEW datatrust.batch_reconciliation AS
SELECT b.batch_id,b.row_count AS input_rows,COUNT(d.record_no) AS classified_rows,
    SUM(CASE WHEN d.decision='accepted' THEN 1 ELSE 0 END) AS accepted,
    SUM(CASE WHEN d.decision='corrected' THEN 1 ELSE 0 END) AS corrected,
    SUM(CASE WHEN d.decision='duplicate' THEN 1 ELSE 0 END) AS duplicates,
    SUM(CASE WHEN d.decision='quarantined' THEN 1 ELSE 0 END) AS quarantined,
    (SELECT COUNT(*) FROM datatrust.verified_records v WHERE v.batch_id=b.batch_id) AS verified
FROM datatrust.batches b LEFT JOIN datatrust.decisions d ON d.batch_id=b.batch_id
GROUP BY b.batch_id,b.row_count;
GO
IF DATABASE_PRINCIPAL_ID(N'datatrust_loader_role') IS NULL
    CREATE ROLE datatrust_loader_role;
GRANT SELECT ON SCHEMA::datatrust TO datatrust_loader_role;
GRANT INSERT ON OBJECT::datatrust.batches TO datatrust_loader_role;
GRANT INSERT ON OBJECT::datatrust.source_files TO datatrust_loader_role;
GRANT INSERT ON OBJECT::datatrust.decisions TO datatrust_loader_role;
GRANT INSERT ON OBJECT::datatrust.verified_records TO datatrust_loader_role;
GRANT INSERT ON OBJECT::datatrust.correction_audit TO datatrust_loader_role;
-- No UPDATE, DELETE, ALTER, CREATE TABLE or schema-administration rights.
