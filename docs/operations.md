# Containerized deployment and Linux operations — v0.4.0

This milestone adds a reproducible, **local synthetic** deployment around the existing cross-platform ETL engine and stewardship dashboard. The optional C# extractor and SQL Server target remain independently tested paths; the default containers run the dependency-free Python/SQLite pipeline. No live enterprise source, model integration, remote deployment, or production credentials are required.

## Architecture

```mermaid
flowchart LR
    F[Synthetic CSV + rules] --> S[Non-root scheduler]
    S --> L[(Evidence volume)]
    S --> P[Checksummed batch publication]
    S --> O[JSON run status + rotating logs]
    L -->|Read only| D[Stewardship dashboard]
    O -->|Read only| D
    D --> R[(Review volume)]
    H[Local browser] -->|127.0.0.1:8765| D
    L --> M[On-demand maintenance]
    R -->|Read only| M
    M --> B[(Separate backup volume)]
    B --> V[Verify and restore to new directory]
```

| Service | Responsibility | Permissions / network |
|---|---|---|
| scheduler | Periodic ETL, source replay, reconciliation, publication, run events | Evidence volume read/write; no container network |
| dashboard | Exception review, workflow history, operations and health view | Evidence volume read-only, review volume read/write; dedicated bridge network, host loopback port only |
| maintenance | On-demand backup, verification and isolated restore | Evidence lock and database access, review volume read-only, backups read/write; no container network |

All three use the same minimal Python image, a non-root UID/GID (10001),
read-only container root filesystem, dropped Linux capabilities, no-new-privileges
and a small temporary filesystem. Docker logs are rotated; the operational JSONL
log maintains one approximately 1 MiB active segment and one previous segment.
ETL evidence and review events are **not** automatically deleted. The named
backup volume is separate from the live volumes but on the same Docker host;
copy backups to an approved off-host location for meaningful disaster recovery.

## Start the local demonstration

Use Docker Engine with Compose v2 (or Docker Desktop using Linux containers).
From the repository root:

```bash
docker compose build scheduler
docker compose up -d --no-build --wait
docker compose ps
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) and select **Operations**.
The synthetic ETL runs immediately, then repeats every 300 seconds by default.
Set the `DATATRUST_INTERVAL_SECONDS` environment variable (5–86400 seconds)
before starting Compose to change the interval. Stop and recreate services
after changing environment configuration. The dashboard reports the last
completed run, freshness, verified/quarantined records and recent run events.

Do not publish the dashboard beyond 127.0.0.1 or use real data. Its selectable
reviewer roles remain simulated, not authenticated identities. Container mode
listens on the container interface to support the loopback-only host
mapping. The dashboard bridge permits standard Docker outbound connectivity,
though the application does not call any external services. Never rely on the
container mode option alone as an authentication boundary. A local
operator with Docker access has control of the containers and volumes.

### Standard operations

```bash
docker compose logs --tail 100 scheduler
docker compose exec scheduler python -m datatrust.ops health --state /state
docker compose stop
docker compose start
```

`stop` preserves the three volumes. Do not remove volumes to restart or update
the app. The CI workflow uses `docker compose down --volumes` only on its
disposable test runner after capturing operational evidence.

For users without Docker, the dependency-free CLI works on Windows/macOS/Linux:

```bash
python -m datatrust.ops run
python -m datatrust.ops health
python -m datatrust.dashboard
```

Run `python -m datatrust.ops schedule --interval 300` for a foreground managed
scheduler. Ctrl+C stops it; the scheduler also handles SIGTERM before a new
cycle starts. Start the dashboard separately. The default state is `run/` and
the local review database is `run/stewardship.sqlite`.

## Serialized runs and publication contract

Managed runs and backups take a non-blocking OS file lock. A conflicting manual
operation returns exit 3; the scheduler waits for its next interval. A process
exit releases the lock. This is cooperative local scheduling, not a distributed
lock: the original CLI, other programs or administrators can bypass it. Do not
operate the original write CLI against the same state concurrently.

The supervisor writes atomic status JSON and JSON Lines events for
`run.started`, `run.succeeded`, `run.failed` and scheduler retries. Logs contain
aggregate counts, batch IDs, timestamps and error types, not raw values or
review rationale. Exit 0 means a reconciled and published batch, including
batches with quarantined records. Health checks additionally verify the
publication manifest, source replay and freshness. Exit 1 means failure or
unhealthy status. Quarantine is a distinct data-quality signal, never treated
as successful correction of the ambiguous rows.

Each publication lives under `state/published/<batch-id>/`. The seven report
files are created in a temporary directory, hashed, and atomically renamed
with a `manifest.json` listing exact file names, byte lengths and SHA-256
fingerprints. Replay compares regenerated reports with an existing manifest;
missing, changed or unexpected members fail without overwrite. The ledger may
commit before publication: a rerun reconstructs the missing report directory
from the completed ledger. Atomic directory rename is a local-filesystem
visibility control, not a power-loss or distributed-filesystem durability
guarantee. Consumers must verify the manifest; never consume staging folders.

## Backup and recovery

Create a backup after both services are healthy:

```bash
docker compose --profile maintenance run --rm --no-deps maintenance \
  backup --state /state --review-db /reviews/stewardship.sqlite --backup-root /backups
