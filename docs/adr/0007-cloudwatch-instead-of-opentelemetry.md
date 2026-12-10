# Cases are traced with correlation IDs in CloudWatch, not OpenTelemetry

**Status:** accepted (user, 2026-12-10). **Basis:** the architecture review of 2026-12-10. It departs from the IT requirements, which list OpenTelemetry, and from NFR-19's tracing wording. The cost sheet prices CloudWatch Logs only, with no X-Ray or collector.

The requirement behind OpenTelemetry stands: trace each case, and alert when a job, notice or export fails. We meet it like this:
- Every log line and every job carries `case_id` and a `request_id`.
- One CloudWatch Logs Insights query rebuilds a case's path through the frontend, backend, runner and worker.
- CloudWatch alarms fire on failed jobs, a late queue, a missing runner heartbeat and ALB errors.

We chose this over OpenTelemetry because distributed tracing pays off when one request crosses many services and you need the timing of each hop. We have three services, and background work is linked through the jobs table, not by calls between services, so a trace would stop at the queue unless its context were carried by hand. On ECS, OpenTelemetry also means a collector sidecar in every task, plus X-Ray costs.

## Consequences

- Correlation fields use OpenTelemetry's naming, so adding the SDK later adds to the code rather than rewriting it.
- No per-hop latency breakdown. Slow requests are found from ALB and application timings in the logs.
- No other vendor (Datadog, Grafana Cloud, Sentry) receives telemetry, so no new data processing agreement is needed.
