"""Local gating for lead actions. The send node still rechecks the live CRM."""
from scripts.common import config


def blocked(lead: dict) -> bool:
    return bool(
        lead.get("_skip")
        or lead.get("_hold")
        or lead.get("suppressed")
        or lead.get("pipeline_state") == "quarantined"
        or str(lead.get("outcome") or "").strip().lower() in config.SUPPRESS_OUTCOMES
    )


def should_draft_email(lead: dict) -> bool:
    return not blocked(lead) and lead.get("channel") in (None, "email")
