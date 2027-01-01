# Database Programmer guide

For the Database Programmer, who sets each study up: its forms, its configuration and its members. The Database Programmer is the only role that adds people to a study and gives them their role and site. A second Database Programmer approves each configuration version. In the test round, sign in as **Database Programmer**; approve as **Database Programmer 2**.

For what the tool does overall, see the [tool guide](../tool-guide.md). For a one-page summary, see the [quick start](../quick-start/database-programmer.md).

## What you can see

- **Menu:** *Study configuration*, *Study forms*, *Study members*, *Reports* and *Studies*.
- **Your work:** the study you are working in, shown at the top left.
- You see no cases.

## Task 1: Sign in and choose the study

1. Sign in (choose **Database Programmer**, password `demo`, **Sign in**).
2. Click **Studies** in the menu.
3. Click **Work in this study** next to the study you want to set up.

![Studies](../images/dbp-studies.png)

## Task 2: Create a study (study managers only)

If your access level is *Study manager*, you can create a study.

1. Click **Studies** in the menu.
2. Click **New study**.
3. Type the **Study code**: capital letters and digits, for example `RENAL04`. It starts every case ID and cannot change.
4. Type the **Name**, **Protocol number** and **Sponsor**.
5. Under **Copy the settings of**, choose a study to start from, for example the Demo Study.
6. Click **Create the study**.

![New study](../images/dbp-new-study.png)

The study's page opens, ready for its members (Task 3).

## Task 3: Add people to the study and give them roles

1. Click **Study members** in the menu.
2. Under **Add a person**, choose the **Person**. Only people the Admin has added to the tool are offered.
3. Choose their **Role in this study**.
4. For a site user, choose their **Site**.
5. For the adjudicator who chairs the committee, tick **Chairs the adjudication committee**.
6. Click **Add to the study**.

![Adding a member](../images/dbp-add-member.png)

**Change a member's role or site:**

1. Under **Members**, click **Change role** next to the person.
2. Choose the new role (and site).
3. Click **Change role**.

