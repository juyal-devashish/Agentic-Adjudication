"""What the study set-up roles may do, defined once (plan P-62, P-65).

The Database Programmer has exactly the Study Administrator's access until the team decides
how to split the two (Nirav Darji, 14 Dec 2026). To split them, change a role's set in
`PERMISSIONS`: no access check anywhere else names either role.

Today their access is the AE form builder and library. The other set-up work Nirav named
(adjudication and safety assessment forms, each study's flow, site users and settings) has
no screen yet; those live in `data/config/` and are edited there.
"""

from __future__ import annotations

BUILD_FORMS = "build_forms"  # build, edit and publish the study's AE forms (P-62)

STUDY_SETUP = frozenset({BUILD_FORMS})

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
