from contextlib import redirect_stdout
from datetime import datetime,timedelta,timezone
import io
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from urllib.request import urlopen
from threading import Thread

from datatrust.ops import (execute_cycle,health,operation_lock,backup,verify_backup,restore,
                           fingerprint,read_json,verify_members,REPORT_FILES,event)
from datatrust.pipeline import ROOT
from datatrust.stewardship import Stewardship
from datatrust.dashboard import make_server


class OperationalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.state=self.root/"state"
        self.review=self.root/"review.sqlite"

    def cycle(self,input_dir=None,rules=None):
        with redirect_stdout(io.StringIO()):
            return execute_cycle(self.state,input_dir or ROOT/"fixtures",rules or ROOT/"config/rules.json")

    def test_manifest_and_idempotent_publication(self):
        first=self.cycle()
        target=self.state/"published"/first["batch_id"]
        manifest=verify_members(target,REPORT_FILES,"datatrust-reports")
        before={p.name:p.read_bytes() for p in target.iterdir()}
        again=self.cycle()
        self.assertTrue(again["reused_existing_batch"])
        self.assertEqual(manifest["batch_id"],first["batch_id"])
        self.assertEqual(before,{p.name:p.read_bytes() for p in target.iterdir()})
        self.assertEqual(len(list((self.state/"published").iterdir())),1)

    def test_quarantine_is_healthy_and_stale_is_not(self):
        result=self.cycle()
        status=health(self.state,60)
        self.assertTrue(status["healthy"])
        self.assertEqual(status["quality"],"review_required")
        self.assertEqual(status["counts"]["quarantined"],7)
        future=datetime.fromisoformat(result["last_success_at"])+timedelta(seconds=61)
        self.assertFalse(health(self.state,60,future)["healthy"])

    def test_tampered_publication_not_overwritten(self):
        s=self.cycle()
        target=self.state/"published"/s["batch_id"]/"verified.csv"
        target.write_text("tampered")
        with self.assertRaisesRegex(ValueError,"fingerprint"):
            health(self.state,60)
        with self.assertRaises(ValueError):
            self.cycle()
        self.assertEqual(target.read_text(),"tampered")
        self.assertEqual(read_json(self.state/"status.json")["state"],"failed")

    def test_failed_run_retains_last_success(self):
        good=self.cycle()
        bad=self.root/"bad";bad.mkdir();(bad/"bad.csv").write_text("bad,header\na,b")
        with self.assertRaises(ValueError):
            self.cycle(bad)
        status=read_json(self.state/"status.json")
        self.assertEqual(status["last_success_batch"],good["batch_id"])
        self.assertEqual(status["state"],"failed")
        self.assertFalse(health(self.state,60)["healthy"])
        self.assertEqual(len(list((self.state/"published").iterdir())),1)
        self.assertTrue(self.cycle()["reused_existing_batch"])

    def test_cross_process_lock_prevents_overlap(self):
        good=self.cycle()
        with operation_lock(self.state):
            p=subprocess.run([sys.executable,"-m","datatrust.ops","run","--state",str(self.state)],
                             cwd=ROOT,capture_output=True,text=True,timeout=10)
        self.assertEqual(p.returncode,3,p.stderr)
        self.assertEqual(read_json(self.state/"status.json")["run_id"],good["run_id"])

    def test_backup_restore_includes_review_history(self):
        s=self.cycle()
        store=Stewardship(self.state/"ledger.sqlite",self.review)
        p=store.submit({"actor":"demo-analyst","batch_id":s["batch_id"],"file_name":"erp.csv","record_no":3,"field_name":"quantity",
                        "proposed_value":"6","origin":"human","evidence":"Synthetic authoritative record example","rationale":"Investigate the conflicting source values"})
        p=store.review(p["proposal_id"],{"actor":"demo-steward","action":"approve","expected_revision":1,"note":"Synthetic evidence checked"})
        store.review(p["proposal_id"],{"actor":"demo-engineer","action":"approve","expected_revision":2,"note":"Synthetic regression tests planned"})
        target=backup(self.state,self.review,self.root/"backups")
        manifest=verify_backup(target)
        self.assertEqual(manifest["counts"],{"batches":1,"proposals":1,"review_events":3})
        restored=self.root/"new-recovery"
        self.assertEqual(restore(target,restored)["counts"],manifest["counts"])
        copy=Stewardship(restored/"state/ledger.sqlite",restored/"reviews/stewardship.sqlite")
        self.assertEqual(copy.batch(s["batch_id"])["proposals"][0]["state"],"approved_for_rule_review")
        self.assertEqual(copy.batch(s["batch_id"])["summary"]["verified"],6)
        with self.assertRaisesRegex(ValueError,"must not exist"):
            restore(target,restored)
        with redirect_stdout(io.StringIO()):
            replay=execute_cycle(restored/"state",ROOT/"fixtures",ROOT/"config/rules.json")
        self.assertTrue(replay["reused_existing_batch"])
        self.assertTrue(health(restored/"state",60)["healthy"])

    def test_modified_backup_rejected_before_restore(self):
        self.cycle()
        Stewardship(self.state/"ledger.sqlite",self.review)
        directory=backup(self.state,self.review,self.root/"backups")
        with (directory/"ledger.sqlite").open("ab") as f:f.write(b"tamper")
        with self.assertRaisesRegex(ValueError,"fingerprint"):
            restore(directory,self.root/"restore")
        self.assertFalse((self.root/"restore").exists())

    def test_wrong_review_ledger_association_rejected(self):
        first=self.cycle()
        store=Stewardship(self.state/"ledger.sqlite",self.review)
        store.submit({"actor":"demo-analyst","batch_id":first["batch_id"],"file_name":"erp.csv","record_no":3,"field_name":"quantity",
                       "proposed_value":"6","origin":"human","evidence":"Synthetic authoritative record example","rationale":"Investigate the conflicting source values"})
        with sqlite3.connect(self.review) as conn:
            conn.execute("DROP TRIGGER proposals_no_update")
            conn.execute("UPDATE proposals SET batch_id=?",("a"*64,))
        # Explicit close for Windows temporary directory cleanup.
        conn.close()
        with self.assertRaisesRegex(ValueError,"matching quarantined"):
            backup(self.state,self.review,self.root/"backups")

    def test_rotated_structured_logs(self):
        self.cycle()
        old=self.state/"events.jsonl"
        old.write_text("x"*(1024*1024))
        with redirect_stdout(io.StringIO()):
            event(self.state,"test.rotation","test")
        self.assertEqual((self.state/"events.previous.jsonl").stat().st_size,1024*1024)
        self.assertEqual(json.loads(old.read_text())["event"],"test.rotation")

    def test_dashboard_operational_endpoint(self):
        self.cycle()
        with make_server(self.state/"ledger.sqlite",self.review,0) as server:
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                base=f"http://127.0.0.1:{server.server_port}"
                with urlopen(base+"/healthz",timeout=5) as response:
                    self.assertTrue(json.load(response)["ready"])
                with urlopen(base+"/api/operations",timeout=5) as response:
                    result=json.load(response)
                    self.assertTrue(result["health"]["healthy"])
                    self.assertEqual(result["status"]["counts"]["verified"],6)
                    self.assertEqual(len(result["events"]),2)
            finally:
                server.shutdown();thread.join(timeout=5)


if __name__=="__main__":
    unittest.main()