![Changing a member's role](../images/dbp-change-role.png)

**Remove a member:** click **Remove** next to them.

**Study details:** at the top of the same page, change the name, protocol number, sponsor or **Status** (*Being set up*, *Active* or *Closed*), then click **Save details**. Changing details needs the *Study manager* access level.

The **Audit trail** at the bottom lists every change with who made it and when.

![Study members](../images/dbp-study-members.png)

## Task 4: Build and publish a form

Each study has three kinds of form:

- the **AE form**: the adverse event data the Data Manager completes;
- the **adjudication form**: the questions every adjudicator answers;
- the **safety assessment form**: filled by the Safety Specialist at the quality check, where the study uses one.

1. Click **Study forms** in the menu.

![Study forms](../images/dbp-study-forms.png)

2. Under **Library**, find a template, for example *Adverse event*.
3. Click **Use this template**.
4. Click **Create the form**.

![Using a template](../images/dbp-use-template.png)

The form opens on the **Build** tab.

5. Change, add or remove fields: use **↑** and **↓** to move a field, **✕** to remove it, and *Add a field to …* to add one. A repeated variable name is flagged.

![The form builder](../images/dbp-form-builder.png)

6. Click the **Preview** tab to see the form as the person filling it will see it.

![The form preview](../images/dbp-form-preview.png)

7. Click **Save draft** to keep your changes without publishing.
8. Click **Publish version 1**.
9. Type the reason for this version.
10. Click **Publish** in the window.

![Publishing a version](../images/dbp-publish-dialog.png)

The **Versions and history** tab lists each published version, who published it, when and why.

![Versions and history](../images/dbp-form-history.png)

A published version never changes. Cases already filled in with a version keep it. To change a form later, edit the draft and publish the next version.

To start from nothing, click **Start from scratch** instead of a template.

## Task 5: Change the study's configuration

Every configuration change goes into a **draft**. You submit the draft; a second Database Programmer approves it as a new version. New cases run on the new version; cases already in progress keep theirs.

1. Click **Study configuration** in the menu.
2. Open the tab you want to change, make the change, and click **Save to the draft**.

| Tab | What you set |
|---|---|
| **Forms** | Which forms the study uses. Links to *Study forms* |
| **Flow steps** | The steps after intake, in order: the safety assessment (and which form the Safety Specialist fills), *Adjudication required?*, the adjudication (and its form), and the Chair's signature on the outcome. The safety assessment and adjudication cannot be switched off |
| **Qualification rules** | Which AE records become cases: conditions such as *Serious adverse event is Y*, lists of preferred terms, and groups (*any of* / *all of*). Use **Add a condition**, **Add a group** and **Add the list** |
| **Assignment** | How adjudicators are assigned: by hand, or automatically (in turn, fewest open reviews, by rule, or by site or country pool), and who assigns by hand. Always two adjudicators; never one from the case's site |
| **AI governance** | AI on or off for the study, and monthly limits for the study and each person |
| **EDC integration** | Where AE records come from, how often, and the field mapping (**Map a field**) |
| **Go-live check** | What must be fixed before the version can go live, and submitting it for approval |
| **History** | Every version, who submitted and approved it, every change with old and new value, and moving a case to another version |

![The Flow steps tab](../images/dbp-config-flow-steps.png)

![The Assignment tab](../images/dbp-config-assignment.png)

![The Qualification rules tab](../images/dbp-config-qualification-rules.png)

![The AI governance tab](../images/dbp-config-ai-governance.png)

![The EDC integration tab](../images/dbp-config-edc-integration.png)

## Task 6: Submit a version for approval

1. Click the **Go-live check** tab.
2. Fix anything listed under *Must fix*. When nothing is left, it says *Nothing to fix: the study is ready to go live*.
3. Under **Why this version**, type the reason.
4. Click **Submit version 1 for approval** (the number is the next version's).

![The Go-live check](../images/dbp-config-go-live-check.png)

The version now waits for a second Database Programmer.

![A version waiting for approval](../images/dbp-config-submitted.png)

## Task 7: Approve another Database Programmer's version

You cannot approve your own version. In the test round, sign in as **Database Programmer 2**.

1. Choose the study (Task 1).
2. Click **Study configuration**, then the **Go-live check** tab.
3. Read the waiting version and its changes.
4. Optionally, set **Takes effect (UTC, optional)** to a later date. Leave it empty for the version to take effect at once.
5. Click **Approve version 1**.

![Approving a version](../images/dbp2-approve.png)

The **History** tab now shows the version with who submitted and who approved it.

![History](../images/dbp2-history.png)

**Moving a case to another version:** on **History**, click **Move to another version** next to a case, choose the version, and give a reason. Use this rarely: a case normally keeps the version it started with.

## What you can't do

- Approve your own configuration version.
- Open, see or work on cases, or download case reports.
- Add people to the tool or change their access level (the Admin does).
- Create a study or change its details without the *Study manager* access level.
- Switch off the safety assessment or the adjudication step.

## Download your reports

1. Click **Reports** in the menu.
2. Click **Download .xlsx** next to the report you want.

![Reports for the Database Programmer](../images/reports-dbp.png)

You can download:

- **Audit Log**: the study's members, configuration and form changes, and every report download.
- **User Roles**: the study's members with their role, site and access level.

Files are named like `DEMO01_User Roles_2027-01-06.xlsx`.

## Known limits in this test round

- **Use only the provided synthetic sample files.** Other files are redacted too, but later stages may fail, because only the synthetic files were tested.
- **Teams and e-mail notifications are not connected in this round**; they come later. Tell the second Database Programmer yourself when a version waits for approval.
- **A study you create starts with no cases.** The invented EDC knows only the Demo Study's subjects, so records pulled for a new study are refused as unknown subjects.
- **A connected EDC** (for example Medidata Rave) is a stand-in that answers with the invented EDC.
- **Turning AI on** only allows it. Whether the tool uses recorded or live AI answers is set on the laptop, not in the study.
- **Never put real patient data** into a form's examples, help text or rules.
