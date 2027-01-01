"""Synthetic ETL operations: serialized runs, atomic reports, health, backup and recovery.

Filesystem publication and backup manifests provide integrity checks, not signatures.
The scheduler is cooperative: direct calls to the earlier CLI bypass its lock.
"""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import sys
import tempfile
import threading
from uuid import uuid4

from .pipeline import ROOT, run, export_batch, json_text
from .sqlserver import read_snapshot
from .stewardship import ACTORS

REPORT_FILES = frozenset({"verified.csv", "decisions.csv", "exceptions.csv", "audit.csv",
                          "summary.json", "ai_review_packet.json", "ai_review_prompt.md"})
BACKUP_FILES = frozenset({"ledger.sqlite", "stewardship.sqlite"})


class BusyError(RuntimeError):
    """Another cooperative operation owns this state directory."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def operation_lock(state: Path):
    """OS advisory lock; automatically releases if a process exits."""
    state.mkdir(parents=True, exist_ok=True)
    with (state / ".operations.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0, os.SEEK_END)
            if lock.tell() == 0:
                lock.write(b"\0")
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise BusyError("Another operation owns this state directory") from exc
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise BusyError("Another operation owns this state directory") from exc
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def atomic_json(path: Path, value: dict) -> None:
    """Atomic visibility on the same filesystem; not a power-loss guarantee."""
    fd, tmp = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    name = Path(tmp)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(value, sort_keys=True, indent=2) + "\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


def read_json(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    return data


def fingerprint(path: Path) -> dict:
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Missing or unsafe manifest member: {path.name}")
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
            size += len(chunk)
    return {"bytes": size, "sha256": h.hexdigest()}


def manifest_files(directory: Path, names: frozenset[str]) -> dict:
    return {name: fingerprint(directory / name) for name in sorted(names)}


def verify_members(directory: Path, names: frozenset[str], kind: str) -> dict:
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError("Manifest directory missing or unsafe")
    if {p.name for p in directory.iterdir()} != names | {"manifest.json"}:
        raise ValueError("Unexpected or missing manifest members")
    fingerprint(directory / "manifest.json")  # reject a redirected manifest
    manifest = read_json(directory / "manifest.json")
    if manifest.get("schema_version") != 1 or manifest.get("kind") != kind or manifest.get("files") != manifest_files(directory, names):
        raise ValueError("Manifest content or file fingerprint mismatch")
    return manifest


def publish(state: Path, summary: dict) -> Path:
    """Build each report directory in staging; expose it only after its manifest is complete."""
    batch_id = summary["batch_id"]
    if not re.fullmatch(r"[0-9a-f]{64}", batch_id):
        raise ValueError("Invalid batch identity")
    published = state / "published"
    published.mkdir(exist_ok=True)
    target = published / batch_id
    with tempfile.TemporaryDirectory(prefix=".staging-", dir=published) as scratch:
        staged = export_batch(state / "ledger.sqlite", Path(scratch), summary)
        manifest = {"schema_version": 1, "kind": "datatrust-reports",
                    "batch_id": batch_id, "files": manifest_files(staged, REPORT_FILES)}
        atomic_json(staged / "manifest.json", manifest)
        if target.exists():
            existing = verify_members(target, REPORT_FILES, "datatrust-reports")
            if existing != manifest:
                raise ValueError("Existing publication differs from regenerated reports; no overwrite")
        else:
            staged.rename(target)
        verify_members(target, REPORT_FILES, "datatrust-reports")
    return target


def event(state: Path, name: str, run_id: str, **fields) -> None:
    # Only operational metrics and codes: no raw source values, review notes, or credentials.
    row = {"timestamp": utc_now(), "event": name, "run_id": run_id, **fields}
    line = json_text(row)
    log = state / "events.jsonl"
    # Operational logs are bounded; immutable ledger and audit records are never rotated.
    if log.exists() and log.stat().st_size >= 1024*1024:
        os.replace(log, state/"events.previous.jsonl")
    with log.open("a", encoding="utf-8", newline="\n") as f:
        f.write(line + "\n")
        f.flush()
    print(line, flush=True)


def execute_cycle(state: Path, input_dir: Path, rules: Path) -> dict:
    with operation_lock(state):
        status_path = state / "status.json"
        previous = read_json(status_path) if status_path.is_file() else {}
        run_id = uuid4().hex
        current = {"schema_version": 1, "state": "running", "run_id": run_id, "started_at": utc_now(),
                   "last_success_at": previous.get("last_success_at"),
                   "last_success_batch": previous.get("last_success_batch")}
        atomic_json(status_path, current)
        event(state, "run.started", run_id)
        try:
            summary, reused = run(input_dir, rules, state / "ledger.sqlite")
            read_snapshot(state / "ledger.sqlite", summary["batch_id"])  # source replay before publication
            publish(state, summary)
            counts = {k: summary[k] for k in ("input_rows","classified_rows","accepted","corrected","duplicates","quarantined","verified","audited_field_changes")}
            completed_at = utc_now()
            current.update(state="succeeded", completed_at=completed_at, last_success_at=completed_at,
                           last_success_batch=summary["batch_id"], batch_id=summary["batch_id"],
                           reused_existing_batch=reused, counts=counts,
                           quality="review_required" if counts["quarantined"] else "no_exceptions")
            event(state, "run.succeeded",run_id,batch_id=summary["batch_id"],reused_existing_batch=reused,**counts)
            atomic_json(status_path,current)
            return current
        except BaseException as exc:
            current.update(state="failed",completed_at=utc_now(),error_type=type(exc).__name__)
            event(state,"run.failed",run_id,error_type=type(exc).__name__)
            atomic_json(status_path,current)
            raise


def health(state: Path, max_age: int, check_time: datetime | None = None) -> dict:
    """A business exception is a quality signal, not an infrastructure outage."""
    status = read_json(state / "status.json")
    if status.get("schema_version") != 1 or status.get("state") != "succeeded":
        return {"healthy": False, "reason": "last_run_not_successful", "state": status.get("state")}
    completed = datetime.fromisoformat(status["last_success_at"])
    age = ((check_time or datetime.now(timezone.utc)) - completed).total_seconds()
    if age < -5 or age > max_age:
        return {"healthy":False,"reason":"last_success_stale_or_clock_invalid","age_seconds":round(age)}
    batch_id = status["last_success_batch"]
    if not isinstance(batch_id,str) or not re.fullmatch(r"[a-f0-9]{64}",batch_id):
        raise ValueError("Invalid health batch identity")
    manifest = verify_members(state/"published"/batch_id, REPORT_FILES, "datatrust-reports")
    if manifest.get("batch_id") != batch_id or not (state/"ledger.sqlite").is_file():
        raise ValueError("Missing or mismatched publication")
    snapshot = read_snapshot(state/"ledger.sqlite",batch_id)
    if len(snapshot["verified_records"]) != status["counts"]["verified"] or len(snapshot["decisions"]) != status["counts"]["input_rows"]:
        raise ValueError("Health ledger reconciliation mismatch")
    return {"healthy": True, "age_seconds":round(age), "batch_id":batch_id, "quality":status["quality"],
            "counts":status["counts"]}


def db_readonly(path: Path):
    if not path.is_file() or path.is_symlink():
        raise ValueError("Database missing or unsafe")
    return sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=30)


def inspect_backup_databases(ledger: Path, reviews: Path) -> dict:
    """Verify integrity, source replay, review lineage and event state continuity."""
    with closing(db_readonly(ledger)) as lc, closing(db_readonly(reviews)) as rc:
        for conn in (lc,rc):
            if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("Database integrity or foreign-key check failed")
        batch_ids = [r[0] for r in lc.execute("SELECT batch_id FROM batches ORDER BY batch_id")]
        if not batch_ids:
            raise ValueError("Backup contains no completed batches")
        for batch_id in batch_ids:
            read_snapshot(ledger,batch_id)
        proposal_count = 0
        event_count = 0
        for pid,bid,file,record,field,observed,submitter in rc.execute(
                    "SELECT proposal_id,batch_id,file_name,record_no,field_name,observed_value,submitted_by FROM proposals"):
            source = lc.execute("""SELECT raw_json FROM decisions WHERE batch_id=? AND file_name=?
                            AND record_no=? AND decision='quarantined'""",(bid,file,record)).fetchone()
            if source is None or json.loads(source[0]).get(field)!=observed:
                raise ValueError("Backup proposal has no matching quarantined source evidence")
            history=rc.execute("""SELECT revision,actor,role,action,resulting_state FROM review_events
                                   WHERE proposal_id=? ORDER BY revision""",(pid,)).fetchall()
            if (submitter not in ACTORS or ACTORS[submitter]["role"]!="analyst" or not history or len(history)>3
                    or history[0]!=(1,submitter,"analyst","submit","pending_steward")):
                raise ValueError("Backup review event history is invalid")
            expected="pending_steward"
            previous_actor=submitter
            for index,(revision,actor,role,action,resulting) in enumerate(history[1:], start=2):
                roles={"pending_steward":"steward","pending_engineering":"engineer"}
                if revision!=index or expected not in roles or role!=roles[expected] or actor in (submitter,previous_actor) or actor not in ACTORS or ACTORS[actor]["role"]!=role or action not in ("approve","reject"):
                    raise ValueError("Backup review transition is invalid")
                expected=("rejected" if action=="reject" else "pending_engineering" if role=="steward" else "approved_for_rule_review")
                if resulting!=expected:
                    raise ValueError("Backup review state is invalid")
                previous_actor=actor
            proposal_count+=1
            event_count+=len(history)
        from .decisions import validate_backup_decisions
        try:
            decision_counts=validate_backup_decisions(lc,rc)
        except (KeyError,TypeError,AttributeError,RecursionError) as exc:
            raise ValueError("Decision backup record malformed") from exc
        return {"batches":len(batch_ids),"proposals":proposal_count,"review_events":event_count,**decision_counts}


def copy_database(source: Path,target: Path):
    # SQLite online backup holds a consistent snapshot even when the demo dashboard is writing.
    with closing(db_readonly(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)


def backup(state: Path, review_db: Path, backup_root: Path) -> Path:
    with operation_lock(state):
        backup_root.mkdir(parents=True,exist_ok=True)
        target=backup_root/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid4().hex[:12])
        with tempfile.TemporaryDirectory(prefix=".backup-",dir=backup_root) as scratch:
            staged=Path(scratch)/"snapshot"
            staged.mkdir()
            copy_database(state/"ledger.sqlite",staged/"ledger.sqlite")
            copy_database(review_db,staged/"stewardship.sqlite")
            counts=inspect_backup_databases(staged/"ledger.sqlite",staged/"stewardship.sqlite")
            manifest={"schema_version":1,"kind":"datatrust-backup","created_at":utc_now(),"counts":counts,
                      "files":manifest_files(staged,BACKUP_FILES)}
            atomic_json(staged/"manifest.json",manifest)
            if target.exists():
                raise ValueError("Backup directory already exists")
            staged.rename(target)
            verify_backup(target)
        return target


def verify_backup(directory: Path) -> dict:
    manifest=verify_members(directory,BACKUP_FILES,"datatrust-backup")
    counts=inspect_backup_databases(directory/"ledger.sqlite",directory/"stewardship.sqlite")
    if manifest.get("counts") != counts:
        raise ValueError("Backup counts do not match databases")
    return manifest


def restore(directory: Path, destination: Path) -> dict:
    """Copy into a new isolated directory. Never replace a running store."""
    if destination.exists() or destination.is_symlink():
        raise ValueError("Restore destination must not exist; no overwrite")
    manifest=verify_backup(directory)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".restore-",dir=destination.parent) as scratch:
        staged=Path(scratch)/"restored"
        (staged/"state").mkdir(parents=True)
        (staged/"reviews").mkdir()
        for filename,subdir in (("ledger.sqlite","state"),("stewardship.sqlite","reviews")):
            target=staged/subdir/filename
            shutil.copyfile(directory/filename,target)
            if fingerprint(target)!=manifest["files"][filename]:
                raise ValueError("Restored database failed fingerprint comparison")
        counts=inspect_backup_databases(staged/"state/ledger.sqlite",staged/"reviews/stewardship.sqlite")
        atomic_json(staged/"restore-manifest.json",manifest)
        if destination.exists():
            raise ValueError("Restore destination appeared during recovery")
        staged.rename(destination)
    return {"restored_to":str(destination),"counts":counts}


def schedule(state: Path, input_dir: Path, rules: Path, interval: int):
    stop=threading.Event()
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_:stop.set())
    while not stop.is_set():
        try:
            execute_cycle(state,input_dir,rules)
        except (BusyError,ValueError,RuntimeError,OSError,sqlite3.Error,csv.Error) as exc:
            print(json_text({"timestamp":utc_now(),"event":"scheduler.retry","error_type":type(exc).__name__}),flush=True)
        stop.wait(interval)


def main() -> int:
    defaults=ROOT/"run"
    parser=argparse.ArgumentParser(description="DataTrust synthetic operations")
    subs=parser.add_subparsers(dest="command",required=True)
    for cmd in ("run","schedule","health","backup"):
        p=subs.add_parser(cmd)
        p.add_argument("--state",type=Path,default=defaults)
        if cmd in ("run","schedule"):
            p.add_argument("--input",type=Path,default=ROOT/"fixtures")
            p.add_argument("--rules",type=Path,default=ROOT/"config/rules.json")
        if cmd=="schedule":
            p.add_argument("--interval",type=int,default=None)
        if cmd=="health":
            p.add_argument("--max-age",type=int,default=None)
        if cmd=="backup":
            p.add_argument("--review-db",type=Path,default=defaults/"stewardship.sqlite")
            p.add_argument("--backup-root",type=Path,default=defaults/"backups")
    p=subs.add_parser("verify-backup")
    p.add_argument("--backup",type=Path,required=True)
    p=subs.add_parser("restore")
    p.add_argument("--backup",type=Path,required=True)
    p.add_argument("--destination",type=Path,required=True)
    a=parser.parse_args()
    try:
        if a.command=="run":
            execute_cycle(a.state,a.input,a.rules)
            return 0
        if a.command in ("schedule","health"):
            interval=int(os.environ.get("DATATRUST_INTERVAL_SECONDS","300"))
            if a.command=="schedule":
                interval=a.interval if a.interval is not None else interval
                if not 5<=interval<=86400:
                    raise ValueError("Interval must be 5–86400 seconds")
                schedule(a.state,a.input,a.rules,interval)
                return 0
            max_age=a.max_age if a.max_age is not None else interval*2+60
            if max_age<1:
                raise ValueError("Invalid health max age")
            result=health(a.state,max_age)
            print(json_text(result))
            return 0 if result["healthy"] else 1
        if a.command=="backup":
            path=backup(a.state,a.review_db,a.backup_root)
            result={"backup":str(path),**verify_backup(path)}
        elif a.command=="verify-backup":
            result=verify_backup(a.backup)
        else:
            result=restore(a.backup,a.destination)
        print(json_text(result))
        return 0
    except BusyError:
        print(json_text({"event":"operation.busy"}),file=sys.stderr)
        return 3
    except (OSError,ValueError,RuntimeError,sqlite3.Error,csv.Error,KeyError,TypeError) as exc:
        # Do not print arbitrary source records or path/credential-bearing exception messages.
        print(json_text({"event":"operation.failed","error_type":type(exc).__name__}),file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
