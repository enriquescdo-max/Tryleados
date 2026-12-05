"""LeadOS API — stripped to essentials for Railway stability"""
import os
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.cors_origins import ALLOWED_ORIGINS
from core.http_guard import OwnerAuthMiddleware

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("LeadOS")

app = FastAPI(title="LeadOS", version="3.2")

# Auth runs inside CORS so a 401 still carries the allowed origin.
app.add_middleware(OwnerAuthMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

try:
    from routers.auth import router as auth_router
    app.include_router(auth_router)
    log.info("auth loaded")
except Exception as e:
    log.warning(f"auth failed: {e}")

try:
    from routers.voice_intake import router as voice_intake_router
    from routers.callbacks import router as callbacks_router
    from routers.followups import router as followups_router
    from routers.metrics import router as metrics_router
    from routers.public_leads import router as public_leads_router
    app.include_router(voice_intake_router)
    app.include_router(callbacks_router)
    app.include_router(followups_router)
    app.include_router(metrics_router)
    app.include_router(public_leads_router)
    log.info("voice intake, callbacks, followups, metrics loaded")
except Exception as e:
    log.warning(f"voice routes failed: {e}")

# ── Routers ──────────────────────────────────────────────────────────────────
try:
    from routers.carrier_scorer import router as carrier_scorer_router
    app.include_router(carrier_scorer_router)
    log.info("carrier_scorer loaded")
except Exception as e:
    log.warning(f"carrier_scorer failed: {e}")

try:
    from routers.campaigns import router as campaigns_router
    app.include_router(campaigns_router)
    log.info("campaigns loaded")
except Exception as e:
    log.warning(f"campaigns failed: {e}")

try:
    from routers.leads import router as leads_router
    app.include_router(leads_router)
    log.info("leads loaded")
except Exception as e:
    log.warning(f"leads failed: {e}")

try:
    from routers.outreach import router as outreach_router
    app.include_router(outreach_router)
    log.info("outreach loaded (HeyGen + Vapi + Instantly + Morning Brief)")
except Exception as e:
    log.warning(f"outreach failed: {e}")

# ── Also mount the original agent-based routes if available ──────────────────
try:
    from api.server import build_routes
    import asyncio
    from core.config import LeadOSConfig
    from core.orchestrator import AgentOrchestrator

    async def _boot():
        try:
            cfg = LeadOSConfig.from_env()
            orch = AgentOrchestrator(cfg)
            await asyncio.wait_for(orch.initialize(), timeout=20)
            build_routes(app, orch)
            asyncio.create_task(orch.run_forever())
            log.info("Agents ready")
        except Exception as e:
            log.warning(f"Agents skipped: {e}")

    @app.on_event("startup")
    async def startup():
        asyncio.create_task(_boot())

except Exception as e:
    log.warning(f"Agent system unavailable: {e}")

try:
    from routers.vapi_webhook import router as vapi_webhook_router
    app.include_router(vapi_webhook_router)
    log.info("vapi_webhook loaded")
except Exception as e:
    log.warning(f"vapi_webhook failed: {e}")

try:
    from routers.addons import router as addons_router
    from routers.whatsapp import router as whatsapp_router
    app.include_router(addons_router)
    app.include_router(whatsapp_router)
    log.info("section 8 add-ons loaded (flags default off)")
except Exception as e:
    log.warning(f"add-ons failed: {e}")

try:
    from routers.content_engine_router import content_engine_router
    app.include_router(content_engine_router)
    log.info("content_engine loaded")
except Exception as e:
    log.warning(f"content_engine failed: {e}")



try:
    from agents.agents_router import router as agents_router
    app.include_router(agents_router, prefix="/agents")
    log.info("agents_router loaded")
except Exception as e:
    log.warning(f"agents_router failed: {e}")


@app.get("/health")
async def health():
    return {"status": "ok", "version": "3.2"}


@app.get("/")
async def root():
    return {"app": "LeadOS", "status": "running", "version": "3.2"}
