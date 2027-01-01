"""The training video of each role: what is staged off camera, then each scene's narration
and what is shown while it is said. The written scripts (scripts/videos/scripts/) are made
from these, so the video and its script cannot differ. Each follows the role's guide in
docs/user-guide/roles/; a video covers the main path and points to the guide for the rest.

Write narration as it is spoken: short sentences, one action each, "you", contractions.
Abbreviations are written as on screen; speech.SPOKEN spells them for the voice.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from playwright.sync_api import Locator, Page

from scripts.videos.recorder import (
    Beat,
    Scene,
    button,
    choose,
    click,
    date_in,
    heading,
    in_row,
    link,
    open_task,
    option,
    select,
    show,
    sign,
    study,
    tab,
    type_in,
    upload,
    words,
)
from scripts.videos.stage import PASSWORD, Demo, ok

CASE = "DEMO01-0001"  # site 101, subject DEMO01-101-0001, AE-001: a myocardial infarction
QUERY_CASE = "DEMO01-0003"  # site 101, the case whose quality check suggests a query
SAMPLES = "demo_uploads/documents/DEMO01-101-0001_AE-001"


@dataclass
class Role:
    slug: str
    title: str
    guide: str  # docs/user-guide/roles/<guide>.md
    stage: Callable[[Demo], None]  # off camera, before the first scene
    scenes: list[Scene]


# -- pieces every video uses ----------------------------------------------------------------


def sign_in(person: str, intro: list[Beat], *, studies: bool = True) -> Scene:
    beats = [
        *intro,
        Beat(f"On the sign-in page, choose {person}.", [words(person)]),
        Beat("Type the password, demo.", [type_in("Password", PASSWORD, shown="demo")]),
        Beat("Then click Sign in.", [button("Sign in")]),
    ]
    if studies:
        beats += [
            Beat("Your studies lists each study you're in, with your role there."),
            Beat("Under Demo Study, click Back to work in this study.", [study("Demo Study")]),
        ]
    return Scene("Sign in", None, "/signin", beats)


def signing(name: str, first: str | None = None) -> list[Beat]:
    """Three beats: open the signature window, type the password, sign."""
    a, b, c = sign(name)
    return [
        Beat(first or f"Click {name}.", [a]),
        Beat("Type your password.", [b]),
        Beat(f"Then click {name} in the window.", [c]),
    ]


def reports(person: str, report: str, what: str, guide: str) -> Scene:
    return Scene(
        "Download your reports",
        person,
        "/tasks",
        [
            Beat("To download your reports, click Reports.", [link("Reports")]),
            Beat(f"Next to {report}, click Download .xlsx.", [in_row(report, "Download .xlsx")]),
            Beat(what),
            Beat(f"For every detail, see the {guide} guide. Thank you for watching."),
        ],
    )


def top_note(p: Page) -> Locator:
    """The confirmation at the top of the page, scrolled fully into view."""
    p.evaluate("window.scrollTo(0, 0)")
    return p.get_by_role("alert")


def case_link(case: str) -> Callable[[Page], Locator]:
    return lambda p: p.get_by_role("link", name=case).or_(p.get_by_text(case, exact=True))


# -- staging --------------------------------------------------------------------------------


def intake(demo: Demo, *, ae_forms: bool = True) -> None:
    """The AE form published, the queued AE file imported, each case's AE form submitted."""
    demo.publish_ae_form()
    demo.import_queued()
    if ae_forms:
        for case in demo.cases():
            demo.submit_ae_form(case)


def to_adjudication(demo: Demo) -> None:
    intake(demo)
    demo.site_submits(CASE)
    demo.quality_check(CASE)
    demo.assign(CASE, "Adjudicator A", "Adjudicator B")


def to_meeting(demo: Demo) -> None:
    to_adjudication(demo)
    demo.to_committee(CASE)


def to_chair(demo: Demo) -> None:
    to_meeting(demo)
    demo.record_meeting(CASE)


def for_safety(demo: Demo) -> None:
    intake(demo)
    demo.site_submits(CASE)
    demo.site_submits(QUERY_CASE)


