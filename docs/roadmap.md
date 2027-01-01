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

## Milestone 4 — Data steward workflow (v0.3.0)

- Local responsive dashboard for synthetic batch operations, exception investigation and audit history.
- Append-only correction proposals with evidence, origin and separate simulated steward/engineering review.
- Revision checks and transactional concurrency controls; no writes to the ETL ledger.
- Aggregate-only AI review prompt, manual reviewer handoff.
- Automated HTTP, workflow and browser tests.
- [Dashboard documentation](dashboard.md). Real identity, production authorization and release automation remain future work.

## Milestone 5 — Governed AI assistance and engineering leadership

Evaluate suggested test cases and failure-mode analyses on controlled synthetic data. Measure precision of proposals before introducing optional provider integration. Publish architecture decision records, a threat model, release criteria and team handoff documentation rather than presenting model output as authoritative.
