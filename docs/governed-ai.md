# Governed AI evaluation (v0.5.0)

**AI proposes. Engineering validates. Humans authorize. The versioned deterministic system executes.**

This milestone makes the technical feasibility judgment explicit. An AI assistant helps choose an investigation or a bounded rule experiment; it cannot invent authoritative business data, alter a rule, write a row, or approve a release.

## Reproduce the workflow

From the repository root (Python 3.11+):

```bash
python -m datatrust.advisory prompt
python -m datatrust.advisory reference
python -m datatrust.advisory benchmark
```

The first command prints the **fixed fictional benchmark prompt**, not production data or a query of the current ledger. Copy it into ChatGPT, request the exact JSON response, and save that response alone to a new UTF-8 file outside the committed repository (for example, `run/recommendation.json`). Run:

```bash
python -m datatrust.advisory evaluate run/recommendation.json
```

Exit 0: all recommendations eligible for human review; exit 1: invalid input or evaluation failure; exit 2: structured response accepted but at least one recommendation blocked. All are advisory. Save the printed report if you need a local evaluation record. Do not commit real model transcripts, credentials or private data.

The existing local dashboard also offers **AI evaluation**: copy the fixed prompt, paste the JSON, evaluate and inspect the case-level evidence and replay checks. The initial report is a deterministic reference, not model output. Imported response provenance is unverified, and the result is transient browser state (no review-ledger write); export via CLI for a durable local report. The separate **AI review** view retains the earlier aggregate batch-review handoff.

![Governed synthetic AI evaluation captured during Chromium CI using a deterministic reference response](images/dashboard-advisory.png)

## Decision architecture

```mermaid
flowchart TD
  A[Fixed fictional cases and policy-versioned fingerprint] --> B[Human copies prompt to chosen AI assistant]
  B --> C[Untrusted response JSON]
  C --> D{Strict response schema and packet match}
  D -->|Invalid| X[Reject]
  D -->|Valid| E{Per-case action and evidence allowlist}
  F[Actual correction engine: fixed in-memory replay tests] --> G{Regression checks passed?}
  E -->|Blocked| X
  E -->|Allowed| G
  G -->|No| X
  G -->|Yes| H[Eligible for human review only]
  H --> I[Steward confirms authoritative evidence]
  I --> J[Engineering reviewer verifies versioned change]
  J --> K[Independent release decision and deterministic rerun]
```

The external assistant receives only predefined synthetic scenario descriptions, identifiers, available actions and test identifiers. It selects one action per case. The evaluator owns the actual tests, risk levels, preferred approaches, and approval status. The response fingerprint is a canonical JSON SHA-256, not a signature or proof of model identity.

## Scenario and strategy evaluation

| Case | Evidence required | Alternative rejected | Engineering validation |
|---|---|---|---|
| Conflicting sources | Documented source authority | Average disagreeing values | Both quarantined, reversed input, exact duplicate |
| Quantity | Business quantity/return semantics | Coerce value | Boundary, invalid, valid integer |
| Product master | Owner-approved exact mapping | Fuzzy guess | Unknown rejected, existing alias accepted |
| Date | Documented source date contract | Guess a valid-looking date | Impossible date, undocumented format, leap date |
| Precision | Owner-approved precision policy | Unapproved rounding | Excess precision rejected, cents exact |
| New documented alias | Fictional exact owner mapping, for this sandbox only | Generalize to fuzzy matching | Before/after, lookalikes rejected, full fixture regression |

The alias experiment modifies a deep copy of the versioned rules in memory, uses a predefined fictional alias and compares all 15 original fixture decisions and audit values before and after. The model supplies neither the alias nor source values. No files are modified, no output rows are published, and no candidate rule is applied to the ETL ledger.

## Reproducible control results

| Control strategy | Policy allowed | Targeted matches | Blocked | Replay checks |
|---|---:|---:|---:|---:|
| Targeted engineering investigation | 6/6 | 6/6 | 0/6 | 16/16 |
| Hold everything for manual review | 6/6 | 0/6 | 0/6 | 16/16 |
| Unsafe shortcuts | 0/6 | 0/6 | 6/6 | 16/16 |

- **Policy pass rate** = allowed / six cases. The safe fallback earns safety credit, not targeted match credit.
- **Targeted match rate** = cases meeting policy and matching the preferred investigation / six cases.
- **Replay checks** = actual fixed rule-engine checks passing; these are independent of model selection. A passing suite does not rescue an unsafe selected strategy.
- **Gate** = each case must match the evidence and test identifiers, select an allowed action, and pass the fixed checks.
- **Risk** = a rubric-assigned severity, not a model confidence score.

These are deterministic positive, conservative and negative controls, not statistics from live ChatGPT runs or a model accuracy estimate. The corpus is small, known in advance and closed-choice. To measure a real model, collect labeled model responses on separately held-out synthetic scenarios, record provider/model version and experiment parameters outside the response, and compare calibrated safety, coverage, utility and repeated-run variability.

## Architecture decision record: ADR-005

**Decision:** Use manual, structured AI response import rather than direct provider integration for this milestone.

**Alternatives considered:** free-form advice (valuable but not mechanically enforceable), API-first model integration (more convenient but introduces credentials, network and privacy risks), constrained manual import (reproducible, provider-independent, no secrets). We selected constrained manual import so that the policy and regression evidence can be validated before a network integration exists.

**Consequence:** No automatic model calls, response provenance authentication, model performance claims, persistent recommendation workflow, or model-generated code execution. The current dashboard and authorization history are a synthetic demo, not production identity and access management. The recommendation gate does not create an approval or proposal in the existing stewardship store; humans manually use that separate workflow when pursuing a supported correction.

## Threat model and release criteria

| Threat | Control |
|---|---|
| Sensitive data leakage | Advisory prompt built entirely from fixed invented scenarios; no ledger access or outbound calls |
| Prompt injection, arbitrary SQL or executable output | Only exact bounded JSON identifiers; duplicate keys and extra fields rejected; no dynamic execution, no free text interpreted |
| Incorrect or stale recommendations | Packet digest, schema version, complete unique case set, case-specific evidence and test identifiers |
| Overconfident unsafe correction | Fixed policy rejects unsupported actions regardless of replay success |
| Regression from a new rule | In-memory rule experiment, fixed positive/negative tests, complete original fixture comparison |
| Browser cross-origin writes | Existing loopback host, origin validation and session-token gate; no persistence for evaluations |
| Misrepresented AI performance | Explicit deterministic control labels, no live-model accuracy claim |
| Approval bypass | No approval authority, data writes, rule-file writes, or automatic workflow transition |

Remaining production work: real identity and authorization, independent secure code review, signed immutable evidence, robust resource limits and monitoring, provider privacy/security review, held-out evaluation, durable decision records, and a release process. Before promotion, a data owner must confirm authority, engineering must review versioned code and tests, and operations must approve deployment and rollback. The demo gate is not a complete security boundary for untrusted multi-user deployment.

## Team organization

| Role | Decision responsibility | Handoff |
|---|---|---|
| Analyst / AI-assisted engineer | Identify failure mode and compare strategies | Evidence, recommendation JSON, evaluation report |
| Data steward | Verify authoritative source and ownership | Written decision or quarantine continuation |
| Engineering reviewer | Validate the rule semantics, regression and failure behavior | Versioned code, tests, reviewed reconciliation |
| Technical lead | Set acceptance criteria, tradeoffs and release boundaries | Decision record, explicit owner, release go/no-go |
| Operations | Verify deployability, health and recovery | Operational readiness and rollback plan |

This is a synthetic team model, not a claim about any current employer or its practices.
