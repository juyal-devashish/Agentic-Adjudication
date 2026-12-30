"""What people may do, defined once (plan P-62, P-65, P-74, P-75).

Two things decide it (Nirav Darji, 30 Dec 2026; P-75):

- **An access level for the tool**, given by the Admin to each person: a *study manager*
  creates studies and edits their details, a *study editor* works inside a study (edits
  data, uploads files), a *viewer* only reads. The level caps the study role: a viewer is
  refused every change, whatever their role (`may_change`), in the app's API and in the
  Agent's tools alike.
- **A role in each study**, given by the study's Database Programmer: the role decides what
  the person sees and does there. Only the Database Programmer adds people to a study and
  gives them a role and a site; the Database Programmer also edits and approves the study's
  configuration (CFG-02: a second Database Programmer approves) and builds its forms.

The **Admin** is the tool's administrator, a flag on the person (`tool_admin` in
users.yaml), not a study role: adds people to the tool, gives them an access level and
sees every study with its status and members. The Admin gives no study role and opens no
study's configuration. Its old role id, `study_admin`, still replays from existing
registers but grants nothing and makes no one a member (`RETIRED_ROLES`).

To change the split, change a role's set in `PERMISSIONS` or the levels below: no access
check anywhere else names a role or a level.
"""

from __future__ import annotations

from typing import Any

BUILD_FORMS = "build_forms"  # build, edit and publish the study's forms (P-62, P-66)
MANAGE_STUDY = "manage_study"  # members, roles, sites, configuration and its approval

PERMISSIONS: dict[str, frozenset[str]] = {
    "database_programmer": frozenset({BUILD_FORMS, MANAGE_STUDY}),
}
RETIRED_ROLES = frozenset({"study_admin"})  # P-75: the Admin is no longer a study role

# The tool's access levels (P-75), most to least
STUDY_MANAGER, EDITOR, VIEWER = "study_manager", "editor", "viewer"
ACCESS_WORDS = {STUDY_MANAGER: "Study manager", EDITOR: "Study editor", VIEWER: "Viewer"}
DEFAULT_ACCESS = EDITOR


def may(role: str, permission: str) -> bool:
    return permission in PERMISSIONS.get(role, frozenset())


def permissions(role: str) -> list[str]:
    return sorted(PERMISSIONS.get(role, frozenset()))


def sees_cases(role: str) -> bool:
    """The set-up roles see no case and no clinical content (P-62)."""
    return role not in PERMISSIONS


def access_of(person: dict[str, Any] | None) -> str:
    """A person's access level; someone given none is a study editor."""
    level = (person or {}).get("access") or DEFAULT_ACCESS
    return level if level in ACCESS_WORDS else DEFAULT_ACCESS


def may_change(person: dict[str, Any] | None) -> bool:
    """Anything but reading: refused to a viewer (P-75)."""
    return access_of(person) != VIEWER


def may_manage_studies(person: dict[str, Any] | None) -> bool:
    """Create a study and edit a study's details: a study manager (P-75)."""
    return access_of(person) == STUDY_MANAGER


def is_tool_admin(person: dict[str, Any] | None) -> bool:
    return bool((person or {}).get("tool_admin"))
