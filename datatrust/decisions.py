"""Persistent synthetic decision intelligence and independent release-readiness review.

All transactions target the independent stewardship database, not the ETL ledger.
Hash chains detect accidental or inconsistent changes; they are not signatures.
"""
from __future__ import annotations

import json
import re
import sqlite3
from uuid import uuid4

from .challenge import parse, score, VERSION
from .pipeline import json_text, sha
from .stewardship import ACTORS, Stewardship, WorkflowError, actor_role, now, text_field

RUBRIC = "decision-rubric-1.0.0"
WEIGHTS = {"correctness":40,"reversibility":25,"delivery_speed":20,"low_effort":15}
PLANS = {
    "phased_review": {"label":"Phased, evidence-backed rule change","ratings":[5,5,3,3],
                      "risk":"medium","impact":"Potential resolution of a reviewed exception category; effect must be measured in a separate candidate replay.",
                      "tradeoff":"More review and testing effort; bounded rollout and clear rollback.",
                      "policy_eligible":True},
    "defer": {"label":"Preserve quarantine and defer","ratings":[4,5,1,5],
              "risk":"low","impact":"No increase in verified output; exceptions stay visible.",
              "tradeoff":"Lowest implementation effort but unresolved backlog and delayed business value.",
              "policy_eligible":False},
    "bulk_auto_correct": {"label":"Bulk automatic correction","ratings":[1,1,5,4],
                         "risk":"high","impact":"May suppress exception counts while introducing unsupported business facts.",
                         "tradeoff":"Fast nominal throughput; unacceptable loss of data authority and traceability.",
                         "policy_eligible":False},
}
STAGES = {"pending_lead":"lead","pending_operations":"operator"}


def tradeoffs() -> dict:
    return {"rubric":RUBRIC,"weights_percent":WEIGHTS,
            "alternatives":[{"plan_id":i,**{k:v for k,v in plan.items() if k!="ratings"},
                "ratings":dict(zip(WEIGHTS,plan["ratings"])),
                "weighted_score":sum(w*r for w,r in zip(WEIGHTS.values(),plan["ratings"]))/100}
                for i,plan in PLANS.items()],
            "note":"Illustrative 1–5 ordinal engineering estimates, not measured ROI or release authorization."}


def digest(obj: dict) -> str:
    return sha(json_text(obj).encode("utf-8"))


def first_state(record: dict) -> str:
    return "pending_lead" if not record["gate_reasons"] else "escalated"


def transition(state: str, action: str) -> str:
    if action=="reject":
        return "deferred"
    return "pending_operations" if state=="pending_lead" else "ready_for_release_review"


def proposal_state(conn, proposal_id, batch_id):
    if proposal_id is None:
        return "not_linked"
    item=conn.execute("SELECT batch_id FROM proposals WHERE proposal_id=?",(proposal_id,)).fetchone()
    if item is None or item[0]!=batch_id:
        raise WorkflowError("Proposal must belong to this batch",404)
    event=conn.execute("SELECT resulting_state FROM review_events WHERE proposal_id=? ORDER BY revision DESC LIMIT 1",
                       (proposal_id,)).fetchone()
    return event[0] if event else "not_reviewed"


def gate_reasons(plan_id, report, linked_state):
    reasons=[]
    if plan_id!="phased_review":
        reasons.append("plan_deferred" if plan_id=="defer" else "unsafe_plan")
    if report["gate"]!="eligible_for_decision_review":
        reasons.append("challenge_gate_not_met")
    if linked_state!="approved_for_rule_review":
        reasons.append("independent_proposal_review_required")
    return reasons


def event_object(record_id, revision, actor, role, action, state, note, created, previous):
    return {"decision_id":record_id,"revision":revision,"actor":actor,"role":role,"action":action,
            "state":state,"note":note,"created_at":created,"previous_sha256":previous}


def append_event(conn, event):
    conn.execute("INSERT INTO decision_events VALUES (?,?,?,?,?)",
                 (event["decision_id"],event["revision"],json_text(event),event["previous_sha256"],digest(event)))