def for_site(demo: Demo) -> None:
    intake(demo)
    demo.start_runner()


def for_programmer(demo: Demo) -> None:
    c = demo.client("Admin", None)
    person = {"id": "tester.one", "name": "Tester One", "access": "editor"}
    ok(c.post("/people", json={**person, "email": "tester.one@adjudication.example"}))


def meeting_done(demo: Demo) -> None:
    demo.consensus(CASE)
    demo.sign_off(CASE)


# -- Admin ----------------------------------------------------------------------------------

ADMIN = Role(
    "admin",
    "Admin",
    "admin",
    lambda demo: None,
    [
        sign_in(
            "Admin",
            [
                Beat("This video shows the Admin's tasks."),
                Beat("You add people to the tool, set their access level, and see every study."),
            ],
            studies=False,
        ),
        Scene(
            "Add a person",
            "Admin",
            "/people",
            [
                Beat(
                    "The Admin screen lists everyone who can sign in, with their access level.",
                    [heading("People")],
                ),
                Beat("To add someone, click Add a person.", [button("Add a person")]),
                Beat(
                    "Type a user ID. It can't be changed later.",
                    [type_in("User ID", "tester.one", dialog=True)],
                ),
                Beat("Type their name.", [type_in("Name", "Tester One", dialog=True)]),
                Beat(
                    "Type their e-mail address.",
                    [type_in("E-mail", "tester.one@adjudication.example", dialog=True)],
                ),
                Beat(
                    "Choose the access level. A study editor works inside a study.",
                    [select("Access level", "Study editor", dialog=True)],
                ),
                Beat("Click Add person.", [button("Add person", dialog=True)]),
                Beat(
                    "They can now sign in, with the password demo. They're in no study yet: "
                    "the study's Database Programmer gives them a role."
                ),
            ],
        ),
        Scene(
            "Change a person",
            "Admin",
            "/people",
            [
                Beat(
                    "To change a name, an e-mail, or an access level, click Edit on the "
                    "person's row.",
                    [in_row("Tester One", "Edit")],
                ),
                Beat(
                    "A viewer can open screens and download reports, but can't change anything.",
                    [select("Access level", "Viewer", dialog=True)],
                ),
                Beat("Click Save.", [button("Save", dialog=True)]),
            ],
        ),
        Scene(
            "Studies and changes",
            "Admin",
            "/people",
            [
                Beat(
                    "Under Studies, you see each study, its status, and every member with "
                    "their role.",
                    [heading("Studies")],
                ),
                Beat("This list is read-only for you. The Database Programmer changes roles."),
                Beat(
                    "Under Changes, you see every person you added or changed, and when.",
                    [heading("Changes")],
                ),
            ],
        ),
        Scene(
            "Download your reports",
            "Admin",
            "/people",
            [
                Beat("To download a report, click Reports.", [link("Reports")]),
                Beat("Choose the study.", [select("Study", "Demo Study")]),
                Beat(
                    "Then click Download .xlsx next to Audit Log, or User Roles.",
                    [in_row("Audit Log", "Download .xlsx")],
                ),
                Beat("For every detail, see the Admin guide. Thank you for watching."),
            ],
        ),
    ],
)


# -- Database Programmer --------------------------------------------------------------------

