"""Human decision workflow against a read-only synthetic evidence ledger.

Demo roles are simulated; they are NOT authenticated production identities.
A review approval authorizes a rule proposal for development, never a row write.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from .pipeline import ROOT
from .review import build_packet
from .rules import HEADERS

ACTORS = {
    "demo-analyst": {"label": "Alex • Analyst", "role": "analyst"},
    "demo-steward": {"label": "Jordan • Data steward", "role": "steward"},
    "demo-engineer": {"label": "Morgan • Engineering reviewer", "role": "engineer"},
    "demo-lead": {"label": "Casey • Technical lead", "role": "lead"},
    "demo-operator": {"label": "Taylor • Operations reviewer", "role": "operator"},
}
STATES = {"pending_steward", "pending_engineering", "approved_for_rule_review", "rejected"}


class WorkflowError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def actor_role(actor: object) -> str:
    if not isinstance(actor, str) or actor not in ACTORS:
        raise WorkflowError("Select a valid demo identity", 403)
    return ACTORS[actor]["role"]


def text_field(payload: dict, name: str, minimum: int = 1, maximum: int = 1000) -> str:
    value = payload.get(name)
    if not isinstance(value, str) or not minimum <= len(value.strip()) <= maximum:
        raise WorkflowError(f"{name.replace('_', ' ').capitalize()} must contain {minimum}–{maximum} characters")
    return value.strip()


class Stewardship:
    def __init__(self, ledger: Path, review_db: Path):
        self.ledger = ledger.resolve()
        self.review_db = review_db.resolve()
        if not self.ledger.is_file():
            raise WorkflowError("Run python -m datatrust before opening the dashboard")
        if self.ledger == self.review_db or (self.review_db.exists() and self.ledger.samefile(self.review_db)):
            raise WorkflowError("Review database must be separate from the ETL ledger")
        self.review_db.parent.mkdir(parents=True, exist_ok=True)
        with self.reviews() as conn:
            conn.executescript((ROOT / "sql/stewardship.sql").read_text(encoding="utf-8"))
            conn.commit()

    @contextmanager
    def evidence(self):
        conn = sqlite3.connect(self.ledger.as_uri() + "?mode=ro", uri=True, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA query_only=ON")
            conn.execute("BEGIN")
            yield conn
        finally:
            conn.close()

    @contextmanager
    def reviews(self):
        conn = sqlite3.connect(self.review_db, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
        finally:
            conn.close()

    @staticmethod
    def valid_batch(batch_id: object) -> str:
        if not isinstance(batch_id, str) or not re.fullmatch(r"[a-f0-9]{64}", batch_id):
            raise WorkflowError("Invalid batch identifier")
        return batch_id

    def batches(self) -> list[dict]:
        with self.evidence() as conn:
            return [dict(r) for r in conn.execute("""SELECT r.*, b.rule_version, b.completed_at
                    FROM batch_reconciliation r JOIN batches b USING(batch_id)
                    ORDER BY b.completed_at DESC, b.batch_id""")]

    def batch(self, batch_id: str) -> dict:
        batch_id = self.valid_batch(batch_id)
        with self.evidence() as conn:
            row = conn.execute("""SELECT r.*, b.rule_version,b.rule_sha256,b.completed_at,b.source_count
                    FROM batch_reconciliation r JOIN batches b USING(batch_id) WHERE r.batch_id=?""", (batch_id,)).fetchone()
            if row is None:
                raise WorkflowError("Batch not found", 404)
            summary = dict(row)
            summary["audited_field_changes"] = conn.execute("SELECT COUNT(*) FROM correction_audit WHERE batch_id=?", (batch_id,)).fetchone()[0]
            summary["source_files"] = [dict(r) for r in conn.execute("SELECT file_name,sha256,length(raw_bytes) AS size_bytes FROM source_files WHERE batch_id=? ORDER BY file_name", (batch_id,))]
            decisions = []
            for r in conn.execute("""SELECT file_name,record_no,business_key,decision,raw_json,candidate_json,reasons_json,winner_file,winner_record
                                     FROM decisions WHERE batch_id=? ORDER BY file_name,record_no""", (batch_id,)):
                d = dict(r)
                for key in ("raw", "candidate", "reasons"):
                    d[key] = json.loads(d.pop(key + "_json") or "null")
                decisions.append(d)
            audits = [dict(r) for r in conn.execute("SELECT file_name,record_no,field,rule_id,before_value,after_value FROM correction_audit WHERE batch_id=? ORDER BY file_name,record_no,field", (batch_id,))]
            verified = [dict(r) for r in conn.execute("SELECT business_key,order_id,line_no,sku,quantity,unit_price_cents,currency,status,order_date,source_file,source_record FROM verified_records WHERE batch_id=? ORDER BY business_key", (batch_id,))]
            ai_review = build_packet(conn, summary)
        return {"summary": summary, "decisions": decisions, "verified": verified, "audit": audits,
                "ai_review": ai_review, "proposals": self.proposals(batch_id)}

    def proposals(self, batch_id: str) -> list[dict]:
        batch_id = self.valid_batch(batch_id)
        with self.reviews() as conn:
            conn.execute("BEGIN")
            return self._proposals(conn, batch_id)

    @staticmethod
    def _proposals(conn: sqlite3.Connection, batch_id: str) -> list[dict]:
        output = []
        for row in conn.execute("SELECT * FROM proposals WHERE batch_id=? ORDER BY created_at DESC,proposal_id", (batch_id,)):
            item = dict(row)
            events = [dict(e) for e in conn.execute("SELECT revision,actor,role,action,resulting_state,note,created_at FROM review_events WHERE proposal_id=? ORDER BY revision", (item["proposal_id"],))]
            item["events"] = events
            item["revision"] = events[-1]["revision"]
            item["state"] = events[-1]["resulting_state"]
            output.append(item)
        return output

    def submit(self, payload: dict) -> dict:
        actor = payload.get("actor")
        role = actor_role(actor)
        if role != "analyst":
            raise WorkflowError("Only the demo analyst can submit proposals", 403)
        batch_id = self.valid_batch(payload.get("batch_id"))
        file_name = text_field(payload, "file_name", maximum=255)
        record_no = payload.get("record_no")
        if type(record_no) is not int or record_no < 1:
            raise WorkflowError("Invalid source record number")
        field = payload.get("field_name")
        if field not in HEADERS or field == "source_system":
            raise WorkflowError("Select a supported field")
        proposed = text_field(payload,"proposed_value",maximum=200)
        rationale = text_field(payload,"rationale",minimum=10,maximum=1000)
        evidence = text_field(payload,"evidence",minimum=10,maximum=1000)
        origin = payload.get("origin")
        if origin not in ("human","ai_advisory"):
            raise WorkflowError("Choose human or AI-advisory origin")
        with self.evidence() as conn:
            row = conn.execute("""SELECT raw_json FROM decisions WHERE batch_id=? AND file_name=?
                            AND record_no=? AND decision='quarantined'""", (batch_id,file_name,record_no)).fetchone()
            if row is None:
                raise WorkflowError("Proposals must reference an existing quarantined record",404)
            observed = json.loads(row[0])[field]
            if observed == proposed:
                raise WorkflowError("Proposed value must differ from the observed value")
        pid = uuid4().hex
        created = now()
        with self.reviews() as conn:
            conn.execute("BEGIN IMMEDIATE")
            # Only one active proposal for each source field; a rejected proposal may be revised.
            active = conn.execute("""SELECT p.proposal_id FROM proposals p JOIN review_events e
                ON p.proposal_id=e.proposal_id
                WHERE p.batch_id=? AND p.file_name=? AND p.record_no=? AND p.field_name=?
                AND e.revision=(SELECT MAX(revision) FROM review_events WHERE proposal_id=p.proposal_id)
                AND e.resulting_state<>'rejected'""", (batch_id,file_name,record_no,field)).fetchone()
            if active:
                raise WorkflowError("An active proposal already exists for this source field",409)
            conn.execute("INSERT INTO proposals VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                         (pid,batch_id,file_name,record_no,field,observed,proposed,rationale,evidence,origin,actor,created))
            conn.execute("INSERT INTO review_events VALUES (?,?,?,?,?,?,?,?)",
                         (pid,1,actor,role,"submit","pending_steward","Submitted for data-owner review",created))
            result = next(p for p in self._proposals(conn,batch_id) if p["proposal_id"] == pid)
            conn.commit()
        return result

    def review(self, pid: str, payload: dict) -> dict:
        if not isinstance(pid,str) or not re.fullmatch(r"[a-f0-9]{32}",pid):
            raise WorkflowError("Invalid proposal identifier")
        actor = payload.get("actor")
        role = actor_role(actor)
        action = payload.get("action")
        if action not in ("approve","reject"):
            raise WorkflowError("Choose approve or reject")
        expected = payload.get("expected_revision")
        if type(expected) is not int or expected < 1:
            raise WorkflowError("Proposal revision required")
        note = text_field(payload,"note",minimum=10,maximum=1000)
        with self.reviews() as conn:
            conn.execute("BEGIN IMMEDIATE")
            proposal = conn.execute("SELECT * FROM proposals WHERE proposal_id=?", (pid,)).fetchone()
            if proposal is None:
                raise WorkflowError("Proposal not found",404)
            current = conn.execute("SELECT * FROM review_events WHERE proposal_id=? ORDER BY revision DESC LIMIT 1", (pid,)).fetchone()
            if current["revision"] != expected:
                raise WorkflowError("Proposal was updated; refresh before reviewing",409)
            states = {"pending_steward":"steward","pending_engineering":"engineer"}
            state = current["resulting_state"]
            if state not in states:
                raise WorkflowError("This proposal is already final",409)
            if states[state] != role or proposal["submitted_by"] == actor or current["actor"] == actor:
                raise WorkflowError("This decision requires the independent reviewer for the current stage",403)
            next_state = ("rejected" if action == "reject" else "pending_engineering"
                          if state == "pending_steward" else "approved_for_rule_review")
            conn.execute("INSERT INTO review_events VALUES (?,?,?,?,?,?,?,?)",
                         (pid,expected+1,actor,role,action,next_state,note,now()))
            result = next(p for p in self._proposals(conn,proposal["batch_id"]) if p["proposal_id"] == pid)
            conn.commit()
        return result
