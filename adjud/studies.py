"""Studies, and who works on each in which role (plan P-67; docs/study-setup-options.md).

One platform, many studies. The register `data/studies/studies.jsonl` is hash-chained and
append-only: who created a study, changed its details, and added, changed or removed a
member, when (AUD-03). The studies and their members are a replay of it; nothing else holds
them.

A person is an identity in `data/config/users.yaml` (name, e-mail, password hash, access
level) or one the Admin added (`person.added`); the Admin's changes to a name, an e-mail
or an access level are `person.updated` entries in the same register, applied over
users.yaml by `identities` (P-74, P-75). What they may do in a study comes from their
membership of it, which only the study's Database Programmer gives: its role, and for a
site user the site, for an adjudicator whether they chair the committee. A person can hold
different roles in different studies (production requirements §4) and sees nothing of a
study they are not a member of.

Before P-67 a data folder had one study, DEMO01, and users.yaml gave each person one role.
`migrate` records that study as the "Demo Study", with those roles as its members; no case log
changes. Until it has run (tests, old tools), the register reads as that study with those
members, without writing anything.

A study's settings are its configuration folder, `data/config/<STUDY>/`. A new study starts
from a copy of another study's folder; changing settings stays a configuration change
(CFG-01 wants a second approver), not a screen.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, field_validator, model_validator

from adjud import roles
from adjud.chain import ChainedLog
from adjud.events import Clock, utc_now
from adjud.paths import DataPaths
from adjud.wording import WEB_ROLE_NAMES

Record = dict[str, Any]

# Letters and digits only: a case ID is "<study>-0001", so a hyphen would make one study's
# cases look like another's.
STUDY_ID_RE = re.compile(r"^[A-Z][A-Z0-9]{1,11}$")
LEGACY_STUDY = "DEMO01"  # the one study before P-67
LEGACY_DETAILS = {"id": LEGACY_STUDY, "name": "Demo Study", "protocol_number": "DEMO-001",
                  "sponsor": "Synthetic Sponsor", "status": "active"}  # fmt: skip
MIGRATION = "system:migration"
StudyStatus = Literal["setup", "active", "closed"]
STATUS_WORDS = {"setup": "Being set up", "active": "Active", "closed": "Closed"}
ROLES = tuple(r for r in WEB_ROLE_NAMES if r not in roles.RETIRED_ROLES)  # can be given
PERSON_ID_RE = re.compile(r"^[a-z][a-z0-9._-]{2,39}$")
NOT_COPIED = ("ai_replays",)  # recorded AI answers belong to the study they were made for


class StudyRefused(Exception):
    """A study change that cannot be made, with a sentence a person can act on."""


class StudyDetails(BaseModel):
    name: str
    protocol_number: str
    sponsor: str
    status: StudyStatus = "setup"

    @field_validator("name", "protocol_number", "sponsor")
    @classmethod
    def _filled(cls, v: str, info: Any) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError(f"enter the study's {info.field_name.replace('_', ' ')}")
        if len(v) > 80:
            raise ValueError(f"the {info.field_name.replace('_', ' ')} is at most 80 characters")
        return v


class Study(StudyDetails):
    id: str
    created_at: str
    created_by: str
    settings_from: str | None = None

    @property
    def status_words(self) -> str:
        return STATUS_WORDS[self.status]


class Membership(BaseModel):
    user: str
    role: str
    site: str | None = None  # a site user's site
    chair: bool = False  # an adjudicator who chairs the committee

    @field_validator("role")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in ROLES and v not in roles.RETIRED_ROLES:  # a retired one still replays
            raise ValueError(f"there is no role {v!r}")
        return v

    @model_validator(mode="after")
    def _fits_role(self) -> Membership:
        if self.role == "site":
            if not (self.site or "").strip():
                raise ValueError("a site user needs a site")
            self.site = str(self.site).strip()
        else:
            self.site = None
        if self.role != "adjudicator":
            self.chair = False
        return self


def study_of(case_id: str) -> str:
    """'DEMO01-0001' -> 'DEMO01'."""
    return case_id.rsplit("-", 1)[0]


def entry_study(rec: Record) -> str | None:
    """The study a register entry is about (study.created holds the whole study); None for
    a change to a person's profile, which belongs to no study."""
    s = rec["data"].get("study")
    return s["id"] if isinstance(s, dict) else s


