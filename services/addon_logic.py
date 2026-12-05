"""Section 8 add-ons. Drafts only. Nothing here sends, dials, or binds coverage."""

from __future__ import annotations

import os
import re
from datetime import timedelta

from core.compliance import draft_allowed
from services.agency_store import normalize_phone, parse_time, phone_digits, utcnow

SCRAPE_SOURCES = {
    "facebook_marketplace",
    "craigslist",
    "social_post",
    "apartment_listing",
    "reddit",
    "apify",
}

# Texas anti-rebating and review-platform rules: no gifts, fees, or rewards in copy.
BANNED_PHRASES = (
    "gift card",
    "gift",
    "incentive",
    "referral fee",
    "discount",
    "rebate",
    "reward",
    "cash",
    "$",
)

_STOP_WORDS = {"stop", "stopall", "unsubscribe", "cancel", "end", "quit"}
_QUERY_STOPWORDS = {
    "a", "an", "the", "of", "and", "or", "to", "for", "in", "on", "at", "is", "are",
    "was", "be", "do", "does", "did", "we", "you", "our", "your", "it", "this",
    "that", "with", "from", "by", "as", "if", "what", "when", "where", "who",
    "how", "can", "i", "me", "my", "about",
}


def reactivation_after_days() -> int:
    raw = os.getenv("REACTIVATION_AFTER_DAYS", "14")
    try:
        return max(1, int(raw))
    except ValueError:
        return 14


def assert_clean_copy(body: str) -> str:
    lowered = (body or "").lower()
    for phrase in BANNED_PHRASES:
        if phrase in lowered:
            raise ValueError(f"Refusing draft copy that mentions {phrase}.")
    return body


def _name(lead: dict) -> str:
    return lead.get("raw_name") or "there"


def _line(lead: dict) -> str:
    return lead.get("line_of_business") or lead.get("insurance_type") or "insurance"


def reminder_body(lead: dict, scheduled_at: str) -> str:
    return (
        f"Hi {_name(lead)}, this is Enrique. Reminder that we have a meeting scheduled for {scheduled_at} "
        f"about your {_line(lead)} question in Travis County. "
        "I can't quote a price or bind coverage by text. Reply STOP to opt out."
    )


def noshow_body(lead: dict) -> str:
    return (
        f"Hi {_name(lead)}, this is Enrique. I had us down for a meeting and missed you. "
        f"If you still want to talk through your {_line(lead)} options in Travis County, reply with a time that works. "
        "I can't quote a price or bind coverage by text. Reply STOP to opt out."
    )


def reactivation_body(lead: dict) -> str:
    return (
        f"Hi {_name(lead)}, this is Enrique. Your {_line(lead)} quote from our earlier conversation is still open "
        "if you want me to revisit it. I can't quote a new price or bind coverage by text. "
        "Reply YES if you want a call, or STOP to opt out."
    )


def review_body(lead: dict) -> str:
    return (
        f"Hi {_name(lead)}, this is Enrique, your licensed agent in Travis County. "
        "If the work was useful, a short Google review of the agency helps neighbors find a local agent. "
        "Reply STOP to opt out."
    )


def referral_body(lead: dict) -> str:
    return (
        f"Hi {_name(lead)}, this is Enrique. If you know a neighbor in Travis County who wants a licensed agent "
        "to compare home, auto, or renters insurance, you can pass along my name. Reply STOP to opt out."
    )


def _seal(draft: dict | None) -> dict | None:
    if not draft:
        return None
    draft["sent"] = False
    draft["auto_send"] = False
    return draft


def queue_draft(store, lead: dict, kind: str, body: str, channel: str = "sms"):
    """Queue one client-facing draft, or skip. Never sends."""
    try:
        body = assert_clean_copy(body)
    except ValueError:
        return None, "copy_rejected"
    suppressed = store.is_suppressed(lead.get("phone"), lead.get("email"))
    decision = draft_allowed(consents=store.consents_for(lead), suppressed=suppressed)
    if not decision.allowed:
        return None, "suppressed" if suppressed else "no_written_consent"
    for existing in store.list_drafts(status="draft"):
        if existing.get("lead_id") == lead.get("id") and existing.get("kind") == kind:
            return _seal(existing), "draft_already_queued"
    draft = store.save_draft(lead["id"], body=body, kind=kind, channel=channel)
    if not draft:
        return None, "lead_missing"
    return _seal(draft), None


def schedule_meeting(store, lead_id: str, scheduled_at: str, notes: str = ""):
    lead = store.get_lead(lead_id)
    if not lead:
        return None
    when = parse_time(scheduled_at)
    if when is None:
        raise ValueError("scheduled_at")
    meeting = store.create_meeting(lead_id, when.isoformat(), notes)
    draft, reason = queue_draft(store, lead, "meeting_reminder", reminder_body(lead, when.isoformat()))
    return {
        "meeting": meeting,
        "reminder_draft": draft,
        "draft_skipped": reason,
        "sent": False,
        "auto_send": False,
    }


def draft_meeting_reminder(store, meeting_id: str):
    meeting = store.get_meeting(meeting_id)
    if not meeting:
        return None
    lead = store.get_lead(meeting["lead_id"])
    if not lead:
        return {"meeting": meeting, "reminder_draft": None, "draft_skipped": "lead_missing", "sent": False, "auto_send": False}
    draft, reason = queue_draft(
        store, lead, "meeting_reminder", reminder_body(lead, str(meeting.get("scheduled_at") or "")),
    )
    return {"meeting": meeting, "reminder_draft": draft, "draft_skipped": reason, "sent": False, "auto_send": False}


