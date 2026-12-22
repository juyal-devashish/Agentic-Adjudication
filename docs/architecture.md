# Architecture: the working model on AWS

**Status:** target architecture, agreed with the user on 2026-12-10. **Not built yet.** The code on `main` is still the file-based proof of concept (a React web app, an event log on disk, Teams, Docker Compose, no database and no cloud service), as [AGENTS.md](../AGENTS.md) describes. This document says where it is going. The build order lives in the 7-week delivery plan, not here.

**Basis, in order of precedence when sources disagree:**
1. Shakti Kant's AWS cost estimate (`Adjudication Workflow AWS Cost Estimate.xlsx`, 10 Dec 2026, priced in eu-central-1, about $197/month without AI).
2. The IT meeting of 9 Dec 2026 (Nirav Darji, Deepak Kumar, Shakti Kant, Devashish Juyal).
3. [IT Requirements (Working Model)](requirements/it-requirements-working-model.md).

Where this design departs from the IT requirements, an ADR says so and why (§16).

**Not yet confirmed by others:** the region (§12) and the open questions in §15. Shakti has not yet seen the region, the runner sidecar (§4), OIDC for image pushes (§11) or the autoscaling limits (§13).

**Scope:** synthetic and UAT data only. Nothing here makes the system ready for real patient data; §14 lists what has to change first.

## 1. Context

**People:** site staff, Safety Specialists, the CEC Coordinator, adjudicators, committee members, admins, and the pharmacovigilance mailbox (e-mail only). In the working model all of them are Tech-Observer staff with company accounts.

**Systems:**

| System | Used for |
|---|---|
| Microsoft Entra ID | Sign-in (with MFA) and group membership |
| Microsoft Teams | Notices, tasks and the assistant, through a Teams bot |
| Microsoft Graph | E-mail from a shared mailbox |
| Anthropic API | Claude, only through `adjud/ai/gateway.py` |
| AWS | Everything else, in one dedicated account |

EDC integrations and SharePoint uploads are future work. Every EDC input has a file-upload route instead.

## 2. Targets

| Target | Value | Note |
|---|---|---|
| Users | About 10, rarely 50 | From the IT requirements |
| Screen actions | Under 2 s at p95 | |
| 300-page case ready for the Quality Check | Under 30 min | |
| Recovery point (RPO) | 5 min | RDS point-in-time restore |
| Recovery time (RTO) | 8 h | Rehearsed once before go-live (§10) |
| Availability | Best effort in business hours | Single-AZ RDS can't promise 99.5%; see §17 |

None of the processing times have been measured yet (§15).

## 3. Design principles

- **Modular monolith.** One Python codebase (`adjud/` plus the API), with clear internal modules, run as different processes from the same image. With one developer and about 50 users, separate services would add network calls, version drift and separate databases with nothing gained.
- **Event sourcing.** The `events` table is the only source of truth for a case. `case_state` is a read model that can be rebuilt from events at any time. Each case has its own hash chain: `prev_hash` and `hash` on every event, computed over canonical JSON exactly as today.
- **Transactional outbox.** A notification is written as an `outbox` row in the same transaction as the event that causes it. The runner delivers it later and retries until it succeeds. An event and its side effect therefore commit together or not at all.
- **Jobs in Postgres.** Background work is a `jobs` row claimed with `SELECT … FOR UPDATE SKIP LOCKED`. Each job has a lease (`locked_until`, about 15 min) and at most 3 attempts; after that it is marked `failed` and the case is flagged for a person. Delivery is at least once, so every handler must be safe to run twice. See [ADR 0006](adr/0006-postgres-jobs-table-instead-of-sqs.md).
- **Content-addressed files.** Every stored file is keyed by its SHA-256 and never overwritten. Events reference `{path, sha256}`, so the hash chain covers the files too.
- **Agents act, code gates check, people decide.** The rules in [AGENTS.md](../AGENTS.md) and [ADR 0001](adr/0001-ai-is-decision-support-at-quality-check.md) don't change with the hosting.

## 4. Runtime