PROFILE_FIELDS = ("name", "email", "access")  # what the Admin may change (P-74, P-75)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Profile(BaseModel):
    name: str
    email: str
    access: str = roles.DEFAULT_ACCESS

    @field_validator("access")
    @classmethod
    def _level(cls, v: str) -> str:
        if v not in roles.ACCESS_WORDS:
            raise ValueError("choose an access level: study manager, study editor or viewer")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("enter the person's name")
        if len(v) > 80:
            raise ValueError("the name is at most 80 characters")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip()
        if not EMAIL_RE.match(v) or len(v) > 120:
            raise ValueError("enter an e-mail address such as name@example.com")
        return v


def identities(config_dir: Path) -> list[dict[str, Any]]:
    """Everyone in users.yaml, then everyone the Admin added, with the Admin's changes from
    the study register of the same data folder (config_dir is `<data>/config`) applied in
    order. Each has an access level (users.yaml may leave it out: a study editor)."""
    users = yaml.safe_load((Path(config_dir) / "users.yaml").read_text())["users"]
    users = [{**u, "access": roles.access_of(u)} for u in users]
    log = ChainedLog(Path(config_dir).parent / "studies" / "studies.jsonl")
    if not log.path.exists():
        return users
    by_id = {u["id"]: u for u in users}
    for rec in log.records():
        if rec["type"] == "person.added":
            p = rec["data"]["person"]
            by_id.setdefault(p["id"], {**p, "added_at": rec["at"], "added_by": rec["actor"]})
        elif rec["type"] == "person.updated" and rec["data"]["person"] in by_id:
            u = by_id[rec["data"]["person"]]
            u.update({k: v[1] for k, v in rec["data"]["changes"].items()})
    return list(by_id.values())


def identity(config_dir: Path, user: str) -> dict[str, Any] | None:
    return next((u for u in identities(config_dir) if u["id"] == user), None)


FIELD_WORDS = {"name": "name", "email": "e-mail", "access": "access level"}


def _value(field: str, v: Any) -> str:
    return roles.ACCESS_WORDS.get(v, str(v)) if field == "access" else str(v)


def entry_words(rec: Record, names: dict[str, str]) -> dict[str, str]:
    """One register entry as the study's audit trail shows it."""
    d, t = rec["data"], rec["type"]
    role = WEB_ROLE_NAMES

    def member(m: Record) -> str:
        extra = [f"site {m['site']}"] if m.get("site") else []
        extra += ["committee Chair"] if m.get("chair") else []
        words = role.get(m["role"], m["role"])
        return f"{words} ({', '.join(extra)})" if extra else words

    if t == "study.created":
        source = d.get("settings_from")
        what = ("Recorded the study that was in the data folder (P-67)" if d.get("migrated")
                else f"Created the study, settings copied from {source}")  # fmt: skip
    elif t == "study.updated":
        what = "Changed " + "; ".join(
            f"{k.replace('_', ' ')} from {STATUS_WORDS.get(a, a)} to {STATUS_WORDS.get(b, b)}"
            for k, (a, b) in d["changes"].items()
        )
    elif t == "member.added":
        m = d["member"]
        what = f"Added {names.get(m['user'], m['user'])} as {member(m)}"
    elif t == "member.changed":
        m = d["member"]
        what = f"Changed {names.get(m['user'], m['user'])} from {member(d['was'])} to {member(m)}"
    elif t == "member.removed":
        what = f"Removed {names.get(d['user'], d['user'])} (was {member(d['was'])})"
    elif t == "person.added":
        p = d["person"]
        level = roles.ACCESS_WORDS.get(p.get("access", ""), p.get("access"))
        what = f"Added {p['name']} ({p['id']}) to the tool with {level} access"
    elif t == "person.updated":
        what = f"Changed {names.get(d['person'], d['person'])}'s " + "; ".join(
            f"{FIELD_WORDS[k]} from {_value(k, d['changes'][k][0])} "
            f"to {_value(k, d['changes'][k][1])}"
            for k in PROFILE_FIELDS
            if k in d["changes"]
        )
    else:
        what = t
    who = "System" if rec["actor"] == MIGRATION else names.get(rec["actor"], rec["actor"])
    return {"at": rec["at"], "who": who, "what": what, "study": entry_study(rec)}


