"""Exercise the daily Windmill handoff with synthetic leads and a mock Slack webhook."""
import json
from unittest.mock import Mock

import httpx
import pytest
import respx

from scripts.common import claude, config, log, slack
from scripts.crm import handoff
from scripts.personalize import hot, warm
from scripts.score import channel, route

WEBHOOK = "https://hooks.example.test/services/demo"


@pytest.fixture
def counts(monkeypatch):
    events = {}
    monkeypatch.setattr(log, "log_stage", lambda name, data: events.update({name: data}))
    return events


@pytest.mark.parametrize("score", [65, 92])
def test_known_investor_gets_one_intro_and_no_email_draft(monkeypatch, counts, score):
    monkeypatch.setattr(config, "SLACK_WEBHOOK_URL", WEBHOOK)
    monkeypatch.setattr(config, "RELATIONSHIP_INVESTORS", ["North Fund"])
    monkeypatch.setattr(claude, "available", lambda: True)
    draft = Mock(return_value="")
    monkeypatch.setattr(claude, "complete_text", draft)
    leads = [dict(company="Sample Co", investors=["Other Fund", "North Fund"],
                  signal="Series A", icp_score=score)]
    route.main(leads)
    channel.main(leads)
    hot.main(leads)
    warm.main(leads)
    with respx.mock() as router:
        post = router.post(WEBHOOK).respond(200, text="ok")
        assert handoff.main(leads) is leads
        assert post.call_count == 1
        assert "Ask North Fund for an intro to Sample Co" in json.loads(post.calls[0].request.content)["text"]
    draft.assert_not_called()
    assert counts["crm/handoff"]["intro_requests"] == 1
    assert counts["crm/handoff"]["reviews"] == 0


@pytest.mark.parametrize("blocked", [
    {"_skip": True}, {"_hold": "spam_risk"}, {"suppressed": True},
    {"outcome": "unsubscribe"}, {"outcome": "reply"}, {"outcome": "bounce"},
])
def test_excluded_leads_are_not_drafted_or_handed_off(monkeypatch, blocked):
    alert = Mock()
    monkeypatch.setattr(slack, "post_intro_request", alert)
    monkeypatch.setattr(slack, "post_review", alert)
    monkeypatch.setattr(claude, "available", lambda: True)
    draft = Mock(return_value="")
    monkeypatch.setattr(claude, "complete_text", draft)
    leads = [dict(stage="hot", sequence="A", channel=ch, **blocked)
             for ch in ("email", "investor_intro")]
    hot.main(leads)
    handoff.main(leads)
    alert.assert_not_called()
    draft.assert_not_called()


@pytest.mark.parametrize("status,body,delivered", [
    (200, "ok", 1), (200, "invalid_payload", 0), (403, "forbidden", 0), (503, "unavailable", 0),
])
def test_review_counts_confirmed_deliveries_only(monkeypatch, counts, status, body, delivered):
    monkeypatch.setattr(config, "SLACK_WEBHOOK_URL", WEBHOOK)
    with respx.mock() as router:
        post = router.post(WEBHOOK).respond(status, text=body)
        handoff.main([dict(stage="contacted", channel="email", sequence="A")])
        assert post.call_count == 1
    assert counts["crm/handoff"]["reviews"] == delivered
    assert counts["crm/handoff"]["unconfirmed"] == 1 - delivered


def test_timeout_does_not_repeat_an_ambiguous_post(monkeypatch):
    monkeypatch.setattr(config, "SLACK_WEBHOOK_URL", WEBHOOK)
    with respx.mock() as router:
        post = router.post(WEBHOOK).mock(side_effect=httpx.ReadTimeout("timeout"))
        assert slack.post("demo") is False
        assert post.call_count == 1


def test_keyless_handoff_does_not_claim_success(monkeypatch, counts):
    monkeypatch.setattr(config, "SLACK_WEBHOOK_URL", "")
    handoff.main([dict(stage="hot", channel="email", sequence="A")])
    assert counts["crm/handoff"]["reviews"] == 0
    assert counts["crm/handoff"]["unconfirmed"] == 1


def test_crm_dedup_preserves_quarantine():
    from scripts.crm import dedup
    from scripts.enrich import completeness

    lead = {"email": "demo@example.test", "stage": "hot"}
    completeness.main([lead])
    assert lead["_skip"]
    dedup.main([lead])
    assert lead["_skip"]


@pytest.mark.parametrize("state", [
    {"_lookup_failed": True}, {"outcome": "unsubscribe"}, {"pipeline_state": "sending"},
])
def test_last_minute_crm_exclusions_reach_handoff(monkeypatch, crm_on, state):
    from scripts.email import send

    monkeypatch.setattr(send.warmup_check, "main", lambda: {"remaining": 1})
    monkeypatch.setattr(send, "_db_send_state", lambda email: state)
    lead = dict(sequence="A", stage="hot", email="demo@example.test", email_body="Demo", spam_score=0)
    send.main([lead], reputation={"send_multiplier": 1})
    assert handoff.action_for(lead) is None


def test_investor_followup_is_not_an_email(monkeypatch):
    from scripts.personalize import followup

    monkeypatch.setattr(claude, "available", lambda: True)
    draft = Mock(return_value="")
    monkeypatch.setattr(claude, "complete_text", draft)
    followup.main([{"channel": "investor_intro", "_followup": True}])
    draft.assert_not_called()
