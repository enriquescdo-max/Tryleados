"""Owner controls for the optional add-ons. Approval never sends a message."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from core.addons import addon_names, describe_addon, env_override
from services.addon_logic import (
    ask_brain,
    draft_meeting_reminder,
    mark_no_show,
    record_policy_bound,
    run_reactivation,
    schedule_meeting,
)
from services.agency_store import get_store

router = APIRouter(prefix="/api/addons", tags=["addons"])


class FlagBody(BaseModel):
    enabled: bool


class MeetingBody(BaseModel):
    lead_id: str
    scheduled_at: str
    notes: str = ""


class DocumentBody(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=200_000)


class QuestionBody(BaseModel):
    question: str = Field(default="", max_length=1000)


class BoundBody(BaseModel):
    lead_id: str


class SuppressionBody(BaseModel):
    phone: str = ""
    email: str = ""
    reason: str = "stop"


def _require(name: str):
    if name not in addon_names():
        raise HTTPException(status_code=404, detail="Unknown add-on.")
    store = get_store()
    state = describe_addon(name, store.get_addon_enabled(name))
    if not state["enabled"]:
        raise HTTPException(status_code=403, detail=f"Add-on '{name}' is off.")
    return store


def _seal_rows(rows: list[dict]) -> list[dict]:
    for row in rows:
        row["sent"] = False
        row["auto_send"] = False
    return rows


@router.get("")
async def list_addons():
    store = get_store()
    addons = [describe_addon(name, store.get_addon_enabled(name)) for name in addon_names()]
    return {"addons": addons, "auto_send": False}


@router.put("/{name}")
async def set_addon(name: str, body: FlagBody):
    if name not in addon_names():
        raise HTTPException(status_code=404, detail="Unknown add-on.")
    override = env_override(name)
    if override is not None and override != body.enabled:
        raise HTTPException(
            status_code=409,
            detail=f"{describe_addon(name, False)['env']} is set in the environment and overrides the dashboard.",
        )
    store = get_store()
    store.set_addon_enabled(name, body.enabled)
    return describe_addon(name, store.get_addon_enabled(name))


@router.get("/drafts")
async def list_drafts(status: str = "draft"):
    store = get_store()
    rows = store.list_drafts(None if status == "all" else status)
    return {"drafts": _seal_rows(rows), "count": len(rows), "auto_send": False}


@router.post("/drafts/{draft_id}/approve")
async def approve_draft(draft_id: str):
    store = get_store()
    current = store.get_draft_by_id(draft_id)
    if not current:
        raise HTTPException(status_code=404, detail="Draft not found.")
    draft = store.approve_draft(current["lead_id"], draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found.")
    draft["sent"] = False
    draft["auto_send"] = False
    return draft


@router.post("/drafts/{draft_id}/discard")
async def discard_draft(draft_id: str):
    store = get_store()
    draft = store.discard_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found.")
    draft["sent"] = False
    draft["auto_send"] = False
    return draft


@router.post("/drafts/{draft_id}/send")
async def send_draft(draft_id: str):
    # The id is unused on purpose. There is no send implementation.
    del draft_id
    raise HTTPException(
        status_code=403,
        detail="Nothing was sent. Approving a draft does not send it. Copy it and send it yourself if you still want to.",
    )


@router.get("/meetings")
async def list_meetings():
    store = _require("meetings")
    return {"meetings": store.list_meetings(), "auto_send": False}


@router.post("/meetings")
async def create_meeting(body: MeetingBody):
    store = _require("meetings")
    if not body.lead_id.strip() or not body.scheduled_at.strip():
        raise HTTPException(status_code=400, detail="A lead and a meeting time are required.")
    try:
        result = schedule_meeting(store, body.lead_id.strip(), body.scheduled_at.strip(), body.notes[:2000])
    except ValueError:
        raise HTTPException(status_code=400, detail="scheduled_at must be an ISO timestamp.")
    if not result:
        raise HTTPException(status_code=404, detail="Lead not found.")
    return result


@router.post("/meetings/{meeting_id}/reminder")
async def meeting_reminder(meeting_id: str):
    store = _require("meetings")
    result = draft_meeting_reminder(store, meeting_id)
    if not result:
        raise HTTPException(status_code=404, detail="Meeting not found.")
    return result


@router.post("/meetings/{meeting_id}/no-show")
async def meeting_no_show(meeting_id: str):
    store = _require("meetings")
    result = mark_no_show(store, meeting_id)
    if not result:
        raise HTTPException(status_code=404, detail="Meeting not found.")
    return result


@router.get("/brain/documents")
async def list_documents():
    store = _require("company_brain")
    docs = [
        {"id": doc["id"], "title": doc["title"], "uploaded_at": doc.get("uploaded_at")}
        for doc in store.list_documents()
    ]
    return {"documents": docs, "client_facing": False}


@router.post("/brain/documents")
async def add_document(body: DocumentBody):
    store = _require("company_brain")
    document = store.add_document(body.title.strip(), body.body)
    return {"id": document["id"], "title": document["title"], "client_facing": False}


@router.post("/brain/ask")
async def ask(body: QuestionBody):
    store = _require("company_brain")
    return ask_brain(store, body.question)


@router.post("/reactivation/run")
async def reactivation_run():
    store = _require("reactivation")
    return run_reactivation(store)


@router.post("/reviews/record-bound")
async def record_bound(body: BoundBody):
    store = _require("reviews")
    if not body.lead_id.strip():
        raise HTTPException(status_code=400, detail="A lead is required.")
    result = record_policy_bound(store, body.lead_id.strip())
    if not result:
        raise HTTPException(status_code=404, detail="Lead not found.")
    return result


@router.post("/suppression")
async def suppress(body: SuppressionBody):
    """Record a STOP. This is not an add-on and it does not message anyone."""
    if not body.phone.strip() and not body.email.strip():
        raise HTTPException(status_code=400, detail="A phone number or email is required.")
    store = get_store()
    row = store.add_suppression(body.phone.strip(), body.reason or "stop", body.email.strip())
    return {"suppressed": True, "already": bool(row.get("already")), "sent": False}
