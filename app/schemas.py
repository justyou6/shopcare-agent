"""Pydantic request/response schemas for ShopCare."""
from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=80)


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    handoffs: list[str] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    pending_refunds: list[dict[str, Any]] = Field(default_factory=list)
    usage: dict[str, Any] = Field(default_factory=dict)
    latency_ms: float
    model: str
    note: str = "演示环境的退款/工单只写入本地 mock 数据库，不会发生真实支付。"


class RefundReviewRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    reviewer: str = Field(default="demo-reviewer", max_length=60)
    note: str = Field(default="", max_length=500)
