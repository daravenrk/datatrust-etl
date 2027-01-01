# Data Correction Management Dashboard — v0.3.0

The stewardship dashboard connects engineering execution to the human decision process. It is a working local web application for the synthetic DataTrust ETL pipeline, not a production approval or access-control system.

## Run the dashboard

From the repository root, on Windows, Linux or macOS with Python 3.11+:

```bash
python -m datatrust
python -m datatrust.dashboard
```

On systems where the Python 3 executable is named `python3`, use that instead. Open [http://127.0.0.1:8765](http://127.0.0.1:8765) in a browser. The app uses Python's standard library, SQLite, HTML, CSS and JavaScript; no Node build, cloud account, AI key or SQL Server is necessary. The optional SQL Server target remains independently runnable.

Use `python -m datatrust.dashboard --port 8766` if the default port is busy, or `--db path/to/ledger.sqlite --reviews path/to/separate/review.sqlite` to select explicit local files.

## Example review workflow

1. Open **Overview** to inspect batch reconciliation, source file fingerprints and exception counts.
2. Open **Exception queue** and explore an ambiguous quantity conflict. Each exception displays the original record, candidate values and standardized reasons.
3. Select the simulated **Alex · Analyst** identity. Choose a field and enter the proposed value, rationale and hypothetical synthetic evidence. Indicate whether the proposal has human or AI-advisory origin.
4. Submit for review. Select **Jordan · Data steward** and inspect the evidence; approve or reject the proposal with a decision note.
5. If approved, select **Morgan · Engineering reviewer** and record an acceptance/regression test plan or reject the proposal.
6. An approved proposal becomes **Approved for rule review**. Only a separately versioned and tested change to the correction engine or rules can modify a later batch. Existing verified records and source files are not changed.
7. Review **Audit trail**, **Verified records**, and **AI review**. The AI review prompt is aggregate-only and can be copied to an approved assistant; suggestions are advisory.

```mermaid
stateDiagram-v2
    [*] --> PendingSteward: Analyst submits
    PendingSteward --> PendingEngineering: Steward approves
    PendingSteward --> Rejected: Steward rejects
    PendingEngineering --> ApprovedForRuleReview: Engineer approves
    PendingEngineering --> Rejected: Engineer rejects
    Rejected --> [*]
    ApprovedForRuleReview --> [*]
```

A rejected proposal can be resubmitted as a new proposal preserving its earlier history. The review store prevents multiple active proposals for the same source field. Review transactions serialize simultaneous approval attempts, and expected revisions reject stale submissions.

## Architecture and ownership

| Component | Responsibility |
|---|---|
| Read-only SQLite ETL ledger | Source evidence, verified records, decisions and correction audit |
| Python HTTP service | Batch and exception API, input validation, demo role guards and revision checks |
| Separate SQLite review database | Append-only proposals and review events |
| HTML / CSS / JavaScript | Responsive, accessible local dashboard |
| Data steward (demo identity) | Review source ownership and business evidence |
| Engineering reviewer (demo identity) | Review technical feasibility and acceptance tests |
| ChatGPT or approved assistant | Propose ideas with no decision or write authority |

The dashboard deliberately separates the review data store from the ETL ledger. SQLite read-only mode and query-only protection prevent the dashboard from writing pipeline evidence. Append-only triggers protect review history from accidental update or deletion through the normal schema; they are not a cryptographic or administrative protection mechanism. The loader remains the only optional SQL Server writer and is separate from the dashboard.

## Security and limits

- Binds only to `127.0.0.1`, with loopback Host validation; rejects writes without the matching HTTP Origin and random in-process session token.
- Serves only a fixed allowlist of static assets and JSON endpoints; no arbitrary filesystem route, external scripts or cross-origin access.
- Renders values as text, not interpreted HTML; checks field values, body sizes, proposal identities and workflow revisions on the server.
- Demo identities can be switched by anyone with access to the local dashboard. **They are not authenticated real users.** The role checks demonstrate separation of responsibilities; they are not security guarantees for shared environments.
- The dashboard has no remote user authentication, TLS, production authorization, durable signed audit or production deployment. Its HTTP service exposes synthetic source values locally. Never use it with real enterprise data.
- Human-entered evidence inside the review store is not sent to any external AI. The generated prompt uses only aggregate counts and standardized reason codes.
- No operation approves a correction for direct application. Review decisions support a separate engineering change-control process.

## Verification

The Python test suite verifies immutable ledger evidence, distinct review steps, denial of unauthorized and stale decisions, idempotent approval concurrency, append-only events, invalid proposal rejection, HTTP write guards and UI asset routing. The existing Windows/Linux workflow runs the dependency-free tests; a dedicated Chromium job exercises the full synthetic review flow, desktop screenshot generation, mobile viewport overflow and absence of browser JavaScript errors. Actual CI results are reported on the repository's Actions page. The live SQL Server job continues to test its isolated database independently.
