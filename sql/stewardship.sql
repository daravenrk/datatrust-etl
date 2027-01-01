-- Independent append-only demonstration review store; no access to ETL tables.
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS proposals (
  proposal_id TEXT PRIMARY KEY,
  batch_id TEXT NOT NULL,
  file_name TEXT NOT NULL,
  record_no INTEGER NOT NULL CHECK(record_no > 0),
  field_name TEXT NOT NULL,
  observed_value TEXT NOT NULL,
  proposed_value TEXT NOT NULL,
  rationale TEXT NOT NULL,
  evidence TEXT NOT NULL,
  origin TEXT NOT NULL CHECK(origin IN ('human','ai_advisory')),
  submitted_by TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review_events (
  proposal_id TEXT NOT NULL REFERENCES proposals(proposal_id),
  revision INTEGER NOT NULL CHECK(revision > 0),
  actor TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('analyst','steward','engineer')),
  action TEXT NOT NULL CHECK(action IN ('submit','approve','reject')),
  resulting_state TEXT NOT NULL CHECK(resulting_state IN ('pending_steward','pending_engineering','approved_for_rule_review','rejected')),
  note TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY(proposal_id,revision)
);
CREATE INDEX IF NOT EXISTS proposals_batch_idx ON proposals(batch_id, file_name, record_no);
CREATE TRIGGER IF NOT EXISTS proposals_no_update BEFORE UPDATE ON proposals
BEGIN SELECT RAISE(ABORT, 'proposals are append-only'); END;
CREATE TRIGGER IF NOT EXISTS proposals_no_delete BEFORE DELETE ON proposals
BEGIN SELECT RAISE(ABORT, 'proposals are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON review_events
BEGIN SELECT RAISE(ABORT, 'review events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON review_events
BEGIN SELECT RAISE(ABORT, 'review events are append-only'); END;
