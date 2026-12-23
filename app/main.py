"""ShopCare FastAPI app — local after-sales customer-service Agent MVP."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from . import config
from .agent import chat as agent_chat
from .db import get_store
from .kb import kb_stats
from .schemas import ChatRequest, ChatResponse, RefundReviewRequest

logger = logging.getLogger("shopcare")
logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(levelname)s %(name)s: %(message)s")

app = FastAPI(
    title="ShopCare 智能客服 Agent",
    description="电商售后智能客服 MVP：多 Agent Handoffs + Sessions + 政策 RAG + 订单工具 + 退款人工审批",
    version="0.1.0",
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict:
    store = get_store()
    return {
        "status": "ok",
        "service": "ShopCare",
        "version": "0.1.0",
        "model": config.LLM_MODEL,
        "api_key_configured": bool(config.LLM_API_KEY) and not config.LLM_API_KEY.startswith("REPLACE_WITH"),
        "today": config.TODAY.isoformat(),
        "stats": store.stats(),
        "kb": kb_stats(),
        "note": "Demo mock data only. Refund approval changes local SQLite records; no real payment happens.",
    }


@app.get("/api/orders")
def orders() -> dict:
    """List fake orders (for the UI's demo order picker)."""
    store = get_store()
    return {"orders": store.list_orders(), "note": "全部为虚构演示数据"}


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    if not req.message.strip():
        raise HTTPException(status_code=422, detail="message must not be empty")
    try:
        result = await agent_chat(req.message.strip(), session_id=req.session_id)
        return ChatResponse.model_validate(result)
    except Exception as exc:
        logger.exception("Chat failed")
        raise HTTPException(status_code=502, detail=f"Agent error: {type(exc).__name__}: {exc}") from exc


@app.get("/api/refunds")
def refunds(status: str | None = None) -> dict:
    if status is not None and status not in {"pending", "approved", "rejected"}:
        raise HTTPException(status_code=400, detail="status must be pending/approved/rejected")
    store = get_store()
    return {"refunds": store.list_refund_proposals(status=status)}


@app.post("/api/refunds/{proposal_id}/review")
def review_refund(proposal_id: int, req: RefundReviewRequest) -> dict:
    """Human approval step. No write action changes a refund state without this call."""
    store = get_store()
    result = store.review_refund(proposal_id, req.decision, reviewer=req.reviewer, note=req.note)
    err = result.get("error")
    if err == "not_found":
        raise HTTPException(status_code=404, detail=result.get("message", "not found"))
    if err == "already_reviewed":
        raise HTTPException(status_code=409, detail=result.get("message", "already reviewed"))
    if err:
        raise HTTPException(status_code=400, detail=result.get("message", err))
    return result


@app.get("/api/tickets")
def tickets() -> dict:
    return {"tickets": get_store().list_tickets()}


@app.get("/api/audit")
def audit(limit: int = 20) -> dict:
    return {"audit": get_store().list_audit(limit=max(1, min(limit, 100)))}


@app.get("/api/eval-summary")
def eval_summary() -> dict:
    path = config.EVAL_RESULTS
    if not path.exists():
        return {"available": False}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"available": True, **{k: v for k, v in data.items() if k != "details"}}
    except Exception as exc:
        return {"available": False, "message": str(exc)}
