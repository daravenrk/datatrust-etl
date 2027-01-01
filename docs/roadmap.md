# Portfolio roadmap

## Milestone 1 — working reference pipeline (v0.1.0)

- Synthetic multi-source ingestion and file fingerprints
- Deterministic correction and strict validation
- Exact duplicate handling and conflict quarantine
- SQLite evidence ledger and reconciliation
- Repeatable exports and aggregate-only AI review prompt
- C# extraction adapter, Bash and PowerShell entry points
- Unit/integration suite and proposed Windows/Linux CI verification

## Milestone 2 — Microsoft integration (v0.2.0)

- Optional SQL Server 2022 target with typed canonical data and full evidence lineage.
- Read-only SQLite snapshot, deterministic source replay and content fingerprint.
- Transactional append, exact readback, reconciliation, idempotent replay and drift refusal.
- Dedicated demo database and restricted loader identity; admin provisioning is separate.
- Cross-platform snapshot tests and live SQL Server integration CI.
- [Integration instructions and limits](sqlserver.md).

## Milestone 3 — Linux operations

Containerize the demonstration, test scheduled and concurrent executions, add structured operational logs, atomic publication manifests and synthetic monitoring. Document recovery, retention and backup procedures.

## Milestone 4 — Data steward workflow

Build a review queue where an authorized human can propose, approve or reject corrections with evidence. Preserve approvals and rule revisions, enforce separation of duties, and prevent unapproved AI recommendations from affecting outputs.

## Milestone 5 — Governed AI assistance and engineering leadership

Evaluate suggested test cases and failure-mode analyses on controlled synthetic data. Measure precision of proposals before introducing optional provider integration. Publish architecture decision records, a threat model, release criteria and team handoff documentation rather than presenting model output as authoritative.
