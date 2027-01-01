# DataTrust ETL

[![Cross-platform verification](https://github.com/daravenrk/datatrust-etl/actions/workflows/ci.yml/badge.svg)](https://github.com/daravenrk/datatrust-etl/actions/workflows/ci.yml)

**Correct what can be proven. Quarantine what cannot.**

An original engineering portfolio project by Richard D. Lyday demonstrating cross-platform data integration, deterministic data correction, reconciliation and bounded AI-assisted engineering review. It models the decisions a technical lead makes between ingestion, automation, data stewardship and operational reliability.

All inputs, organizations, identifiers and values in this repository are fictional. No employer data, code, infrastructure or proprietary business logic is used.

## The problem

Two independent systems report the same order lines in different formats. Records may contain recognized aliases, formatting differences, duplicate entries, contradictory quantities, unknown products or invalid values. The goal is not to make every row look clean: it is to produce trustworthy data with an explanation for every decision.

## Architecture

```mermaid
flowchart LR
    A[Synthetic ERP CSV] --> C[Extract and fingerprint]
    B[Synthetic warehouse CSV] --> C
    C --> D[Python deterministic rules]
    D --> E[Reconcile by business key]
    E --> F[Verified records]
    E --> G[Quarantine and duplicates]
    E --> H[(SQLite evidence ledger)]
    F --> H
    G --> H
    H --> I[CSV and JSON exports]
    H --> J[Aggregate AI review packet]
    J --> K[Human review + tested rule proposal]
    K -. Approved versioned change .-> D
```

The optional C#/.NET adapter stages exact source values and source fingerprints. The Python engine verifies the manifest against its own reading before accepting it. This separates extraction from decision logic, keeps the rules consistent across platforms, and supports Microsoft and Linux ecosystems.

| Layer | Technology |
|---|---|
| Extraction | C# / Microsoft .NET 10; CSV |
| Transformation and reconciliation | Python 3.11+ standard library |
| Evidence and reporting | SQL / SQLite; optional Microsoft SQL Server 2022 target |
| Windows orchestration | PowerShell |
| Linux orchestration | Bash |
| Validation | Python unittest; GitHub Actions Windows/Linux matrix |
| AI assistance | Aggregate review and structured ChatGPT response evaluation against a fixed synthetic benchmark |

## Demonstration results

The bundled synthetic dataset contains 15 source records.

| Outcome | Rows |
|---|---:|
| Accepted without correction | 2 |
| Corrected by explicit rules | 4 |
| Exact canonical duplicates | 2 |
| Quarantined | 7 |
| **Total classified** | **15** |
| **Verified output records** | **6** |

Eight field-level corrections were audited. For example, a recognized SKU alias can be normalized and a source-documented date converted to ISO format. Conflicting quantities for the same order line are held for review rather than guessed or averaged.

## Quick start

Clone this repository, then run from its root. No database server, cloud credentials, external Python packages or AI API keys are required.

Linux/macOS (Python 3.11+):

```bash
bash scripts/run.sh
python3 -m unittest discover -s tests -v
```

Windows (Python 3.11+, PowerShell):

```powershell
.\scripts\run.ps1
python -m unittest discover -s tests -v
```

Direct cross-platform CLI:

```bash
python -m datatrust
```

Optional Microsoft .NET 10 SDK integration:

```bash
bash scripts/run.sh --dotnet
```

```powershell
.\scripts\run.ps1 -UseDotNet
```

Use `python -m datatrust --fail-on-quarantine` for an operational gate. Exit 0 means successful execution, 1 means pipeline failure, and 2 means the audit and export completed but reviewable exceptions remain.

## Optional Microsoft SQL Server target (v0.2.0)

The SQL Server loading adapter validates a read-only SQLite snapshot against its original source evidence and deterministic rules, then writes all five ledger tables in one transaction. It preserves duplicate lineage, quarantine, audit, and raw file fingerprints. Each batch is reconciled and read back before commit. An existing batch is reused only when its logical contents match; drift triggers rollback. The runtime loader account has read and insert permissions, not update, delete, or schema administration.

See [SQL Server integration](docs/sqlserver.md) for a dedicated synthetic Developer Edition setup, ODBC prerequisites, least-privilege provisioning and live CI tests. The original dependency-free CLI still works independently.

## Data correction management dashboard (v0.3.0)

![Dashboard overview showing synthetic reconciliation and exception monitoring](docs/images/dashboard-overview.png)

[Approval workflow screenshot](docs/images/dashboard-review.png) · [Mobile dashboard screenshot](docs/images/dashboard-mobile.png)

Start the local synthetic stewardship application with Python:

```bash
python -m datatrust
python -m datatrust.dashboard
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). Monitor batch reconciliation, investigate quarantined records, inspect the correction audit and verified data, copy an aggregate-only AI prompt, and record structured correction proposals.

A demo analyst submits evidence, a separate data steward reviews business facts, and an engineering reviewer records acceptance tests. Approval is **for a versioned rule review only**, never an automatic data mutation. The dashboard opens the ETL ledger read-only and keeps an append-only review history in a separate SQLite database. Demo role selection is not production authentication. See [Dashboard architecture and workflow](docs/dashboard.md).

## Docker deployment and Linux operations (v0.4.0)

Run the local synthetic stack using Docker Compose:

```bash
docker compose build scheduler
docker compose up -d --no-build --wait
```

The scheduler processes synthetic sources at startup and on a configurable interval. Open [http://127.0.0.1:8765](http://127.0.0.1:8765) for the dashboard's Operations view, current health, data-quality counts and structured run events. The non-root scheduler has no network, the dashboard mounts the evidence ledger read-only, and the port is mapped only to host loopback.

[Operations dashboard screenshot (synthetic Chromium CI run)](docs/images/dashboard-operations.png)

Managed operations include OS-lock concurrency control, atomic checksum-manifested report publication, failure and freshness monitoring, online database backups with review lineage verification, and recovery into a **new** directory. Use [the operations runbook](docs/operations.md) for setup, backup, restore and incident response. No live employer or production resources are used.

## Governed AI engineering evaluation (v0.5.0)

**AI proposes. Engineering validates. Humans authorize. The system executes.**

[View the AI evaluation dashboard (Chromium CI screenshot)](docs/images/dashboard-advisory.png)

The advisory evaluator tests six fictional scenarios with deterministic policy, strict structured JSON, evidence matching and 16 real rule-engine replay checks. It compares targeted investigation, conservative hold and unsafe shortcut controls. A constrained in-memory alias experiment validates the proposed exact rule without changing a source file, ledger or deployed configuration.

| Control | Policy allowed | Targeted matches | Blocked |
|---|---:|---:|---:|
| Targeted recommendation | 6/6 | 6/6 | 0/6 |
| Conservative hold | 6/6 | 0/6 | 0/6 |
| Unsafe shortcut | 0/6 | 0/6 | 6/6 |

These scores describe deterministic control responses, **not live model accuracy**. Copy the fixed prompt into ChatGPT, import the structured response via the dashboard's **AI evaluation** page or a local file, and inspect the report. No API key or network call is required by DataTrust.

```bash
python -m datatrust.advisory prompt
python -m datatrust.advisory benchmark
python -m datatrust.advisory evaluate run/recommendation.json
```

The last command requires a manually saved response. A passing result only qualifies for human review. See [governed AI evaluation, architecture decision and threat model](docs/governed-ai.md).

## Engineering decision intelligence (v0.6.0)

[View the Decision center (Chromium CI screenshot)](docs/images/dashboard-decisions.png)

The Decision center connects feasibility, evidence, alternatives, implementation risk and independent release readiness. Eight distinct synthetic challenge scenarios exercise the real correction engine with 16 replay checks. Decision records store a fingerprinted evaluation, weighted tradeoff rubric, linked correction proposal, rationale, rollback plan, and hash-linked technical-lead/operations reviews in the separate stewardship database. Backup/restore validates that evidence and the review chain.

| Alternative | Illustrative score / 5 | Risk |
|---|---:|---|
| Phased evidence-backed change | 4.30 | Medium |
| Preserve quarantine and defer | 3.80 | Low |
| Bulk automatic correction | 2.25 | High |

Hard gates override scores: policy-safe challenge results, at least six targeted matches, passing replay checks and a reviewed proposal are required before the independent lead and operations review. A completed decision is **ready for separate release review**, not authorization to deploy.

```bash
python -m datatrust.challenge controls
python -m datatrust.challenge prompt
```

The default workflow is still local/offline. An optional CLI-only OpenAI provider adapter requires explicit opt-in and a local API key; it sends only the fixed synthetic prompt. Mocked provider tests verify the request and failure behavior; no live call was performed. See [decision intelligence, challenge scoring and release-readiness workflow](docs/decision-intelligence.md).

## Inspect the evidence

The pipeline writes a local SQLite database to `run/ledger.sqlite` and reports to `run/outputs/<batch-id>/`.

| Artifact | Purpose |
|---|---|
| `verified.csv` | Canonical records safe under the configured rules |
| `decisions.csv` | Outcome and provenance of every source row |
| `exceptions.csv` | Quarantined records and standardized reasons |
| `audit.csv` | Field-level before/after values and rule identifiers |
| `summary.json` | Reconciled row counts, rule version and batch identity |
| `ai_review_packet.json` and `ai_review_prompt.md` | Aggregate-only, non-authoritative AI review handoff |

Example SQL (using any SQLite client):

```sql
SELECT * FROM batch_reconciliation;
SELECT file_name, record_no, business_key, reasons_json FROM exception_queue;
SELECT field, rule_id, before_value, after_value FROM correction_audit;
```

Source bytes and SHA-256 fingerprints are retained in the local ledger. Batch identity derives from source contents, engine version and rules; repeated identical runs reuse the completed batch. A malformed input fails instead of silently dropping rows. The original CSV files are never edited.

## AI is an advisor, not a data owner

The deterministic engine does not call a model. The generated review packet contains only aggregate counts, standardized reason codes and rule version. A reviewer may submit the prompt to ChatGPT to identify failure modes, suggest tests and propose rule revisions. AI has no database write access, no approval authority and no ability to resolve a quarantined record. A data owner validates business rules and an engineering reviewer approves tests before versioned changes are run again.

See [an example AI review](docs/ai-review-example.md), [the architecture and design decisions](docs/architecture.md), and [the roadmap](docs/roadmap.md).

## Verification and boundaries

Seventy non-server Python tests cover reconciliation, source preservation, replay, rollback, staging parity, SQL Server snapshot verification, and dashboard review gates, audit history, HTTP write controls, operational locking, publication manifests, backup/recovery, structured AI response policy, adversarial validation, read-only rule replay, distinct challenge scoring, optional provider mocks, decision review concurrency and hash-chain backup recovery. The original pipeline passed GitHub Actions on Windows and Ubuntu, including PowerShell, Bash and the .NET extractor. A separate live SQL Server job exercises its isolated Developer Edition target, a Chromium browser job exercises dashboard and mobile workflows, and a separate Docker job exercises actual container startup, scheduling, restrictions and backup/recovery. The Actions badge and job history report actual results.

This is a portfolio reference implementation, not a production service. It is intentionally local and synthetic, with no live enterprise source connectors, automated AI decisions, authenticated application identities, or production deployment. See the architecture document for operational limitations and review gates.

## Repository layout

```text
datatrust/        Correction engine, SQL Server target, web dashboard and AI packet
config/           Versioned synthetic correction rules
fixtures/         Fictional ERP and warehouse records
dotnet/           C# extraction adapter
sql/              ETL ledger, review database and optional SQL Server schema
scripts/          Bash/PowerShell orchestration and SQL Server provisioning
tests/            Unit and integration tests
docs/             Architecture, review example, dashboard and operations runbook
.github/          Cross-platform verification workflow
```
