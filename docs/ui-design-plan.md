# UI design plan — Flow 1 POC

Applies [frontend-design-skill.md](frontend-design-skill.md) to the Streamlit UI.

## Brief, as understood

- **Subject:** the intake desk of a clinical events committee. Adverse-event records come in, sites send hospital paperwork, identifiers are blacked out, the site signs, and a sealed package goes on to adjudication.
- **Audience:** site coordinators (occasional users who need the next step spelled out), a Safety Specialist, a data manager, and stakeholders watching a demo.
- **Primary job:** move a case from "AE arrived" to "signed, de-identified package", with proof at every step.
- **The subject's own vernacular:** the redaction bar, controlled-document stamps, case folders, signatures, audit trails, hospital forms.

## Tokens

### Color

| Name | Hex | Use |
|---|---|---|
| Form | `#EDF1F3` | The desk around the page, the case header, inputs: the cool blue-grey of carbonless hospital form paper |
| Sheet | `#FAFBFB` | The page itself (one bordered sheet on the desk), tables |
| Folder | `#DDE5E9` | Sidebar, the "case folder" the user is working in |
| Ink | `#1C2833` | Text: blue-black ballpoint |
| Stamp violet | `#4A3AA0` | Primary actions, links, focus: indelible stamp ink |
| Redaction | `#000000` | Reserved: the synthetic-data band, the current lifecycle step, redaction bars. Nothing else is true black |

Status inks, used only as text and thin marks: verified `#23704F`, needs attention `#A6342B`, waiting `#86651A`.

### Type

One family: **Public Sans**, the US Web Design System typeface drawn for government forms, self-hosted (OFL). Headings 700 with slight negative tracking, body 400. Scale (P-64, compact for a tool used all day): body 14 px, small text 13 and 12 px, headings 24 / 18 / 16 / 14 px, spacing in 4 px steps (4, 8, 12, 16, 20, 24). Defined once in `web/src/theme.ts` and mirrored as `--text-*` and `--space-*` in `web/src/styles.css`; screens use those, not their own sizes. Tabular figures for dates, counts and hashes, instead of a monospace face. Running text blocks at most 72 characters wide.

### Layout

The case is a folder on a desk. The sidebar is the folder tab (who you are, which case). The main area is the case sheet, left-aligned and as wide as the window (prose keeps its own ~72-character measure), with no horizontal scrolling at 1366x768. A case's heading is its ID, with its status and study beside it after thin rules. Roles that may read files get a files panel on the right of every case tab:

```text
┌ folder (sidebar) ─┐ ┌ case sheet ─────────────────────────────────────────────┐
│ ███ Synthetic data │ │ DEMO01-0001                                             │
│     only           │ │ Myocardial infarction, onset 14 Mar 2026                │
│ You are            │ │ Subject DEMO01-101-0001 at site 101                      │
│ [Site user     ▾]  │ │                                                         │
│ [Site 101 Coord ▾] │ │ 1 Case created  2 Documents  ███ 3 De-identifying ███   │
│ Case               │ │ 4 Site review  5 Submitted                              │
│ [DEMO01-0001   ▾]  │ │                                                         │
│                    │ │ Next: review the redacted pages, then sign and submit.  │
│ AE import          │ │ ─────────────────────────────────────────────────────── │
│ Documents          │ │ Files … Review … Sign and submit                         │
│ Case record        │ │                                                         │
└────────────────────┘ └─────────────────────────────────────────────────────────┘
```

### Principles

1. **Black means redacted or decisive.** True black appears only where something is blacked out or where the case is right now. That bar is the one memorable element; everything else stays quiet.
2. **Every screen says what to do next**, for the person viewing it, in one sentence.
3. **Plain names.** States are shown in the user's words ("Waiting for site review"), never as enum names.
4. **Evidence is quiet.** Hashes, timestamps and IDs are small and grey: there when an auditor looks, not shouting.

## Review against the brief and the generic defaults

