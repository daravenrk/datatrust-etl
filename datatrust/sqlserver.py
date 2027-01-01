"""Optional SQL Server target; no change to the deterministic correction engine."""
from __future__ import annotations

import argparse
import csv
import io
from contextlib import closing
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from typing import Any

from .pipeline import ROOT, json_text, sha
from . import ENGINE_VERSION
from .rules import HEADERS, evaluate, reconcile, validate_rules

# Closed allowlist of schema objects and columns, not user-supplied identifiers.
TABLES = {
    "batches": ("batch_id", "engine_version", "rule_version", "rule_sha256", "rule_json", "source_count", "row_count", "completed_at"),
    "source_files": ("batch_id", "file_name", "sha256", "raw_bytes"),
    "decisions": ("batch_id", "file_name", "record_no", "raw_json", "business_key", "candidate_json", "decision", "reasons_json", "winner_file", "winner_record"),
    "verified_records": ("batch_id", "business_key", "order_id", "line_no", "sku", "quantity", "unit_price_cents", "currency", "status", "order_date", "source_file", "source_record"),
    "correction_audit": ("batch_id", "file_name", "record_no", "field", "rule_id", "before_value", "after_value"),
}
COUNTS = ("input_rows", "classified_rows", "accepted", "corrected", "duplicates", "quarantined", "verified")
KEY_LENGTHS = {"batches": 1, "source_files": 2, "decisions": 3, "verified_records": 2, "correction_audit": 4}
Snapshot = dict[str, list[tuple]]


def ordered(table: str, rows: list[tuple]) -> list[tuple]:
    return sorted(rows, key=lambda row: row[:KEY_LENGTHS[table]])


def canonical(row: Any) -> tuple:
    return tuple(v.isoformat() if isinstance(v, date) else bytes(v) if isinstance(v, (memoryview, bytearray)) else v for v in row)


def logical_snapshot(snapshot: Snapshot) -> Snapshot:
    # Completion timestamps may differ on independent hosts but do not define batch identity.
    return {t: [row[:-1] if t == "batches" else row for row in ordered(t, snapshot[t])] for t in TABLES}


def digest(snapshot: Snapshot) -> str:
    """Portable logical fingerprint including original binary input, excluding timestamps."""
    normalized = {t: [[{"hex": v.hex()} if isinstance(v, bytes) else v for v in row]
                      for row in rows] for t, rows in logical_snapshot(snapshot).items()}
    return hashlib.sha256(json_text(normalized).encode("utf-8")).hexdigest()


