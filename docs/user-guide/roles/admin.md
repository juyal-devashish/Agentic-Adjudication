# Admin guide

For the tool's administrator, who adds people to the tool, gives each an access level, and keeps an eye on every study and its members. In the test round, sign in as **Admin**.

The Admin is in no study. Study roles and sites are given by each study's Database Programmer (see the [Database Programmer guide](database-programmer.md)).

For what the tool does overall, see the [tool guide](../tool-guide.md). For a one-page summary, see the [quick start](../quick-start/admin.md).

## What you can see

- **Menu:** *Admin* and *Reports*.
- **Header:** *Study: None yet*, because the Admin works across the tool, not in one study.
- **Admin screen:** everyone who can sign in, with their e-mail, access level and studies; every study with its status, protocol, sponsor and members; and a log of your changes.
- You see no cases.

## Task 1: Sign in

1. Choose **Admin** on the Sign in screen.
2. Type the password `demo`.
3. Click **Sign in**.

The *Admin* screen opens.

![The Admin screen](../images/admin-people.png)

## Task 2: Add a person to the tool

1. Under **People**, click **Add a person**.
2. Type a **User ID**, for example `tester.one`. It cannot change later.
3. Type the person's **Name**.
4. Type their **E-mail**.
5. Choose their **Access level**: *Study manager*, *Study editor* or *Viewer* (see below).
6. Click **Add person**.

![Adding a person](../images/admin-add-person.png)

The person can now sign in, with the password `demo` in this test round. They are in no study yet: ask the study's Database Programmer to add them and give them a role.

## Task 3: Change a person's name, e-mail or access level

1. Under **People**, find the person.
2. Click **Edit** on their row.
3. Change the **Name**, **E-mail** or **Access level**.
4. Click **Save**.

![Editing a person](../images/admin-edit-person.png)

The User ID cannot be changed.

### Access levels

| Access level | What it allows |
|---|---|
| **Study manager** | Everything a study editor can do, and creating studies and changing their details (when the person is also a Database Programmer) |
| **Study editor** | Working inside a study in their role: uploading, editing, signing |
| **Viewer** | Opening screens and downloading reports only. Every change is refused, whatever their role |

## Task 4: Check the studies and their members

1. Scroll down to **Studies**.
2. Each study shows its name, code and status (*Being set up*, *Active* or *Closed*), its protocol number and sponsor.
3. Below it, each member is listed with their role and, for site users, their site.

This list is read-only for you. To change a member's role or site, ask the study's Database Programmer.

## Task 5: See what you changed

Scroll down to **Changes**. Every person you added or changed is listed with what changed, who changed it and when.

![The Changes log](../images/admin-changes.png)

## What you can't do

- Give anyone a study role or a site, or add them to a study (the Database Programmer does).
- Open a study's configuration or forms.
- Open, see or work on cases.
- Change a User ID.
- Remove a person from the tool or turn off their sign-in (not available in this round).

## Download your reports

1. Click **Reports** in the menu.
2. Under **Study**, choose the study.
3. Click **Download .xlsx** next to the report you want.

![Reports for the Admin](../images/reports-admin.png)

You can download for any study:

- **Audit Log**: the people you added and changed, the study's members and set-up changes, and every report download.
- **User Roles**: the study's members with their role, site and access level.

Files are named like `DEMO01_User Roles_2027-01-06.xlsx`.

## Known limits in this test round

- **Use only the provided synthetic sample files.** Other files are redacted too, but later stages may fail, because only the synthetic files were tested.
- **The sign-in is a demo.** Anyone can choose anyone, and every password is `demo`, including for people you add. The real tool will use company accounts.
- **People cannot be removed or switched off** in this round.
- **Teams and e-mail notifications are not connected in this round**; they come later. Nobody is told when you add them; tell them yourself.
- **Use only synthetic names and e-mail addresses** for the people you add. Never real patient data anywhere in the tool.
