"""No driver required for source-ledger boundary tests."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from datatrust.pipeline import ROOT, run
from datatrust.sqlserver import read_snapshot, digest, validate_snapshot

class SqlServerSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "ledger.sqlite"
        self.summary, _ = run(ROOT / "fixtures", ROOT / "config/rules.json", self.db)

    def test_source_snapshot_preserves_all_evidence(self):
        snapshot = read_snapshot(self.db)
        self.assertEqual(len(snapshot["decisions"]), 15)
        self.assertEqual(len(snapshot["verified_records"]), 6)
        self.assertEqual(len(snapshot["correction_audit"]), 8)
        self.assertEqual(len(snapshot["source_files"]), 2)
        self.assertEqual(validate_snapshot(snapshot)["quarantined"], 7)
        self.assertEqual(digest(snapshot), digest(read_snapshot(self.db, self.summary["batch_id"])))

    def test_hash_rejects_modified_original_bytes(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE source_files SET raw_bytes=? WHERE file_name='erp.csv'", (b"tampered",))
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            read_snapshot(self.db)

    def test_source_replay_rejects_modified_verified_data(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE verified_records SET quantity=99 WHERE order_id='ORD-100'")
        with self.assertRaisesRegex(ValueError, "deterministic source replay"):
            read_snapshot(self.db)

    def test_source_replay_rejects_modified_audit(self):
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("UPDATE correction_audit SET after_value='unapproved'")
        with self.assertRaisesRegex(ValueError, "deterministic source replay"):
            read_snapshot(self.db)

    def test_nonexistent_ledger_not_created(self):
        missing = self.db.with_name("missing.sqlite")
        with self.assertRaisesRegex(ValueError, "does not exist"):
            read_snapshot(missing)
        self.assertFalse(missing.exists())

    def test_independent_completion_timestamps_do_not_change_logical_digest(self):
        snapshot = read_snapshot(self.db)
        other = {**snapshot, "batches": [snapshot["batches"][0][:-1] + ("2099-01-01T00:00:00Z",)]}
        self.assertEqual(digest(snapshot), digest(other))

    def test_multiple_batches_require_explicit_selection(self):
        rules = json.loads((ROOT / "config/rules.json").read_text())
        rules["version"] = "2.0.0"
        path = self.db.with_name("rules.json")
        path.write_text(json.dumps(rules))
        run(ROOT / "fixtures", path, self.db)
        with self.assertRaisesRegex(ValueError, "Specify --batch"):
            read_snapshot(self.db)
        self.assertEqual(len(read_snapshot(self.db, self.summary["batch_id"])["decisions"]), 15)


if __name__ == "__main__":
    unittest.main()