def legacy_members(config_dir: Path) -> list[Membership]:
    """users.yaml's roles, as they were before P-67: the Demo Study's first members. The
    Admin, who holds no study role (P-75), is none of them."""
    return [Membership(user=u["id"], role=u["role"], site=u.get("site"),
                       chair=bool(u.get("chair"))) for u in identities(config_dir)
            if u.get("role") in ROLES]  # fmt: skip


def _error(exc: Exception) -> str:
    """A Pydantic error as one sentence."""
    errs = getattr(exc, "errors", None)
    if callable(errs):
        text = "; ".join(str(e["msg"]).removeprefix("Value error, ") for e in errs())
    else:
        text = str(exc)
    return text[:1].upper() + text[1:] + "."


@dataclass
class Register:
    """The studies and their members, replayed from the hash-chained log."""

    studies: dict[str, Study] = field(default_factory=dict)
    members: dict[str, dict[str, Membership]] = field(default_factory=dict)

    @classmethod
    def replay(cls, records: list[Record]) -> Register:
        reg = cls()
        for rec in records:
            d = rec["data"]
            if rec["type"] == "study.created":
                s = Study(**d["study"], created_at=rec["at"], created_by=rec["actor"],
                          settings_from=d.get("settings_from"))  # fmt: skip
                reg.studies[s.id] = s
                reg.members[s.id] = {}
            elif rec["type"] == "study.updated":
                s = reg.studies[d["study"]]
                reg.studies[s.id] = s.model_copy(update={k: v[1] for k, v in d["changes"].items()})
            elif rec["type"] in ("member.added", "member.changed"):
                m = Membership(**d["member"])
                if m.role in roles.RETIRED_ROLES:  # the Admin of P-74: no longer a member
                    reg.members[d["study"]].pop(m.user, None)
                else:
                    reg.members[d["study"]][m.user] = m
            elif rec["type"] == "member.removed":
                reg.members[d["study"]].pop(d["user"], None)
        return reg

    def managers(self, study: str) -> list[str]:
        return [u for u, m in self.members.get(study, {}).items()
                if roles.may(m.role, roles.MANAGE_STUDY)]  # fmt: skip


