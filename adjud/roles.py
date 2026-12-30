"""What the set-up roles may do, defined once (plan P-62, P-65, P-74).

The two set-up roles split the work (Nirav Darji, 30 Dec 2026; P-74):

- The **Admin** (role id `study_admin`, kept so existing registers still replay) is the
  tool's administrator: people's profiles and their role in every study. The Admin also
  approves or rejects a study configuration version (CFG-02), so one Database Programmer
  can still have a second approver.
- The **Database Programmer** is the study administrator: creates studies, gives people
  access to a study (adds and removes members), edits the study's details and
  configuration, and builds its forms.

Membership of a study still decides where a person may act, except for managing people:
an Admin of any study manages people across the tool (`StudyStore.is_admin`). To change
the split, change a role's set in `PERMISSIONS`: no access check anywhere else names
either role. A study's settings live in `data/config/<STUDY>/` and are edited there.
"""

from __future__ import annotations

BUILD_FORMS = "build_forms"  # build, edit and publish the study's forms (P-62, P-66)
MANAGE_STUDY = "manage_study"  # create studies; a study's details, members, configuration
MANAGE_PEOPLE = "manage_people"  # people's profiles and their role in every study (P-74)
APPROVE_CONFIG = "approve_config"  # approve or reject a configuration version (CFG-02)

PERMISSIONS: dict[str, frozenset[str]] = {
    "study_admin": frozenset({MANAGE_PEOPLE, APPROVE_CONFIG}),
    "database_programmer": frozenset({BUILD_FORMS, MANAGE_STUDY, APPROVE_CONFIG}),
}


def may(role: str, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, frozenset())


def permissions(role: str) -> list[str]:
    return sorted(PERMISSIONS.get(role, frozenset()))


def sees_cases(role: str) -> bool:
    """The set-up roles see no case and no clinical content (P-62)."""
    return role not in PERMISSIONS
