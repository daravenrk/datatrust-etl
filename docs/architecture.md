# Architecture and engineering decisions

## Objective and scope

Produce canonical order lines from synthetic CSV sources, with explicit evidence for every classification. The trusted boundary is the version-controlled rules and independently tested decision logic, not an AI response. The design prefers safe partial delivery over speculative completeness.

## Decision log

| Decision | Rationale | Trade-off |
|---|---|---|
| Preserve source bytes and hashes | Establish reproducible evidence and detect modified input | Storage increases with batches |
| Reject structurally malformed CSV | Avoid silent record loss and uncertain interpretation | One bad file can block the entire batch |
| Normalize only declared aliases and formats | Corrections are reviewable and explainable | Unknown values remain unresolved |
| Use integer cents for money | Avoid binary floating-point errors | Demonstration supports two-decimal currencies only |
| Hold all conflicting records for a business key | One source cannot be assumed authoritative | Reduced verified throughput until evidence is obtained |
| Select a stable representative for exact duplicates | Reconcile duplicate sources, retaining their lineage | Representative selection is not source-system authority |
| Use SQLite and a transaction | Local reproducibility; atomic ledger publication | Not designed for distributed writers or large-scale workloads |
| Use Python as the single rule engine and .NET for extraction | Separate concerns without duplicate correction logic | Two runtimes for the optional integrated path |
| Recheck the .NET manifest against source files | Extraction parity rather than blind trust in staging | Reads the files twice |
| AI review of aggregate metrics only | Advisory support without raw records or write authority | AI cannot investigate individual exceptions without human evidence |

## Data flow and invariants

1. Read original bytes from all CSV files; fingerprint each file; verify headers and record widths.
2. If a .NET extraction manifest is given, ensure its schema and exact file names, hashes and parsed rows agree with the primary ingestion path.
3. Normalize approved aliases, date formats and representations; log each applied field change; retain original values.
4. Validate mandatory identity, product, numeric, currency, status and date constraints.
5. Group records by canonical order ID and line number. A conflict or a malformed peer with the same identifiable key holds the group. Exact normalized matches share one canonical record and retain duplicate lineage.
6. Persist ledger, accepted output, decisions and corrections within one transaction; reconcile all rows.
7. Export derived reports; generate aggregate-only AI review packet.

Invariants:

- input rows = accepted + corrected + duplicates + quarantined
- verified rows = accepted + corrected
- each source row has one decision
- each duplicate points to a retained canonical record
- a business key is unique within the verified batch
- no ambiguous value is promoted by AI
- successful replay of the same input/rules completes without creating another batch

## Optional SQL Server destination

The v0.2.0 adapter replays the unchanged correction engine from original bytes and rules stored in a read-only SQLite transaction, compares all decisions and audit rows, then mirrors them to a dedicated SQL Server database. Transaction-scoped application locks prevent duplicate publication, and exact logical readback is required before commit. The SQL Server target adds typed dates, constraints and a separate insert/read-only loader role while preserving the SQLite content-derived identity and keeping AI advisory. See [SQL Server integration](sqlserver.md) for permissions, deployment and testing details.

## Stewardship dashboard

The v0.3.0 local web interface reads the ETL ledger through SQLite read-only mode. A separate SQLite database holds append-only proposals and review events, with transactional expected-revision checks. Analyst, data steward and engineering reviewer are simulated demo identities; they illustrate separate responsibilities rather than authenticated organizational access. Approved requests enter a rule-change review stage only. No dashboard endpoint can write verified data. See [Dashboard workflow](dashboard.md).

## Managed local operations

The v0.4.0 supervisor serializes scheduled pipeline runs and backups with an OS advisory lock, performs deterministic source replay, publishes complete checksummed report directories and records aggregate run events. Docker Compose separates the non-root networkless scheduler from a loopback-only dashboard with a read-only evidence volume and an on-demand maintenance container. The operations layer verifies database snapshots and review lineage, and restores into a new directory instead of replacing live data. [Operations runbook](operations.md).

## Ownership and operational review

| Responsibility | Accountable role |
|---|---|
| Source schema, authoritative value or mapping | Data owner/steward |
| Pipeline logic, reproducibility, test coverage | Engineering lead and developer |
| Quality gates and regression evidence | Engineering reviewer |
| Access review, retention, secret management | Security/platform owner |
| Exception triage and business approval | Data steward |
| Advisory failure-mode and test suggestions | AI assistant supervised by reviewer |

For a proposed rule change, record the evidence, alternative interpretations, affected fields and anticipated output changes. Add positive and negative test cases, obtain business and engineering approval, update the rules version, rerun, compare old and new batch results, and document intended differences. The local dashboard demonstrates this human process through simulated roles and persisted review history; actual organizational identity and approval enforcement remain future work.

## Failure handling and security boundaries

Invalid incoming structure or staging mismatch fails the run; semantic data-quality errors enter quarantine. The transaction prevents a partial persisted batch after an exception. Each export file is replaced individually; the export directory is not a transactional publication, so production consumers should require a committed manifest and checksums. The original ledger is intended as evidence but is not cryptographically signed or tamper-proof. Replaying a completed batch regenerates derived exports. SQLite supports local use; distributed concurrency, recovery, schema migrations, lifecycle rules, access controls and workload testing remain future work.

The AI packet contains only counts and standardized reason codes. No source rows, arbitrary input text, credentials, or model output enters the transformation engine. That design minimizes prompt-injection surface but does not replace organizational governance; review prompts and aggregates before sharing. Real data would require formal classification and approved AI tooling. Do not open untrusted CSV exports in spreadsheet software without appropriate formula-injection defenses. This dataset is synthetic only.