@dataclass
class StudyStore:
    paths: DataPaths
    clock: Clock = utc_now

    @property
    def log(self) -> ChainedLog:
        return ChainedLog(self.paths.root / "studies" / "studies.jsonl", clock=self.clock)

    def exists(self) -> bool:
        return self.log.path.exists()

    def entries(self, study: str | None = None) -> list[Record]:
        recs = self.log.records() if self.exists() else []
        return recs if study is None else [r for r in recs if entry_study(r) == study]

    def register(self) -> Register:
        return Register.replay(self.entries()) if self.exists() else self._legacy()

    def _legacy(self) -> Register:
        """Before `migrate`: the folder's one study with users.yaml's roles, not written."""
        reg = Register()
        if self._has_legacy():
            reg.studies[LEGACY_STUDY] = Study(**LEGACY_DETAILS, created_at="",
                                              created_by=MIGRATION)  # fmt: skip
            reg.members[LEGACY_STUDY] = {m.user: m for m in legacy_members(self.paths.config)}
        return reg

    def _has_legacy(self) -> bool:
        return (self.paths.study_config(LEGACY_STUDY) / "study.yaml").exists() and (
            self.paths.config / "users.yaml"
        ).exists()

    # --- reads ------------------------------------------------------------------------------

    def studies(self) -> dict[str, Study]:
        return self.register().studies

    def study(self, study: str) -> Study:
        found = self.studies().get(study)
        if found is None:
            raise StudyRefused(f"There is no study {study}.")
        return found

    def members(self, study: str) -> dict[str, Membership]:
        return self.register().members.get(study, {})

    def memberships(self, user: str) -> list[tuple[Study, Membership]]:
        """The studies this person belongs to, in the order they were created."""
        reg = self.register()
        return [(s, reg.members[s.id][user]) for s in reg.studies.values()
                if user in reg.members.get(s.id, {})]  # fmt: skip

    def person(self, user: str) -> dict[str, Any] | None:
        return identity(self.paths.config, user)

    def may_create(self, user: str) -> bool:
        """Who may create a study: a study manager who is a Database Programmer of a study,
        whose settings the new study copies (P-74, P-75)."""
        return roles.may_manage_studies(self.person(user)) and any(
            roles.may(m.role, roles.MANAGE_STUDY) for _, m in self.memberships(user)
        )

    def is_admin(self, user: str) -> bool:
        """The tool's Admin (P-75): a flag on the person, not a study role."""
        return roles.is_tool_admin(self.person(user))

    def inbox_study(self) -> str | None:
        """The study whose AE files arrive in the data folder's own `inbox/`: the first one
        registered (the Demo Study). Every later study has `inbox/<STUDY>/`."""
        return next(iter(self.studies()), None)

    # --- writes -----------------------------------------------------------------------------

    def _append(self, type_: str, actor: str, data: Record,
                validate: Any = None) -> Record:  # fmt: skip
        return self.log.append({"type": type_, "actor": actor, "data": data}, validate=validate)

    def migrate(self) -> bool:
        """Record the data folder's one study as the Demo Study, its members being the
        people of users.yaml in their roles; once (False when the register already exists
        or there is no study to record)."""
        if self.exists() or not self._has_legacy():
            return False

        def empty(prior: list[Record]) -> None:
            if prior:
                raise StudyRefused("The study register already exists.")

        try:
            self._append("study.created", MIGRATION,
                         {"study": LEGACY_DETAILS, "migrated": True}, validate=empty)  # fmt: skip
        except StudyRefused:
            return False  # another process migrated first
        for m in legacy_members(self.paths.config):
            self._append("member.added", MIGRATION, {"study": LEGACY_STUDY,
                                                     "member": m.model_dump()})  # fmt: skip
        return True

    def create(self, actor: str, study_id: str, details: Record, settings_from: str) -> Study:
        """A new study, its settings copied from another study's configuration folder; the
        person creating it becomes a member in the set-up role they hold in that study."""
        study_id = study_id.strip().upper()
        if not STUDY_ID_RE.match(study_id):
            raise StudyRefused(
                "A study code is 2 to 12 capital letters and digits, starting with a letter "
                "(no spaces or hyphens), for example CARD02."
            )
        try:
            d = StudyDetails(**details)
        except ValueError as exc:
            raise StudyRefused(_error(exc)) from exc
        source = self.members(settings_from).get(actor)
        if source is None or not roles.may(source.role, roles.MANAGE_STUDY):
            raise StudyRefused(
                "Only a Database Programmer of a study can create a study from its settings."
            )
        self._study_manager(actor)
        if study_id in self.studies() or self.paths.study_config(study_id).exists():
            raise StudyRefused(f"There is already a study {study_id}.")

        def new(prior: list[Record]) -> None:
            if study_id in Register.replay(prior).studies:
                raise StudyRefused(f"There is already a study {study_id}.")

        self._copy_settings(settings_from, study_id)
        self._append("study.created", actor,
                     {"study": {"id": study_id, **d.model_dump()},
                      "settings_from": settings_from}, validate=new)  # fmt: skip
        me = Membership(user=actor, role=source.role)
        self._append("member.added", actor, {"study": study_id, "member": me.model_dump()})
        return self.study(study_id)

    def _copy_settings(self, source: str, target: str) -> None:
        """Copy the configuration folder, naming the new study where the old one was named
        (study.yaml, the de-identification allow-list, the rule set's name)."""
        src, dest = self.paths.study_config(source), self.paths.study_config(target)
        if not (src / "study.yaml").exists():
            raise StudyRefused(f"Study {source} has no settings to copy.")
        tmp = dest.with_name(f".{target}.tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(src, tmp, ignore=shutil.ignore_patterns(*NOT_COPIED))
        for f in tmp.rglob("*.yaml"):
            f.write_text(re.sub(rf"\b{re.escape(source)}\b", target, f.read_text()))
        tmp.rename(dest)

    def update(self, actor: str, study_id: str, details: Record) -> Study:
        self._manager(actor, study_id)
        self._study_manager(actor)
        current = self.study(study_id)
        try:
            d = StudyDetails(**{**current.model_dump(include=set(StudyDetails.model_fields)),
                                **details})  # fmt: skip
        except ValueError as exc:
            raise StudyRefused(_error(exc)) from exc
        changes = {k: [getattr(current, k), v] for k, v in d.model_dump().items()
                   if getattr(current, k) != v}  # fmt: skip
        if not changes:
            raise StudyRefused("Nothing has changed.")
        self._append("study.updated", actor, {"study": study_id, "changes": changes})
        return self.study(study_id)

    def add_member(self, actor: str, study_id: str, member: Record) -> Membership:
        self._manager(actor, study_id)
        m = self._membership(study_id, member)
        who = self.person(m.user)
        if who is None:
            raise StudyRefused(f"There is no person {m.user}.")
        if roles.is_tool_admin(who):
            raise StudyRefused("The Admin manages the tool and holds no role in a study.")

        def absent(prior: list[Record]) -> None:
            if m.user in Register.replay(prior).members.get(study_id, {}):
                raise StudyRefused("That person is already a member of this study.")

        self._append("member.added", actor,
                     {"study": study_id, "member": m.model_dump()}, validate=absent)  # fmt: skip
        return m

    def change_member(self, actor: str, study_id: str, member: Record) -> Membership:
        """A member's role (site, chair) in a study: the study's Database Programmer's step,
        and theirs only (P-75)."""
        self._manager(actor, study_id)
        m = self._membership(study_id, member)
        was = self.members(study_id).get(m.user)
        if was is None:
            raise StudyRefused("That person is not a member of this study.")
        if was == m:
            raise StudyRefused("Nothing has changed.")
        self._keeps_a_manager(study_id, m.user, m.role)
        self._append("member.changed", actor, {"study": study_id, "member": m.model_dump(),
                                               "was": was.model_dump()})  # fmt: skip
        return m

    def remove_member(self, actor: str, study_id: str, user: str) -> None:
        self._manager(actor, study_id)
        was = self.members(study_id).get(user)
        if was is None:
            raise StudyRefused("That person is not a member of this study.")
        self._keeps_a_manager(study_id, user, None)
        self._append("member.removed", actor,
                     {"study": study_id, "user": user, "was": was.model_dump()})  # fmt: skip

    def add_person(self, actor: str, user: str, details: Record) -> Record:
        """The Admin adds a person to the tool with an access level (P-75). They sign in
        with the demo password and hold no study role until a study's Database Programmer
        gives them one."""
        self._admin(actor)
        user = user.strip().lower()
        if not PERSON_ID_RE.match(user):
            raise StudyRefused(
                "A user ID is 3 to 40 small letters, digits, dots, hyphens or underscores, "
                "starting with a letter, for example dm.kim."
            )
        unknown = set(details) - set(PROFILE_FIELDS)
        if unknown:
            raise StudyRefused(
                f"Only a name, an e-mail and an access level, not {sorted(unknown)}."
            )
        try:
            p = Profile(**details)
        except ValueError as exc:
            raise StudyRefused(_error(exc)) from exc
        everyone = identities(self.paths.config)
        if any(u["id"] == user for u in everyone):
            raise StudyRefused(f"There is already a person {user}.")
        demo_hash = next(u["password_hash"] for u in everyone if u.get("password_hash"))

        def new(prior: list[Record]) -> None:
            if any(r["type"] == "person.added" and r["data"]["person"]["id"] == user
                   for r in prior):  # fmt: skip
                raise StudyRefused(f"There is already a person {user}.")

        person = {"id": user, **p.model_dump(), "password_hash": demo_hash}
        self._append("person.added", actor, {"person": person}, validate=new)
        return person

    def update_person(self, actor: str, user: str, changes: Record) -> Record:
        """The Admin changes a person's name, e-mail or access level (P-74, P-75). The
        password and the person's id stay as they are; a study role is the Database
        Programmer's (change_member)."""
        self._admin(actor)
        current = self.person(user)
        if current is None:
            raise StudyRefused(f"There is no person {user}.")
        unknown = set(changes) - set(PROFILE_FIELDS)
        if unknown:
            raise StudyRefused(
                f"Only a name, an e-mail and an access level can be changed, not {sorted(unknown)}."
            )
        try:
            p = Profile(**{**{k: current.get(k, "") for k in PROFILE_FIELDS}, **changes})
        except ValueError as exc:
            raise StudyRefused(_error(exc)) from exc
        diff = {k: [current.get(k), v] for k, v in p.model_dump().items()
                if current.get(k) != v}  # fmt: skip
        if not diff:
            raise StudyRefused("Nothing has changed.")

        def unchanged(prior: list[Record]) -> None:  # under the lock: not changed meanwhile
            now = identity(self.paths.config, user) or {}
            if any(now.get(k) != old for k, (old, _) in diff.items()):
                raise StudyRefused(f"{user} was changed meanwhile. Reload to see the details.")

        self._append("person.updated", actor, {"person": user, "changes": diff},
                     validate=unchanged)  # fmt: skip
        return {**current, **p.model_dump()}

    def _admin(self, actor: str) -> None:
        if not self.is_admin(actor):
            raise StudyRefused("Only the Admin adds people to the tool and sets their access.")

    def _study_manager(self, actor: str) -> None:
        if not roles.may_manage_studies(self.person(actor)):
            raise StudyRefused("Creating a study or changing its details needs the study "
                               "manager access level, which the Admin gives.")  # fmt: skip

    def _manager(self, actor: str, study_id: str) -> None:
        self.study(study_id)
        m = self.members(study_id).get(actor)
        if m is None or not roles.may(m.role, roles.MANAGE_STUDY):
            raise StudyRefused("Only the study's Database Programmer can change it.")

    def _membership(self, study_id: str, member: Record) -> Membership:
        try:
            m = Membership(**member)
        except ValueError as exc:
            raise StudyRefused(_error(exc)) from exc
        sites = [str(s) for s in self.settings(study_id).get("sites") or []]
        if m.site is not None and m.site not in sites:
            raise StudyRefused(f"Study {study_id} has no site {m.site}.")
        return m

    def _keeps_a_manager(self, study_id: str, user: str, new_role: str | None) -> None:
        if new_role is not None and roles.may(new_role, roles.MANAGE_STUDY):
            return
        if self.register().managers(study_id) == [user]:
            raise StudyRefused(
                "The study needs at least one Database Programmer: add another before "
                "changing this one."
            )

    def settings(self, study_id: str) -> Record:
        path = self.paths.study_config(study_id) / "study.yaml"
        return (yaml.safe_load(path.read_text()) or {}) if path.exists() else {}


def people(data: DataPaths, config_dir: Path, study: str) -> dict[str, dict[str, Any]]:
    """Everyone in a study as that study knows them: their identity from users.yaml with
    the role (site, chair) of their membership. Someone who is not a member is absent.
    Before the register exists (migrate), users.yaml as it is."""
    users = identities(config_dir)
    store = StudyStore(data)
    if not store.exists():
        return {u["id"]: u for u in users if u.get("role") in ROLES}
    members = store.members(study)
    out = {}
    for u in users:
        m = members.get(u["id"])
        if m is not None:
            base = {k: v for k, v in u.items() if k not in ("role", "site", "chair")}
            out[u["id"]] = {**base, "role": m.role, "site": m.site, "chair": m.chair}
    return out


def study_inbox(data: DataPaths, study: str) -> tuple[Path, Path]:
    """Where a study's AE files wait and go once imported: the data folder's own `inbox/`
    and `processed/` for the first study, a folder named after the study in each for the
    others, so one study's import never reads another's file."""
    store = StudyStore(data)
    first = store.inbox_study() if store.exists() else study
    if study == first:
        return data.inbox, data.processed
    return data.inbox / study, data.processed / study
