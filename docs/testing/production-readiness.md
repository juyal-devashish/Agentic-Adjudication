# Production readiness

**This is not production-ready.** It is a proof of concept for synthetic data only, with a demo sign-in (every demo person's password is `demo`). It is not validated, and nothing here makes it compliant with 21 CFR Part 11 or EU GMP Annex 11. It shows how the workflow works, nothing more.

The target for the working model is [docs/architecture.md](../architecture.md) (AWS, agreed 2026-12-10, not built). What must change before the first real document is in its [§14](../architecture.md#14-gate-before-real-patient-data). This table lists the gaps the QA run of 2027-01-01 found or confirmed in the code as it is. Sizes: **S** is under a day, **M** a few days, **L** a week or more.

| Area | State now | What production needs | Source | Size | Who decides |
|---|---|---|---|---|---|
| Sign-in | A list of people and one shared demo password (bcrypt hashes in `data/config/users.yaml`). No MFA and no limit on attempts | Entra ID sign-in with MFA; groups mapped to roles | architecture §7; IT requirements | L | IT, Devashish |
| Session | A signed cookie kept in the browser for 12 h, with `https_only` off. A copy of the cookie still works after sign-out (QA C-05) | Server-side sessions or the load balancer's OIDC session, ended on sign-out; secure cookies over HTTPS | architecture §7; plan P-61 | M | IT, Devashish |
| API surface | `/openapi.json` answers without sign-in. No security headers (CSP, HSTS, X-Frame-Options, X-Content-Type-Options). The server sets no request-size limit; the upload limits (50 MB, 200 pages) are checked after the file is received | OpenAPI off or behind sign-in; security headers at the app or the load balancer; a body-size limit at the load balancer | architecture §6; OWASP ASVS | S | Devashish |
| Access rules | Roles and the study are checked in the API for every route (QA pass C: about 95 routes × 14 people, twice). Open questions on blinding are in the QA report's decisions (the Latest Adjudication Outcome report, reassigned adjudicators, an adjudicator's Case record) | The open decisions settled; an independent access review before real data | spec ACC-01 to ACC-04; plan P-45, P-67 | M | Business owner, Devashish |
| Electronic signatures | Password re-entry by the signed-in person, recorded as a hash-chained event with its meaning | Signatures tied to a personal identity provider account; signature manifestation and controls reviewed for Part 11 / Annex 11 | spec §6.14, NFR-CMP-01; ADR 0001 | L | QA / regulatory |
| Storage | Files and hash-chained JSONL logs in one data folder, locked per case with file locks; one machine | Postgres (events table as the source of truth) and S3 with content-addressed files | architecture §3, §5 | L | IT, Devashish |
| Background work | One `runner` loop; a case's state is its queue | A Postgres jobs table with leases and retries; a transactional outbox for notices | architecture §3; ADR 0006 | M | Devashish |
| Secrets | Environment variables or an untracked `.env` | AWS Secrets Manager; no `.env` on servers | architecture §8 | S | IT |
| Encryption | None at rest; plain HTTP on the local machine | KMS at rest; TLS at the load balancer | architecture §8 | M | IT |
| Backups | None | RDS point-in-time restore (RPO 5 min), S3 versioning; a restore rehearsed once | architecture §10 | M | IT |
| Logs and monitoring | Console output only (the container logs); no log files, retention or alerts | CloudWatch with correlation IDs; alerts | architecture §9; ADR 0007 | M | IT |
| De-identification | Text-layer PDFs reach 100% removal on the synthetic kit (gate passed 2027-01-01). Scans, spreadsheets and DICOM are measured, not gated. Identifiers typed into a file name are not checked (QA decision, S1) | The file-name decision taken; measured on more document types; the worker isolated from the internet | architecture §14 item 1; AGENTS.md | M | Business owner, IT |
| AI | Through one gateway (`off` / `replay` / `live`), gated by code, with a budget cap. AI-1 sends unredacted page images to the provider, so it is for synthetic data only | Claude on Amazon Bedrock in the same region; AI-1 off or approved for real data | architecture §14 item 5; AGENTS.md | M | IT, business owner |
| Container image | Builds from the Dockerfile (checked 2027-01-01): 3.68 GB, runs as root, the uv download cache is left inside | A non-root user; the uv cache removed; images built and scanned in CI, pushed with OIDC | architecture §11 | S | Nabin, IT |
| Dependencies | `pip-audit` (2027-01-01): filelock and pypdf upgraded to fixed versions (F-004); one advisory left, for pillow 13.0.0, with no fixed version listed. `npm audit`: none | Automated dependency scanning in CI; upgrades on a schedule | QA finding F-004 | S | Devashish |
| EDC export | A CSV per case for the EDC. Free text is written as typed, so a value starting with `=` could be read as a formula by a spreadsheet | The EDC's own import interface, or CSV values made formula-safe in agreement with the EDC team | spec §6.7, §11 | S | Business owner, Devashish |
| Environments | One machine, local Docker Compose | One UAT environment on AWS; local development | architecture §12 | L | IT |
| Validation | Automated tests (unit, API, browser, the Flow 1 kit) and manual QA rounds. No validation documentation | A computerised-system validation plan, requirements traceability and qualification (IQ/OQ/PQ) | spec §12, NFR-CMP-01 | L | QA / regulatory |

The QA report of the same date, [qa-report-2027-01-01.md](qa-report-2027-01-01.md), lists the findings behind these rows.