```

The result prints a backup directory inside the backup volume, e.g.
`/backups/<timestamp>-<id>`. Substitute its actual path in the next commands.
The maintenance process locks managed ETL runs, takes SQLite online snapshots
of both databases, verifies each database's integrity and foreign keys, replays
every backed-up batch against the original source evidence and validates proposal
references and approval histories. The snapshots are consistent individually,
not a single distributed transaction; since managed ETL writes are excluded
during backup and proposals refer to existing completed batches, the validation
detects missing references. The backup manifest includes hashes, sizes and
reconciled counts. No external backup provider is assumed.

```bash
docker compose --profile maintenance run --rm --no-deps maintenance \
  verify-backup --backup /backups/<timestamp>-<id>
docker compose --profile maintenance run --rm --no-deps maintenance \
  restore --backup /backups/<timestamp>-<id> --destination /backups/recovery-test
```

Restore refuses an existing destination. The recovery tree contains
`state/ledger.sqlite`, `reviews/stewardship.sqlite` and
`restore-manifest.json`. The live volumes are unchanged. Verify the recovered
copy before switching any service; this demo intentionally has **no automatic
overwrite or live cutover**. Report publications, run status and logs are not
included in the database backup. They can be regenerated by a managed run using
the same synthetic fixtures and rule revision. Keep version-controlled rules
and fixtures with backup retention.

For a host-local test, open a new recovery directory and restore using the CLI:

```bash
python -m datatrust.ops backup --state run --review-db run/stewardship.sqlite --backup-root run/backups
python -m datatrust.ops verify-backup --backup run/backups/<timestamp>-<id>
python -m datatrust.ops restore --backup run/backups/<timestamp>-<id> --destination run/recovery-test
python -m datatrust.ops run --state run/recovery-test/state
python -m datatrust.dashboard --db run/recovery-test/state/ledger.sqlite --reviews run/recovery-test/reviews/stewardship.sqlite --port 8766
```

Example recovery targets: measure time since the last verified database backup
(RPO), record elapsed recovery exercise time and procedure (RTO). No production
SLA is promised. Backup and publication manifests are not signed, so a privileged
operator could change both data and its manifest. Do not treat these as
tamper-proof or as a substitute for encrypted, access-controlled off-host backup.

## Operations dashboard

![Operations dashboard captured by Chromium CI with synthetic data](images/dashboard-operations.png)

## Incident runbook

| Symptom | Next step |
|---|---|
| Healthy, quarantine present | Triage data-quality exceptions with the data steward; do not force records into verified output |
| Status failed or stale | Inspect recent structured events, source contract, disk and process status; fix cause then rerun |
| Operation busy | Wait for the active managed run or backup; do not remove the lock file while processes use it |
| Manifest mismatch | Hold report delivery, preserve evidence and regenerate into a separate recovery state; never overwrite the existing publication |
| Dashboard unavailable | Check scheduler health, container health, localhost port and database mount; inspect logs locally |
| Database damage | Stop writes, verify a selected backup, restore into a new directory, replay, review evidence and plan explicit cutover |
| Disk growth | Monitor evidence and backup volume usage; review retention policy before deleting any evidence. Rotate only operational logs automatically |

The container deployment is deliberately not a production service: no image
signature/pinned digest, distributed locking, authenticated users, TLS, secret
manager, external monitoring, off-host retention, performance or fault-tolerance
guarantees. These are planned follow-up engineering decisions.

## Verification

The dependency-free Windows/Linux unit suite covers parallel operation refusal,
idempotent and tamper-resistant publication, stale/failure health, log rotation,
verified backup, review lineage, restore refusal and recovery replay. The
separate **Docker deployment and recovery (Linux)** CI job builds the image,
starts the Compose services, exercises real scheduling and checks non-root
execution, read-only mounts, network isolation and loopback binding. It uses the
actual dashboard API to create a synthetic proposal and review history, backs up
both databases, checks fingerprints, restores in a new directory and verifies
the recovered history. Tests run only on disposable CI infrastructure. The
Actions page contains the authoritative result and captured operational evidence.

## Decision evidence recovery (v0.6.0)

Backups of the separate stewardship store additionally verify persisted engineering decision hashes, batch and reviewed-proposal linkage, challenge and rubric replay, and distinct review transitions. Legacy backups without decision tables retain their original manifest counts; new backups with decision records include engineering_decisions and decision_events. Restore into a separate destination and preserve the versioned verification implementation for future historical verification. No automatic candidate release or overwrite.