def validate_snapshot(snapshot: Snapshot) -> dict[str, int]:
    batch = snapshot["batches"]
    if len(batch) != 1:
        raise ValueError("Exactly one completed batch is required")
    bid, engine, version, rule_hash, rule_json, source_count, row_count, _ = batch[0]
    if not re.fullmatch(r"[0-9a-f]{64}", bid):
        raise ValueError("Invalid batch identity")
    rules = json.loads(rule_json)
    validate_rules(rules)
    if engine != ENGINE_VERSION:
        raise ValueError("Unsupported correction-engine version; use its matching loader")
    if rules.get("version") != version or sha(rule_json.encode("utf-8")) != rule_hash:
        raise ValueError("Ledger rule evidence failed hash/version verification")
    sources = snapshot["source_files"]
    if len(sources) != source_count or any(sha(row[3]) != row[2] for row in sources):
        raise ValueError("Source count or source-byte fingerprint mismatch")
    identity = {"engine_version": engine, "rule_sha256": rule_hash,
                "sources": [{"file_name": row[1], "sha256": row[2]} for row in ordered("source_files", sources)]}
    if sha(json_text(identity).encode("utf-8")) != bid:
        raise ValueError("Ledger batch identity does not match its evidence")
    # Re-run the SAME pure correction engine from retained source bytes and rules.
    # Do not trust the SQLite outcome merely because row totals and hashes agree.
    candidates = []
    for _, name, _, raw_bytes in ordered("source_files", sources):
        reader = csv.reader(io.StringIO(raw_bytes.decode("utf-8-sig"), newline=""), strict=True)
        if next(reader, None) != list(HEADERS):
            raise ValueError("Ledger source schema mismatch")
        number = 0
        for fields in reader:
            if not fields:
                continue
            number += 1
            if len(fields) != len(HEADERS):
                raise ValueError("Malformed retained source record")
            candidates.append(evaluate(dict(zip(HEADERS, fields)), name, number, rules))
    expected_decisions, expected_verified, expected_audit = [], [], []
    for item in reconcile(candidates):
        winner_file, winner_record = item.winner or (None, None)
        expected_decisions.append((bid, item.file_name, item.record_no, json_text(item.raw), item.key,
                                   json_text(item.value), item.decision, json_text(item.reasons), winner_file, winner_record))
        if item.decision in ("accepted", "corrected"):
            v = item.value
            expected_verified.append((bid, item.key, *(v[col] for col in TABLES["verified_records"][2:-2]),
                                      item.file_name, item.record_no))
            expected_audit.extend((bid, item.file_name, item.record_no, *change) for change in item.changes)
    for table, rows in (("decisions", expected_decisions), ("verified_records", expected_verified),
                        ("correction_audit", expected_audit)):
        if ordered(table, rows) != snapshot[table]:
            raise ValueError(f"Ledger {table} differs from deterministic source replay")
    decisions = snapshot["decisions"]
    by_source = {(row[1], row[2]): row for row in decisions}
    counts = {"input_rows": row_count, "classified_rows": len(decisions),
              "accepted": 0, "corrected": 0, "duplicates": 0, "quarantined": 0,
              "verified": len(snapshot["verified_records"])}
    for row in decisions:
        decision = row[6]
        mapped = "duplicates" if decision == "duplicate" else decision
        if mapped not in ("accepted", "corrected", "duplicates", "quarantined"):
            raise ValueError("Unknown ledger decision")
        counts[mapped] += 1
        if decision == "duplicate":
            winner = by_source.get((row[8], row[9]))
            if winner is None or winner[6] not in ("accepted", "corrected") or winner[4:6] != row[4:6]:
                raise ValueError("Invalid duplicate lineage")
    accepted = {row[4] for row in decisions if row[6] in ("accepted", "corrected")}
    verified = snapshot["verified_records"]
    if (row_count != len(decisions) or counts["verified"] != counts["accepted"] + counts["corrected"]
            or accepted != {row[1] for row in verified}):
        raise ValueError("Ledger reconciliation failed")
    for row in verified:
        source = by_source.get((row[-2], row[-1]))
        if source is None or source[6] not in ("accepted", "corrected") or source[4] != row[1]:
            raise ValueError("Invalid verified source lineage")
        expected = dict(zip(TABLES["verified_records"][2:-2], row[2:-2]))
        if json.loads(source[5]) != expected:
            raise ValueError("Verified record differs from its canonical candidate")
    audit = snapshot["correction_audit"]
    for row in audit:
        source = by_source.get((row[1], row[2]))
        if source is None or source[6] != "corrected" or json.loads(source[3]).get(row[3]) != row[5]:
            raise ValueError("Correction audit does not match source evidence")
    return counts


