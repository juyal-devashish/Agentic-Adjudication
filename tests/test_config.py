"""Smoke test: committed config parses, matches the test kit where it should, and holds
the keys later steps rely on."""

from pathlib import Path

import bcrypt
import yaml

from adjud.ai.config import AiConfig

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "data" / "config"
KIT_CONFIG = ROOT / "data" / "flow1-testkit" / "config"


def load(base: Path, rel: str) -> dict:
    return yaml.safe_load((base / rel).read_text())


def test_rules_and_related_data_are_the_kits():
    for rel in ("DEMO01/eligibility_rules.yaml", "DEMO01/related_data.yaml"):
        assert load(CONFIG, rel) == load(KIT_CONFIG, rel), rel


def test_users_are_the_kits_with_a_data_manager_and_bcrypt_hashes():
    ours = load(CONFIG, "users.yaml")["users"]
    kit = load(KIT_CONFIG, "users.yaml")["users"]
    # Plan P-25: the data manager replaces the kit's study admin; everyone else is the kit's.
    expected = [
        {"id": "dm.dana", "role": "data_manager"}
        if u["role"] == "study_admin"
        else {k: u[k] for k in ("id", "role")}
        for u in kit
    ]
    # P-75: after the data manager, a read-only one (the viewer access level), the Admin
    # (the tool's administrator, in no study: no role) and two Database Programmers.
    after_dm = expected.index({"id": "dm.dana", "role": "data_manager"}) + 1
    expected[after_dm:after_dm] = [
        {"id": "dm.viewer", "role": "data_manager"},
        {"id": "admin.lena", "role": None},
        {"id": "dbp.omar", "role": "database_programmer"},
        {"id": "dbp.tomas", "role": "database_programmer"},
    ]
    # P-41: Flows 3 and 4 add a CEC Coordinator and three adjudicators (one is the Chair).
    expected += [{"id": "cec.sofia", "role": "cec_coordinator"},
                 *({"id": a, "role": "adjudicator"}
                   for a in ("adj.okafor", "adj.lindqvist", "adj.reyes"))]  # fmt: skip
    assert [{"id": u["id"], "role": u.get("role")} for u in ours] == expected
    assert [u["id"] for u in ours if u.get("chair")] == ["adj.okafor"]
    assert [u["id"] for u in ours if u.get("tool_admin")] == ["admin.lena"]
    access = {u["id"]: u.get("access", "editor") for u in ours}
    assert access["dm.viewer"] == "viewer" and access["dbp.omar"] == "study_manager"
    for u in ours:
        assert bcrypt.checkpw(b"demo", u["password_hash"].encode())


def test_study_config_has_ai_off_by_default():
    study = load(CONFIG, "DEMO01/study.yaml")
    assert study["study"] == "DEMO01"
    ai = AiConfig.model_validate(study["ai"])
    assert ai.mode == "off"  # the master switch: no agent runs
    assert ai.functions["phi_detection"] is False  # AI-1 sends unredacted images
    assert ai.model == "claude-opus-5-5"  # plan P-26 (revised 2026-11-12)
    assert study["sites"] == load(KIT_CONFIG, "DEMO01/study.yaml")["sites"]


def test_deid_policy_matches_kit_categories():
    ours, kit = load(CONFIG, "DEMO01/deid_policy.yaml"), load(KIT_CONFIG, "DEMO01/deid_policy.yaml")
    assert ours["date_policy"] == "dob_only"
    for key in ("must_redact", "should_redact", "allow_list", "context_labels"):
        assert ours[key] == kit[key], key
