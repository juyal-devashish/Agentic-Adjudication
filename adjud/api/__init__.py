"""The web app's API (P-61): a thin HTTP layer over the adjud package for the React app in
`web/`. Every route calls one existing workflow function as the signed-in person; the
workflow, the store and the audit trail are unchanged. Demo sign-in only: it refuses to
start with APP_ENV=production."""
