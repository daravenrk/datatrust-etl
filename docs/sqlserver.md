# Microsoft SQL Server integration — v0.2.0

The optional target adapter copies the **completed** synthetic SQLite batch into a
dedicated SQL Server 2022 Developer database named `DataTrustDemo`. It does not
maintain a second correction rule engine. The loader rereads the original bytes
and rule revision from SQLite, verifies hashes and batch identity, replays the
same Python correction logic, and checks every decision, verified row and audit
change before writing.

```mermaid
flowchart LR
    A[C# or Python extraction] --> B[Deterministic Python ETL]
    B --> C[(SQLite evidence ledger)]
    C --> D[Read-only snapshot and source replay]
    D --> E[Transactional SQL Server loader]
    E --> F[(DataTrustDemo)]
    F --> G[Readback and reconciliation]
    G -->|Match| H[Commit or reuse batch]
    G -->|Mismatch| I[Rollback and report drift]
```

## Design decisions

- **Separate extraction, correction, and loading.** SQL Server does not guess
  values or resolve quarantined records.
- **Reproduce evidence, not just final data.** All five ledger tables are copied,
  including the raw file bytes, each decision, duplicate lineage and correction
  audit. SQL Server foreign keys are immediate, so canonical decisions are
  inserted before duplicates.
- **One transaction per batch.** A transaction-owned application lock serializes
  equivalent batch loads; constraints and full SQL readback precede commit.
  Concurrent legitimate replays reuse an existing batch rather than reinsert.
- **Content comparison, no overwrite.** Readback matches logical content from
  the SQLite snapshot, including a SHA-256 fingerprint. Completion and SQL
  load timestamps are provenance only: independent runs of identical inputs
  and rule/engine versions may have different timestamps. The target retains
  the first published completion timestamp. Any other target drift halts the
  loader for human investigation.
- **Least-privilege runtime.** A separate database administrator applies the
  schema. The loader role can read and insert the five tables, not update,
  delete, change schema or change permissions. This restricts accidental writes
  but is not a cryptographic audit guarantee; a principal with insert access can
  still insert data outside the adapter. Only connect to the isolated demo DB.
- SQL Server target uses `date` and `bigint` for canonical dates and integer
  cents; evidence text and original bytes are retained without normalization.
- Package version 0.2.0 adds the SQL Server target. Correction engine version
  remains 0.1.0 so previous content-derived batch IDs remain valid.

## Try the local demonstration

Use a separate development environment with Python 3.11+, Docker (x86-64 Linux
containers), Microsoft ODBC Driver 18 for SQL Server and Docker-compatible
resource capacity. The SQL Server Developer image is for development and testing,
not production; review Microsoft's terms before accepting its license. The
project's GitHub Actions job uses an ephemeral isolated Developer container.

Install the optional Python dependency:

```bash
python -m pip install -r requirements-sqlserver.txt
```

Official Microsoft prerequisites:
- [SQL Server containers on Linux](https://learn.microsoft.com/en-us/sql/linux/quickstart-install-connect-docker)
- [ODBC Driver for SQL Server](https://learn.microsoft.com/en-us/sql/connect/odbc/download-odbc-driver-for-sql-server)
- [Microsoft ODBC driver installation on Linux](https://learn.microsoft.com/en-us/sql/connect/odbc/linux/installing-the-microsoft-odbc-driver-for-sql-server-on-linux)

On Linux, for a **new dedicated** disposable instance, generate two new
strong passwords using your approved password manager; set the SA password in
the `MSSQL_SA_PASSWORD` environment variable. Do not put credentials into Git,
shell history or README files. If you have reviewed and accepted Microsoft's
Developer license, start the local container:

```bash
docker run -d --name datatrust-sql-demo \
  -e ACCEPT_EULA=Y -e MSSQL_PID=Developer -e MSSQL_SA_PASSWORD \
  -p 127.0.0.1:14333:1433 mcr.microsoft.com/mssql/server:2022-latest
```

Set these temporary environment variables securely using the approved secret
mechanism for your workstation. The examples show the connection-string shape
only, not actual credentials. The certificate bypass is appropriate only for
this disposable local developer container; production must validate the server
certificate.

| Environment variable | Purpose |
|---|---|
| DATATRUST_SQL_ADMIN_MASTER | `DRIVER={ODBC Driver 18 for SQL Server};SERVER=127.0.0.1,14333;DATABASE=master;UID=sa;PWD=<SA password>;Encrypt=yes;TrustServerCertificate=yes;` |
| DATATRUST_SQL_ADMIN_DEMO | Same SQL instance and SA login, but `DATABASE=DataTrustDemo` |
| DATATRUST_SQL_LOADER_PASSWORD | Separate strong password for the demo loader login |
| DATATRUST_SQL_CONNECTION | Same SQL instance, `DATABASE=DataTrustDemo;UID=datatrust_loader;PWD=<loader password>`, encrypted local demo connection |

Run provisioning **once** on your new disposable instance. It refuses to replace
an existing database or loader login. A partial provisioning failure requires
manual DBA inspection; it never drops an existing database automatically.
Alternatively, an administrator may create the database, apply
[`schema.sql`](../sql/sqlserver/schema.sql) in SSMS, create a dedicated login/user
and assign `datatrust_loader_role`.

```bash
python scripts/provision_sqlserver.py
python -m datatrust
python -m datatrust.sqlserver
python -m datatrust.sqlserver
```

After provisioning, unset the two administrator connection variables and loader
password variable before running the regular loader. Only the loader connection
is required. If the SQLite ledger contains multiple batches, specify
`--batch <batch-id>`. The second run reports that it reused the batch.

On Windows with ODBC Driver 18 installed, the same Python commands run in
PowerShell; use the PowerShell environment variable syntax and an isolated
SQL Server instance. The .NET extraction adapter and Windows/Linux orchestration
remain independently verified by the existing cross-platform CI matrix.

Inspect the result using SSMS or a SQL client connected to DataTrustDemo:

```sql
SELECT * FROM datatrust.batch_reconciliation;
SELECT decision, COUNT(*) AS rows FROM datatrust.decisions GROUP BY decision;
SELECT file_name, record_no, reasons_json FROM datatrust.exception_queue;
SELECT field, before_value, after_value, rule_id FROM datatrust.correction_audit;
```

## Test approach

The original 12 tests and 7 snapshot-boundary tests run on both Windows and
Linux without SQL Server. The separate live job uses fresh credentials and an
isolated SQL Server 2022 Developer container to test actual load and replay,
restricted identity, target drift detection, induced rollback, and concurrent
same-batch publication. The live tests intentionally create a trigger and use
administrator rights to simulate tampering; **do not run them on a valuable or
shared database**. They are skipped unless DATATRUST_SQL_INTEGRATION=1 is
explicitly set. The optional dependency and container image are scoped to the
live job.

## Boundaries

Only synthetic inputs are intended. No real enterprise connection strings,
schemas, data, or model credentials are included. SQL Server is an optional
destination, not a second source of truth. The design loads small batches in
memory: bulk staging, migration management, monitoring, certificate deployment,
backups and performance validation are future work. The target does not have
row-level security, a data-steward dashboard, or automated AI authority.
