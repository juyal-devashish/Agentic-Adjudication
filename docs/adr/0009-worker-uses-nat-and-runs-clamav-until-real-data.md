# The de-identification worker uses NAT and runs ClamAV until real data arrives

**Status:** accepted (user, 2026-12-10), for synthetic and UAT data only. **Basis:** the architecture review of 2026-12-10, under its rule that the cost sheet comes first. It departs from the IT requirements ("the de-identification worker has no internet access") and from the production requirements' NFR-09.

**What we do now.** The worker runs in the same private subnets as the backend and reaches the internet through the NAT gateway. The "no internet" rule is kept in code and configuration, not by the network:
- the worker has no outbound clients;
- AI-1 (AI finding PHI on page images) is off;
- its security group allows outbound traffic only on 443 and to the database.

**Malware scanning** is ClamAV inside the worker, as the IT requirements specify. Because the worker can reach the internet, ClamAV updates its own definitions.

**Why not enforce isolation now.** Doing it in the network needs VPC interface endpoints (ECR, CloudWatch Logs, KMS, Secrets Manager) so the worker can run with no route out. That is about $30 a month the cost sheet does not include, and every record is synthetic, so the network control protects nothing yet. Without endpoints, the worker could not pull its image or write logs from an isolated subnet.

## Consequences

- **Network isolation is the first item of the gate before real patient data** ([architecture.md](../architecture.md) §14).
- **Scanning has to change at the same time.** Once the worker has no route out, ClamAV can't update its definitions. Isolation therefore also brings either GuardDuty Malware Protection for S3 on the quarantine bucket, or a private definitions mirror. The worker then processes only files tagged clean.
- **ClamAV's signature database uses about 1 GB of memory,** next to spaCy and Presidio on a 2 GB worker. It is measured before go-live. If it doesn't fit, the choice is a larger worker or GuardDuty, both cost-sheet changes.
