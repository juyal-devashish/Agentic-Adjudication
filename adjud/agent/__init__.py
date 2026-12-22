"""The Agent's parts that do not depend on the chat it answers in (plan P-58, P-71).

    workspace.py  Tasks, cases, status and the data manager's import, for one person in
                  one study; the web app's Tasks read it too
    tools.py      the Agent's tools, one toolbox per role, scoped to that person's cases
    phi_gate.py   the check for identifiers on everything the Agent posts (Q17)

The Agent in Microsoft Teams (`adjud.teams_app`, ADR 0011) is built on them.
"""
