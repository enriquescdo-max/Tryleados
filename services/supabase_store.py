"""Supabase-backed store. Used only when LEADOS_STORE=supabase or a real URL is set.

Network errors surface to the caller. Tests use the memory store and do not
construct this class.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from services.agency_store import MemoryStore, disqualifier_flags, phone_digits, utcnow


class SupabaseStore(MemoryStore):
    """Writes through to Supabase and keeps the same method names as memory.

    Reads prefer Supabase. If a call fails, the exception propagates so the
    API can return 503 instead of pretending the lead was saved.
    """

    def __init__(self, db=None):
        super().__init__()
        if db is None:
            from routers.leads import get_supabase
            db = get_supabase()
        if db is None:
            raise RuntimeError("Supabase is not configured.")
        self.db = db

    def upsert_intake(self, intake: dict, *, now: datetime | None = None) -> dict:
        lead = super().upsert_intake(intake, now=now)
        self.db.table("leads").upsert({
            "id": lead["id"],
            "source": lead.get("source"),
            "raw_name": lead.get("raw_name"),
            "raw_contact": lead.get("raw_contact"),
            "phone": lead.get("phone"),
            "email": lead.get("email"),
            "zip": lead.get("zip"),
            "location": lead.get("location") or lead.get("zip"),
            "language": lead.get("language"),
            "line_of_business": lead.get("line_of_business"),
            "insurance_type": lead.get("insurance_type"),
            "transcript_summary": lead.get("transcript_summary"),
            "disqualifiers": lead.get("disqualifiers") or [],
            "callback_requested": lead.get("callback_requested") or False,
            "status": lead.get("status") or "new",
            "source_call_id": lead.get("source_call_id"),
            "sla_started_at": lead.get("sla_started_at"),
            "sla_due_at": lead.get("sla_due_at"),
            "urgency_score": lead.get("urgency_score"),
        }, on_conflict="id").execute()
        if lead.get("source_call_id"):
            call = self.calls[-1]
            self.db.table("voice_calls").insert({
                "id": call["id"],
                "call_id": call["call_id"],
                "lead_id": call["lead_id"],
                "from_number": call.get("from_number"),
                "language": call.get("language"),
                "line_of_business": call.get("line_of_business"),
                "zip": call.get("zip"),
                "summary": call.get("summary"),
                "disqualifiers": disqualifier_flags(intake),
                "disposition": call.get("disposition"),
            }).execute()
        return lead

    def list_leads(self) -> list[dict]:
        result = self.db.table("leads").select("*").order("created_at", desc=True).limit(500).execute()
        return result.data or []

    def get_lead(self, lead_id: str) -> dict | None:
        result = self.db.table("leads").select("*").eq("id", lead_id).limit(1).execute()
        rows = result.data or []
        return rows[0] if rows else None

    def consents_for(self, lead: dict) -> list[dict]:
        lead_id = lead.get("id")
        if not lead_id:
            return []
        result = self.db.table("consent_ledger").select("*").eq("lead_id", lead_id).execute()
        return result.data or []

    def add_consent(self, row: dict) -> dict:
        saved = super().add_consent(row)
        self.db.table("consent_ledger").insert({
            "id": saved["id"],
            "lead_id": saved.get("lead_id"),
            "phone": saved.get("phone"),
            "email": saved.get("email"),
            "channel": saved.get("channel"),
            "source": saved.get("source"),
            "consent_text": saved.get("consent_text"),
            "written": saved.get("written"),
            "scope": saved.get("scope"),
            "evidence": saved.get("evidence"),
            "granted_at": saved.get("granted_at"),
        }).execute()
        return saved

    def save_draft(self, lead_id: str, *, body: str | None = None, kind: str = "followup", channel: str = "sms"):
        draft = super().save_draft(lead_id, body=body, kind=kind, channel=channel)
        if draft:
            self.db.table("followup_drafts").insert({
                "id": draft["id"],
                "lead_id": draft["lead_id"],
                "body": draft["body"],
                "kind": draft.get("kind") or "followup",
                "channel": draft.get("channel") or "sms",
                "status": "draft",
                "sent": False,
            }).execute()
        return draft

    def get_draft_by_id(self, draft_id: str):
        result = self.db.table("followup_drafts").select("*").eq("id", draft_id).limit(1).execute()
        rows = result.data or []
        if not rows:
            return None
        row = rows[0]
        row["sent"] = False
        row["auto_send"] = False
        return row

    def list_drafts(self, status: str | None = None):
        query = self.db.table("followup_drafts").select("*").order("created_at", desc=True)
        if status:
            query = query.eq("status", status)
        rows = query.execute().data or []
        for row in rows:
            row["sent"] = False
            row["auto_send"] = False
        return rows

    def approve_draft(self, lead_id: str, draft_id: str, *, now: datetime | None = None):
        draft = self.get_draft_by_id(draft_id)
        if not draft or str(draft.get("lead_id")) != str(lead_id):
            return None
        if draft.get("status") == "discarded":
            return None
        approved_at = (now or utcnow()).isoformat()
        self.db.table("followup_drafts").update({
            "status": "approved",
            "approved_at": approved_at,
        }).eq("id", draft_id).execute()
        draft["status"] = "approved"
        draft["approved_at"] = approved_at
        draft["sent"] = False
        draft["auto_send"] = False
        return draft

    def discard_draft(self, draft_id: str, *, now: datetime | None = None):
        draft = self.get_draft_by_id(draft_id)
        if not draft or draft.get("status") == "discarded":
            return None
        discarded_at = (now or utcnow()).isoformat()
        self.db.table("followup_drafts").update({
            "status": "discarded",
            "discarded_at": discarded_at,
        }).eq("id", draft_id).execute()
        draft["status"] = "discarded"
        draft["discarded_at"] = discarded_at
        draft["sent"] = False
        draft["auto_send"] = False
        return draft

    def get_addon_enabled(self, name: str) -> bool:
        result = self.db.table("addon_flags").select("enabled").eq("name", name).limit(1).execute()
        rows = result.data or []
        if not rows:
            return False
        return bool(rows[0].get("enabled"))

    def set_addon_enabled(self, name: str, enabled: bool) -> bool:
        self.db.table("addon_flags").upsert({
            "name": name,
            "enabled": bool(enabled),
            "updated_at": utcnow().isoformat(),
        }, on_conflict="name").execute()
        return bool(enabled)

    def is_suppressed(self, phone: str | None = None, email: str | None = None) -> bool:
        digits = phone_digits(phone)
        if digits:
            found = self.db.table("suppression").select("id").eq("phone", digits).limit(1).execute()
            if found.data:
                return True
        mail = (email or "").strip().lower()
        if mail:
            found = self.db.table("suppression").select("id").eq("email", mail).limit(1).execute()
            if found.data:
                return True
        return False

    def add_suppression(self, phone: str | None, reason: str, email: str | None = None) -> dict:
        digits = phone_digits(phone)
        mail = (email or "").strip().lower()
        if self.is_suppressed(digits, mail):
            return {"phone": digits, "email": mail, "reason": reason, "already": True}
        row = {
            "id": str(uuid.uuid4()),
            "phone": digits,
            "email": mail,
            "reason": reason or "stop",
            "created_at": utcnow().isoformat(),
            "already": False,
        }
        self.db.table("suppression").insert({
            "id": row["id"],
            "phone": digits or None,
            "email": mail or None,
            "reason": row["reason"],
        }).execute()
        return row

    def create_meeting(self, lead_id: str, scheduled_at: str, notes: str = "") -> dict:
        meeting = super().create_meeting(lead_id, scheduled_at, notes)
        self.db.table("meetings").insert({
            "id": meeting["id"],
            "lead_id": meeting["lead_id"],
            "scheduled_at": meeting["scheduled_at"],
            "status": meeting["status"],
            "notes": meeting.get("notes") or "",
        }).execute()
        return meeting

    def get_meeting(self, meeting_id: str):
        result = self.db.table("meetings").select("*").eq("id", meeting_id).limit(1).execute()
        rows = result.data or []
        return rows[0] if rows else None

    def list_meetings(self):
        result = self.db.table("meetings").select("*").order("scheduled_at", desc=True).execute()
        return result.data or []

    def mark_meeting_status(self, meeting_id: str, status: str):
        meeting = super().mark_meeting_status(meeting_id, status)
        if meeting:
            self.db.table("meetings").update({"status": meeting["status"]}).eq("id", meeting_id).execute()
        return meeting

    def add_document(self, title: str, body: str):
        document = super().add_document(title, body)
        self.db.table("brain_documents").insert({
            "id": document["id"],
            "title": document["title"],
            "body": document["body"],
        }).execute()
        return document

    def list_documents(self):
        result = self.db.table("brain_documents").select("*").order("uploaded_at", desc=True).execute()
        return result.data or []

    def whatsapp_seen(self, message_id: str | None) -> bool:
        if not message_id:
            return False
        found = self.db.table("whatsapp_inbound").select("id").eq("message_id", message_id).limit(1).execute()
        return bool(found.data)

    def remember_whatsapp(self, message_id, from_phone, body, lead_id=None):
        if self.whatsapp_seen(message_id):
            return None
        row = {
            "id": str(uuid.uuid4()),
            "message_id": message_id,
            "from_phone": from_phone,
            "body": body,
            "lead_id": lead_id,
            "received_at": utcnow().isoformat(),
        }
        self.db.table("whatsapp_inbound").insert({
            "id": row["id"],
            "message_id": message_id,
            "from_phone": from_phone,
            "body": body,
            "lead_id": lead_id,
        }).execute()
        return row

    def record_bound(self, lead_id: str, *, now: datetime | None = None):
        lead = super().record_bound(lead_id, now=now)
        if not lead:
            return None
        self.db.table("leads").update({
            "bound_at": lead["bound_at"],
            "bound_by": "owner",
            "status": "bound",
        }).eq("id", lead_id).execute()
        lead["coverage_bound_by_system"] = False
        return lead

    def complete_callback(self, lead_id: str, *, now: datetime | None = None):
        lead = super().complete_callback(lead_id, now=now)
        if lead:
            self.db.table("leads").update({
                "first_response_at": lead["first_response_at"],
                "status": "contacted",
            }).eq("id", lead_id).execute()
        return lead

    def mark_sla_alerted(self, lead_id: str, *, now: datetime | None = None):
        lead = super().mark_sla_alerted(lead_id, now=now)
        if lead:
            self.db.table("leads").update({
                "sla_alerted_at": lead["sla_alerted_at"],
            }).eq("id", lead_id).execute()
        return lead
