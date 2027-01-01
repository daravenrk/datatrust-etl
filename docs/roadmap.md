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

## Milestone 3 — Linux operations (v0.4.0)

- Non-root, read-only container runtime; loopback dashboard and isolated scheduler.
- Configurable recurring synthetic ETL with OS locking and immutable checksum-manifested publications.
- Distinct pipeline health and business-quality status, rotating structured run logs and dashboard operations view.
- Database backups, fingerprint verification, review lineage validation and non-destructive restore.
- Linux Docker deployment CI; [operations runbook](operations.md).
- Shared/production deployment, signed images, distributed locking and off-host backup remain future work.

## Milestone 4 — Data steward workflow (v0.3.0)

- Local responsive dashboard for synthetic batch operations, exception investigation and audit history.
- Append-only correction proposals with evidence, origin and separate simulated steward/engineering review.
- Revision checks and transactional concurrency controls; no writes to the ETL ledger.
- Aggregate-only AI review prompt, manual reviewer handoff.
- Automated HTTP, workflow and browser tests.
- [Dashboard documentation](dashboard.md). Real identity, production authorization and release automation remain future work.

## Milestone 5 — Governed AI assistance and engineering leadership (v0.5.0)

- Strict manual ChatGPT JSON response import and fingerprint-bound benchmark.
- Six fixed fictional scenarios, safe/targeted/unsafe controls and 16 deterministic replay checks.
- In-memory exact-alias experiment and unchanged original fixture reconciliation.
- Local AI evaluation dashboard, CLI, policy reporting and automated hostile-input tests.
- [Architecture decision, threat model, release criteria and team handoffs](governed-ai.md).
- No live-model accuracy claims or provider calls; no automatic approval, persistence or data writes.

## Milestone 6 — Engineering decision intelligence and release-readiness demonstration (v0.6.0)

- Eight distinct public synthetic challenge cases, 16 replay checks, multi-response scoring and deterministic controls (not blinded or live-model accuracy).
- Explicit opt-in CLI-only OpenAI provider adapter using fixed synthetic data; mocked integration tests, no live request.
- Persistent linked engineering decisions, weighted alternatives and rationale, independent simulated lead and operations gates, revision and hash-chain checks.
- Decision records included in verified backup and recovery; no deployment permission or data writes.
- [Decision intelligence and release-readiness workflow](decision-intelligence.md).

## Milestone 7 — Production architecture and independent evaluation (planned)

- Blinded independent synthetic test corpus and repeatable model study.
- Verified identities, real authorization, signed release evidence, independently tested candidate artifacts and actual release controls.
- Performance and capacity benchmarks, production monitoring and off-host recovery design.
