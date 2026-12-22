"""The two seeded studies run differently, as configured (P-69, tools/seed_studies.py):
CARD02 assigns adjudicators from the site's pool by itself and has the Chair sign; NEURO03
waits for its Safety Specialist to assign, blocks every AI step and derives the outcome
without the Chair. Offline: the mock EDC, AI off or blocked, no Teams."""

from __future__ import annotations

import pytest

from adjud.documents import upload
from adjud.flow3 import current_round
from adjud.integrity import rebuild_all, verify_all
from adjud.runner import Runner
from adjud.study_config import ConfigStore
from adjud.workflow import State
from tests.test_flow3 import SS, pdf, to_qc_review
from tests.test_studies import demo  # noqa: F401 - fixture
from tests.test_study_flow import ASSESSMENT
from tools.make_flow3_fixtures import SCENARIOS
from tools.seed_studies import STUDIES, seed

AGREE = SCENARIOS["agree"]


def through_qc(paths, study: str, clock) -> tuple[Runner, str]:
    """The study's EDC pulled, its first case (AE-001, site 101) uploaded, signed by the
    site and passed by the Safety Specialist: the case reaches Flow 3."""
    runner = Runner(paths, study, clock)
    from adjud.edc_pull import pull

    pull(runner.pipeline, "dm.dana")
    store = runner.pipeline.store
    cid = runner.pipeline.case_for(f"{study}|{study}-101-0001|AE-001")
    files = [("summary.pdf", pdf("DISCHARGE SUMMARY\nChest pain.")),
             ("ecg.pdf", pdf("ECG REPORT\nST elevation."))]  # fmt: skip
    upload(store, cid, files, "site101.coord")
    text = to_qc_review(runner, store, cid)
    # both seeded studies name a safety assessment form (P-70): filled with the pass
    assert runner.flow2.assessment_form(cid) is not None
    runner.flow2.sign_qc_pass(cid, SS, "demo", text, "Documents present", ASSESSMENT)
    runner.run_case_steps()  # Flow 3 handoff
    runner.run_case_steps()  # and the configured next step
    return runner, cid


@pytest.fixture
def seeded(demo):  # noqa: F811
    assert seed(demo) == list(STUDIES)
    return demo


def test_both_studies_are_seeded_published_and_ready(seeded):
    for study in STUDIES:
        published = ConfigStore(seeded, study).published()
        assert published is not None and published.version == 1 and published.by == "dbp.omar"
    assert seed(seeded) == []  # a second run leaves them as they are
    assert all(rep.ok for rep in verify_all(seeded))


def test_card02_assigns_from_the_sites_pool_and_neuro03_waits_for_its_safety_specialist(
    seeded, clock
):
    card, cid = through_qc(seeded, "CARD02", clock)
    store = card.pipeline.store
    assert store.state(cid).state == State.ADJ_REVIEW  # nobody had to assign
    rnd = current_round(store, cid)
    assert sorted(rnd.holders.values()) == ["adj.lindqvist", "adj.okafor"]  # site 101: UK
    assert not any(e["type"] == "ai.blocked" for e in store.events(cid))

    neuro, nid = through_qc(seeded, "NEURO03", clock)
    nstore = neuro.pipeline.store
    assert nstore.state(nid).state == State.READY_FOR_ADJUDICATION
    assert neuro.flow3.by_hand(nid) and neuro.flow3.assigners(nid) == ("safety_specialist",)
    blocked = {e["data"]["function"] for e in nstore.events(nid) if e["type"] == "ai.blocked"}
    assert "narrative" in blocked  # AI off: logged, and the manual path taken

    # NEURO03: the Safety Specialist assigns; no Chair signs; the outcome is derived
    neuro.flow3.add_adjudicators(nid, SS, ["adj.reyes", "adj.okafor"])
    neuro.flow3.start_reviews(nid, SS)
    rnd = current_round(nstore, nid)
    for slot in ("1", "2"):
        neuro.flow3.sign_review(nid, rnd.holders[slot], "demo", AGREE[f"adjudicator_{slot}"])
    for _ in range(4):
        neuro.run_case_steps()
    assert nstore.state(nid).state == State.CLOSED
    assert "outcome.signed" not in [e["type"] for e in nstore.events(nid)]

    # CARD02: the same answers wait for the Chair's signature
    rnd = current_round(store, cid)
    for slot in ("1", "2"):
        card.flow3.sign_review(cid, rnd.holders[slot], "demo", AGREE[f"adjudicator_{slot}"])
    for _ in range(4):
        card.run_case_steps()
    assert store.state(cid).state != State.CLOSED
    assert card.flow4.waits_for_sign_off(cid)
    assert all(rep.ok for rep in verify_all(seeded))
    assert not any(r.changed for r in rebuild_all(seeded, write=False))


def test_the_edc_schedules_differ(seeded, clock):
    from datetime import UTC, datetime

    clock.now = datetime(2026, 12, 17, 5, 0, tzinfo=UTC)
    card, neuro = Runner(seeded, "CARD02", clock), Runner(seeded, "NEURO03", clock)
    assert card.scheduled_pull(0) and not card.scheduled_pull(14 * 60)  # every 15 minutes
    assert not neuro.scheduled_pull(0)  # daily at 06:00 UTC: not yet
    assert card.pipeline.store.list_cases() and not neuro.pipeline.store.list_cases()


def test_with_live_ai_card02_calls_and_neuro03_never_does(seeded, monkeypatch):
    """The server runs live AI for both; only the study that switched AI on calls (a fake
    client with one answer stands in for the API)."""
    import json

    from adjud.ai.functions import DOCUMENT_TYPE
    from adjud.ai.gateway import Gateway
    from adjud.ai.tools import case_toolbox
    from adjud.edc_pull import pull
    from tests.test_ai import ANSWER, PAYLOAD, FakeClient, reply, text

    monkeypatch.setenv("ADJUD_AI_MODE", "live")
    env = {"ANTHROPIC_API_KEY": "test-key-not-real"}
    requests = {}
    for study in STUDIES:
        runner = Runner(seeded, study)
        pull(runner.pipeline, "dm.dana")
        store = runner.pipeline.store
        cid = sorted(store.list_cases())[0]
        client = FakeClient(reply(text(json.dumps(ANSWER))))
        gw = Gateway.for_study(store, seeded.config, study, client=client, env=env)
        gw.cfg.functions["document_type"] = True
        gw.run(cid, DOCUMENT_TYPE, PAYLOAD, case_toolbox(store, cid))
        requests[study] = len(client.requests)
    assert requests == {"CARD02": 1, "NEURO03": 0}
