# Study set-up: one link per study, or one platform with many studies

16 Dec 2026. In the 14 Dec review Nirav Darji asked whether the tool should have
(a) one link per study, or (b) a single platform where an administrator creates studies and
assigns people roles per study. He prefers (b) for dashboards per study and asked for both to
be assessed. This note compares them, says how far the code is from each, and recommends one.

## Recommendation (for Nirav)

**Build one platform with many studies (option b), and keep the option of a separate
installation for any sponsor whose contract demands one.** A person signs in once, sees only
the studies they belong to, and holds the role each study gave them, so a Safety Specialist on
one study can be an adjudicator on another. That is what the production requirements already
ask (§4: "A person can hold different roles on different studies"; USR-01: access by role
*and* study). It is also the only option where dashboards across studies come for free, and
its running cost does not grow with the number of studies. One link per study is simpler to
explain and separates sponsors' data physically. But every new study then needs its own
installation, validation records and upkeep, and that multiplies by the four environments IT
requires: twenty studies (the design basis) would be eighty installations. The price of (b) is
that keeping studies apart becomes a feature we must prove in validation rather than a fact of
the hosting. Release 1 is one pilot study, so (b) costs little now and avoids a migration when
the second study arrives. One thing to check before this is final: how the team works across
studies today (open question 1).

## How the code models a study today

| What | Today | Where |
| --- | --- | --- |
| Case | Carries its study; the case ID starts with it (`DEMO01-0001`) | `adjud/store.py:138`, `case.json` |
| Study settings | One folder per study: rules, de-identification policy, checklist, AI switches | `data/config/<STUDY>/` |
| Forms | One hash-chained log per study | `data/forms/<STUDY>/forms.jsonl` |
| Import | Rejects rows of another study (`WRONG_STUDY`) | `adjud/intake.py:237` |
| The app, the runner, Slack | Each runs exactly one study, fixed in code | `study = "DEMO01"` in `adjud/api/services.py:21`, `adjud/runner.py:41`, `adjud/slack_app/core.py` |
| People | One global role each; no study membership | `data/config/users.yaml` |
| Case lists | Every case in the data folder, whatever its study | `FileCaseStore.list_case_states` |

So the data model already leans to (b): every record is labelled with its study. What is
missing is the part a platform needs: a list of studies, membership with a role per study,
and lists filtered by the person's studies.

## What the requirements say

- **Release 1 is one pilot study**; several studies are Later Release (production requirements
  §3, NFR-03: 20 studies, 200 users).
- **Roles are per study** (§4) and access is limited by role and study (USR-01).
- **Changing access or configuration is audited** (AUD-03) and configuration changes need a
  second approver and an effective date (CFG-01).
- **Four environments**: development, test, validation, production (NFR-17); validated to
  GAMP 5 Category 5 (NFR-16).
- **The IT working model** (which wins) is one AWS account with a minimal architecture for
  about 10 users, rarely 50. It says nothing about studies, and nothing in it suggests one
  stack per study.

## Comparison

| | (a) One link per study | (b) One platform, many studies |
| --- | --- | --- |
| **User experience** | One bookmark, task list and sign-in per study. A person on three studies keeps three tabs and checks three task lists. Simple when a person works on one study | One link and one sign-in. After sign-in, the person's studies with their open work; they switch study in the header. Links in notices open the right study. Slightly more to learn: which study am I in |
| **Data separation (studies, sponsors)** | Physical: each study has its own database, storage and, if wanted, its own AWS account. A bug cannot show one sponsor's data to another | Logical: every record carries its study and every list is filtered by the person's studies. A bug in that filter could leak, so it must be enforced in one place and tested. Can be strengthened per sponsor (own storage prefix, encryption key or database schema). A sponsor that contractually needs physical separation gets its own installation of the same software |
| **Access control** | Membership is "which installation can you sign in to"; one role per installation. Each installation is registered with Entra ID, or one registration with a group per study | One Entra registration. Study administrators add people and give each a role in their study, in the app, audited. Meets §4 and USR-01 directly |
| **Dashboards** | Per study only. Across studies needs a separate reporting layer that reads every installation | Per study, and across the studies a person belongs to, from one place (RPT-01) |
| **Audit and validation (GxP)** | The software is validated once per release, but each installation needs its own installation qualification and records, per environment. Study set-up happens outside the app (a deployment), so it is change-controlled by IT | One installation qualification per environment. Keeping studies apart is a validated function (operational qualification tests that nobody sees another study's cases). Creating a study and changing membership are audited records in the app (AUD-03); CFG-01's second approver applies to them |
| **Deployment and cost** | One stack (database, storage, workers, AI gateway) per study per environment. Cost and upkeep grow with the number of studies: 20 studies × 4 environments = 80 stacks | One stack per environment. Cost grows with data and users, not with studies. A new study is a few minutes in the app, not a deployment |
| **Distance from the current code** | Small: the app already runs one study per process. Make the study a setting and give each installation its own data folder (about a day) | Moderate: a study register, membership per study, lists filtered by study, a study picker, and the runner working through every study. Built on branch `feat/studies` (below) |

## Open questions for Nirav

1. **How does the team work across studies today?** For example: do Safety Specialists and
   adjudicators work on several studies at once, and does one sponsor ever require that its
   data sit apart from other sponsors'? (Devashish will ask; the answer may change the
   recommendation for a given sponsor, not the platform.)
2. **Who may create a study?** In the demo, anyone who is a Study Administrator or Database
   Programmer on any study. Production may want this to be one named group.
3. **Second approver for study changes** (CFG-01): creating a study and changing membership
   are audited but take effect immediately in the demo.
4. **Cross-study dashboards:** who may see counts across studies (a sponsor's view, a
   department head's view)?
5. **Sponsor isolation:** is a storage prefix and encryption key per sponsor enough, or does a
   sponsor need its own installation?

## What was built (option b, plan P-67)

- **A study register**, `data/studies/studies.jsonl`: hash-chained like the case logs. It
  records each study (code, name, protocol number, sponsor, status, and the study whose
  settings it copied) and each member's role in it. Creating a study, editing it, and adding,
  changing or removing a member are each an entry with who and when. `tools.verify_log`
  checks it. Code: `adjud/studies.py`.
- **Roles per study.** People stay in `users.yaml` (name, e-mail, password); their role
  comes from their membership of a study. The same person is the Data Manager of one study
  and the Safety Specialist of another, and the role holds at signing and for notices, not
  only on screens.
- **Studies kept apart in one place.** Each study's case store lists and opens only that
  study's cases. Every list, task, notice, signature check, import queue and runner step is
  built on it.
- **After sign-in**, a person in several studies sees *Your studies*: their role, their open
  tasks and the cases by status in each, the start of a dashboard per study. They choose
  where to work; the header names the study. A link in a notice opens the case's own study.
- **Study set-up**, for a study's Study Administrator or Database Programmer: a new study
  (starting from a copy of another study's settings), its details and status, its members
  and their roles, its settings (shown, not edited), and its audit trail.
- **Migration.** A data folder from before is recorded as the Demo Study (DEMO01) the first
  time the app or runner starts, with everyone in their `users.yaml` role. No case log
  changes, so no reset is needed.

**Limits of the demo:** people are not created in the app (only added to studies); study
settings are edited in the configuration folder, not on screen; the Slack app and the
Streamlit fallback cover the Demo Study only; the mock EDC holds only the Demo Study's
subjects, so a new study's import is refused until its synthetic EDC data exists; creating
a study and changing members take effect at once, without CFG-01's second approver.
