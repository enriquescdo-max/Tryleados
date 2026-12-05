"""Section 8 add-ons. Flags default off. Drafts never send. Consent and STOP gate every draft."""

import hashlib
import hmac
import json
import os
import unittest
import uuid
from datetime import timedelta

os.environ["SUPABASE_URL"] = "https://example.supabase.co"
os.environ["SUPABASE_SERVICE_KEY"] = "dummy"
os.environ["SUPABASE_KEY"] = "dummy"
os.environ["ANTHROPIC_API_KEY"] = "dummy"
os.environ["LEADOS_STORE"] = "memory"
os.environ["LEADOS_OWNER_EMAIL"] = "owner@example.com"
os.environ["LEADOS_SESSION_SECRET"] = "addons-session-secret"
os.environ["VAPI_WEBHOOK_SECRET"] = "addons-vapi-secret"
os.environ["VOICE_BRIDGE_WEBHOOK_SECRET"] = "addons-bridge-secret"
os.environ.pop("OUTBOUND_SEND_ENABLED", None)
os.environ.pop("AI_OUTBOUND_CALLS_ENABLED", None)
os.environ.pop("AUTO_OUTREACH_ENABLED", None)
os.environ.pop("ENABLE_AUTO_OUTREACH", None)

from core.owner_auth import hash_password

os.environ["LEADOS_OWNER_PASSWORD_HASH"] = hash_password("correct-horse-battery")

from fastapi.testclient import TestClient

import main
from core.compliance import draft_allowed
from services.addon_logic import referral_body, review_body
from services.agency_store import MEMORY, utcnow

ROOT = os.path.join(os.path.dirname(__file__), "..")
ADDON_ENVS = (
    "ADDON_MEETINGS_ENABLED",
    "ADDON_COMPANY_BRAIN_ENABLED",
    "ADDON_WHATSAPP_ENABLED",
    "ADDON_REACTIVATION_ENABLED",
    "ADDON_REVIEWS_ENABLED",
)
BANNED = ("gift card", "gift", "incentive", "referral fee", "discount", "rebate", "reward", "cash", "$")


