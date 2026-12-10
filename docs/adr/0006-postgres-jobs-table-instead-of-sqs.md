# Background jobs live in a Postgres table, not SQS

**Status:** accepted (user, 2026-12-10). **Basis:** the architecture review of 2026-12-10. It departs from the IT requirements, which list an SQS queue as provisional. The cost sheet has no SQS line.

Background work (de-identification, the Quality Check run, AE import, delivery) is a row in a `jobs` table in the same Postgres database as the events. Workers claim a row with `SELECT … FOR UPDATE SKIP LOCKED` and set a lease (`locked_until`, about 15 minutes). A crashed worker's lease expires, and another worker takes the job. After 3 failed attempts a job is marked `failed` and the case is flagged for a person. Delivery is at least once, so every handler is safe to run twice.

We chose this over SQS for three reasons:
- **The job commits with the event that causes it.** A job must exist if and only if its event committed. With SQS, a crash between the database commit and the send loses or duplicates the job, so we would need an outbox table anyway. At our scale, that table can simply be the queue.
- **One less service.** It's one less thing for IT to set up, permission and pay for.
- **Load.** A few hundred jobs a day is negligible for Postgres.

## Consequences

- Queue depth, oldest pending job and failed jobs are SQL queries. The runner publishes them as CloudWatch metrics, and the worker scales on queue depth.
- No dead-letter queue comes built in. The `failed` status and its alarm stand in for it.
- **When to move to SQS** (keeping the outbox): sustained thousands of jobs a minute, or a consumer outside the VPC.