| Default to avoid | Where it crept into the first draft | Revision |
|---|---|---|
| SaaS card kit, "big number + small label" tiles | Page 1 used five `st.metric` tiles for an import; page 2's header used four | Import results become one sentence ("22 records: 11 new cases, 11 not eligible"). The case header is a document heading, not tiles |
| Meta strings joined with middle dots | Nav titles "1 · EDC input"; case picker "DEMO01-0001 · STATE" | Nav uses task names; the picker shows the case and its plain-language state in words |
| ALL-CAPS labels | "SYNTHETIC DATA ONLY", raw `AWAITING_SITE_CONFIRMATION` everywhere | Sentence case throughout; enum names mapped to plain words |
| Emoji as status | ✅ ⛔ ❌ ⏳ in the file table | Status words in status inks |
| Generic blue or teal "health" accent | (first instinct for a clinical tool) | Stamp violet: specific to signing and stamping documents |
| Monospace for small data labels | — | Tabular figures in Public Sans; hashes shortened and grey |
| Numbered markers used as decoration | — | Numbers only on the lifecycle rail, which really is a sequence |

Motion: none on load. Only Streamlit's own feedback on user actions. `prefers-reduced-motion` is respected.

## Copy rules for this UI

- Buttons name the action, and the result uses the same word: "Import files" → "Imported 01_initial.csv"; "Sign and submit" → "Signed and submitted".
- Errors say what happened and what to do, without apologising: "This file is password-protected. Send an unprotected copy."
- Empty states invite the next action: "No documents yet. Upload the discharge summary, ECG report and lab results."

## Review notes from building it

Screenshots (`uv run python -m tools.screenshots --out <dir>`) were taken after each pass, at 1440 and 390 px width.

- **Pass 1** found a real bug: with the pages in `ui/pages/`, Streamlit's legacy multipage mode took over on a direct link or a browser refresh and crashed the page. The pages now live in `ui/views/` with explicit URLs (`/import`, `/documents`, `/record`).
- Two buttons said "Upload" (the file picker's and the form's). The form's button became "Add to case".
- The rail was indented by Streamlit's list styles, the sidebar case name was cut off, and the "200MB" picker hint contradicted the 50 MB limit. All three are fixed.
- **Pass 2** removed the leftover system vocabulary: `Dob`/`Mrn`, `UNSUPPORTED_TYPE` in the reasons, raw AE JSON, user IDs in the audit trail, times without a timezone.
- **Pass 3:** on a phone the forced-open sidebar covered the page, so it is now "auto". An empty "Type" column is hidden, and the "Found by" column is dropped as a system detail. That was the one accessory removed.

- **Pass 4** (case review): everything sat on one flat grey plane, so sections, tables and the page ran together, and the next step said where to go without taking you there. Changes:
  - The page is one sheet on the desk. Sections are separated by a hairline above each heading, not by cards.
  - The case header is the case's cover sheet, on form paper. It holds the case number, the event term and the key facts (status and since when, onset, subject, site, AE, flags), then the rail and the next step.
  - The rail has eight equal steps: one row on desktop, two on a phone.
  - When the viewer has an action, the next step carries one link to the page where it is taken (`wording.next_page`). There is no link to the page already open, and none for someone with nothing to do.
  - With no case chosen, every case page lists the cases the viewer may see. Selecting a row opens the case.
  - The Case record has an in-page contents line and an "Only actions by people" filter on the audit trail. The seal check still counts every entry.
  - The study-wide identifier measurements are collapsed on a case page.
  - QC results are inked, with a one-line count of failed checks.
  - The frozen narrative is shown at full contrast instead of in a greyed-out text box.
  - During site review, the upload sits in an expander.
  - The signing reasons come before the disabled button.

## Web app (P-61)

The React app in `web/` replaces the Streamlit screens for the next demo (Nirav, 11 Dec 2026: "didn't look like a web app"). Same type and copy rules as above, and since 11 Dec 2026 its own colours (below); what changes is the frame: a real application shell, a sign-in, and one case screen per case instead of a page per role with a case picker.

### Brief, as understood

- **Audience:** the adjudication team and senior management, each signing in as one role. They judge whether this is the tool they will use, so it must behave like one: URLs per screen, a back button that works, sign-in and sign-out, nothing that reruns the page.
- **Primary job per role:** open *My tasks*, pick the top one, finish it on the case screen without hunting for the page.

### Layout

The desk metaphor stays. The folder becomes a fixed left rail; the case sheet is a route.

