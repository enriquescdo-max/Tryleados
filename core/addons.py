"""Optional add-ons. Every flag defaults off.

An empty environment variable does not turn an add-on on. The dashboard
writes a stored flag, which also defaults to false. Setting the env var to
false forces the add-on off. Setting it to true forces it on.
"""

from __future__ import annotations

import os

ADDON_LABELS = {
    "meetings": "Meetings & no-shows",
    "company_brain": "Company brain",
    "whatsapp": "WhatsApp inbound",
    "reactivation": "Reactivation drafts",
    "reviews": "Review & referral drafts",
}

ADDON_BLURBS = {
    "meetings": "Log appointments. Reminder and no-show texts stay drafts until you approve them.",
    "company_brain": "Staff questions answered only from documents the agency uploaded. Internal. Nothing is sent.",
    "whatsapp": "Inbound webhook only. No WhatsApp account is configured. No outbound messages.",
    "reactivation": "Win-back drafts for unsold quotes older than N days, and only with written consent.",
    "reviews": "After you record that you bound a policy, review and referral drafts. No gifts or fees.",
}

ENV_FLAGS = {
    "meetings": "ADDON_MEETINGS_ENABLED",
    "company_brain": "ADDON_COMPANY_BRAIN_ENABLED",
    "whatsapp": "ADDON_WHATSAPP_ENABLED",
    "reactivation": "ADDON_REACTIVATION_ENABLED",
    "reviews": "ADDON_REVIEWS_ENABLED",
}

_ON = {"1", "true", "yes", "on"}
_OFF = {"0", "false", "no", "off"}


def addon_names() -> tuple[str, ...]:
    return tuple(ENV_FLAGS)


def env_override(name: str) -> bool | None:
    """True forces on, False forces off, None means use the stored flag."""
    raw = os.getenv(ENV_FLAGS[name])
    if raw is None or not str(raw).strip():
        return None
    value = str(raw).strip().lower()
    if value in _ON:
        return True
    if value in _OFF:
        return False
    return None


def describe_addon(name: str, stored: bool) -> dict:
    override = env_override(name)
    if override is True:
        enabled, source = True, "env_on"
    elif override is False:
        enabled, source = False, "env_off"
    else:
        enabled, source = bool(stored), "stored"
    return {
        "name": name,
        "label": ADDON_LABELS[name],
        "blurb": ADDON_BLURBS[name],
        "env": ENV_FLAGS[name],
        "enabled": enabled,
        "source": source,
        "stored": bool(stored),
        "auto_send": False,
    }
