"""Send actionable investor requests and hot email reviews to Slack."""
from __future__ import annotations

from scripts.common import log, outreach, slack


def action_for(lead: dict) -> str | None:
    """Choose one handoff without calling Slack or changing the lead."""
    if outreach.blocked(lead):
        return None
    channel = lead.get("channel")
    stage = lead.get("stage")
    sequence = lead.get("sequence")
    if channel == "investor_intro" and stage in ("hot", "warm") and sequence in ("A", "B"):
        return "intro_requests"
    if channel in (None, "email") and stage in ("hot", "contacted") and sequence == "A":
        return "reviews"
    return None


def main(leads: list[dict] | None = None) -> list[dict]:
    """Log confirmed deliveries separately from failed or unconfigured webhooks."""
    if leads is None:
        leads = []

    handlers = {"intro_requests": slack.post_intro_request, "reviews": slack.post_review}
    counts = {"intro_requests": 0, "reviews": 0, "unconfirmed": 0}
    for lead in leads:
        action = action_for(lead)
        if action:
            confirmed = handlers[action](lead)
            counts[action if confirmed else "unconfirmed"] += 1

    try:
        log.log_stage("crm/handoff", counts)
    except Exception:
        pass
    return leads


if __name__ == "__main__":
    import json

    fixture_leads = [
        {
            "email": "pat@acme.example",
            "name": "Pat Doe",
            "company": "Acme Cloud",
            "title": "CTO",
            "icp_score": 85,
            "signal": "Acme Cloud raises $10M Series A",
            "email_subject": "Congrats on the raise",
            "stage": "contacted",
            "sequence": "A",
        },
        {
            "email": "sam@widget.example",
            "name": "Sam Smith",
            "company": "Widget Corp",
            "title": "VP Sales",
            "icp_score": 55,
            "signal": None,
            "email_subject": "Useful resource for Widget Corp",
            "stage": "warm",
            "sequence": "B",
        },
        {
            "email": "alex@demo.example",
            "name": "Alex Builder",
            "company": "Demo Inc",
            "title": "CEO",
            "icp_score": 30,
            "signal": None,
            "stage": "cold",
            "sequence": None,
        },
    ]

    print("=== crm/handoff.py smoke (keyless — no Slack webhook) ===")
    print("Expected: 1 hot lead eligible, post_review returns False (no webhook), leads unchanged")
    result = main(fixture_leads)
    print(json.dumps(result, default=str, indent=2)[:2000])
