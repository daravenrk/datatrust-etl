from __future__ import annotations
import csv
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from datatrust.pipeline import ROOT, connect, export_batch, run, stage_files
from datatrust.rules import evaluate, reconcile

RULES = ROOT / "config/rules.json"
FIXTURES = ROOT / "fixtures"


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / "test.sqlite"

    def test_expected_reconciliation_and_replay(self):
        summary, reused = run(FIXTURES, RULES, self.db)
        self.assertFalse(reused)
        self.assertEqual({k: summary[k] for k in ("input_rows","accepted","corrected","duplicates","quarantined","verified","audited_field_changes")},
                         {"input_rows":15,"accepted":2,"corrected":4,"duplicates":2,"quarantined":7,"verified":6,"audited_field_changes":8})
        path = export_batch(self.db, self.root / "exports", summary)
        first = {p.name:p.read_bytes() for p in path.iterdir()}
        summary2, reused = run(FIXTURES, RULES, self.db)
        self.assertTrue(reused)
        self.assertEqual(summary, summary2)
        export_batch(self.db, self.root / "exports", summary2)
        self.assertEqual(first, {p.name:p.read_bytes() for p in path.iterdir()})

    def test_conflicts_never_reach_verified_table(self):
        summary, _ = run(FIXTURES, RULES, self.db)
        with closing(connect(self.db)) as conn, conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM verified_records WHERE order_id='ORD-102'").fetchone()[0], 0)
            rows = conn.execute("SELECT reasons_json FROM decisions WHERE business_key='ORD-102:1'").fetchall()
            self.assertEqual(len(rows), 2)
            self.assertTrue(all("CROSS_SOURCE_CONFLICT" in json.loads(r[0]) for r in rows))
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM decisions WHERE batch_id=?", (summary["batch_id"],)).fetchone()[0], 15)

    def test_preserve_original_bytes_and_audit(self):
        run(FIXTURES, RULES, self.db)
        with closing(connect(self.db)) as conn, conn:
            for source in conn.execute("SELECT file_name,raw_bytes FROM source_files"):
                self.assertEqual(source["raw_bytes"], (FIXTURES/source["file_name"]).read_bytes())
            audit = conn.execute("SELECT before_value,after_value,rule_id FROM correction_audit WHERE file_name='erp.csv' AND record_no=1 AND field='sku'").fetchone()
            self.assertEqual(tuple(audit), ("widget-a", "SKU-001", "APPROVED_SKU_ALIAS"))
            row = conn.execute("SELECT order_date,unit_price_cents,quantity FROM verified_records WHERE order_id='ORD-100'").fetchone()
            self.assertEqual(tuple(row), ("2026-01-15", 1250, 2))

    def test_duplicate_has_valid_winner(self):
        run(FIXTURES, RULES, self.db)
        with closing(connect(self.db)) as conn, conn:
            rows = conn.execute("SELECT d.winner_file,d.winner_record,w.decision FROM decisions d JOIN decisions w ON d.batch_id=w.batch_id AND d.winner_file=w.file_name AND d.winner_record=w.record_no WHERE d.decision='duplicate'").fetchall()
            self.assertEqual(len(rows), 2)
            self.assertTrue(all(r["decision"] in ("accepted","corrected") for r in rows))
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_ambiguous_date_and_fractional_cents_quarantined(self):
        run(FIXTURES, RULES, self.db)
        with closing(connect(self.db)) as conn, conn:
            for key,reason in [("ORD-109:1","INVALID_OR_AMBIGUOUS_DATE"),("ORD-110:1","INVALID_PRICE")]:
                row = conn.execute("SELECT decision,reasons_json FROM decisions WHERE business_key=?", (key,)).fetchone()
                self.assertEqual(row["decision"], "quarantined")
                self.assertIn(reason, json.loads(row["reasons_json"]))

    def test_stage_parity_and_tamper_rejection(self):
        _, files = stage_files(FIXTURES)
        manifest = self.root / "stage.json"
        manifest.write_text(json.dumps({"schema_version":1,"files":files}), encoding="utf-8")
        summary, _ = run(FIXTURES,RULES,self.db,manifest)
        self.assertEqual(summary["verified"],6)
        files[0]["rows"][0]["quantity"] = "999"
        manifest.write_text(json.dumps({"schema_version":1,"files":files}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"parity"):
            run(FIXTURES,RULES,self.db,manifest)

    def test_rule_revision_is_new_batch(self):
        s1,_ = run(FIXTURES,RULES,self.db)
        rules=json.loads(RULES.read_text())
        rules["version"]="1.0.1"
        update=self.root/"rules.json"
        update.write_text(json.dumps(rules))
        s2,reused=run(FIXTURES,update,self.db)
        self.assertFalse(reused)
        self.assertNotEqual(s1["batch_id"],s2["batch_id"])
        with closing(connect(self.db)) as conn, conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM batches").fetchone()[0],2)

    def test_malformed_input_no_partial_batch(self):
        data=self.root/"fixtures"
        shutil.copytree(FIXTURES,data)
        (data/"malformed.csv").write_text("bad,header\na,b\n")
        with self.assertRaisesRegex(ValueError,"schema"):
            run(data,RULES,self.db)
        self.assertFalse(self.db.exists())

    def test_transaction_rolls_back_on_insert_error(self):
        with closing(connect(self.db)) as conn, conn:
            conn.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON verified_records BEGIN SELECT RAISE(ABORT, 'simulated failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            run(FIXTURES,RULES,self.db)
        with closing(connect(self.db)) as conn, conn:
            for table in ("batches","source_files","decisions","verified_records","correction_audit"):
                self.assertEqual(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],0)

    def test_ai_packet_contains_aggregates_not_rows(self):
        summary,_=run(FIXTURES,RULES,self.db)
        dest=export_batch(self.db,self.root/"out",summary)
        packet=json.loads((dest/"ai_review_packet.json").read_text())
        self.assertEqual(packet["write_authority"],"none")
        self.assertEqual(packet["aggregate"]["decision_counts"]["verified"],6)
        self.assertNotIn("ORD-100",json.dumps(packet))
        self.assertNotIn("widget-a",json.dumps(packet))

    def test_invalid_peer_quarantines_otherwise_valid_record(self):
        rules=json.loads(RULES.read_text())
        _,files=stage_files(FIXTURES)
        raw=files[0]["rows"][0]
        good=evaluate(raw,"a.csv",1,rules)
        bad=evaluate({**raw,"quantity":"?"},"b.csv",1,rules)
        reconciled=reconcile([good,bad])
        self.assertTrue(all(c.decision=="quarantined" for c in reconciled))
        self.assertTrue(all("KEY_HAS_INVALID_PEER" in c.reasons for c in reconciled))

    def test_zero_row_sources_reconcile(self):
        input_dir=self.root/"empty"
        input_dir.mkdir()
        first=(FIXTURES/"erp.csv").read_text().splitlines()[0]
        (input_dir/"empty.csv").write_text(first+"\n")
        summary,_=run(input_dir,RULES,self.db)
        self.assertEqual(summary["input_rows"],0)
        self.assertEqual(summary["verified"],0)


if __name__ == "__main__":
    unittest.main()
