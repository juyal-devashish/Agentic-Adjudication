# The runner runs as a sidecar in the backend task

**Status:** accepted (user, 2026-12-10). **Basis:** the architecture review of 2026-12-10, under its rule that the cost sheet comes first. The cost sheet prices three Fargate services (frontend, backend, de-identification worker), as the 9 Dec IT meeting planned. This replaces an earlier choice in the same review to give the runner its own ECS service, which would have cost about $9 a month more.

The runner (state-machine steps, the Quality Check's AI calls, and e-mail and Teams delivery) runs as a second container in the backend's ECS task:
- It uses the backend image, started as `python -m adjud.runner`.
- It shares the task's 0.5 vCPU / 1 GB with the API container.
- A Postgres advisory lock keeps exactly one runner active. When the backend scales to two tasks, the second task's runner waits for the lock and takes over if the first task dies.
- The container is marked essential, so if the runner exits, ECS replaces the whole task.
- A heartbeat alarm catches a runner that is running but stuck.

## Consequences

- **A heavy Quality Check run competes with API requests for CPU.** Whether 0.5 vCPU is enough is measured before go-live, against the 2-second p95 target for screens.
- **When to split it out:** if screens slow down while the runner works, the runner becomes its own ECS service with a fixed count of one. That is a priced change to the cost sheet, and the same image and lock make it a configuration change, not a code change.
- **The API and runner share one IAM task role,** because task roles attach to tasks, not containers. Their needs nearly overlap. Secrets are still injected per container: only the runner gets the Anthropic key.
