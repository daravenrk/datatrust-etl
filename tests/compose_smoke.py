"""Run on the host after Docker Compose started the disposable synthetic stack."""
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]
BASE="http://127.0.0.1:8765"


def compose(*args,check=True):
    p=subprocess.run(["docker","compose",*args],cwd=ROOT,text=True,capture_output=True,timeout=90)
    if check and p.returncode:
        raise RuntimeError(f"Compose operation failed: {args[0]} ({p.returncode})\n{p.stderr}")
    return p


def get(path):
    with urlopen(BASE+path,timeout=8) as r:
        return json.load(r)


def post(path,payload,token):
    req=Request(BASE+path,json.dumps(payload).encode(),headers={"Content-Type":"application/json","Origin":BASE,
                "X-DataTrust-Token":token},method="POST")
    with urlopen(req,timeout=8) as r:
        return json.load(r)


def maintenance(*args):
    for _ in range(5):
        result=compose("--profile","maintenance","run","--rm","--no-deps","maintenance",*args,check=False)
        if result.returncode==0:
            return json.loads(result.stdout)
        if result.returncode!=3:
            raise RuntimeError(f"Maintenance failed ({result.returncode}): {result.stderr}")
        time.sleep(1)
    raise RuntimeError("Maintenance lock remained busy")


def main():
    assert get("/healthz")["ready"] is True
    for service in ("scheduler","dashboard"):
        assert compose("exec","-T",service,"id","-u").stdout.strip()=="10001"
    scheduler_id=compose("ps","-q","scheduler").stdout.strip()
    dashboard_id=compose("ps","-q","dashboard").stdout.strip()
    for cid in (scheduler_id,dashboard_id):
        inspected=json.loads(subprocess.check_output(["docker","inspect",cid],text=True))[0]
        assert inspected["HostConfig"]["ReadonlyRootfs"] is True
        assert "ALL" in inspected["HostConfig"]["CapDrop"]
    scheduler=json.loads(subprocess.check_output(["docker","inspect",scheduler_id],text=True))[0]
    dashboard=json.loads(subprocess.check_output(["docker","inspect",dashboard_id],text=True))[0]
    assert scheduler["HostConfig"]["NetworkMode"]=="none"
    assert any(m["Destination"]=="/state" and not m["RW"] for m in dashboard["Mounts"])
    assert dashboard["HostConfig"]["PortBindings"]["8765/tcp"]==[{"HostIp":"127.0.0.1","HostPort":"8765"}]
    # Wait for the actual scheduler to execute at least one repeat, not a manually seeded test.
    for _ in range(45):
        ops=get("/api/operations")
        if ops["status"]["state"]=="succeeded" and ops["status"]["reused_existing_batch"]:
            break
        time.sleep(1)
    else:
        raise RuntimeError("Scheduled replay did not occur")
    assert ops["health"]["healthy"] and ops["status"]["counts"]["verified"]==6
    assert ops["status"]["counts"]["quarantined"]==7
    assert ops["status"]["quality"]=="review_required"
    batch_id=ops["status"]["batch_id"]
    token=get("/api/session")["token"]
    p=post("/api/proposals",{"actor":"demo-analyst","batch_id":batch_id,"file_name":"erp.csv","record_no":3,
        "field_name":"quantity","proposed_value":"6","origin":"human","rationale":"Synthetic proposed correction",
        "evidence":"Synthetic data owner evidence required"},token)
    p=post("/api/proposals/"+p["proposal_id"]+"/review",{"actor":"demo-steward","action":"approve","expected_revision":1,
        "note":"Synthetic source documentation reviewed"},token)
    p=post("/api/proposals/"+p["proposal_id"]+"/review",{"actor":"demo-engineer","action":"approve","expected_revision":2,
        "note":"Require positive and negative acceptance tests"},token)
    assert p["state"]=="approved_for_rule_review"
    reference=get("/api/challenge")["reference"]
    d=post("/api/decisions",{"actor":"demo-analyst","batch_id":batch_id,"proposal_id":p["proposal_id"],
        "plan_id":"phased_review","response":json.dumps(reference),"rationale":"Synthetic staged rule feasibility",
        "rollback":"Restore prior version and preserve original evidence"},token)
    assert d["state"]=="pending_lead"
    for actor in ("demo-lead","demo-operator"):
        d=post("/api/decisions/"+d["decision_id"]+"/review",{"actor":actor,"action":"approve",
            "expected_revision":d["revision"],"note":"Independent synthetic release readiness review"},token)
    assert d["state"]=="ready_for_release_review" and d["deployment_authority"]=="none"
    saved=maintenance("backup","--state","/state","--review-db","/reviews/stewardship.sqlite","--backup-root","/backups")
    assert saved["counts"]=={"batches":1,"proposals":1,"review_events":3,"engineering_decisions":1,"decision_events":3}
    checked=maintenance("verify-backup","--backup",saved["backup"])
    assert checked["files"]==saved["files"]
    restored=maintenance("restore","--backup",saved["backup"],"--destination","/backups/recovery-test")
    assert restored["counts"]==saved["counts"]
    # Inspect recovered data in a fresh process. The running ledger and review DB remain untouched.
    recovered=compose("--profile","maintenance","run","--rm","--no-deps","--entrypoint","python","maintenance",
        "-c","from datatrust.ops import inspect_backup_databases; from pathlib import Path; import json; print(json.dumps(inspect_backup_databases(Path('/backups/recovery-test/state/ledger.sqlite'),Path('/backups/recovery-test/reviews/stewardship.sqlite'))))")
    assert json.loads(recovered.stdout)==saved["counts"]
    assert get("/api/batches/"+batch_id)["summary"]["verified"]==6
    print(json.dumps({"compose":"passed","scheduled_replay":True,"container_user":10001,"scheduler_no_network":True,
                      "read_only_dashboard_ledger":True,"loopback_port":True,"backup_restore":restored["counts"]},indent=2))


if __name__=="__main__":
    main()