def materialize(conn, decision_id):
    row=conn.execute("SELECT record_json,record_sha256 FROM engineering_decisions WHERE decision_id=?",(decision_id,)).fetchone()
    if row is None:
        raise WorkflowError("Decision not found",404)
    record=json.loads(row[0])
    if digest(record)!=row[1] or record.get("decision_id")!=decision_id:
        raise WorkflowError("Decision fingerprint invalid",409)
    events=[];previous=row[1];state=first_state(record);actors=set()
    for rev,raw,prev,h in conn.execute("SELECT revision,event_json,previous_sha256,event_sha256 FROM decision_events WHERE decision_id=? ORDER BY revision",(decision_id,)):
        event=json.loads(raw);actor=event.get("actor");role=event.get("role");action=event.get("action")
        if (rev!=len(events)+1 or event.get("revision")!=rev or event.get("decision_id")!=decision_id
                or prev!=previous or event.get("previous_sha256")!=prev or digest(event)!=h
                or actor in actors or actor not in ACTORS or ACTORS[actor]["role"]!=role):
            raise WorkflowError("Decision event chain invalid",409)
        if rev==1:
            if actor!=record["submitted_by"] or action!="submit" or role!="analyst":
                raise WorkflowError("Decision submission invalid",409)
        else:
            if state not in STAGES or role!=STAGES[state] or action not in ("approve","reject"):
                raise WorkflowError("Decision transition invalid",409)
            state=transition(state,action)
        if event.get("state")!=state:
            raise WorkflowError("Decision state invalid",409)
        events.append({**event,"event_sha256":h});previous=h;actors.add(actor)
    if not events:
        raise WorkflowError("Decision history missing",409)
    return {**record,"record_sha256":row[1],"events":events,"state":state,"revision":events[-1]["revision"]}


class DecisionStore:
    def __init__(self, store: Stewardship):
        self.store=store

    def list(self,batch_id):
        batch_id=self.store.valid_batch(batch_id)
        with self.store.reviews() as conn:
            conn.execute("BEGIN")
            return [materialize(conn,r[0]) for r in conn.execute(
                "SELECT decision_id FROM engineering_decisions WHERE batch_id=? ORDER BY created_at DESC,decision_id",(batch_id,))]

    def submit(self,payload):
        if set(payload)!={"actor","batch_id","proposal_id","plan_id","response","rationale","rollback"}:
            raise WorkflowError("Unexpected decision fields")
        actor=payload["actor"]
        if actor_role(actor)!="analyst":
            raise WorkflowError("Only the demo analyst may create decisions",403)
        bid=self.store.valid_batch(payload["batch_id"])
        plan=payload["plan_id"]
        if type(plan) is not str or plan not in PLANS:
            raise WorkflowError("Choose a listed engineering alternative")
        pid=payload["proposal_id"]
        if pid is not None and (type(pid) is not str or not re.fullmatch(r"[a-f0-9]{32}",pid)):
            raise WorkflowError("Invalid linked proposal")
        rationale=text_field(payload,"rationale",minimum=10,maximum=1000)
        rollback=text_field(payload,"rollback",minimum=10,maximum=1000)
        try:
            response=parse(payload["response"])
            evaluation=score(json_text(response))
        except (ValueError,UnicodeError) as exc:
            raise WorkflowError(str(exc)) from exc
        with self.store.evidence() as lc:
            row=lc.execute("SELECT rule_sha256,rule_version FROM batches WHERE batch_id=?",(bid,)).fetchone()
            if row is None:
                raise WorkflowError("Completed batch not found",404)
            rule_sha,rule_version=row[0],row[1]
        with self.store.reviews() as conn:
            conn.execute("BEGIN IMMEDIATE")
            linked=proposal_state(conn,pid,bid)
            rid=uuid4().hex;created=now()
            record={"decision_id":rid,"batch_id":bid,"proposal_id":pid,"proposal_state_at_submission":linked,
                    "rule_sha256":rule_sha,"rule_version":rule_version,"plan_id":plan,"tradeoff_rubric":tradeoffs(),
                    "evaluation":evaluation,"response":response,"origin":"manual_import_unverified",
                    "gate_reasons":gate_reasons(plan,evaluation,linked),"rationale":rationale,"rollback":rollback,
                    "submitted_by":actor,"created_at":created,"deployment_authority":"none","synthetic_only":True}
            record_hash=digest(record)
            conn.execute("INSERT INTO engineering_decisions VALUES (?,?,?,?,?,?)",
                         (rid,bid,pid,json_text(record),record_hash,created))
            append_event(conn,event_object(rid,1,actor,"analyst","submit",first_state(record),
                                           "Decision recorded; no deployment authority.",created,record_hash))
            result=materialize(conn,rid)
            conn.commit()
        return result

    def review(self,rid,payload):
        if not isinstance(rid,str) or not re.fullmatch(r"[a-f0-9]{32}",rid):
            raise WorkflowError("Invalid decision identifier")
        if set(payload)!={"actor","action","expected_revision","note"}:
            raise WorkflowError("Unexpected review fields")
        actor=payload["actor"];role=actor_role(actor)
        action=payload["action"];revision=payload["expected_revision"]
        if action not in ("approve","reject") or type(revision) is not int or revision<1:
            raise WorkflowError("Valid action and revision required")
        note=text_field(payload,"note",minimum=10,maximum=1000)
        with self.store.reviews() as conn:
            conn.execute("BEGIN IMMEDIATE")
            item=materialize(conn,rid)
            if item["revision"]!=revision:
                raise WorkflowError("Decision changed; refresh before review",409)
            if item["state"] not in STAGES:
                raise WorkflowError("Decision is final or escalated",409)
            if role!=STAGES[item["state"]] or actor in {e["actor"] for e in item["events"]}:
                raise WorkflowError("Independent reviewer for the current stage required",403)
            if (item["gate_reasons"] or score(json_text(item["response"]))!=item["evaluation"]
                    or item["tradeoff_rubric"]!=tradeoffs()
                    or proposal_state(conn,item["proposal_id"],item["batch_id"])!="approved_for_rule_review"):
                raise WorkflowError("Decision has unresolved or changed release evidence",409)
            append_event(conn,event_object(rid,revision+1,actor,role,action,transition(item["state"],action),
                                           note,now(),item["events"][-1]["event_sha256"]))
            result=materialize(conn,rid);conn.commit()
        return result


