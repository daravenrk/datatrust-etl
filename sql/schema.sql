PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS batches (
  batch_id TEXT PRIMARY KEY,
  engine_version TEXT NOT NULL,
  rule_version TEXT NOT NULL,
  rule_sha256 TEXT NOT NULL,
  rule_json TEXT NOT NULL,
  source_count INTEGER NOT NULL CHECK (source_count >= 0),
  row_count INTEGER NOT NULL CHECK (row_count >= 0),
  completed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_files (
  batch_id TEXT NOT NULL REFERENCES batches(batch_id),
  file_name TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  raw_bytes BLOB NOT NULL,
  PRIMARY KEY (batch_id, file_name)
);
CREATE TABLE IF NOT EXISTS decisions (
  batch_id TEXT NOT NULL,
  file_name TEXT NOT NULL,
  record_no INTEGER NOT NULL CHECK (record_no > 0),
  raw_json TEXT NOT NULL,
  business_key TEXT,
  candidate_json TEXT,
  decision TEXT NOT NULL CHECK (decision IN ('accepted','corrected','duplicate','quarantined')),
  reasons_json TEXT NOT NULL,
  winner_file TEXT,
  winner_record INTEGER,
  PRIMARY KEY (batch_id, file_name, record_no),
  FOREIGN KEY (batch_id, file_name) REFERENCES source_files(batch_id, file_name),
  FOREIGN KEY (batch_id, winner_file, winner_record) REFERENCES decisions(batch_id, file_name, record_no) DEFERRABLE INITIALLY DEFERRED,
  CHECK ((decision = 'duplicate' AND winner_file IS NOT NULL AND winner_record IS NOT NULL) OR
         (decision <> 'duplicate' AND winner_file IS NULL AND winner_record IS NULL))
);
CREATE TABLE IF NOT EXISTS verified_records (
  batch_id TEXT NOT NULL,
  business_key TEXT NOT NULL,
  order_id TEXT NOT NULL,
  line_no INTEGER NOT NULL CHECK (line_no > 0),
  sku TEXT NOT NULL,
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
  currency TEXT NOT NULL,
  status TEXT NOT NULL,
  order_date TEXT NOT NULL,
  source_file TEXT NOT NULL,
  source_record INTEGER NOT NULL,
  PRIMARY KEY (batch_id, business_key),
  FOREIGN KEY (batch_id, source_file, source_record) REFERENCES decisions(batch_id, file_name, record_no)
);
CREATE TABLE IF NOT EXISTS correction_audit (
  batch_id TEXT NOT NULL,
  file_name TEXT NOT NULL,
  record_no INTEGER NOT NULL,
  field TEXT NOT NULL,
  rule_id TEXT NOT NULL,
  before_value TEXT NOT NULL,
  after_value TEXT NOT NULL,
  PRIMARY KEY (batch_id, file_name, record_no, field),
  FOREIGN KEY (batch_id, file_name, record_no) REFERENCES decisions(batch_id,file_name,record_no)
);
CREATE VIEW IF NOT EXISTS exception_queue AS
SELECT batch_id,file_name,record_no,business_key,raw_json,reasons_json
FROM decisions WHERE decision = 'quarantined';
CREATE VIEW IF NOT EXISTS batch_reconciliation AS
SELECT b.batch_id, b.row_count AS input_rows, COUNT(d.record_no) AS classified_rows,
       SUM(CASE WHEN d.decision='accepted' THEN 1 ELSE 0 END) AS accepted,
       SUM(CASE WHEN d.decision='corrected' THEN 1 ELSE 0 END) AS corrected,
       SUM(CASE WHEN d.decision='duplicate' THEN 1 ELSE 0 END) AS duplicates,
       SUM(CASE WHEN d.decision='quarantined' THEN 1 ELSE 0 END) AS quarantined,
       (SELECT COUNT(*) FROM verified_records v WHERE v.batch_id=b.batch_id) AS verified
FROM batches b LEFT JOIN decisions d ON b.batch_id=d.batch_id
GROUP BY b.batch_id;
