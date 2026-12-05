"""Inbound WhatsApp webhook. Disabled until the owner turns the add-on on.

TODO(whatsapp): No WhatsApp Business account is configured. Do not create one
from this code. Before ADDON_WHATSAPP_ENABLED may be turned on, Enrique has
to approve the account and set WHATSAPP_APP_SECRET and WHATSAPP_VERIFY_TOKEN
in the host environment. This route never sends a message.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse

from core.addons import describe_addon
from services.addon_logic import ingest_whatsapp
from services.agency_store import get_store

router = APIRouter(prefix="/webhook", tags=["whatsapp"])

WHATSAPP_TODO = (
    "TODO: WhatsApp Business is not configured. Leave ADDON_WHATSAPP_ENABLED off "
    "until Enrique approves the account. Then set WHATSAPP_APP_SECRET and "
    "WHATSAPP_VERIFY_TOKEN. This route is inbound-only and never sends a message."
)


def _enabled() -> bool:
    store = get_store()
    return describe_addon("whatsapp", store.get_addon_enabled("whatsapp"))["enabled"]


def _off():
    raise HTTPException(status_code=403, detail={
        "error": "whatsapp_addon_off",
        "todo": WHATSAPP_TODO,
        "sent": False,
        "outbound": False,
    })


def _unconfigured():
    raise HTTPException(status_code=503, detail={
        "error": "whatsapp_not_configured",
        "todo": WHATSAPP_TODO,
        "sent": False,
        "outbound": False,
    })


def verify_meta_signature(body: bytes, header: str | None, secret: str) -> bool:
    if not header or not secret or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    presented = header.split("=", 1)[1].strip()
    return hmac.compare_digest(expected, presented)


def extract_messages(payload: dict) -> list[dict]:
    if payload.get("from"):
        text = payload.get("text") or ""
        if isinstance(text, dict):
            text = text.get("body") or ""
        return [{
            "from": payload.get("from"),
            "name": payload.get("name"),
            "text": text,
            "message_id": payload.get("message_id") or payload.get("id"),
        }]
    messages = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            names = {}
            for contact in value.get("contacts") or []:
                names[contact.get("wa_id")] = (contact.get("profile") or {}).get("name")
            for message in value.get("messages") or []:
                messages.append({
                    "from": message.get("from"),
                    "name": names.get(message.get("from")),
                    "text": (message.get("text") or {}).get("body") or "",
                    "message_id": message.get("id"),
                })
    return messages


@router.get("/whatsapp")
async def verify(request: Request):
    if not _enabled():
        _off()
    expected = os.getenv("WHATSAPP_VERIFY_TOKEN", "").strip()
    if not expected:
        _unconfigured()
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge") or ""
    if mode == "subscribe" and token and hmac.compare_digest(token, expected):
        return PlainTextResponse(challenge)
    raise HTTPException(status_code=403, detail="Invalid WhatsApp verify token.")


@router.post("/whatsapp")
async def inbound(request: Request):
    if not _enabled():
        _off()
    secret = os.getenv("WHATSAPP_APP_SECRET", "").strip()
    if not secret:
        _unconfigured()
    raw = await request.body()
    if not verify_meta_signature(raw, request.headers.get("x-hub-signature-256"), secret):
        raise HTTPException(status_code=401, detail="Invalid WhatsApp signature.")
    try:
        payload = json.loads(raw.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON.")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid JSON.")
    store = get_store()
    results = [ingest_whatsapp(store, message) for message in extract_messages(payload)]
    return {"received": len(results), "results": results, "sent": False, "outbound": False}