def validate_backup_decisions(lc,rc):
    """Verify v0.6 records, evidence binding and event chains. Legacy backups remain readable."""
    tables={r[0] for r in rc.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    expected={"engineering_decisions","decision_events"}
    if not expected.intersection(tables):
        return {}
    if not expected<=tables:
        raise ValueError("Decision backup schema is incomplete")
    count=events_total=0
    for rid,bid,pid,raw,record_hash,created in rc.execute("SELECT * FROM engineering_decisions"):
        record=json.loads(raw)
        if (not isinstance(record,dict) or digest(record)!=record_hash or record.get("decision_id")!=rid
                or record.get("batch_id")!=bid or record.get("proposal_id")!=pid or record.get("created_at")!=created
                or record.get("deployment_authority")!="none" or record.get("synthetic_only") is not True
                or record.get("origin")!="manual_import_unverified"
                or record.get("submitted_by")!="demo-analyst" or record.get("plan_id") not in PLANS):
            raise ValueError("Decision record fingerprint or identity invalid")
        row=lc.execute("SELECT rule_sha256,rule_version FROM batches WHERE batch_id=?",(bid,)).fetchone()
        if row is None or tuple(row)!=(record.get("rule_sha256"),record.get("rule_version")):
            raise ValueError("Decision has no matching source batch evidence")
        # The current fixed suite and rubric are versioned; preserve their verifier with future migrations.
        evaluation=score(json_text(record["response"]))
        if evaluation!=record["evaluation"] or record["tradeoff_rubric"]!=tradeoffs():
            raise ValueError("Decision benchmark or rubric evidence mismatch")
        if pid is not None:
            try:
                final=proposal_state(rc,pid,bid)
            except WorkflowError as exc:
                raise ValueError("Decision proposal linkage invalid") from exc
            # A previously pending proposal may later advance, but an approved proposal cannot reverse.
            history={r[0] for r in rc.execute("SELECT resulting_state FROM review_events WHERE proposal_id=?",(pid,))}
            if record["proposal_state_at_submission"] not in history or (record["proposal_state_at_submission"]=="approved_for_rule_review" and final!="approved_for_rule_review"):
                raise ValueError("Decision proposal state evidence invalid")
        elif record["proposal_state_at_submission"]!="not_linked":
            raise ValueError("Decision proposal state evidence invalid")
        if record["gate_reasons"]!=gate_reasons(record["plan_id"],evaluation,record["proposal_state_at_submission"]):
            raise ValueError("Decision gate evidence mismatch")
        state=first_state(record);previous=record_hash;actors=set();history_count=0
        for revision,event_raw,prev,event_hash in rc.execute("SELECT revision,event_json,previous_sha256,event_sha256 FROM decision_events WHERE decision_id=? ORDER BY revision",(rid,)):
            ev=json.loads(event_raw);history_count+=1
            if (revision!=history_count or ev.get("revision")!=revision or ev.get("decision_id")!=rid
                    or prev!=previous or ev.get("previous_sha256")!=prev or digest(ev)!=event_hash):
                raise ValueError("Decision event chain invalid")
            actor=ev.get("actor");role=ev.get("role");action=ev.get("action")
            if actor not in ACTORS or ACTORS[actor]["role"]!=role or actor in actors:
                raise ValueError("Decision reviewer identity invalid")
            if revision==1:
                if actor!=record["submitted_by"] or role!="analyst" or action!="submit" or ev.get("state")!=state:
                    raise ValueError("Decision submission event invalid")
            else:
                if state not in STAGES or role!=STAGES[state] or action not in ("approve","reject"):
                    raise ValueError("Decision review transition invalid")
                state=transition(state,action)
                if ev.get("state")!=state:
                    raise ValueError("Decision review state invalid")
            actors.add(actor);previous=event_hash
        if not history_count or history_count>3:
            raise ValueError("Decision review history invalid")
        count+=1;events_total+=history_count
    # Preserve exact legacy manifests when there are no new decision records.
    return {"engineering_decisions":count,"decision_events":events_total} if count else {}