```
             HTTPS (ACM certificate)
Browser ─────────────────────────► ALB ── Entra sign-in (authenticate-oidc)
Teams ── Bot Framework ──────────►  │      skipped only for /api/messages
                                    ├─ /         ─► frontend task: nginx + React build
                                    └─ /api/*    ─► backend task: FastAPI (uvicorn)
                                                    + runner container (sidecar)
           de-id worker task ◄── jobs table ──┐
           (OCR, PHI detection, redaction,    │
            ClamAV)                           │
                 │                            ▼
                 └──────────► S3 ◄──────► RDS Postgres
```

| ECS service (Fargate) | Image | Size (cost sheet) | Copies | Does |
|---|---|---|---|---|
| `frontend` | frontend | 0.5 vCPU / 1 GB | 1–2 | Serves the React + TypeScript build from nginx |
| `backend` | backend | 0.5 vCPU / 1 GB, shared by both containers | 1–2 | **API container:** synchronous FastAPI handlers under uvicorn. **Runner container:** the same image started as `python -m adjud.runner`, polling every 10 s |
| `worker` | worker | 1 vCPU / 2 GB | 1–3 | De-identification: conversion, OCR (Tesseract), PHI detection (Presidio, spaCy), redaction, verification, malware scan (ClamAV) |

The cost sheet prices three Fargate services, so the runner runs as a second container in the backend task, not as its own service. A Postgres advisory lock keeps exactly one runner active; when the backend scales to two tasks, the second runner waits for the lock. The runner container is marked essential, so if it dies ECS replaces the whole task. See [ADR 0010](adr/0010-runner-runs-as-a-sidecar-in-the-backend-task.md).

**What runs in the request and what runs in the background:**
- **In the request:** reads, edits, signing, and uploads (which only record the file and queue a job).
- **In the background:** OCR and de-identification, the Quality Check run (document typing, AI Suggestion, narrative draft, dossier), AE file import, and all e-mail and Teams delivery.
- The *Remove identifiers now* button queues a high-priority job instead of running OCR in the request.
- Anything slower than about a second, or that calls an outside service, leaves the request path. That is what keeps screen actions under 2 s.

**Uploads** go straight from the browser to the quarantine bucket with a presigned S3 PUT URL from the API. The URL expires after 15 minutes and only allows writing. The API then records the upload and queues the de-identification job. Large files (50 MB per file, 300 MB per ZIP) never pass through the API or the ALB.

**AI-1** (AI finding PHI on page images) stays off in this deployment. The worker never calls an AI provider.

**Health checks:**
- `frontend` and `backend` each serve `/healthz`, which the ALB checks before routing traffic to a task.
- The runner and the worker have no load balancer; ECS container health checks cover them, and the runner's heartbeat alarm (§9) catches a runner that is up but stuck.

## 5. Data

**RDS for PostgreSQL:** db.t4g.small, single-AZ, 20 GB, encrypted. It holds:
- events and case state;
- the jobs and outbox tables;
- users, role membership and assignments;
- the signing PIN hashes.

Migrations use Alembic and run as a one-off ECS task before services are updated (§11).

**S3: two buckets, each with its own KMS key.**

| Bucket | Holds | Who can read it |
|---|---|---|
| `quarantine` | Originals as uploaded (PHI) | Only the worker's task role, which alone can use the quarantine key for decryption. The API can only write, through presigned URLs |
| `documents` | Redacted files, reports, dossiers, exports | The backend and the worker |

- Both buckets have versioning on, so a mistaken delete can be undone. Old versions expire after 30 days.
- Originals stay in quarantine until the study closes. The study-close purge is still to be built.
- Content addressing means nothing is ever overwritten. Versioning only matters for deletes.

## 6. Network

- **One VPC.** The ALB needs subnets in two Availability Zones (an AWS requirement). The tasks, the NAT gateway and RDS run in one AZ, matching single-AZ RDS.
- **Public subnets** hold only the ALB and the NAT gateway. No task has a public IP.
- **Private subnets** hold every task, all of them going out through **one NAT gateway**:
  - the backend reaches Graph and Bot Framework;
  - the runner reaches Anthropic, Graph and Teams;
  - the worker reaches ClamAV's definition updates.
- **S3 is reached through a gateway VPC endpoint,** which is free and keeps S3 traffic off the NAT gateway.
- **Security groups:**
  - The ALB accepts 443 from anywhere and only forwards to the frontend and backend.
  - RDS accepts 5432 only from the backend and worker security groups.
  - The worker accepts no inbound traffic. Its outbound traffic is limited to 443 and the database.

