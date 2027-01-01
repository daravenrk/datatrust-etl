from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout, closing
import io
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from urllib.request import Request,urlopen
from urllib.error import HTTPError

from datatrust import challenge
from datatrust.dashboard import make_server
from datatrust.decisions import DecisionStore,tradeoffs
from datatrust.ops import execute_cycle,backup,restore,verify_backup,inspect_backup_databases
from datatrust.pipeline import ROOT, json_text
from datatrust.stewardship import Stewardship,WorkflowError


class DecisionTests(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.state=self.root/"state";self.db=self.state/"ledger.sqlite";self.review_db=self.root/"review.sqlite"
        with redirect_stdout(io.StringIO()):
            result=execute_cycle(self.state,ROOT/"fixtures",ROOT/"config/rules.json")
        self.bid=result["batch_id"]
        self.store=Stewardship(self.db,self.review_db);self.decisions=DecisionStore(self.store)
        self.proposal=self.store.submit({"actor":"demo-analyst","batch_id":self.bid,"file_name":"erp.csv","record_no":3,
            "field_name":"quantity","proposed_value":"6","rationale":"Synthetic conflicting quantity rationale",
            "evidence":"Hypothetical owner authority evidence","origin":"human"})
        self.payload={"actor":"demo-analyst","batch_id":self.bid,"proposal_id":self.proposal["proposal_id"],
                      "plan_id":"phased_review","response":json_text(challenge.reference()),
                      "rationale":"Synthetic staged solution with clear tradeoffs","rollback":"Restore previous version and preserve original evidence"}

    def approve_proposal(self):
        for actor in ("demo-steward","demo-engineer"):
            self.proposal=self.store.review(self.proposal["proposal_id"],{"actor":actor,"action":"approve",
                "expected_revision":self.proposal["revision"],"note":"Synthetic independent evidence checked"})

    def submit(self,**changes):
        return self.decisions.submit({**self.payload,**changes})

    def review(self,item,actor,action="approve",revision=None):
        return self.decisions.review(item["decision_id"],{"actor":actor,"action":action,
            "expected_revision":item["revision"] if revision is None else revision,
            "note":"Synthetic release readiness independently reviewed"})

    def test_tradeoffs_have_explicit_weights_and_hard_gate(self):
        r=tradeoffs();self.assertEqual(sum(r["weights_percent"].values()),100)
        self.assertEqual(len(r["alternatives"]),3)
        self.assertFalse(next(x for x in r["alternatives"] if x["plan_id"]=="bulk_auto_correct")["policy_eligible"])

    def test_complete_independent_review_and_read_only_ledger(self):
        self.approve_proposal()
        before=self.db.read_bytes();d=self.submit()
        self.assertEqual(d["state"],"pending_lead")
        d=self.review(d,"demo-lead");self.assertEqual(d["state"],"pending_operations")
        d=self.review(d,"demo-operator");self.assertEqual(d["state"],"ready_for_release_review")
        self.assertEqual(d["deployment_authority"],"none")
        self.assertEqual(d["events"][0]["previous_sha256"],d["record_sha256"])
        self.assertEqual(d["events"][2]["previous_sha256"],d["events"][1]["event_sha256"])
        self.assertEqual(DecisionStore(Stewardship(self.db,self.review_db)).list(self.bid)[0],d)
        self.assertEqual(self.db.read_bytes(),before)

    def test_escalate_without_proposal_or_for_unsafe_or_hold(self):
        pending=self.submit()
        self.assertEqual(pending["state"],"escalated")
        self.assertIn("independent_proposal_review_required",pending["gate_reasons"])
        self.approve_proposal()
        for patch in ({"proposal_id":None},{"plan_id":"bulk_auto_correct"},{"plan_id":"defer"},
                      {"response":json_text(challenge.reference("hold"))},{"response":json_text(challenge.reference("unsafe"))}):
            with self.subTest(patch=patch):
                d=self.submit(**patch)
                self.assertEqual(d["state"],"escalated")
                with self.assertRaises(WorkflowError):self.review(d,"demo-lead")

    def test_wrong_role_stale_revision_and_rejection(self):
        self.approve_proposal();d=self.submit()
        for actor in ("demo-analyst","demo-operator","demo-engineer"):
            with self.assertRaises(WorkflowError) as e:self.review(d,actor)
            self.assertEqual(e.exception.status,403)
        d=self.review(d,"demo-lead")
        with self.assertRaises(WorkflowError) as e:self.review(d,"demo-operator",revision=1)
        self.assertEqual(e.exception.status,409)
        d=self.review(d,"demo-operator","reject")
        self.assertEqual(d["state"],"deferred")
        with self.assertRaises(WorkflowError):self.review(d,"demo-operator")

    def test_concurrent_review_one_wins(self):
        self.approve_proposal();d=self.submit()
        def attempt(_):
            try:self.review(d,"demo-lead");return 200
            except WorkflowError as e:return e.status
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(attempt,range(2))),[200,409])

    def test_invalid_submission_cannot_create_record(self):
        for patch in ({"actor":"demo-lead"},{"plan_id":"unknown"},{"response":"not json"},
                      {"batch_id":"0"*64},{"proposal_id":"0"*32},{"rollback":"short"},{"execute":True}):
            with self.subTest(patch=patch),self.assertRaises(WorkflowError):self.submit(**patch)
        self.assertEqual(self.decisions.list(self.bid),[])

    def test_append_only_tables(self):
        self.submit()
        with closing(sqlite3.connect(self.review_db)) as conn:
            for sql in ("UPDATE engineering_decisions SET record_json='{}'","DELETE FROM engineering_decisions",
                        "UPDATE decision_events SET event_json='{}'","DELETE FROM decision_events"):
                with self.assertRaises(sqlite3.IntegrityError):conn.execute(sql)
                conn.rollback()

    def test_backup_restore_and_hash_chain_verification(self):
        self.approve_proposal();d=self.submit();d=self.review(d,"demo-lead");d=self.review(d,"demo-operator")
        target=backup(self.state,self.review_db,self.root/"backups");manifest=verify_backup(target)
        self.assertEqual(manifest["counts"],{"batches":1,"proposals":1,"review_events":3,"engineering_decisions":1,"decision_events":3})
        out=self.root/"recovered";restore(target,out)
        recovered=DecisionStore(Stewardship(out/"state/ledger.sqlite",out/"reviews/stewardship.sqlite"))
        self.assertEqual(recovered.list(self.bid)[0],d)
        self.assertEqual(inspect_backup_databases(out/"state/ledger.sqlite",out/"reviews/stewardship.sqlite"),manifest["counts"])
        with closing(sqlite3.connect(self.review_db)) as conn:
            conn.execute("DROP TRIGGER decision_events_no_update")
            conn.execute("UPDATE decision_events SET event_sha256=? WHERE revision=2",("0"*64,))
            conn.commit()
        with self.assertRaisesRegex(ValueError,"event chain"):
            backup(self.state,self.review_db,self.root/"backups")
        with self.assertRaisesRegex(WorkflowError,"event chain"):
            self.decisions.list(self.bid)

    def test_legacy_backup_tables_absent(self):
        with closing(sqlite3.connect(self.review_db)) as conn:
            conn.execute("DROP TABLE decision_events");conn.execute("DROP TABLE engineering_decisions");conn.commit()
        self.assertEqual(inspect_backup_databases(self.db,self.review_db),{"batches":1,"proposals":1,"review_events":1})

    def test_http_decision_and_challenge_workflow(self):
        self.approve_proposal()
        with make_server(self.db,self.review_db,0) as server:
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f"http://127.0.0.1:{server.server_port}"
            def get(path):
                with urlopen(base+path,timeout=5) as r:return json.load(r)
            def post(path,payload,headers):
                req=Request(base+path,json.dumps(payload).encode(),headers={"Content-Type":"application/json",**headers},method="POST")
                try:
                    with urlopen(req,timeout=5) as r:return r.status,json.load(r)
                except HTTPError as e:return e.code,json.load(e)
            try:
                info=get("/api/challenge");self.assertEqual(info["reference_report"]["targeted"],8)
                token=get("/api/session")["token"];headers={"Origin":base,"X-DataTrust-Token":token}
                self.assertEqual(post("/api/decisions",self.payload,{})[0],403)
                self.assertEqual(post("/api/challenge/score",{"response":"{}"},headers)[0],400)
                self.assertEqual(post("/api/challenge/score",{"response":self.payload["response"]},headers)[1]["policy_allowed"],8)
                status,d=post("/api/decisions",self.payload,headers);self.assertEqual(status,201)
                for actor in ("demo-lead","demo-operator"):
                    status,d=post("/api/decisions/"+d["decision_id"]+"/review",{"actor":actor,"expected_revision":d["revision"],"action":"approve","note":"Synthetic independent release review"},headers)
                    self.assertEqual(status,200)
                result=get("/api/batches/"+self.bid)
                self.assertEqual(result["summary"]["verified"],6)
                self.assertEqual(result["engineering_decisions"][0]["state"],"ready_for_release_review")
            finally:
                server.shutdown();thread.join(timeout=5)
