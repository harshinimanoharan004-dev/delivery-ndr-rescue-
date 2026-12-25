import asyncio
import json
import logging
import os
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import settings
from .db import init_db, list_brand_configs, upsert_brand_config
from .service import (
    compute_metrics,
    create_conversation_from_ndr,
    get_conversation_detail,
    handle_customer_message,
    list_conversations,
    seed_sample_conversations,
    send_ops_reply,
    send_reminder,
    start_eval_conversation,
    toggle_human_takeover,
    trigger_voice_fallback,
)
from .tms_client import TMSClient, TMSClientError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("dellivery.api")

app = FastAPI(title="Dellivery NDR Rescue API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup_event() -> None:
    init_db()
    if settings.AUTO_POLL_ENABLED and settings.TMS_API_KEY:
        asyncio.create_task(_background_poller())


async def _background_poller() -> None:
    while True:
        try:
            client = TMSClient(api_key=settings.TMS_API_KEY)
            ndrs = await asyncio.to_thread(client.list_open_ndrs, 2, 50)
            existing = {c["awb"] for c in list_conversations(limit=500)}
            for ndr in ndrs:
                if ndr.get("awb") not in existing:
                    create_conversation_from_ndr(ndr, tms_api_key=settings.TMS_API_KEY)
        except Exception as exc:
            logger.warning("Background poll error: %s", exc)
        await asyncio.sleep(settings.AUTO_POLL_INTERVAL_SECONDS)


# --- Pydantic Schemas ---


class EvalStartRequest(BaseModel):
    awb: str
    tms_api_key: str


class MessageRequest(BaseModel):
    text: str


class TakeoverRequest(BaseModel):
    enabled: bool


class OpsReplyRequest(BaseModel):
    text: str
    agent_name: Optional[str] = "Ops Agent"


class BrandConfigUpdate(BaseModel):
    tone: Optional[str] = "warm_professional"
    allowed_actions: Optional[List[str]] = None
    languages: Optional[List[str]] = None
    max_reminders: Optional[int] = 1
    voice_fallback_enabled: Optional[bool] = True
    ops_phone: Optional[str] = "1800-102-3456"


class PollRequest(BaseModel):
    tms_api_key: Optional[str] = None
    max_pages: Optional[int] = 1


# --- Health ---


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "eval_hooks_enabled": settings.ENABLE_EVAL_HOOKS,
        "llm_provider": settings.LLM_PROVIDER,
    }


# --- Automated Evaluation Hooks (exact contract) ---


@app.post("/api/eval/conversations")
def eval_start_conversation(body: EvalStartRequest) -> Dict[str, Any]:
    if not settings.ENABLE_EVAL_HOOKS:
        raise HTTPException(status_code=403, detail="Eval hooks disabled (set ENABLE_EVAL_HOOKS=true)")
    try:
        res = start_eval_conversation(body.awb, body.tms_api_key)
        return {"conversation_id": res["conversation_id"], "messages": res["messages"]}
    except TMSClientError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc))


@app.post("/api/eval/conversations/{conv_id}/messages")
def eval_send_message(conv_id: str, body: MessageRequest) -> Dict[str, Any]:
    if not settings.ENABLE_EVAL_HOOKS:
        raise HTTPException(status_code=403, detail="Eval hooks disabled (set ENABLE_EVAL_HOOKS=true)")
    try:
        res = handle_customer_message(conv_id, body.text)
        return {"messages": res["messages"]}
    except KeyError:
        raise HTTPException(status_code=404, detail="Conversation not found")


@app.get("/api/eval/report")
def get_eval_report() -> Dict[str, Any]:
    report_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "eval_report.json")
    if not os.path.exists(report_path):
        raise HTTPException(status_code=404, detail="Run python eval_harness.py first to generate eval_report.json")
    with open(report_path, "r", encoding="utf-8") as f:
        return json.load(f)


# --- Ops Console & Customer Chat Endpoints ---


