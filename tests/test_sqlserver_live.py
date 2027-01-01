"""Opt-in integration tests against a disposable SQL Server Developer instance."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import tempfile
import unittest

from datatrust.pipeline import ROOT, run
from datatrust.sqlserver import TABLES, connect_sql, load_snapshot, read_snapshot

@unittest.skipUnless(os.environ.get("DATATRUST_SQL_INTEGRATION") == "1", "requires disposable SQL Server")
class SqlServerLiveTests(unittest.TestCase):
    def setUp(self):
        import pyodbc
        self.pyodbc = pyodbc
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.connection_string = os.environ["DATATRUST_SQL_CONNECTION"]
        self.admin_connection = os.environ["DATATRUST_SQL_ADMIN_DEMO"]

    def snapshot(self, version):
        rules = json.loads((ROOT / "config/rules.json").read_text(encoding="utf-8"))
        rules["version"] = version
        rules_path = self.root / "rules.json"
        rules_path.write_text(json.dumps(rules), encoding="utf-8")
        db = self.root / "ledger.sqlite"
        summary, _ = run(ROOT / "fixtures", rules_path, db)
        return read_snapshot(db, summary["batch_id"])

    def load(self, snapshot):
        with closing(connect_sql(self.connection_string)) as conn:
            return load_snapshot(conn, snapshot)

    def test_roundtrip_replay_and_restricted_loader(self):
        snapshot = self.snapshot("sql-ci-roundtrip")
        first = self.load(snapshot)
        second = self.load(snapshot)
        self.assertFalse(first["reused_existing_batch"])
        self.assertTrue(second["reused_existing_batch"])
        self.assertEqual(first["snapshot_sha256"], second["snapshot_sha256"])
        self.assertEqual({k: first[k] for k in ("input_rows","verified","duplicates","quarantined","audited_field_changes")},
                         {"input_rows":15,"verified":6,"duplicates":2,"quarantined":7,"audited_field_changes":8})
        with closing(connect_sql(self.connection_string)) as conn, closing(conn.cursor()) as cur:
            with self.assertRaises(self.pyodbc.Error):
                cur.execute("UPDATE datatrust.verified_records SET quantity=999 WHERE batch_id=?", first["batch_id"])
            conn.rollback()
            with self.assertRaises(self.pyodbc.Error):
                cur.execute("DELETE FROM datatrust.batches WHERE batch_id=?", first["batch_id"])
            conn.rollback()
        # A privileged tamper is detectable and never overwritten by replay.
        with closing(self.pyodbc.connect(self.admin_connection, autocommit=True)) as conn, closing(conn.cursor()) as cur:
            cur.execute("UPDATE datatrust.verified_records SET quantity=999 WHERE batch_id=? AND order_id='ORD-100'", first["batch_id"])
            try:
                with self.assertRaisesRegex(RuntimeError, "Target data drift"):
                    self.load(snapshot)
                self.assertEqual(cur.execute("SELECT quantity FROM datatrust.verified_records WHERE batch_id=? AND order_id='ORD-100'", first["batch_id"]).fetchone()[0],999)
            finally:
                cur.execute("UPDATE datatrust.verified_records SET quantity=2 WHERE batch_id=? AND order_id='ORD-100'", first["batch_id"])
        self.assertTrue(self.load(snapshot)["reused_existing_batch"])

    def test_transaction_rollback(self):
        snapshot = self.snapshot("sql-ci-rollback")
        bid = snapshot["batches"][0][0]
        with closing(self.pyodbc.connect(self.admin_connection, autocommit=True)) as conn, closing(conn.cursor()) as cur:
            cur.execute("CREATE TRIGGER datatrust.simulated_failure ON datatrust.verified_records AFTER INSERT AS THROW 51010, 'Synthetic failure', 1;")
            try:
                with self.assertRaises(self.pyodbc.Error):
                    self.load(snapshot)
                for table in TABLES:
                    self.assertEqual(cur.execute(f"SELECT COUNT(*) FROM datatrust.{table} WHERE batch_id=?",bid).fetchone()[0],0)
            finally:
                cur.execute("DROP TRIGGER datatrust.simulated_failure;")
        self.assertFalse(self.load(snapshot)["reused_existing_batch"])

    def test_concurrent_same_batch_has_one_publication(self):
        snapshot = self.snapshot("sql-ci-concurrency")
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(self.load, (snapshot,snapshot)))
        self.assertCountEqual([r["reused_existing_batch"] for r in results],[False,True])
        self.assertEqual(results[0]["snapshot_sha256"], results[1]["snapshot_sha256"])


if __name__ == "__main__":
    unittest.main()