PROGRAMMER = Role(
    "database-programmer",
    "Database Programmer",
    "database-programmer",
    for_programmer,
    [
        sign_in(
            "Database Programmer",
            [
                Beat("This video shows the Database Programmer's tasks."),
                Beat(
                    "You give people their roles, build the study's forms, and set up how "
                    "the study runs."
                ),
            ],
        ),
        Scene(
            "Give a person a role",
            "Database Programmer",
            "/tasks",
            [
                Beat("Click Study members.", [link("Study members")]),
                Beat(
                    "Under Add a person, choose the person. The Admin adds people to the tool "
                    "first.",
                    [select("Person", "Tester One")],
                ),
                Beat(
                    "Choose their role in this study.",
                    [select("Role in this study", "Safety Specialist")],
                ),
                Beat("Click Add to the study.", [button("Add to the study")]),
            ],
        ),
        Scene(
            "Build and publish the AE form",
            "Database Programmer",
            "/tasks",
            [
                Beat("Click Study forms.", [link("Study forms")]),
                Beat(
                    "Under Library, find the Adverse event template, and click Use this template.",
                    [
                        click(
                            "**Use this template** on *Adverse event*",
                            lambda p: (
                                p.get_by_role("article", name="Adverse event")
                                .or_(
                                    p.locator("div")
                                    .filter(has=p.get_by_role("heading", name="Adverse event"))
                                    .filter(has=p.get_by_role("button", name="Use this template"))
                                    .last
                                )
                                .get_by_role("button", name="Use this template")
                            ),
                        )
                    ],
                ),
                Beat("Click Create the form.", [button("Create the form")]),
                Beat("On the Build tab you can change, add, or remove fields.", [tab("Build")]),
                Beat("The Preview tab shows the form as people will fill it.", [tab("Preview")]),
                Beat("When it's ready, click Publish version 1.", [button("Publish version 1")]),
                Beat(
                    "Type the reason for this version.",
                    [
                        click(
                            "the reason box in the window",
                            lambda p: p.get_by_role("dialog").last.locator("textarea, input"),
                        ),
                        type_in(
                            "Reason", "First AE form for the Demo Study.", dialog=True, exact=False
                        ),
                    ],
                ),
                Beat(
                    "Then click Publish in the window.",
                    [
                        click(
                            "**Publish** in the window",
                            lambda p: (
                                p.get_by_role("dialog")
                                .last.get_by_role("button")
                                .filter(has_text="Publish")
                            ),
                        )
                    ],
                ),
            ],
        ),
        Scene(
            "Submit the configuration",
            "Database Programmer",
            "/tasks",
            [
                Beat(
                    "Study configuration holds how the study runs. Each tab sets one part.",
                    [link("Study configuration")],
                ),
                Beat(
                    "You change a tab, then click Save to the draft. The draft changes nothing "
                    "until it's approved.",
                    [tab("Flow steps")],
                ),
                Beat("To submit it, open the Go-live check tab.", [tab("Go-live check")]),
                Beat(
                    "Type why this version is needed.",
                    [type_in("Why this version", "First version of the Demo Study's settings.")],
                ),
                Beat(
                    "Click Submit version 1 for approval.",
                    [button("Submit version 1 for approval")],
                ),
                Beat("You can't approve your own version. A second Database Programmer does."),
            ],
        ),
        Scene(
            "Approve another's version",
            "Database Programmer 2",
            "/setup",
            [
                Beat(
                    "Here, Database Programmer 2 opens Study configuration, and the Go-live "
                    "check tab.",
                    [tab("Go-live check")],
                ),
                Beat(
                    "They read the waiting version, and click Approve version 1.",
                    [button("Approve version 1")],
                ),  # fmt: skip
                Beat(
                    "The History tab lists every version, with who submitted and approved it.",
                    [tab("History")],
                ),  # fmt: skip
            ],
        ),
        reports(
            "Database Programmer",
            "User Roles",
            "You can also download the Audit Log of the study's set-up.",
            "Database Programmer",
        ),
    ],
)


# -- Data Manager ---------------------------------------------------------------------------

