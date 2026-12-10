# Host in AWS us-east-1

**Status:** accepted (user, 2026-12-10). It still needs Nirav to confirm that no study has sites outside the US. **Basis:** the user, who reports that the operation runs in the US. It replaces the "EU by default" in the production requirements (CON-01, NFR-06) and the spec (§8, D-04, NFR-BCK-03). Frankfurt or Ireland came up in the 9 Dec IT meeting only because our own documents assumed the EU, and the cost sheet was priced in eu-central-1 on the same assumption.

Everything runs in us-east-1 (N. Virginia). The rule this follows is CON-01's own: data stays where the studies' data processing agreements allow. Residency is set by where the patients are, not where the company sits, and no non-US site has been named. Among US regions:
- us-east-1 is the cheapest;
- it gets new Claude models on Bedrock first, which matters once AI moves to Bedrock (gate item 5 in [architecture.md](../architecture.md));
- its history of large outages is an accepted risk for a tool that needs only best-effort availability in business hours.

## Consequences

- **Choose now, not later.** Moving regions later means rebuilding the stack: a new VPC, the database restored from a copied snapshot, new buckets and keys. With synthetic data that is cheap; with real data it is a migration project.
- **If a study enrolls patients outside the US,** this decision is reopened before that study's data arrives.
- **The cost sheet's eu-central-1 prices are an upper bound.** us-east-1 prices are equal or lower.
- **The requirements snapshots keep their EU wording.** The live documents they copy are where that wording changes.