@app.get("/api/conversations")
def api_list_conversations(
    status: Optional[str] = Query(None),
    brand: Optional[str] = Query(None),
    reason_code: Optional[str] = Query(None),
    language: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
) -> Dict[str, Any]:
    return {"items": list_conversations(status, brand, reason_code, language, search, limit)}


@app.get("/api/conversations/{conv_id}")
def api_get_conversation(conv_id: str) -> Dict[str, Any]:
    detail = get_conversation_detail(conv_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return detail


@app.post("/api/conversations/{conv_id}/messages")
def api_customer_message(conv_id: str, body: MessageRequest) -> Dict[str, Any]:
    try:
        return handle_customer_message(conv_id, body.text)
    except KeyError:
        raise HTTPException(status_code=404, detail="Conversation not found")


@app.post("/api/conversations/{conv_id}/takeover")
def api_takeover(conv_id: str, body: TakeoverRequest) -> Dict[str, Any]:
    try:
        return toggle_human_takeover(conv_id, body.enabled)
    except KeyError:
        raise HTTPException(status_code=404, detail="Conversation not found")


@app.post("/api/conversations/{conv_id}/ops-reply")
def api_ops_reply(conv_id: str, body: OpsReplyRequest) -> Dict[str, Any]:
    try:
        return send_ops_reply(conv_id, body.text, body.agent_name or "Ops Agent")
    except KeyError:
        raise HTTPException(status_code=404, detail="Conversation not found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/conversations/{conv_id}/remind")
def api_send_reminder(conv_id: str) -> Dict[str, Any]:
    try:
        return send_reminder(conv_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Conversation not found")


@app.post("/api/conversations/{conv_id}/voice-fallback")
def api_voice_fallback(conv_id: str) -> Dict[str, Any]:
    try:
        return trigger_voice_fallback(conv_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Conversation not found")


@app.post("/api/conversations/seed-sample")
def api_seed_sample(limit: int = Query(12, ge=1, le=50)) -> Dict[str, Any]:
    try:
        return seed_sample_conversations(limit=limit)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/api/tms/poll")
def api_poll_tms(body: PollRequest) -> Dict[str, Any]:
    key = body.tms_api_key or settings.TMS_API_KEY
    if not key:
        raise HTTPException(status_code=400, detail="Provide tms_api_key or set TMS_API_KEY env var")
    client = TMSClient(api_key=key)
    try:
        ndrs = client.list_open_ndrs(max_pages=body.max_pages or 1, per_page=50)
    except TMSClientError as exc:
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc))
    existing = {c["awb"] for c in list_conversations(limit=500)}
    created = 0
    for ndr in ndrs:
        if ndr.get("awb") not in existing:
            create_conversation_from_ndr(ndr, tms_api_key=key)
            existing.add(ndr.get("awb"))
            created += 1
    return {"fetched": len(ndrs), "created": created}


@app.post("/api/tms/webhook")
def api_tms_webhook(payload: Dict[str, Any]) -> Dict[str, Any]:
    ndr = payload.get("data") or payload
    res = create_conversation_from_ndr(ndr, tms_api_key=settings.TMS_API_KEY or None)
    return {"received": True, "conversation_id": res["conversation_id"]}


@app.get("/api/metrics")
def api_metrics() -> Dict[str, Any]:
    return compute_metrics()


@app.get("/api/brands")
def api_list_brands() -> Dict[str, Any]:
    return {"items": list_brand_configs()}


@app.put("/api/brands/{brand}")
def api_update_brand(brand: str, body: BrandConfigUpdate) -> Dict[str, Any]:
    updated = upsert_brand_config(brand, body.dict(exclude_none=True))
    return {"brand": brand, **updated}


# --- Serve built React frontend in single-container production deploy ---

_FRONTEND_DIST = os.path.abspath(
    os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "frontend", "dist")
)
if os.path.isdir(_FRONTEND_DIST):
    assets_dir = os.path.join(_FRONTEND_DIST, "assets")
    if os.path.isdir(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = os.path.join(_FRONTEND_DIST, full_path)
        if full_path and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(os.path.join(_FRONTEND_DIST, "index.html"))