DATA_MANAGER = Role(
    "data-manager",
    "Data Manager",
    "data-manager",
    lambda demo: demo.publish_ae_form(),
    [
        sign_in(
            "Data Manager",
            [
                Beat("This video shows the Data Manager's tasks."),
                Beat(
                    "You bring in the AE records, complete each AE form, and assign the "
                    "adjudicators."
                ),
            ],
        ),
        Scene(
            "Import the AE records",
            "Data Manager",
            "/tasks",
            [
                Beat("When an AE file is waiting, click AE import.", [link("AE import")]),
                Beat("Click Import queued files.", [button("Import queued files")]),
                Beat(
                    "The result lists every record: the new cases, and any record that isn't "
                    "eligible.",
                    [heading("Import results")],
                ),
                Beat(
                    "Click a record that isn't eligible to see which rule it didn't meet.",
                    [
                        click(
                            "the record that is not eligible",
                            lambda p: p.get_by_role("row").filter(
                                has_text=re.compile("not eligible", re.I)
                            ),
                        )
                    ],
                ),
            ],
        ),
        Scene(
            "Complete the AE form",
            "Data Manager",
            "/tasks",
            [
                Beat("Click Cases.", [link("Cases")]),
                Beat(f"Click the case, {CASE}.", [click(f"**{CASE}**", case_link(CASE))]),
                Beat("Click the AE form tab.", [tab("AE form")]),
                Beat(
                    "Values marked from the EDC are filled in for you. Check them.",
                    [heading("Adverse event")],
                ),
                Beat(
                    "Fill in each required field still empty, such as Action taken with the "
                    "study drug.",
                    [select("Action taken with the study drug")],
                ),
                Beat("Then click Submit the AE form.", [button("Submit the AE form")]),
            ],
        ),
        Scene(
            "Assign the adjudicators",
            "Data Manager",
            "/tasks",
            before=lambda d: (d.site_submits(CASE), d.quality_check(CASE)),
            beats=[
                Beat(
                    "After the site and the Safety Specialist have done their part, you get "
                    "the task, Assign the adjudicators.",
                    [open_task("Assign the adjudicators")],
                ),
                Beat(
                    "Under Choose, pick the two adjudicators. Nobody from the case's own site "
                    "is offered.",
                    [
                        select("Adjudicators", "Adjudicator A"),
                        select("Adjudicators", "Adjudicator B"),
                    ],
                ),
                Beat("Click Add.", [button("Add")]),
                Beat(
                    "Nobody is told until you click Start the reviews.",
                    [button("Start the reviews")],
                ),
                Beat("Both adjudicators now get their blinded review."),
            ],
        ),
        Scene(
            "Use the Dashboard",
            "Data Manager",
            "/tasks",
            [
                Beat("The Dashboard counts your cases at each stage.", [link("Dashboard")]),
                Beat(
                    "Stuck cases and Adjudicator workload help you follow up.",
                    [heading("Adjudicator workload")],
                ),
            ],
        ),
        reports(
            "Data Manager",
            "Master Tracker",
            "You can download all thirteen reports. Each download is recorded in the Audit Log.",
            "Data Manager",
        ),
    ],
)


# -- Site user ------------------------------------------------------------------------------

SITE = Role(
    "site-user",
    "Site user",
    "site-user",
    for_site,
    [
        sign_in(
            "Site user 101",
            [
                Beat("This video shows the site user's tasks."),
                Beat("You upload the case's documents, check the redactions, and sign."),
                Beat("Use only the synthetic sample files. Never upload real patient data."),
            ],
        ),
        Scene(
            "Upload the documents",
            "Site user 101",
            "/tasks",
            [
                Beat(
                    f"In My tasks, find Upload the documents for {CASE}, and click Open.",
                    [open_task(CASE)],
                ),
                Beat(
                    "The shaded line lists the documents the study asks for.",
                    [heading("Upload")],
                ),
                Beat(
                    "Open the sample folder for this case, and drag all its files onto the "
                    "upload area.",
                    [upload(SAMPLES, "the sample folder's files")],
                ),
                Beat(
                    "The tool removes identifiers from each file. A scanned page takes a few "
                    "seconds."
                ),
            ],
        ),
        Scene(
            "Check the redactions",
            "Site user 101",
            f"/cases/{CASE}/documents",
            before=lambda d: d.wait(CASE, "AWAITING_SITE_CONFIRMATION"),
            beats=[
                Beat(
                    "When each file shows Verified, click a file to check it.",
                    [
                        click(
                            "the first file",
                            lambda p: p.get_by_role("button").filter(has_text=re.compile(r"\.pdf")),
                        ),  # fmt: skip
                    ],
                ),
                Beat(
                    "Under Redacted text, each item blacked out is listed. Click one to "
                    "outline it on the page.",
                    [
                        click(
                            "the first redacted item",
                            lambda p: p.get_by_role("button", name=re.compile(r"^Item 1:")),
                        )
                    ],
                ),
                Beat(
                    "Leave an identifier on Keep redacted. If an item isn't one, choose Remove "
                    "redaction, and say why."
                ),
                Beat("Then click Save decisions.", [button("Save decisions")]),
            ],
        ),
        Scene(
            "Sign and submit",
            "Site user 101",
            f"/cases/{CASE}/documents",
            [
                *signing(
                    "Sign and submit",
                    "When every file is Verified, click Sign and submit.",
                ),
                Beat("The case is submitted. Nothing more is needed from you."),
                Beat(
                    "If the Safety Specialist sends a query, it comes back to My tasks. Upload "
                    "what is missing, and sign again."
                ),
            ],
        ),
        reports(
            "Site user 101",
            "Queries",
            "Your reports hold only your own site's cases.",
            "Site user",
        ),
    ],
)


