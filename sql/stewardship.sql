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

-- v0.6: persistent decision records and hash-linked events in the separate review store.
CREATE TABLE IF NOT EXISTS engineering_decisions (
  decision_id TEXT PRIMARY KEY,
  batch_id TEXT NOT NULL,
  proposal_id TEXT REFERENCES proposals(proposal_id),
  record_json TEXT NOT NULL,
  record_sha256 TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS engineering_decisions_batch_idx ON engineering_decisions(batch_id);
CREATE TABLE IF NOT EXISTS decision_events (
  decision_id TEXT NOT NULL REFERENCES engineering_decisions(decision_id),
  revision INTEGER NOT NULL CHECK(revision > 0),
  event_json TEXT NOT NULL,
  previous_sha256 TEXT NOT NULL,
  event_sha256 TEXT NOT NULL,
  PRIMARY KEY(decision_id, revision)
);
CREATE TRIGGER IF NOT EXISTS decisions_no_update BEFORE UPDATE ON engineering_decisions
BEGIN SELECT RAISE(ABORT, 'engineering decisions are append-only'); END;
CREATE TRIGGER IF NOT EXISTS decisions_no_delete BEFORE DELETE ON engineering_decisions
BEGIN SELECT RAISE(ABORT, 'engineering decisions are append-only'); END;
CREATE TRIGGER IF NOT EXISTS decision_events_no_update BEFORE UPDATE ON decision_events
BEGIN SELECT RAISE(ABORT, 'decision events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS decision_events_no_delete BEFORE DELETE ON decision_events
BEGIN SELECT RAISE(ABORT, 'decision events are append-only'); END;