```text
███ Synthetic data only. Demo sign-in: not for real patients. ██████████████████████████
┌ folder ───────────┐ ┌ header (sheet) ──────────────────────────────────────────────┐
│ Adjudication      │ │ Study DEMO01   Site Larkfield General      Site user 101  Sign out│
│                   │ └──────────────────────────────────────────────────────────────┘
│ My tasks       2  │ ┌ case sheet ──────────────────────────────────────────────────┐
│ Cases             │ │ Case DEMO01-0001                                              │
│ AE import  (DM)   │ │ Myocardial infarction                                         │
│                   │ │ Status Site review since 14 Mar   Onset …  Subject …  Site …  │
│                   │ │ 1 Case created  2 Documents  ███ 4 Site review ███  5 …       │
│                   │ │ Next: check the redacted pages, then sign and submit. [Sign…] │
│                   │ │ ───────────────────────────────────────────────────────────── │
│ Site user 101        │ │ Documents | Quality check | Review | Record                   │
│ Site user         │ │ (the step's screen for this role)                             │
└───────────────────┘ └───────────────────────────────────────────────────────────────┘
```

- Left-aligned throughout; the sheet is at most 1180 px, running text at most 72 characters.
- The case header is the cover sheet on form paper (as pass 4): facts as a definition list, the rail, the next step with its one primary action.
- Tabs below the header are only those the role may open on this case; the tab that holds the role's current step opens first.
- Tables are the main reading surface: Sheet background, hairline rows, 14 px tabular figures, no zebra stripes, no cards.
- Forms (Nirav, 16 Dec 2026): each question is one row, the label with its required marker and help on the left and the answer on the right, rows divided by a hairline. Long text takes the whole width with its label above. Rows stack when the form itself is narrower than about 34 rem (a phone, or beside the files panel). One row style serves every form: the AE form, the adjudication and committee forms, and the builder's preview of every form kind. Screenshots before and after: [screenshots/forms/](screenshots/forms/README.md).
- A link on the case cover that opens a tab (*Open the AE form*, the next step) also scrolls the tabs into view: the cover is tall, and a tab that changes below the fold looks like a click that did nothing.

### Review against the generic defaults

| Default to avoid | Temptation in the app shell | Choice |
|---|---|---|
| Dark navy top bar with logo and avatar circle | The obvious "enterprise app" frame | Navy frame since the colour pass (Devashish asked for more colour), but no logo or avatar: the study and site as facts and the person's name in words |
| Dashboard of KPI tiles as the landing page | "Welcome back" plus counts per state | *My tasks* is a list of sentences with one button each; counts appear only as the number beside *My tasks* |
| Coloured pill badges for every state | Mantine `Badge` in six colours | State in words; ink only for states that mean good or needs attention (as `STATE_INK`); a thin rule, not a pill |
| Toasts for everything | Mantine notifications after every click | A signed step answers in place, with the same verb ("Signed and submitted"), and the case header updates |
| Sign-in page with a stock illustration | Split screen hero | A plain sheet on the navy frame: who you are, password, and the demo label in the orange band |

The memorable element is the orange current step on the rail; the signature dialog is the second deliberate moment: it states what the signature means, asks for the password, and answers in place.

### Colour (second pass, 11 Dec 2026)

The first web palette (form paper and stamp violet, as the Streamlit screens) read as too plain; Devashish asked for something more vibrant, such as orange. Signal orange on a navy frame: orange is the one loud colour, and it marks where to act.

| Name | Hex | Use |
|---|---|---|
| Signal | `#FF6B1A` | The synthetic-data band, the current step on the rail, primary buttons, the task count, the sheet's top edge, the next-step bar's rule. Always with Ink text: white on this orange fails contrast |
| Signal deep | `#C2470A` | Orange as text on white (links, case numbers, outline buttons): 5:1 on white |
| Signal wash | `#FFF1E7` | The next-step bar, table row hover |
| Navy | `#14213D` | The frame: sidebar and top bar, sign-in backdrop, done steps on the rail, table header rules |
| Desk | `#EEF1F7` | Around the sheet, the case cover |
| Ink | `#141B2D` | Text |
| Redaction | `#000000` | Redaction bars only |

Status inks, as text: verified `#0F7B5A`, needs attention `#C81E3A`, waiting `#2754C5` (blue, so it is not mistaken for the orange). Success messages are green, never orange. The Streamlit fallback keeps the first palette.

Motion: none on load; Mantine's own transitions only on dialogs and menus; `prefers-reduced-motion` respected.

## Notes for future passes

- Streamlit owns most markup; CSS targets only stable `data-testid` hooks plus our own HTML blocks, and stays in `ui/theme.py`.
- Screenshots of each page are taken with Playwright (`tools/screenshots.py`) for review.