# -- Safety Specialist ----------------------------------------------------------------------

SAFETY = Role(
    "safety-specialist",
    "Safety Specialist",
    "safety-specialist",
    for_safety,
    [
        sign_in(
            "Safety Specialist",
            [
                Beat("This video shows the Safety Specialist's quality check."),
                Beat(
                    "You check the site's documents and the narrative, then pass the case, or "
                    "send a query to the site."
                ),
            ],
        ),
        Scene(
            "Review the quality check",
            "Safety Specialist",
            "/tasks",
            [
                Beat(
                    f"In My tasks, open the quality check for {CASE}. The task says what is "
                    "suggested.",
                    [open_task(CASE)],
                ),
                Beat(
                    "Under Checks, read each result, and the Suggested outcome below them.",
                    [heading("Checks")],
                ),
                Beat(
                    "The AI Suggestion says whether the documents are complete. It's advice only.",
                    [heading("AI Suggestion")],
                ),
                Beat(
                    "Match with the EDC compares each EDC field with what the documents say.",
                    [heading("Match with the EDC")],
                ),
                Beat(
                    "Under Narrative, read the draft. Click a cited page to see it, and edit "
                    "the text if needed.",
                    [heading("Narrative")],
                ),
            ],
        ),
        Scene(
            "Sign the pass and the narrative",
            "Safety Specialist",
            f"/cases/{CASE}/qc",
            [
                Beat(
                    "If the documents are complete, choose Pass under Your decision.",
                    [option(re.compile("^Pass"), "**Pass**")],
                ),
                *signing(
                    "Sign the pass and the narrative",
                    "Click Sign the pass and the narrative.",
                ),
                Beat("The case is ready for adjudication."),
            ],
        ),
        Scene(
            "Send a query to the site",
            "Safety Specialist",
            "/tasks",
            [
                Beat(
                    f"On {QUERY_CASE}, a document is missing, so a query is suggested.",
                    [open_task(QUERY_CASE)],
                ),
                Beat(
                    "Send a query to the site is already chosen, with its reasons and "
                    "message filled in.",
                    [heading("Your decision")],
                ),
                Beat(
                    "Check the message to the site.",
                    [option("Message to the site", "**Message to the site**")],
                ),  # fmt: skip
                *signing("Sign the query"),
                Beat("The case goes back to the site with your message."),
            ],
        ),
        reports(
            "Safety Specialist",
            "Queries",
            "The Queries report lists every query, with its reasons.",
            "Safety Specialist",
        ),
    ],
)


# -- Adjudicator ----------------------------------------------------------------------------

