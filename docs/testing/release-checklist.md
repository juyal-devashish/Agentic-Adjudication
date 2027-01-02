# Release checklist: rebuilding the test environment from `main`

For whoever rebuilds the shared test environment. It is a synthetic-data demo: no real patient data, ever. It is not production ([production-readiness.md](production-readiness.md)).

## 1. What to build

- **Commit:** the latest `main`. It holds the QA run of 2027-01-01 if `docs/testing/qa-report-2027-01-01.md` exists. Note the commit you built: `git log -1 --oneline`.
- **One image** runs every service: `docker compose build` (from the `Dockerfile`: the React app built with Node 22, then Python 3.12 with Tesseract English and German and the pinned spaCy model). Nothing else needs installing on the host.
- **Don't publish the image anywhere** unless asked to. It carries no secrets: `.dockerignore` keeps out `.env*`, `data/`, `.git` and key files.

## 2. Settings

Settings come from environment variables, or an untracked `.env` next to `docker-compose.yml` that Compose reads. `.env.example` lists every name the code reads, with no values. For the test round you need:

| Setting | Value for the test round |
|---|---|
| `APP_BASE_URL` | The address testers open, e.g. `http://<host>:8000`. Links in notices point here |
| `ADJUD_SESSION_SECRET` | A long random string, so sign-ins survive a restart. Empty: everyone signs in again after each restart |
| `ADJUD_AI_MODE` | `replay` (recorded answers, no API calls) unless live AI is approved. `live` also needs `ANTHROPIC_API_KEY`; without a key it falls back to `off` and says so |
| `ADJUD_AGENT_MODE` | `off` unless the Agent in Teams is part of the round |
| `NOTIFY_CHANNELS` | Empty (console only), or `email` / `teams` with their settings in `.env.example` |

Never set `APP_ENV=production`: the demo sign-in refuses to start with it, by design.

## 3. What must be mounted

Compose mounts `./data` into every service at `/app/data`. That folder must hold:

- `data/config/`: committed; the studies' settings, people and forms.
- `data/flow1-testkit/`: committed; the synthetic AE files and documents the demo reset loads.

Everything else under `data/` (cases, inbox, logs, reports, exports) is written at run time and is never committed. Back it up before a reset if testers' work must be kept.

## 4. Start and check

```bash
docker compose build
docker compose run --rm runner python -m tools.reset_demo --preload   # fresh demo data
docker compose up -d                                                   # web app and runner
```

Then check, in this order:

1. `docker compose ps`: `web` is `healthy` (its health check asks for the sign-in page's list of people) and `runner` is `running`.
2. Open `APP_BASE_URL`: the sign-in page shows the "Synthetic data only" banner and the demo people. Sign in as the Data Manager (password `demo`): the Tasks page shows "1 AE file waiting to be imported". After about 5 minutes the runner imports it by itself; from then on the Cases page lists DEMO01-0001 to DEMO01-0003 instead.
3. The records are intact:
   ```bash
   docker compose run --rm runner python -m tools.verify_log           # every log "OK", none "BAD"; last line "N/N logs verified."
   docker compose run --rm runner python -m tools.rebuild_state --check  # last line "N cases, 0 differs."
   ```
4. `docker compose logs web runner` shows no traceback.

Known gap (QA report, D-12): in replay mode the short demo's DEMO01-0002 (fatal MI) shows no AI Suggestion at the Quality Check. Its recorded answer was made when code could not type its scanned letter, and no new one has been recorded yet. DEMO01-0001 and DEMO01-0003 show their AI Suggestions. Tell the testers, so they don't report it as a new bug.

## 5. Reset the data

`tools.reset_demo` wipes the runtime data (cases, inbox, logs, studies created in the app) and loads the short demo: three cases and one record that isn't eligible. `--preload` also puts the first AE file in the inbox; `--all` loads the whole kit instead.

```bash
docker compose stop runner
docker compose run --rm runner python -m tools.reset_demo --preload
docker compose start runner
```

Tell the testers first: a reset deletes everything they did.

## 6. How testers report a problem

Report in GitHub Issues for this repository, one problem per issue, with the label `needs-triage`. Include:

- the study, the case ID (e.g. `DEMO01-0002`) and the role you were signed in as;
- what you did, step by step, what you expected and what happened instead;
- the time (the app shows UTC) and a screenshot if it helps.

The data is synthetic, so a screenshot is fine. Never put a real name, e-mail address or any real patient or study data in an issue.
