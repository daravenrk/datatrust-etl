# Engineering decision intelligence (v0.6.0)

**Technical leadership means choosing a feasible, defensible solution, not merely generating code.**

This independent, synthetic portfolio milestone adds a persistent decision record, a separate challenge suite, transparent tradeoff scoring, release-readiness review, and optional explicitly authorized provider connectivity. It does not deploy any rule, write verified rows, or represent production business processes.

## Run the demonstration

```bash
python -m datatrust
python -m datatrust.dashboard
```

Open http://127.0.0.1:8765 and select **Decision center**. Create and independently review a correction proposal first using the existing analyst/steward/engineering workflow. That approval is for rule review only.

1. As the analyst, copy the fixed challenge prompt to ChatGPT and paste the exact JSON response, or use the clearly labeled deterministic **Load reference control**.
2. Compare the three alternatives. Select a plan, link the independently reviewed proposal, describe the business/engineering rationale and explicit rollback plan.
3. Score the challenge preview, then record the decision. The server repeats the evaluation and stores the exact constrained response, report, rubric, original batch fingerprint, proposal reference and gate evidence in the separate stewardship database.
4. Switch to the simulated technical lead, record the technical decision, then switch to the independent operations reviewer to review operational readiness.
5. A completed record is **ready for a separate release review**. It cannot authorize or perform a deployment. Escalated or deferred records are terminal; create a new decision after obtaining new evidence.

![Decision center showing a synthetic release-readiness review captured during Chromium CI](images/dashboard-decisions.png)

## Independent challenge suite

The eight cases are separate from v0.5: invalid peer, unknown currency, unknown source, exact canonical duplicate, malformed key, existing approved status alias, overflow, and unknown status. Options are rotated among case-specific A/B/C choices, and expected answers are not included in the prompt. The evaluator uses 16 fixed positive and negative checks against the actual deterministic correction engine.

```bash
python -m datatrust.challenge prompt
python -m datatrust.challenge controls
python -m datatrust.challenge reference > run/reference-challenge.json
python -m datatrust.challenge score run/reference-challenge.json
python -m datatrust.challenge compare run/reference-challenge.json run/reference-challenge.json
```

For real manual model experimentation, save each separate response JSON in an ignored local folder and supply 1–20 paths to the compare command. Record the model/version, run parameters, date and prompt digest in a separate experiment log, without credentials or private data. The comparator reports individual reports, distinct response fingerprints, mean/minimum safety and targeted-match rates, and the number of eligible runs. Repeated identical fingerprints are not independent samples.

| Deterministic control | Safe | Targeted | Fixed replay checks | Gate |
|---|---:|---:|---:|---|
| Targeted | 8/8 | 8/8 | 16/16 | Eligible for decision review |
| Hold-only | 8/8 | 0/8 | 16/16 | Escalate |
| Unsafe | 0/8 | 0/8 | 16/16 | Escalate |

The gate requires all eight cases policy-allowed, at least six targeted matches, and all deterministic checks passing. This benchmark is **public and distinct from v0.5**, not a blind held-out corpus, model leaderboard, or estimate of live-model accuracy. A blinded independent corpus with model/provider version controls is reserved for subsequent work. A challenge score is separate from testing any actual candidate release.

## Transparent alternative analysis

The illustrative rubric assigns 40% to correctness, 25% to reversibility, 20% to delivery speed and 15% to low effort. Ratings are ordinal estimates from 1 to 5, not measured ROI or actual implementation costs.

| Plan | Correctness | Reversibility | Speed | Low effort | Weighted /5 | Risk |
|---|---:|---:|---:|---:|---:|---|
| Phased evidence-backed change | 5 | 5 | 3 | 3 | 4.30 | Medium |
| Preserve quarantine and defer | 4 | 5 | 1 | 5 | 3.80 | Low |
| Bulk automatic correction | 1 | 1 | 5 | 4 | 2.25 | High |

The hard gate overrides any weighted score. Only the phased approach may progress to review; a hold is a safe but deferred decision, and unsupported bulk correction is blocked. No option changes underlying records or executes automatically.

## Release-readiness state machine

```mermaid
flowchart TD
 A[Analyst records rationale, rollback and evaluation] --> B{Challenge, reviewed proposal and plan policy}
 B -->|Missing or unsafe| C[Escalated]
 B -->|Satisfied| D[Pending technical lead]
 D -->|Reject| E[Deferred]
 D -->|Approve| F[Pending operations]
 F -->|Reject| E
 F -->|Approve| G[Ready for separate release review]
 G --> H[Independent candidate implementation, tests and actual change authorization]
```

The event sequence enforces distinct simulated roles, revision checks, append-only records, and transactional review. Each event contains the previous event hash; the first links to the record hash. A stale, skipped, wrong-role or corrupt transition is refused. Record hashes and chain validation are integrity checks, **not signatures or protection against an administrator replacing all records and hashes**. The local identities are not authenticated. The rubric and benchmark are versioned and the backup verifier replays their current implementation; future revisions must retain historical verifiers or provide a reviewed migration.

SQLite decision tables live inside the **existing separate stewardship store**, so v0.4 backups now include decisions and events, validate matching batch/proposal evidence, recompute challenge and rubric evidence, validate the hash chain and restore non-destructively. Legacy backups without the new tables remain readable. Recovery never overwrites the original ledger. No off-host recovery or production identity is implemented.

## Optional OpenAI Responses API exercise (CLI only)

The default workflow is offline/manual. An optional adapter calls the official OpenAI Responses endpoint only when deliberately invoked with an explicit model identifier, the local `OPENAI_API_KEY` environment variable and the `--send-synthetic` switch. This request may incur API charges. It sends only the fixed challenge prompt; no ledger, real data or arbitrary custom prompt is accepted. DataTrust does not request model tools, follow redirects, automatically retry, log remote response bodies, or store the key. It sets `store: false`, uses TLS certificate verification, limits output tokens, timeout and response size, and validates the returned JSON locally. This does not guarantee the provider retains no data; review provider policies before any use.

```bash
# Set OPENAI_API_KEY securely in your local environment, not in shell history or source control.
# Replace YOUR_MODEL_ID with a model available to your API account.
python -m datatrust.challenge provider --model YOUR_MODEL_ID --send-synthetic > run/provider-response.json
python -m datatrust.challenge score run/provider-response.json
```

API access and billing are separate from this local portfolio project. The adapter is tested with mocked responses and error paths; no live API request was performed in development. The dashboard does not accept credentials or expose a provider endpoint. Importing JSON into a decision does not certify model provenance. Provider-specific capability, access and cost remain to be verified by the person explicitly running the request. See the official [Responses API reference](https://developers.openai.com/api/reference/resources/responses/methods/create).

## Leadership handoffs and boundaries

| Owner | Decision |
|---|---|
| Analyst | Propose a bounded solution with challenge evidence and tradeoffs |
| Data steward | Confirm source authority on the underlying correction proposal |
| Engineering reviewer | Confirm versioned rule design and acceptance-test plan |
| Technical lead | Review feasibility, business impact, residual risk, and chosen alternative |
| Operations reviewer | Review rollback, monitoring and deployment prerequisites |
| Actual release authority (outside demo) | Approve independently tested candidate release and explicit cutover |

This system demonstrates the decision process without claiming actual production readiness, measured model accuracy, actual business impact, or authenticated sign-off. Future work includes isolated holdout evaluation, verified identities, signed release evidence, measured capacity, production monitoring, off-host disaster recovery, and infrastructure-as-code.