ADJUDICATOR = Role(
    "adjudicator",
    "Adjudicator",
    "adjudicator",
    lambda demo: (to_adjudication(demo), demo.review(CASE, "Adjudicator A")),
    [
        sign_in(
            "Adjudicator B",
            [
                Beat("This video shows an adjudicator's review."),
                Beat(
                    "Your review is independent and blind: you never see another "
                    "adjudicator's answers."
                ),
            ],
        ),
        Scene(
            "Read the case",
            "Adjudicator B",
            "/tasks",
            [
                Beat(
                    "In My tasks, open Your independent review.",
                    [open_task("independent review")],
                ),
                Beat("At the top, the AE form is read-only.", [heading("AE form")]),
                Beat(
                    "Under Dossier and narrative, page through the dossier.",
                    [heading("Dossier and narrative")],
                ),
                Beat(
                    "Click a page number to turn the page.",
                    [click("page **2**", lambda p: p.get_by_role("button", name="2", exact=True))],
                ),
                Beat(
                    "On the right is the narrative, signed at the quality check. Each statement "
                    "cites a dossier page.",
                    [heading("Narrative, signed at the Quality Check")],
                ),
            ],
        ),
        Scene(
            "Answer and sign",
            "Adjudicator B",
            f"/cases/{CASE}/review",
            [
                Beat("The form is under Event adjudication.", [heading("Event adjudication")]),
                Beat(
                    "Is the event confirmed? Choose Yes. More questions appear.",
                    [choose("Is the reported event confirmed?", "Yes")],
                ),
                Beat(
                    "Choose the classification, and the seriousness.",
                    [
                        choose("Event classification", "Myocardial infarction"),
                        choose("Seriousness", "Serious"),
                    ],
                ),  # fmt: skip
                Beat(
                    "Enter the onset date.",
                    [date_in("Onset date", "2026-03-14", "14 Mar 2026")],
                ),
                Beat(
                    "Answer whether it's related to the study drug, and to the device.",
                    [
                        choose("Related to the study drug?", "Not related"),
                        choose("Related to the study device?", "Not applicable (no device)"),
                    ],
                ),  # fmt: skip
                Beat(
                    "Write your rationale, citing the dossier pages.",
                    [
                        type_in(
                            "Rationale",
                            "Chest pain, raised troponin and ST changes [dossier p. 2].",
                            exact=False,
                        )
                    ],
                ),  # fmt: skip
                Beat("To finish later, you can click Save draft."),
                *signing("Sign my review"),
                Beat(
                    "When both reviews are signed, the tool compares them. If they disagree, "
                    "Adjudicator 3 gets only the disputed questions."
                ),
                Beat(
                    "If the dossier isn't enough, Ask for more data sends the site a query instead."
                ),
            ],
        ),
        reports(
            "Adjudicator B",
            "Task Assignment",
            "It lists only your own tasks.",
            "Adjudicator",
        ),
    ],
)


# -- CEC Coordinator ------------------------------------------------------------------------