def mark_no_show(store, meeting_id: str):
    meeting = store.mark_meeting_status(meeting_id, "no_show")
    if not meeting:
        return None
    lead = store.get_lead(meeting["lead_id"])
    if not lead:
        return {"meeting": meeting, "followup_draft": None, "draft_skipped": "lead_missing", "sent": False, "auto_send": False}
    draft, reason = queue_draft(store, lead, "meeting_noshow", noshow_body(lead))
    return {
        "meeting": meeting,
        "followup_draft": draft,
        "draft_skipped": reason,
        "sent": False,
        "auto_send": False,
    }


def _reactivation_block(lead: dict, now) -> str | None:
    if lead.get("bound_at") or (lead.get("status") or "") == "bound":
        return "already_bound"
    if (lead.get("status") or "").lower() != "quoted":
        return "not_unsold_quote"
    source = (lead.get("source") or "").lower()
    if source in SCRAPE_SOURCES or any(token in source for token in ("facebook", "craigslist", "reddit")):
        return "scraped_source"
    anchor = parse_time(lead.get("quoted_at")) or parse_time(lead.get("created_at"))
    if anchor is None or anchor > now - timedelta(days=reactivation_after_days()):
        return "too_recent"
    return None


def run_reactivation(store, now=None) -> dict:
    now = now or utcnow()
    created = []
    skipped = []
    already_queued = []
    for lead in store.list_leads():
        reason = _reactivation_block(lead, now)
        if reason:
            skipped.append({"lead_id": lead.get("id"), "reason": reason})
            continue
        draft, queue_reason = queue_draft(store, lead, "reactivation", reactivation_body(lead))
        if queue_reason == "draft_already_queued":
            already_queued.append(_seal(draft))
            continue
        if not draft:
            skipped.append({"lead_id": lead.get("id"), "reason": queue_reason})
            continue
        created.append(draft)
    return {
        "created": created,
        "already_queued": already_queued,
        "skipped": skipped,
        "after_days": reactivation_after_days(),
        "sent": False,
        "auto_send": False,
    }


def record_policy_bound(store, lead_id: str) -> dict | None:
    """The owner records a bind they already did. The system does not bind coverage."""
    lead = store.record_bound(lead_id)
    if not lead:
        return None
    lead["coverage_bound_by_system"] = False
    drafts = []
    skipped = []
    for kind, body in (
        ("review_request", review_body(lead)),
        ("referral_request", referral_body(lead)),
    ):
        draft, reason = queue_draft(store, lead, kind, body)
        if reason == "draft_already_queued":
            drafts.append(_seal(draft))
            continue
        if draft and not reason:
            drafts.append(draft)
            continue
        skipped.append({"lead_id": lead_id, "kind": kind, "reason": reason})
    return {
        "lead_id": lead_id,
        "bound_at": lead.get("bound_at"),
        "bound_by": "owner",
        "status": lead.get("status"),
        "coverage_bound_by_system": False,
        "drafts": drafts,
        "skipped": skipped,
        "sent": False,
        "auto_send": False,
    }


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9']+", (text or "").lower())
    return [word for word in words if word not in _QUERY_STOPWORDS and len(word) > 2]


def _chunks(body: str) -> list[str]:
    parts = [chunk.strip() for chunk in re.split(r"\n\s*\n", body or "") if chunk.strip()]
    if not parts and (body or "").strip():
        return [(body or "").strip()]
    return parts


def ask_brain(store, question: str) -> dict:
    """Answer only with a verbatim chunk from an uploaded document, or say not found."""
    not_found = {
        "answer": "not found",
        "citations": [],
        "not_found": True,
        "client_facing": False,
        "sent": False,
        "auto_send": False,
    }
    query = _tokens(question)
    if not query:
        return not_found
    matches = []
    for document in store.list_documents():
        for chunk in _chunks(document.get("body") or ""):
            tokens = set(_tokens(chunk))
            if all(token in tokens for token in query):
                matches.append((len(chunk), document, chunk))
    if not matches:
        return not_found
    matches.sort(key=lambda item: item[0])
    _, document, chunk = matches[0]
    excerpt = chunk[:800]
    return {
        "answer": excerpt,
        "citations": [{
            "document_id": document.get("id"),
            "title": document.get("title"),
            "excerpt": excerpt,
        }],
        "not_found": False,
        "client_facing": False,
        "sent": False,
        "auto_send": False,
    }


def is_stop(text: str) -> bool:
    token = re.sub(r"[^a-z]", "", (text or "").strip().lower())
    return token in _STOP_WORDS


def ingest_whatsapp(store, message: dict) -> dict:
    """File one inbound WhatsApp message on the lead queue. Never replies."""
    base = {"sent": False, "outbound": False, "draft": None, "auto_send": False}
    if not phone_digits(message.get("from")):
        return {**base, "queued": False, "duplicate": False, "error": "missing_phone"}
    message_id = message.get("message_id")
    if store.whatsapp_seen(message_id):
        return {**base, "queued": False, "duplicate": True}
    phone = normalize_phone(message.get("from"))
    text = (message.get("text") or "").strip()
    stopped = is_stop(text)
    if stopped:
        store.add_suppression(phone, reason="stop")
    summary = "WhatsApp STOP. Suppressed. No reply drafted." if stopped else text[:1000]
    lead = store.upsert_intake({
        "name": message.get("name") or None,
        "phone": phone,
        "summary": summary,
        "source": "whatsapp_inbound",
        "callback_consent": False,
        "callback_requested": False,
    })
    store.remember_whatsapp(message_id, phone, text, lead.get("id"))
    return {
        **base,
        "queued": True,
        "duplicate": False,
        "lead_id": lead.get("id"),
        "suppressed": stopped,
    }
