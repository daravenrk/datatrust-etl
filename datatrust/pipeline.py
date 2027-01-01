"""Strict extraction, transactional reconciliation, and deterministic exports."""
from __future__ import annotations
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import sqlite3
from typing import Any
from . import ENGINE_VERSION
from .rules import HEADERS, evaluate, reconcile, validate_rules

ROOT = Path(__file__).resolve().parents[1]


def json_text(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stage_files(input_dir: Path) -> tuple[dict[str, bytes], list[dict]]:
    files: dict[str, bytes] = {}
    result: list[dict] = []
    paths = sorted(input_dir.glob("*.csv"), key=lambda p: p.name)
    if not paths:
        raise ValueError(f"No .csv inputs in {input_dir}")
    for path in paths:
        data = path.read_bytes()
        files[path.name] = data
        reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader, None)
        if header != list(HEADERS):
            raise ValueError(f"Unexpected schema in {path.name}: expected {','.join(HEADERS)}")
        rows = []
        for row in reader:
            if not row:
                continue
            if len(row) != len(HEADERS):
                raise ValueError(f"Malformed row in {path.name}, CSV line {reader.line_num}")
            rows.append(dict(zip(HEADERS, row)))
        result.append({"file_name": path.name, "sha256": sha(data), "rows": rows})
    return files, result


def connect(db: Path) -> sqlite3.Connection:
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript((ROOT / "sql/schema.sql").read_text(encoding="utf-8"))
    return conn


def run(input_dir: Path, rule_path: Path, db_path: Path, stage_path: Path | None = None) -> tuple[dict, bool]:
    rules = json.loads(rule_path.read_text(encoding="utf-8"))
    validate_rules(rules)
    rules_json = json_text(rules)
    rules_hash = sha(rules_json.encode("utf-8"))
    files, stage = stage_files(input_dir)
    if stage_path is not None:
        # The .NET stage must exactly match the independent Python parser and original file hashes.
        # This is a demonstrator parity check; large production ETL would stream a signed manifest.
        external_stage = json.loads(stage_path.read_text(encoding="utf-8-sig"))
        if not isinstance(external_stage, dict) or external_stage.get("schema_version") != 1 or external_stage.get("files") != stage:
            raise ValueError("External stage failed source/hash/row parity validation")
        stage = external_stage["files"]
    identity = {"engine_version": ENGINE_VERSION, "rule_sha256": rules_hash,
                "sources": [{"file_name": f["file_name"], "sha256": f["sha256"]} for f in stage]}
    batch_id = sha(json_text(identity).encode("utf-8"))
    candidates = reconcile([evaluate(raw, f["file_name"], i, rules)
                            for f in stage for i, raw in enumerate(f["rows"], start=1)])
    conn = connect(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        cached = conn.execute("SELECT 1 FROM batches WHERE batch_id=?", (batch_id,)).fetchone() is not None
        if not cached:
            conn.execute("INSERT INTO batches VALUES (?,?,?,?,?,?,?,?)",
                         (batch_id, ENGINE_VERSION, rules["version"], rules_hash, rules_json, len(files), len(candidates),
                          datetime.now(timezone.utc).isoformat()))
            conn.executemany("INSERT INTO source_files VALUES (?,?,?,?)",
                             [(batch_id, name, sha(data), data) for name, data in files.items()])
            for c in candidates:
                winner_file, winner_record = c.winner or (None, None)
                conn.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?,?,?,?,?)",
                             (batch_id,c.file_name,c.record_no,json_text(c.raw),c.key,json_text(c.value),c.decision,
                              json_text(c.reasons),winner_file,winner_record))
            for c in candidates:
                if c.decision in ("accepted","corrected"):
                    v = c.value
                    conn.execute("INSERT INTO verified_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                                 (batch_id,c.key,v["order_id"],v["line_no"],v["sku"],v["quantity"],v["unit_price_cents"],
                                  v["currency"],v["status"],v["order_date"],c.file_name,c.record_no))
                    conn.executemany("INSERT INTO correction_audit VALUES (?,?,?,?,?,?,?)",
                                     [(batch_id,c.file_name,c.record_no,field,rule_id,before,after)
                                      for field,rule_id,before,after in c.changes])
        totals = dict(conn.execute("SELECT * FROM batch_reconciliation WHERE batch_id=?", (batch_id,)).fetchone())
        if (totals["input_rows"] != totals["classified_rows"] or
            totals["classified_rows"] != totals["accepted"] + totals["corrected"] + totals["duplicates"] + totals["quarantined"] or
            totals["verified"] != totals["accepted"] + totals["corrected"]):
            raise RuntimeError("Reconciliation invariant failed; rolling back transaction")
        conn.commit()
        changes = conn.execute("SELECT COUNT(*) FROM correction_audit WHERE batch_id=?", (batch_id,)).fetchone()[0]
        return {**totals, "source_files":len(files), "rule_version":rules["version"], "rule_sha256":rules_hash,
                "audited_field_changes":changes}, cached
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


def _atomic_text(path: Path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8", newline="\n")
    tmp.replace(path)


def export_batch(db_path: Path, out_dir: Path, summary: dict) -> Path:
    # Namespaced by content-derived batch ID; export is rerunnable. SQLite is the source of truth.
    batch = summary["batch_id"]
    dest = out_dir / batch
    dest.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        for filename, query in (
            ("verified.csv", "SELECT business_key,order_id,line_no,sku,quantity,unit_price_cents,currency,status,order_date,source_file,source_record FROM verified_records WHERE batch_id=? ORDER BY business_key"),
            ("decisions.csv", "SELECT file_name,record_no,business_key,decision,reasons_json,winner_file,winner_record,raw_json,candidate_json FROM decisions WHERE batch_id=? ORDER BY file_name,record_no"),
            ("exceptions.csv", "SELECT file_name,record_no,business_key,reasons_json,raw_json FROM exception_queue WHERE batch_id=? ORDER BY file_name,record_no"),
            ("audit.csv", "SELECT file_name,record_no,field,rule_id,before_value,after_value FROM correction_audit WHERE batch_id=? ORDER BY file_name,record_no,field"),
        ):
            cur = conn.execute(query, (batch,))
            buffer = io.StringIO(newline="")
            writer = csv.writer(buffer, lineterminator="\n")
            writer.writerow([col[0] for col in cur.description])
            writer.writerows(cur)
            _atomic_text(dest / filename, buffer.getvalue())
        _atomic_text(dest / "summary.json", json.dumps(summary, indent=2, sort_keys=True) + "\n")
        from .review import build_packet
        packet = build_packet(conn, summary)
        _atomic_text(dest / "ai_review_packet.json", json.dumps(packet, indent=2, sort_keys=True) + "\n")
        _atomic_text(dest / "ai_review_prompt.md", packet["prompt"] + "\n")
    finally:
        conn.close()
    return dest