COORDINATOR = Role(
    "cec-coordinator",
    "CEC Coordinator",
    "cec-coordinator",
    to_meeting,
    [
        sign_in(
            "CEC Coordinator",
            [
                Beat("This video shows the CEC Coordinator's tasks."),
                Beat(
                    "When two reviews and Adjudicator 3 leave a question open, you record the "
                    "committee's meeting."
                ),
            ],
        ),
        Scene(
            "Prepare the meeting",
            "CEC Coordinator",
            "/tasks",
            [
                Beat("In My tasks, open the committee task.", [open_task(CASE)]),
                Beat(
                    "Open questions lists each question still open, with every adjudicator's "
                    "answer.",
                    [heading("Open questions")],
                ),
                Beat(
                    "Click Show the rationales to read why each answered as they did.",
                    [button("Show the rationales")],
                ),
                Beat("Share the case and its open questions with the committee for its meeting."),
            ],
        ),
        Scene(
            "Record the meeting",
            "CEC Coordinator",
            f"/cases/{CASE}/committee",
            [
                Beat(
                    "After the meeting, check the date. Every member is listed as an attendee; "
                    "remove anyone who wasn't there.",
                    [heading("Record the meeting")],
                ),
                Beat(
                    "Write a summary of the discussion.",
                    [
                        type_in(
                            "Summary of the discussion",
                            "The committee agreed the event is not related to the study drug.",
                            exact=False,
                        )
                    ],
                ),  # fmt: skip
                Beat(
                    "Choose the committee's decision on each open question.",
                    [choose("Decision: Related to the study drug?", "Not related")],
                ),
                Beat(
                    "Click Record the meeting. The Chair then signs the consensus.",
                    [
                        click(
                            "**Record the meeting**",
                            lambda p: p.get_by_role("button", name="Record the meeting").last,
                        )
                    ],
                ),
            ],
        ),
        Scene(
            "Follow the outcome",
            "CEC Coordinator",
            f"/cases/{CASE}/outcome",
            before=meeting_done,
            beats=[
                Beat(
                    "Once the Chair signs it off, the outcome is exported to the EDC, and the "
                    "case is closed.",
                    [heading("Outcome")],
                ),
                Beat(
                    "To adjudicate a closed case again, open its Assignments tab.",
                    [tab("Assignments")],
                ),
                Beat(
                    "Under Re-adjudicate, type the reason.",
                    [type_in("Reason", "New information from the site.", exact=False)],
                ),
                *signing("Sign and start re-adjudication"),
                Beat("Round two starts, with the same adjudicators."),
                Beat(
                    "The Case record tab lists every step, with who did it and when.",
                    [tab("Case record")],
                ),  # fmt: skip
            ],
        ),
        reports(
            "CEC Coordinator",
            "Latest Adjudication Outcome",
            "You can also download the trackers, the other outcome reports, and the queries.",
            "CEC Coordinator",
        ),
    ],
)


# -- Committee Chair ------------------------------------------------------------------------

CHAIR = Role(
    "committee-chair",
    "Committee Chair",
    "committee-chair",
    to_chair,
    [
        sign_in(
            "Adjudicator A",
            [
                Beat("This video shows the committee Chair's two tasks."),
                Beat("You sign the committee's consensus, and you sign off every outcome."),
                Beat("In this test round, the Chair is Adjudicator A."),
            ],
        ),
        Scene(
            "Sign the committee's consensus",
            "Adjudicator A",
            "/tasks",
            [
                Beat(
                    "In My tasks, open Sign the committee's consensus.",
                    [open_task("Sign the committee's consensus")],
                ),
                Beat(
                    "The Committee tab shows the open question, and each adjudicator's answer.",
                    [heading("Open questions")],
                ),
                Beat(
                    "Under Recorded meeting, check the date, the attendees, the summary, "
                    "and the decision.",
                    [heading("Recorded meeting")],
                ),
                Beat(
                    "If anything is wrong, don't sign. Ask the CEC Coordinator to record the "
                    "meeting again."
                ),
                *signing("Sign the consensus", "If it's right, click Sign the consensus."),
            ],
        ),
        Scene(
            "Sign off the outcome",
            "Adjudicator A",
            "/tasks",
            before=lambda d: d.wait(CASE, "OUTCOME"),
            beats=[
                Beat(
                    "Then the outcome waits for you. Open Sign off the outcome.",
                    [open_task("Sign off the outcome")],
                ),
                Beat(
                    "Outcome for sign-off shows each question, its final answer, and what "
                    "decided it.",
                    [heading("Outcome for sign-off")],
                ),
                Beat(
                    "Check that every review is signed, and look at what the site submitted.",
                    [heading("What the site submitted")],
                ),
                *signing("Sign off the outcome"),
                Beat(
                    "A green note at the top confirms your sign-off.",
                    [show("the green note", top_note)],
                ),
                Beat(
                    "The tool then exports the outcome to the EDC. The case closes within about "
                    "a minute."
                ),
            ],
        ),
        reports(
            "Adjudicator A",
            "Task Assignment",
            "It lists your own tasks, including your sign-offs.",
            "Committee Chair",
        ),
    ],
)


ROLES = {
    r.slug: r
    for r in [ADMIN, PROGRAMMER, DATA_MANAGER, SITE, SAFETY, ADJUDICATOR, COORDINATOR, CHAIR]
}
