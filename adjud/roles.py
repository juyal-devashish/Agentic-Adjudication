"""What the study set-up roles may do, defined once (plan P-62, P-65).

The Database Programmer has exactly the Study Administrator's access until the team decides
how to split the two (Nirav Darji, 14 Dec 2026). To split them, change a role's set in
`PERMISSIONS`: no access check anywhere else names either role.

Their access: the study forms (builder and library), and the study itself: its details and
who is a member in which role (P-67). Both are per study: a person holds these permissions
in the studies where their membership gives them a set-up role. A study's settings live in
`data/config/<STUDY>/` and are edited there.
"""

from __future__ import annotations

BUILD_FORMS = "build_forms"  # build, edit and publish the study's forms (P-62, P-66)
MANAGE_STUDY = "manage_study"  # the study's details and members; create studies (P-67)

STUDY_SETUP = frozenset({BUILD_FORMS, MANAGE_STUDY})

PERMISSIONS: dict[str, frozenset[str]] = {
    "study_admin": STUDY_SETUP,
    "database_programmer": STUDY_SETUP,
}


def may(role: str, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, frozenset())


def permissions(role: str) -> list[str]:
    return sorted(PERMISSIONS.get(role, frozenset()))


def sees_cases(role: str) -> bool:
    """The set-up roles see no case and no clinical content (P-62)."""
    return role not in PERMISSIONS