**The worker is not network-isolated in the working model.** The IT requirements (and NFR-09 in the production requirements) say the de-identification worker has no internet access. Here that rule is kept in code, not by the network: the worker has no outbound clients, AI-1 is off, and its security group allows only 443 out. Enforcing it in the network needs VPC interface endpoints, which the cost sheet does not include. That change is the first item of the gate before real data (§14). See [ADR 0009](adr/0009-worker-uses-nat-and-runs-clamav-until-real-data.md).

## 7. Identity and access

**Sign-in.** The ALB's `authenticate-oidc` action signs every user in with Entra ID before a request reaches a container.
- The Entra app registration uses the redirect URL `https://<host>/oauth2/idpresponse`.
- The ALB passes the user's identity to the backend in the `x-amzn-oidc-*` headers, and the backend verifies their signature.

**One exception: `/api/messages`.** It skips ALB sign-in, because Bot Framework sends its own token. The backend validates that JWT before doing anything else.

**Authorization lives in the app.** Entra provides only identity and group membership. The app maps groups to roles and keeps a membership table for per-case and per-study assignments.

**Signing.** Signing a step asks for the user's signing PIN, stored hashed with a pepper. A signing session lapses after 30 minutes idle.

**AWS permissions: one task role per ECS service.** IAM task roles attach to tasks, not containers, so the API and runner containers share the backend's role.

| Task role | Can |
|---|---|
| `frontend` | Nothing in AWS |
| `backend` (API and runner) | Create presigned PUT URLs for `quarantine`; read and write `documents` with its key; publish CloudWatch metrics |
| `worker` | Read `quarantine` and decrypt with its key; read and write `documents` with its key |

Each service also has its own **execution role**, used only to pull its image and inject its secrets at start-up.

## 8. Secrets and encryption

**AWS Secrets Manager holds three secrets.** ECS injects them as environment variables at start-up through the task definition's `secrets` block, and only into the containers that need them.

| Secret | Contents | Injected into |
|---|---|---|
| Database credential | Managed and rotated by RDS | API, runner, worker |
| App secret | PIN pepper, Bot Framework app secret, Graph client secret | API, runner |
| AI key | Anthropic API key | Runner only |

Nothing secret lives in an image, the repository or a `.env` file in AWS.

**Encryption in transit:**
- Browser to ALB: HTTPS only, with a free ACM certificate. Port 80 only redirects to 443, and the ALB uses AWS's TLS 1.2+ policy.
- ALB to containers: plain HTTP inside the private subnets.
- To RDS: TLS is forced (`rds.force_ssl=1`), and the app verifies the RDS certificate.
- Calls to S3, KMS, Graph, Bot Framework and Anthropic are HTTPS by default.

**Encryption at rest:**
- RDS storage is encrypted.
- Each S3 bucket uses its own KMS key (§5).

## 9. Observability

**Logs:**
- Every container writes JSON lines to CloudWatch Logs through the `awslogs` driver, kept for 90 days.
- No log line contains PHI, document text or secrets.
- The hash-chained event log is the audit record, not the logs.

**Correlation:**
- Every log line and job carries `case_id` and a `request_id`, named to match OpenTelemetry's conventions.
- One CloudWatch Logs Insights query reconstructs a case's path through the frontend, backend, runner and worker.
- See [ADR 0007](adr/0007-cloudwatch-instead-of-opentelemetry.md).

**Metrics:** the runner publishes queue depth, oldest pending job age and failed jobs, using the CloudWatch Embedded Metric Format.

**Alarms** go to SNS, which e-mails the developer:

| Alarm | Why |
|---|---|
| ALB 5xx responses | Requests are failing |
| Oldest pending job over 30 min | The "ready for QC in 30 min" target is at risk |
| Any job marked `failed` | A case needs a person |
| Runner heartbeat missing | Nothing in the background is moving |
| RDS free storage low | The database is filling up |
| RDS CPU high | The database is the bottleneck |

These custom metrics and alarms fall within CloudWatch's free tier.

