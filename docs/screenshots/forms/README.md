# Forms: one click to open, questions left and answers right

Before and after the fixes for two issues from Nirav's review on 16 Dec 2026. All data is synthetic: the demo cases with the generic templates from the form library.

1. **Open the AE form on one click.** The link on the case cover changed the tab, but the form opened below the cover and the page did not move. For the Data Manager, the AE form is already the open tab, so nothing visible changed at all. Now one click brings the form into view, whichever tab was open. The shots show the window right after one click, at 1280 × 650 (01).
   The exact symptom reported, that a second click opens the form, was not reproduced: on the old build a second click did nothing visible either. The likely reading is that the form appeared once the page was scrolled. If it happens again, note the link, the role and the address used.
2. **A standard form layout.** Each question is now one row: the label, required marker and help on the left, and the answer on the right. Long text takes the whole width. On a phone the rows stack (`-narrow` shots).

| # | Screen | Who sees it |
|---|---|---|
| 01 | Case cover, right after one click on *Open the AE form* | Data Manager |
| 02, 03 | AE form, desktop and phone | Data Manager |
| 04, 05 | Adjudication form in the review, desktop and phone | Adjudicator |
| 06, 07 | Committee meeting form, desktop and phone | CEC Coordinator |
| 08, 09 | Form builder preview, AE form, desktop and phone | Study Administrator, Database Programmer |
| 10 | Form builder preview, adjudication form | Study Administrator, Database Programmer |
| 11 | Form builder preview, safety assessment form (no screen fills it in yet, so the preview is the only place it renders) | Study Administrator, Database Programmer |

The read-only AE form, as the Safety Specialist and the adjudicators see it, already showed labels on the left and values on the right, and is unchanged. The AE form summary on the case cover is a compact fact sheet, not a form, and is also unchanged.
