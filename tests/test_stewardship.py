from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from datatrust.dashboard import make_server
from datatrust.pipeline import ROOT, run
from datatrust.stewardship import Stewardship, WorkflowError


class StewardshipTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ledger = self.root / "ledger.sqlite"
        self.review_db = self.root / "review.sqlite"
        self.summary,_ = run(ROOT/"fixtures", ROOT/"config/rules.json",self.ledger)
        self.batch_id = self.summary["batch_id"]
        self.store = Stewardship(self.ledger,self.review_db)
        self.payload = {"actor":"demo-analyst","batch_id":self.batch_id,"file_name":"erp.csv","record_no":3,
                        "field_name":"quantity","proposed_value":"6","rationale":"Synthetic proposed quantity correction",
                        "evidence":"Hypothetical authoritative source confirmation","origin":"ai_advisory"}

    def submit(self):
        return self.store.submit(dict(self.payload))

    def review(self, item, actor, action="approve", rev=None):
        return self.store.review(item["proposal_id"], {"actor":actor,"action":action,
          "expected_revision":item["revision"] if rev is None else rev,"note":"Synthetic evidence and acceptance tests reviewed"})

    def test_batches_and_packet_read_only(self):
        before=self.ledger.read_bytes()
        batch=self.store.batch(self.batch_id)
        self.assertEqual(batch["summary"]["verified"],6)
        self.assertEqual(len(batch["decisions"]),15)
        self.assertEqual(len(batch["audit"]),8)
        self.assertEqual(batch["ai_review"]["write_authority"],"none")
        self.assertNotIn("ORD-100",json.dumps(batch["ai_review"]))
        self.assertEqual(self.ledger.read_bytes(),before)

    def test_two_independent_approvals_never_modify_ledger(self):
        before=hashlib.sha256(self.ledger.read_bytes()).digest()
        item=self.submit()
        self.assertEqual(item["state"],"pending_steward")
        self.assertEqual(item["observed_value"],"5")
        self.assertEqual(item["origin"],"ai_advisory")
        item=self.review(item,"demo-steward")
        self.assertEqual(item["state"],"pending_engineering")
        item=self.review(item,"demo-engineer")
        self.assertEqual(item["state"],"approved_for_rule_review")
        self.assertEqual([e["role"] for e in item["events"]],["analyst","steward","engineer"])
        self.assertEqual(hashlib.sha256(self.ledger.read_bytes()).digest(),before)
        self.assertEqual(self.store.batch(self.batch_id)["summary"]["quarantined"],7)

    def test_wrong_actor_cannot_skip_gate(self):
        item=self.submit()
        for actor in ("demo-analyst","demo-engineer","unknown"):
            with self.assertRaises(WorkflowError) as error:
                self.review(item,actor)
            self.assertEqual(error.exception.status,403)
        item=self.review(item,"demo-steward")
        with self.assertRaises(WorkflowError):
            self.review(item,"demo-steward")

    def test_reject_and_resubmit_preserves_history(self):
        item=self.submit()
        rejected=self.review(item,"demo-steward","reject")
        self.assertEqual(rejected["state"],"rejected")
        with self.assertRaises(WorkflowError):
            self.review(rejected,"demo-engineer")
        revised=self.submit()
        self.assertNotEqual(item["proposal_id"],revised["proposal_id"])
        self.assertEqual(len(self.store.proposals(self.batch_id)),2)

    def test_input_validation_and_nonquarantined_record(self):
        for patch in ({"record_no":1},{"field_name":"source_system"},{"proposed_value":"5"},{"rationale":"brief"},
                      {"actor":"demo-steward"},{"origin":"invented"},{"record_no":True}):
            with self.subTest(patch=patch):
                with self.assertRaises(WorkflowError):
                    self.store.submit({**self.payload,**patch})
        self.assertEqual(self.store.proposals(self.batch_id),[])

    def test_duplicate_and_stale_revision_rejected(self):
        item=self.submit()
        with self.assertRaises(WorkflowError) as error:
            self.submit()
        self.assertEqual(error.exception.status,409)
        updated=self.review(item,"demo-steward")
        with self.assertRaises(WorkflowError) as error:
            self.review(updated,"demo-engineer",rev=1)
        self.assertEqual(error.exception.status,409)

    def test_concurrent_review_only_one_succeeds(self):
        item=self.submit()
        def action(_):
            try:self.review(item,"demo-steward");return 200
            except WorkflowError as exc:return exc.status
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(action,range(2))),[200,409])
        self.assertEqual(len(self.store.proposals(self.batch_id)[0]["events"]),2)

    def test_append_only_review_store(self):
        self.submit()
        with closing(sqlite3.connect(self.review_db)) as conn:
            for query in ("UPDATE proposals SET proposed_value='changed'","DELETE FROM proposals",
                          "UPDATE review_events SET note='changed'","DELETE FROM review_events"):
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(query)
                conn.rollback()

    def test_review_db_cannot_alias_ledger(self):
        with self.assertRaises(WorkflowError):
            Stewardship(self.ledger,self.ledger)

    def test_read_only_db_connection(self):
        with self.store.evidence() as conn:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("DELETE FROM decisions")

    def test_http_api_and_browser_write_guard(self):
        with make_server(self.ledger,self.review_db,0) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            base=f"http://127.0.0.1:{server.server_port}"
            def get(path):
                with urlopen(base+path,timeout=5) as r:return r.read(),r.headers
            def post(path,payload,headers):
                req=Request(base+path,json.dumps(payload).encode(),headers={"Content-Type":"application/json",**headers},method="POST")
                try:
                    with urlopen(req,timeout=5) as r:return r.status,json.load(r)
                except HTTPError as e:return e.code,json.load(e)
            try:
                body,headers=get("/")
                self.assertIn(b"DataTrust",body)
                self.assertIn("frame-ancestors 'none'",headers["Content-Security-Policy"])
                self.assertIn(b"async function api",get("/app.js")[0])
                token=json.loads(get("/api/session")[0])["token"]
                self.assertEqual(len(json.loads(get("/api/batches")[0])),1)
                self.assertEqual(json.loads(get("/api/batches/"+self.batch_id)[0])["summary"]["verified"],6)
                self.assertEqual(post("/api/proposals",self.payload,{})[0],403)
                self.assertEqual(post("/api/proposals",self.payload,{"Origin":"http://untrusted.example","X-DataTrust-Token":token})[0],403)
                valid={"Origin":base,"X-DataTrust-Token":token}
                status,item=post("/api/proposals",self.payload,valid)
                self.assertEqual(status,201)
                status,item=post("/api/proposals/"+item["proposal_id"]+"/review",{"actor":"demo-steward","action":"approve","expected_revision":1,"note":"Reviewed synthetic owner evidence"},valid)
                self.assertEqual(status,200)
                self.assertEqual(item["state"],"pending_engineering")
            finally:
                server.shutdown()
                thread.join(timeout=5)

if __name__=="__main__":
    unittest.main()