**Cost:** an AWS Budgets alert at the cost-sheet total e-mails the developer and Shakti at 80% of actual spend and at 100% of forecast spend.

**AWS changes:** CloudTrail's free 90-day event history covers who changed what in the account. A permanent trail is part of §14.

## 10. Backups and recovery

**RDS:**
- Automated backups are kept for 7 days, as on the cost sheet.
- A daily snapshot plus transaction logs give point-in-time restore to within about 5 minutes. That is the RPO.
- Deletion protection is on, and a final snapshot is taken if the instance is ever deleted.

**S3:** versioning, as in §5.

**Restore drill:** run once before go-live.
1. Restore the database to a new instance at a chosen point in time.
2. Point a test service at it.
3. Run the hash-chain verification over every case.

A point-in-time restore is exactly when an event log could silently lose its tail. The drill is also what proves the 8-hour RTO.

## 11. Build and release

1. **Build.** GitHub Actions builds the three images (frontend, backend, worker), tags each with the git SHA and pushes them to ECR.
   - ECR tags are immutable, and every push is scanned.
   - GitHub authenticates to AWS through OIDC: a role only this repository's `main` branch can assume, allowed only to push to these three repositories. No long-lived AWS keys exist.
   - Until that role exists, images are pushed by hand with short-lived SSO credentials (`aws sso login`).
2. **Migrate.** Alembic migrations run as a one-off ECS task before any service changes. Migrations are expand-then-contract: a release only adds to the schema, so old and new tasks work side by side during a rolling deploy.
3. **Deploy.** CI does not deploy. Shakti or the developer updates each ECS service to the new SHA.
   - The rolling deploy uses ECS's deployment circuit breaker, so a release whose tasks fail their health checks rolls back on its own.
   - Rolling back by hand means pointing the service at the previous SHA.

Shakti writes the task definitions from the sizes, ports and health check paths in §4.

## 12. Environments and region

**Environments:**
- One AWS environment, UAT, in a new AWS account dedicated to this tool.
- Development runs locally with Docker Compose, which mirrors it: the same images plus Postgres.
- A second environment would double the bill and protect nothing while every record is synthetic.
- The risk accepted: there is no staging in front of UAT. The circuit breaker and SHA rollback limit it.

**Region:** us-east-1 (N. Virginia).
- The operation runs in the US.
- Data residency follows where the patients are, and no non-US site has been named.
- us-east-1 is the cheapest US region and gets new Claude models on Bedrock first.
- This replaces the EU default in the earlier documents. See [ADR 0008](adr/0008-host-in-us-east-1.md).

**Domain:** a subdomain of Tech-Observer's existing domain, for example `adjudication.<company domain>`.
- IT adds a CNAME to the ALB in its existing DNS, plus a second CNAME that validates the ACM certificate.
- No Route 53 hosted zone is needed.

## 13. Scaling

ECS Service Auto Scaling, with Shakti:

| Service | Min | Max | Scales on |
|---|---|---|---|
| `frontend` | 1 | 2 | CPU |
| `backend` | 1 | 2 | CPU. The second task's runner waits on the advisory lock |
| `worker` | 1 | 3 | Queue depth (the runner's metric). `SKIP LOCKED` makes extra workers safe |

Sizes start at the cost sheet's figures and change after the measurements in §15. Resizing on Fargate means editing the task definition; nothing needs migrating.

## 14. Gate before real patient data

None of this is needed for synthetic data. All of it is needed before the first real document.

1. **Network-enforced isolation for the worker:**
   - add VPC interface endpoints (ECR API and Docker, CloudWatch Logs, KMS, Secrets Manager);
   - move the worker to a subnet with no route to the internet.

   Without internet, ClamAV can't update its definitions. So this item also replaces ClamAV with GuardDuty Malware Protection for S3 on the quarantine bucket, or serves the definitions from a private mirror. The worker then processes only files tagged clean.
2. **A CloudTrail trail** stored in S3, kept as long as the records.
3. **AWS WAF on the ALB,** once users from outside the company can reach it.
4. **A separate AWS account for production data,** not just a separate VPC.
5. **AI through Claude on Amazon Bedrock in the same region,** switched in the AI gateway's config, so prompts don't leave AWS.
6. **External users** (sites, external adjudicators) **as Entra B2B guests,** with MFA. Their groups map to roles exactly as staff groups do, so the app's authorization doesn't change.

## 15. Open questions

| Question | Who answers | Blocks | Assumed until then |
|---|---|---|---|
| Do any studies have sites outside the US? | Nirav | The region (§12) | No. Stay in us-east-1 |
| OCR seconds per page; worker peak memory with Presidio, spaCy and ClamAV loaded | Measure before go-live | Worker size and the 30-minute target | 1 vCPU / 2 GB is enough. If not: a bigger worker, or ClamAV replaced by GuardDuty (both cost-sheet changes) |
| Can the runner share 0.5 vCPU / 1 GB with the API? | Measure before go-live | Screen p95 under 2 s | Yes. If not: the runner becomes its own service (§17, item 2) |
| The app's hostname | Shakti or Deepak | The Entra app registration, the ACM certificate | — |
| How originals are purged when a study closes | Nirav | The study-close step | Keep everything |

## 16. Where this departs from earlier documents

| Earlier document says | This design | Why |
|---|---|---|
| SQS queue (IT requirements, provisional) | Postgres `jobs` table | [ADR 0006](adr/0006-postgres-jobs-table-instead-of-sqs.md) |
| OpenTelemetry (IT requirements; NFR-19's tracing) | CloudWatch with correlation IDs | [ADR 0007](adr/0007-cloudwatch-instead-of-opentelemetry.md) |
| EU by default (production requirements CON-01, NFR-06; spec §8, D-04) | us-east-1 | [ADR 0008](adr/0008-host-in-us-east-1.md) |
| De-identification worker has no internet (IT requirements §4, NFR-09) | Worker behind NAT, ClamAV in the worker, isolation at the gate | [ADR 0009](adr/0009-worker-uses-nat-and-runs-clamav-until-real-data.md) |
| Separate workflow workers (spec §8.2) | Runner as a sidecar in the backend task | [ADR 0010](adr/0010-runner-runs-as-a-sidecar-in-the-backend-task.md) |
| Azure, HTMX or React, RabbitMQ, OpenTelemetry with Azure Monitor (spec §8.3, D-02 to D-04) | AWS, React, Postgres jobs, CloudWatch | This document supersedes spec §8 for hosting and stack |
| Separate dev, test, validation and production environments (NFR-17) | One UAT environment, local dev | §12. Synthetic data only |
| RPO 1 hour | RPO 5 minutes | RDS point-in-time restore gives it at no extra cost |

## 17. Scale path

What breaks first as load grows, the signal that shows it coming, and the fix. Nothing here is built now.

| # | Bottleneck | Signal | Fix |
|---|---|---|---|
| 1 | De-identification throughput | The oldest-job alarm fires regularly | Raise the worker maximum, then the task size |
| 2 | The runner taking CPU from the API | Screen p95 over 2 s while a Quality Check run is going | Run the runner as its own ECS service |
| 3 | Database connections | Connections near the instance limit as backend tasks grow | RDS Proxy, or a larger instance |
| 4 | Polling delay | Users notice the 10 s wait | Postgres `LISTEN/NOTIFY` |
| 5 | Postgres as a queue | Sustained thousands of jobs a minute | SQS, keeping the outbox |
| 6 | Single-AZ RDS | An availability target of 99.5% or more is agreed | Multi-AZ RDS and a second NAT gateway |

**Anchoring the hash chains.**
- **The gap:** a per-case hash chain detects edits, but someone with database admin rights could rewrite a whole chain and recompute every hash.
- **The fix:** every hour, the runner writes each chain's head hash to an S3 bucket with Object Lock in compliance mode, which nobody can change or delete before retention ends, not even the account's root user.
- **Verification** then checks each chain against its last anchor.
- **Not chosen:** Amazon QLDB is deprecated. Signing chain heads with a KMS key proves who signed but not when, so it could be added on top but not used instead.

**More than one customer.** Each sponsor gets its own deployment in its own AWS account (silo), with its own keys, backups and blast radius.
- **What it costs:** upgrades multiply by the number of tenants, and there are no queries across tenants.
- **When to change:** many small tenants would call for one shared deployment with a `tenant_id` and row-level security.
