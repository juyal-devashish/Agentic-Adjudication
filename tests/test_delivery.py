"""Delivery Attempts per Channel (plan P-54, ADR 0002): one Channel's tries never use
up or end another's, and lines written before Channels existed count as e-mail."""

from __future__ import annotations

import json

from adjud.delivery import EMAIL, DeliveryLog, channels_from_env
from adjud.microsoft import TEAMS
from tests.test_mailer import FakeSmtp, mailer, pipe  # noqa: F401  (fixture)


def test_notify_channels_unset_means_the_default():
    assert channels_from_env({}) is None
    assert channels_from_env({"NOTIFY_CHANNELS": " "}) is None
    assert channels_from_env({"NOTIFY_CHANNELS": "outbox,smtp,teams"}) == {EMAIL, TEAMS}
    assert channels_from_env({"NOTIFY_CHANNELS": "smtp,slack"}) == {EMAIL}  # removed (P-73)
    assert channels_from_env({"NOTIFY_CHANNELS": "outbox, Teams"}) == {"teams"}  # P-63
    assert channels_from_env({"NOTIFY_CHANNELS": "outbox, pager"}) == set()  # unknown


def test_teams_attempts_never_count_for_email(pipe):  # noqa: F811
    log = DeliveryLog(pipe.store, pipe.clock)
    note = log.notes()[0]
    for _ in range(3):
        log.record(note, TEAMS, "system:teams", "failed", [], "timeout")
    log.record(log.notes()[1], TEAMS, "system:teams", "sent", [], None)
    client = FakeSmtp()
    counts = mailer(pipe, client).deliver_pending()
    assert counts == {"sent": len(log.notes()), "failed": 0}  # every note, both included
    assert log.pending(TEAMS) == log.notes()[2:]


def test_lines_without_a_channel_count_as_email(pipe):  # noqa: F811
    log = DeliveryLog(pipe.store, pipe.clock)
    note = log.notes()[0]
    log.outbox.mkdir(parents=True, exist_ok=True)
    log.path.write_text(json.dumps({"id": note["id"], "status": "sent", "to": []}) + "\n")
    assert log.attempts(EMAIL) == {note["id"]: ["sent"]}
    assert note not in log.pending(EMAIL) and note in log.pending(TEAMS)