def read_snapshot(ledger: Path, batch_id: str | None = None) -> Snapshot:
    """Read a consistent SQLite snapshot without creating or changing the source."""
    if not ledger.is_file():
        raise ValueError("Ledger does not exist; run the synthetic pipeline first")
    with closing(sqlite3.connect(ledger.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")
        if batch_id is None:
            ids = conn.execute("SELECT batch_id FROM batches ORDER BY batch_id").fetchall()
            if len(ids) != 1:
                raise ValueError("Specify --batch when the ledger contains zero or multiple batches")
            batch_id = ids[0][0]
        if not re.fullmatch(r"[0-9a-f]{64}", batch_id):
            raise ValueError("Batch ID must be a lowercase SHA-256 hex digest")
        if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Ledger contains broken foreign keys")
        snapshot = {t: ordered(t, [canonical(row) for row in conn.execute(
            f"SELECT {','.join(cols)} FROM {t} WHERE batch_id=?", (batch_id,))])
                    for t, cols in TABLES.items()}
        validate_snapshot(snapshot)
        return snapshot


def connect_sql(connection_string: str):
    # Local pipeline remains dependency-free; optional pyodbc import is lazy.
    import pyodbc
    return pyodbc.connect(connection_string, timeout=10, autocommit=False)


def read_target(cur: Any, batch_id: str) -> Snapshot:
    result = {}
    for t, cols in TABLES.items():
        cur.execute(f"SELECT {','.join(cols)} FROM datatrust.{t} WHERE batch_id=?", batch_id)
        result[t] = ordered(t, [canonical(row) for row in cur.fetchall()])
    return result


def load_snapshot(conn: Any, snapshot: Snapshot) -> dict:
    """Atomic append, target roundtrip comparison, and idempotent replay."""
    expected_counts = validate_snapshot(snapshot)
    batch_id = snapshot["batches"][0][0]
    cur = conn.cursor()
    try:
        cur.execute("SELECT DB_NAME()")
        if cur.fetchone()[0] != "DataTrustDemo":
            raise ValueError("Refusing to load outside the dedicated DataTrustDemo database")
        cur.execute("SET XACT_ABORT ON; SET NOCOUNT ON;")
        cur.execute("SELECT version FROM datatrust.schema_version")
        if [tuple(row) for row in cur.fetchall()] != [(1,)]:
            raise ValueError("SQL Server schema version not supported")
        # pyodbc manual-commit mode starts a transaction; application lock serializes same-batch loads.
        cur.execute("""DECLARE @result int;
            EXEC @result = sys.sp_getapplock @Resource=?, @LockMode='Exclusive',
              @LockOwner='Transaction', @LockTimeout=10000;
            SELECT @result;""", "datatrust:" + batch_id)
        if cur.fetchone()[0] < 0:
            raise RuntimeError("Unable to acquire batch load lock")
        cur.execute("SELECT 1 FROM datatrust.batches WHERE batch_id=?", batch_id)
        reused = cur.fetchone() is not None
        if not reused:
            for table, columns in TABLES.items():
                rows = snapshot[table]
                # SQL Server checks FKs immediately; insert all duplicate winners first.
                if table == "decisions":
                    rows = sorted(rows, key=lambda row: (row[6] == "duplicate", row[1], row[2]))
                if rows:
                    placeholders = ",".join("?" for _ in columns)
                    cur.executemany(f"INSERT datatrust.{table} ({','.join(columns)}) VALUES ({placeholders})", rows)
        observed = read_target(cur, batch_id)
        if logical_snapshot(observed) != logical_snapshot(snapshot) or digest(observed) != digest(snapshot):
            raise RuntimeError("Target data drift or incomplete load; refusing to overwrite evidence")
        cur.execute(f"SELECT {','.join(COUNTS)} FROM datatrust.batch_reconciliation WHERE batch_id=?", batch_id)
        row = cur.fetchone()
        if row is None or dict(zip(COUNTS, row)) != expected_counts:
            raise RuntimeError("SQL Server reconciliation mismatch")
        conn.commit()
        return {"batch_id": batch_id, "reused_existing_batch": reused, "snapshot_sha256": digest(snapshot),
                "source_files": len(snapshot["source_files"]), "audited_field_changes": len(snapshot["correction_audit"]),
                **expected_counts}
    except BaseException:
        conn.rollback()
        raise
    finally:
        cur.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Load a synthetic completed SQLite batch to Microsoft SQL Server")
    parser.add_argument("--db", type=Path, default=ROOT / "run/ledger.sqlite")
    parser.add_argument("--batch", help="Exact batch ID; optional for a one-batch ledger")
    args = parser.parse_args()
    connection_string = os.environ.get("DATATRUST_SQL_CONNECTION")
    if not connection_string:
        print("Set DATATRUST_SQL_CONNECTION for the dedicated DataTrustDemo database.", file=sys.stderr)
        return 1
    try:
        snapshot = read_snapshot(args.db, args.batch)
        with closing(connect_sql(connection_string)) as conn:
            result = load_snapshot(conn, snapshot)
    except (ValueError, RuntimeError, sqlite3.Error, OSError, ImportError) as exc:
        print(f"SQL Server load failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        # Do not echo driver errors or connection strings (which may contain credentials).
        print(f"SQL Server operation failed ({type(exc).__name__}); check driver, database, and permissions.", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