def _sign(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


class AddonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(main.app)

    def setUp(self):
        MEMORY.reset()
        os.environ["LEADOS_STORE"] = "memory"
        os.environ.pop("OUTBOUND_SEND_ENABLED", None)
        os.environ.pop("AI_OUTBOUND_CALLS_ENABLED", None)
        os.environ.pop("WHATSAPP_APP_SECRET", None)
        os.environ.pop("WHATSAPP_VERIFY_TOKEN", None)
        os.environ.pop("REACTIVATION_AFTER_DAYS", None)
        for name in ADDON_ENVS:
            os.environ.pop(name, None)

    def _auth(self):
        res = self.client.post(
            "/api/auth/login",
            json={"email": "owner@example.com", "password": "correct-horse-battery"},
        )
        self.assertEqual(res.status_code, 200, res.text)
        return {"Authorization": f"Bearer {res.json()['token']}"}

    def _enable(self, auth, name):
        res = self.client.put(f"/api/addons/{name}", headers=auth, json={"enabled": True})
        self.assertEqual(res.status_code, 200, res.text)
        self.assertTrue(res.json()["enabled"])
        self.assertFalse(res.json()["auto_send"])

    def _quote(self, *, phone="+15125550777", source="web_form", written=True, days=30, name="Jordan Lee"):
        if written:
            saved = self.client.post("/api/public/web-lead", json={
                "first_name": name.split()[0],
                "last_name": name.split()[-1],
                "phone": phone,
                "zip": "78704",
                "email": "jordan@example.com",
                "insurance_types": ["auto"],
                "tcpa_consent": True,
                "consent_text": "I agree to be contacted by a licensed agent by phone or text.",
            })
            self.assertEqual(saved.status_code, 200, saved.text)
            lead = MEMORY.leads[saved.json()["lead_id"]]
        else:
            # Same shape as a voice callback: verbal consent, not written text consent.
            lead_id = str(uuid.uuid4())
            lead = {
                "id": lead_id,
                "raw_name": name,
                "phone": phone,
                "status": "new",
                "source": "voice_inbound",
                "line_of_business": "auto",
                "created_at": utcnow().isoformat(),
            }
            MEMORY.leads[lead_id] = lead
            MEMORY.add_consent({
                "lead_id": lead_id,
                "phone": phone,
                "channel": "call",
                "source": "call",
                "written": False,
                "scope": "owner_callback",
                "consent_text": "Caller agreed the licensed agent may call them back.",
            })
        lead["status"] = "quoted"
        lead["source"] = source
        lead["quoted_at"] = (utcnow() - timedelta(days=days)).isoformat()
        lead["line_of_business"] = "auto"
        return lead

    def test_flags_default_off_and_require_the_owner(self):
        self.assertEqual(self.client.get("/api/addons").status_code, 401)
        auth = self._auth()
        listed = self.client.get("/api/addons", headers=auth)
        self.assertEqual(listed.status_code, 200, listed.text)
        payload = listed.json()
        self.assertFalse(payload["auto_send"])
        names = {row["name"]: row for row in payload["addons"]}
        self.assertEqual(
            set(names),
            {"meetings", "company_brain", "whatsapp", "reactivation", "reviews"},
        )
        for row in names.values():
            self.assertFalse(row["enabled"])
            self.assertFalse(row["stored"])
            self.assertTrue(row["env"].startswith("ADDON_"))
        blocked = self.client.post("/api/addons/reactivation/run", headers=auth)
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(MEMORY.drafts, [])

    def test_env_kill_switch_overrides_the_dashboard(self):
        auth = self._auth()
        self._enable(auth, "reactivation")
        os.environ["ADDON_REACTIVATION_ENABLED"] = "false"
        listed = self.client.get("/api/addons", headers=auth)
        row = next(item for item in listed.json()["addons"] if item["name"] == "reactivation")
        self.assertFalse(row["enabled"])
        self.assertEqual(row["source"], "env_off")
        refused = self.client.put(
            "/api/addons/reactivation", headers=auth, json={"enabled": True},
        )
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(self.client.post("/api/addons/reactivation/run", headers=auth).status_code, 403)

    def test_reactivation_requires_written_consent_and_skips_stop_and_scrape(self):
        auth = self._auth()
        self._enable(auth, "reactivation")
        ok = self._quote(phone="+15125551111", days=21)
        verbal = self._quote(phone="+15125552222", written=False, days=40, name="Verbal Only")
        recent = self._quote(phone="+15125553333", days=2, name="Recent Quote")
        scraped = self._quote(phone="+15125554444", source="facebook_marketplace", days=60, name="Scraped Post")
        stopped = self._quote(phone="+15125555555", days=30, name="Stopped Person")
        suppressed = self.client.post(
            "/api/addons/suppression",
            headers=auth,
            json={"phone": stopped["phone"], "reason": "stop"},
        )
        self.assertEqual(suppressed.status_code, 200, suppressed.text)

        first = self.client.post("/api/addons/reactivation/run", headers=auth)
        self.assertEqual(first.status_code, 200, first.text)
        body = first.json()
        self.assertFalse(body["sent"])
        self.assertFalse(body["auto_send"])
        self.assertEqual(len(body["created"]), 1)
        self.assertEqual(body["created"][0]["lead_id"], ok["id"])
        self.assertEqual(body["created"][0]["kind"], "reactivation")
        self.assertFalse(body["created"][0]["sent"])
        self.assertIn("STOP", body["created"][0]["body"])
        reasons = {row["lead_id"]: row["reason"] for row in body["skipped"]}
        self.assertEqual(reasons[verbal["id"]], "no_written_consent")
        self.assertEqual(reasons[recent["id"]], "too_recent")
        self.assertEqual(reasons[scraped["id"]], "scraped_source")
        self.assertEqual(reasons[stopped["id"]], "suppressed")
        self.assertEqual(len([row for row in MEMORY.drafts if row["kind"] == "reactivation"]), 1)

        decision = draft_allowed(consents=MEMORY.consents_for(verbal), suppressed=False)
        self.assertFalse(decision.allowed)
        stopped_decision = draft_allowed(consents=MEMORY.consents_for(stopped), suppressed=True)
        self.assertFalse(stopped_decision.allowed)

        second = self.client.post("/api/addons/reactivation/run", headers=auth)
        self.assertEqual(second.json()["created"], [])
        self.assertEqual(len(second.json()["already_queued"]), 1)
        self.assertEqual(len([row for row in MEMORY.drafts if row["kind"] == "reactivation"]), 1)

    def test_approving_a_draft_does_not_send_even_if_outbound_is_on(self):
        auth = self._auth()
        self._enable(auth, "reactivation")
        lead = self._quote(days=20)
        created = self.client.post("/api/addons/reactivation/run", headers=auth).json()["created"][0]
        approved = self.client.post(f"/api/addons/drafts/{created['id']}/approve", headers=auth)
        self.assertEqual(approved.status_code, 200, approved.text)
        self.assertEqual(approved.json()["status"], "approved")
        self.assertFalse(approved.json()["sent"])
        self.assertFalse(approved.json()["auto_send"])
        os.environ["OUTBOUND_SEND_ENABLED"] = "true"
        sent = self.client.post(f"/api/addons/drafts/{created['id']}/send", headers=auth)
        self.assertEqual(sent.status_code, 403, sent.text)
        self.assertIn("Nothing was sent", sent.text)
        self.assertFalse(MEMORY.get_draft_by_id(created["id"])["sent"])
        followup = self.client.post(f"/api/leads/{lead['id']}/followups", headers=auth)
        self.assertEqual(followup.status_code, 200, followup.text)
        follow_id = followup.json()["id"]
        self.client.post(f"/api/leads/{lead['id']}/followups/{follow_id}/approve", headers=auth)
        self.client.post("/api/addons/suppression", headers=auth, json={"phone": lead["phone"], "reason": "stop"})
        blocked = self.client.post(f"/api/leads/{lead['id']}/followups/{follow_id}/send", headers=auth)
        self.assertEqual(blocked.status_code, 403)
        self.assertIn("STOP", blocked.text)
        self.assertTrue(all(row.get("sent") is False for row in MEMORY.drafts))

    def test_discard_removes_a_draft_from_the_queue(self):
        auth = self._auth()
        self._enable(auth, "reactivation")
        self._quote(days=18)
        created = self.client.post("/api/addons/reactivation/run", headers=auth).json()["created"][0]
        discarded = self.client.post(f"/api/addons/drafts/{created['id']}/discard", headers=auth)
        self.assertEqual(discarded.status_code, 200, discarded.text)
        self.assertEqual(discarded.json()["status"], "discarded")
        self.assertFalse(discarded.json()["sent"])
        waiting = self.client.get("/api/addons/drafts", headers=auth)
        self.assertEqual(waiting.json()["count"], 0)
        again = self.client.post(f"/api/addons/drafts/{created['id']}/approve", headers=auth)
        self.assertEqual(again.status_code, 404)

    def test_meetings_log_without_consent_and_draft_only_with_consent(self):
        auth = self._auth()
        refused = self.client.post("/api/addons/meetings", headers=auth, json={
            "lead_id": "missing", "scheduled_at": utcnow().isoformat(),
        })
        self.assertEqual(refused.status_code, 403)
        self.assertEqual(MEMORY.meetings, {})
        self._enable(auth, "meetings")
        verbal = self._quote(phone="+15125556666", written=False, name="No Text Consent")
        logged = self.client.post("/api/addons/meetings", headers=auth, json={
            "lead_id": verbal["id"],
            "scheduled_at": "2026-12-10T15:00:00+00:00",
            "notes": "Home review at the office",
        })
        self.assertEqual(logged.status_code, 200, logged.text)
        self.assertIsNone(logged.json()["reminder_draft"])
        self.assertEqual(logged.json()["draft_skipped"], "no_written_consent")
        self.assertFalse(logged.json()["sent"])
        self.assertFalse(verbal.get("bound_at"))

        consented = self._quote(phone="+15125557777", name="Pat Consent")
        drafted = self.client.post("/api/addons/meetings", headers=auth, json={
            "lead_id": consented["id"],
            "scheduled_at": "2026-12-11T15:00:00Z",
        })
        self.assertEqual(drafted.status_code, 200, drafted.text)
        reminder = drafted.json()["reminder_draft"]
        self.assertEqual(reminder["kind"], "meeting_reminder")
        self.assertFalse(reminder["sent"])
        self.assertIn("STOP", reminder["body"])
        meeting_id = drafted.json()["meeting"]["id"]
        noshow = self.client.post(f"/api/addons/meetings/{meeting_id}/no-show", headers=auth)
        self.assertEqual(noshow.status_code, 200, noshow.text)
        self.assertEqual(noshow.json()["meeting"]["status"], "no_show")
        self.assertEqual(noshow.json()["followup_draft"]["kind"], "meeting_noshow")
        self.assertFalse(noshow.json()["sent"])
        self.client.post("/api/addons/suppression", headers=auth, json={"phone": consented["phone"], "reason": "stop"})
        other = self.client.post("/api/addons/meetings", headers=auth, json={
            "lead_id": consented["id"],
            "scheduled_at": "2026-12-12T15:00:00Z",
        })
        self.assertEqual(other.json()["draft_skipped"], "suppressed")
        self.assertIsNone(other.json()["reminder_draft"])

    def test_company_brain_cites_uploaded_text_or_says_not_found(self):
        auth = self._auth()
        self.assertEqual(self.client.post("/api/addons/brain/ask", json={"question": "hours"}).status_code, 401)
        closed = self.client.post("/api/addons/brain/ask", headers=auth, json={"question": "office hours"})
        self.assertEqual(closed.status_code, 403)
        self._enable(auth, "company_brain")
        before = len(MEMORY.drafts)
        hours = (
            "Office hours are Monday through Friday from 8 to 5 in Austin.\n\n"
            "The agency does not bind coverage by chat."
        )
        proof = "Proof of insurance requests go to the service desk."
        self.assertEqual(self.client.post("/api/addons/brain/documents", headers=auth, json={
            "title": "Office hours", "body": hours,
        }).status_code, 200)
        self.assertEqual(self.client.post("/api/addons/brain/documents", headers=auth, json={
            "title": "Service desk", "body": proof,
        }).status_code, 200)
        found = self.client.post("/api/addons/brain/ask", headers=auth, json={
            "question": "What are the office hours?",
        })
        self.assertEqual(found.status_code, 200, found.text)
        payload = found.json()
        self.assertFalse(payload["not_found"])
        self.assertFalse(payload["client_facing"])
        self.assertFalse(payload["sent"])
        self.assertIn(payload["answer"], hours)
        self.assertEqual(payload["citations"][0]["title"], "Office hours")
        missing = self.client.post("/api/addons/brain/ask", headers=auth, json={
            "question": "What is the premium for a Ferrari policy?",
        })
        self.assertEqual(missing.json()["answer"], "not found")
        self.assertEqual(missing.json()["citations"], [])
        cited = self.client.post("/api/addons/brain/ask", headers=auth, json={
            "question": "Where do proof of insurance requests go?",
        })
        self.assertEqual(cited.json()["citations"][0]["title"], "Service desk")
        self.assertIn(cited.json()["answer"], proof)
        self.assertEqual(len(MEMORY.drafts), before)

    def test_whatsapp_is_inbound_only_and_off_until_configured(self):
        body = json.dumps({
            "from": "+15125558888",
            "name": "Ana Ruiz",
            "text": "I need renters insurance",
            "message_id": "wamid.1",
        }).encode()
        closed = self.client.post("/webhook/whatsapp", content=body, headers={"Content-Type": "application/json"})
        self.assertEqual(closed.status_code, 403, closed.text)
        self.assertIn("TODO", closed.text)
        self.assertIn("never sends", closed.text)
        self.assertEqual(MEMORY.leads, {})
        self.assertEqual(self.client.get("/webhook/whatsapp").status_code, 403)

        auth = self._auth()
        self._enable(auth, "whatsapp")
        unconfigured = self.client.post("/webhook/whatsapp", content=body)
        self.assertEqual(unconfigured.status_code, 503, unconfigured.text)
        self.assertIn("TODO", unconfigured.text)
        self.assertEqual(MEMORY.leads, {})

        os.environ["WHATSAPP_APP_SECRET"] = "test-whatsapp-secret"
        os.environ["WHATSAPP_VERIFY_TOKEN"] = "test-verify-token"
        bad = self.client.post("/webhook/whatsapp", content=body, headers={"X-Hub-Signature-256": "sha256=nope"})
        self.assertEqual(bad.status_code, 401)
        signed = self.client.post("/webhook/whatsapp", content=body, headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign("test-whatsapp-secret", body),
        })
        self.assertEqual(signed.status_code, 200, signed.text)
        result = signed.json()["results"][0]
        self.assertTrue(result["queued"])
        self.assertFalse(result["sent"])
        self.assertFalse(result["outbound"])
        self.assertIsNone(result["draft"])
        lead = MEMORY.get_lead(result["lead_id"])
        self.assertEqual(lead["source"], "whatsapp_inbound")
        self.assertFalse(lead.get("bound_at"))
        self.assertFalse(any(row.get("written") for row in MEMORY.consents_for(lead)))
        self.assertEqual(MEMORY.drafts, [])
        again = self.client.post("/webhook/whatsapp", content=body, headers={
            "X-Hub-Signature-256": _sign("test-whatsapp-secret", body),
        })
        self.assertTrue(again.json()["results"][0]["duplicate"])
        self.assertEqual(len(MEMORY.leads), 1)

        stop_body = json.dumps({
            "from": "15125558888",
            "text": "STOP",
            "message_id": "wamid.stop",
        }).encode()
        stopped = self.client.post("/webhook/whatsapp", content=stop_body, headers={
            "X-Hub-Signature-256": _sign("test-whatsapp-secret", stop_body),
        })
        self.assertEqual(stopped.status_code, 200, stopped.text)
        self.assertTrue(stopped.json()["results"][0]["suppressed"])
        self.assertIsNone(stopped.json()["results"][0]["draft"])
        self.assertTrue(MEMORY.is_suppressed("+15125558888"))
        self.assertFalse(stopped.json()["sent"])
        verify = self.client.get("/webhook/whatsapp", params={
            "hub.mode": "subscribe",
            "hub.verify_token": "test-verify-token",
            "hub.challenge": "12345",
        })
        self.assertEqual(verify.status_code, 200)
        self.assertEqual(verify.text, "12345")

    def test_reviews_wait_for_a_human_bind_and_skip_gifts(self):
        auth = self._auth()
        lead = self._quote(phone="+15125559999", name="Riley Nguyen")
        refused = self.client.post("/api/addons/reviews/record-bound", headers=auth, json={"lead_id": lead["id"]})
        self.assertEqual(refused.status_code, 403)
        self.assertFalse(MEMORY.leads[lead["id"]].get("bound_at"))

        self._enable(auth, "reviews")
        bare = self._quote(phone="+15125550001", written=False, name="No Consent Bind")
        recorded = self.client.post("/api/addons/reviews/record-bound", headers=auth, json={"lead_id": bare["id"]})
        self.assertEqual(recorded.status_code, 200, recorded.text)
        self.assertEqual(recorded.json()["bound_by"], "owner")
        self.assertFalse(recorded.json()["coverage_bound_by_system"])
        self.assertEqual(recorded.json()["drafts"], [])
        self.assertTrue(all(row["reason"] == "no_written_consent" for row in recorded.json()["skipped"]))
        self.assertEqual(MEMORY.leads[bare["id"]]["bound_by"], "owner")

        stopped = self._quote(phone="+15125550002", name="Opted Out")
        self.client.post("/api/addons/suppression", headers=auth, json={"phone": stopped["phone"], "reason": "stop"})
        quiet = self.client.post("/api/addons/reviews/record-bound", headers=auth, json={"lead_id": stopped["id"]})
        self.assertEqual(quiet.json()["drafts"], [])
        self.assertTrue(all(row["reason"] == "suppressed" for row in quiet.json()["skipped"]))

        drafted = self.client.post("/api/addons/reviews/record-bound", headers=auth, json={"lead_id": lead["id"]})
        self.assertEqual(drafted.status_code, 200, drafted.text)
        self.assertFalse(drafted.json()["coverage_bound_by_system"])
        self.assertFalse(drafted.json()["sent"])
        kinds = sorted(row["kind"] for row in drafted.json()["drafts"])
        self.assertEqual(kinds, ["referral_request", "review_request"])
        for row in drafted.json()["drafts"]:
            self.assertFalse(row["sent"])
            lowered = row["body"].lower()
            for phrase in BANNED:
                self.assertNotIn(phrase, lowered)
            self.assertIn("STOP", row["body"])
        for builder in (review_body, referral_body):
            lowered = builder(lead).lower()
            for phrase in BANNED:
                self.assertNotIn(phrase, lowered)

    def test_migration_locks_new_tables_and_examples_do_not_enable_sending(self):
        path = os.path.join(ROOT, "db/migrations/005_section8_addons.sql")
        with open(path, encoding="utf-8") as handle:
            sql = handle.read().lower()
        self.assertGreaterEqual(sql.count("enable row level security"), 5)
        self.assertGreaterEqual(sql.count("force row level security"), 5)
        self.assertIn("revoke all on table public.suppression from anon", sql)
        self.assertIn("revoke all on table public.whatsapp_inbound from anon", sql)
        self.assertIn("revoke all on table public.brain_documents from anon", sql)
        self.assertIn("check (sent = false)", sql)
        self.assertIn("bound_by = 'owner'", sql)
        self.assertNotIn("disable row level security", sql)
        self.assertNotIn("grant all", sql)
        self.assertNotIn("to anon", sql)
        for rel in (
            "services/addon_logic.py",
            "routers/addons.py",
            "routers/whatsapp.py",
            "core/addons.py",
        ):
            with open(os.path.join(ROOT, rel), encoding="utf-8") as handle:
                text = handle.read().lower()
            self.assertNotIn("twilio", text)
            self.assertNotIn("messages.create", text)
            self.assertNotIn("anthropic", text)
        with open(os.path.join(ROOT, "voice_bridge/.env.example"), encoding="utf-8") as handle:
            example = handle.read()
        self.assertIn("VOICE_TEST_MODE=true", example)
        self.assertNotIn("VOICE_TEST_MODE=false", example)
        with open(os.path.join(ROOT, "voice_bridge/calls.py"), encoding="utf-8") as handle:
            calls = handle.read()
        self.assertIn('VOICE_TEST_MODE", "true"', calls)
        with open(os.path.join(ROOT, ".env.example"), encoding="utf-8") as handle:
            root_env = handle.read()
        self.assertNotIn("OUTBOUND_SEND_ENABLED=true", root_env)
        self.assertNotIn("AI_OUTBOUND_CALLS_ENABLED=true", root_env)
        self.assertNotIn("AUTO_OUTREACH_ENABLED=true", root_env)
        self.assertNotIn("ADDON_MEETINGS_ENABLED=true", root_env)
        self.assertNotIn("ADDON_WHATSAPP_ENABLED=true", root_env)


if __name__ == "__main__":
    unittest.main()
