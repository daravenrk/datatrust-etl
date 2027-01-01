"""Provision a NEW synthetic demo database on a dedicated development instance.

Requires a master-database administrator. The actual loader never receives these
credentials. Refuses to replace an existing database or login.
"""
from contextlib import closing
import os
from pathlib import Path
import re
import time

import pyodbc

ROOT = Path(__file__).resolve().parents[1]


def main():
    master = os.environ["DATATRUST_SQL_ADMIN_MASTER"]
    admin = os.environ["DATATRUST_SQL_ADMIN_DEMO"]
    password = os.environ["DATATRUST_SQL_LOADER_PASSWORD"]
    if not re.fullmatch(r"[A-Za-z0-9!@#$%^&*_-]{16,128}", password):
        raise ValueError("Provide a strong, 16–128 character demo loader password")
    for attempt in range(45):
        try:
            connection = pyodbc.connect(master, autocommit=True, timeout=3)
            break
        except pyodbc.Error:
            if attempt == 44:
                raise RuntimeError("Dedicated SQL Server development instance did not become ready") from None
            time.sleep(3)
    with closing(connection) as conn, closing(conn.cursor()) as cur:
        if cur.execute("SELECT DB_NAME()").fetchone()[0] != "master":
            raise ValueError("Provisioning requires a master database connection")
        db_id, login_id = cur.execute("SELECT DB_ID(N'DataTrustDemo'), SUSER_ID(N'datatrust_loader')").fetchone()
        if db_id is not None or login_id is not None:
            raise ValueError("Demo database or loader login already exists; refusing to replace")
        cur.execute("CREATE DATABASE DataTrustDemo")
        cur.execute("""DECLARE @p nvarchar(128) = ?;
            DECLARE @sql nvarchar(max) = N'CREATE LOGIN [datatrust_loader] WITH PASSWORD = '
                + QUOTENAME(@p, '''') + N', CHECK_POLICY=ON, DEFAULT_DATABASE=[DataTrustDemo]';
            EXEC sys.sp_executesql @sql;""", password)
    with closing(pyodbc.connect(admin, autocommit=True, timeout=10)) as conn, closing(conn.cursor()) as cur:
        if cur.execute("SELECT DB_NAME()").fetchone()[0] != "DataTrustDemo":
            raise ValueError("Wrong destination database")
        script = (ROOT / "sql/sqlserver/schema.sql").read_text(encoding="utf-8")
        for batch in re.split(r"(?im)^\s*GO\s*$", script):
            if batch.strip():
                cur.execute(batch)
        cur.execute("CREATE USER [datatrust_loader] FOR LOGIN [datatrust_loader];")
        cur.execute("ALTER ROLE datatrust_loader_role ADD MEMBER [datatrust_loader];")
    print("Created dedicated synthetic DataTrustDemo with an insert/read-only loader role.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never print a credential-bearing connection string or dynamic login statement.
        raise SystemExit(f"Provisioning failed ({type(exc).__name__}); inspect the dedicated instance and prerequisites.") from None
