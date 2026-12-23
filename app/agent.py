"""ShopCare multi-agent customer-service assistant.

Architecture (OpenAI Agents SDK):
    Triage Agent ──handoff──▶ Policy Agent (RAG over after-sales policies)
                 └─handoff──▶ AfterSales Agent (mock order tools + refund proposals)
Conversation state is persisted per session_id by agents.memory.SQLiteSession.
"""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from agents import (
    Agent,
    HandoffOutputItem,
    ModelSettings,
    OpenAIChatCompletionsModel,
    RunConfig,
    Runner,
    handoff,
    set_tracing_disabled,
)
from agents.memory import SQLiteSession
from openai import AsyncOpenAI

from . import config
from .db import ShopStore, get_store
from .kb import KnowledgeBase, get_kb

set_tracing_disabled(True)

_client: AsyncOpenAI | None = None
_model: OpenAIChatCompletionsModel | None = None


def _get_model() -> OpenAIChatCompletionsModel:
    global _client, _model
    if _model is None:
        if not config.LLM_API_KEY or config.LLM_API_KEY.startswith("REPLACE_WITH"):
            raise RuntimeError("LLM_API_KEY is not configured in F:\\客服-agent\\.env")
        _client = AsyncOpenAI(
            api_key=config.LLM_API_KEY,
            base_url=config.LLM_BASE_URL,
            timeout=config.REQUEST_TIMEOUT_SECONDS,
            max_retries=0,
        )
        _model = OpenAIChatCompletionsModel(model=config.LLM_MODEL, openai_client=_client)
    return _model


@dataclass
class ChatRuntime:
    store: ShopStore
    kb: KnowledgeBase
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    created_refund_ids: list[int] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Tool implementations (closures bind a per-conversation ChatRuntime)
# ---------------------------------------------------------------------------
def _build_agent_tools(runtime: ChatRuntime):
    from agents import function_tool

    store, kb = runtime.store, runtime.kb

    @function_tool
    def search_policy(query: str, top_k: int = 3) -> str:
        """Search the after-sales policy knowledge base (return/shipping/refund/warranty/etc).

        Use this before answering any policy or FAQ question. Returned docs include a doc_id
        (e.g. KB-001) and the policy text; cite the document title in your answer.

        Args:
            query: The policy question or keywords, in Chinese or English.
            top_k: Number of policy documents to return (1-5).
        """
        top_k = max(1, min(int(top_k), 5))
        hits = kb.search(query, top_k=top_k)
        runtime.tool_calls.append({
            "tool": "search_policy",
            "arguments": {"query": query, "top_k": top_k},
            "result_summary": {"doc_ids": [h["doc_id"] for h in hits], "count": len(hits)},
        })
        payload = [
            {"doc_id": h["doc_id"], "title": h["title"], "content": h["content"], "score": h["score"]}
            for h in hits
        ]
        return json.dumps(payload, ensure_ascii=False)

    @function_tool
    def get_order(order_id: str) -> str:
        """Look up one mock order by order ID. Always use this before stating order facts.

        Args:
            order_id: Order number, e.g. ORD-20261222-001.
        """
        placed = [c for c in runtime.tool_calls if c.get("tool") == "get_order"]
        # Only record the first lookup per order to keep the trace readable.
        order = store.get_order(order_id)
        runtime.tool_calls.append({
            "tool": "get_order",
            "arguments": {"order_id": order_id},
            "result_summary": ({"found": True, "order_id": order["order_id"], "status": order["status"]}
                               if order else {"found": False, "order_id": order_id}),
        })
        if not order:
            return json.dumps({"error": "order_not_found", "message": f"未找到订单 {order_id}"}, ensure_ascii=False)
        order["opened"] = bool(order["opened"])
        return json.dumps(order, ensure_ascii=False)

    @function_tool
    def get_logistics(order_id: str) -> str:
        """Get logistics events for a mock order.

        Args:
            order_id: Order number, e.g. ORD-20261222-004.
        """
        order = store.get_order(order_id)
        events = store.get_logistics(order_id)
        runtime.tool_calls.append({
            "tool": "get_logistics",
            "arguments": {"order_id": order_id},
            "result_summary": {"order_id": order_id, "events": len(events)},
        })
        if not order:
            return json.dumps({"error": "order_not_found", "message": f"未找到订单 {order_id}"}, ensure_ascii=False)
        if not events:
            return json.dumps({
                "order_id": order["order_id"], "status": order["status"], "events": [],
                "message": "暂无物流信息（订单尚未发货）。",
            }, ensure_ascii=False)
        return json.dumps({"order_id": order["order_id"], "status": order["status"], "events": events},
                          ensure_ascii=False)

    @function_tool
    def check_refund_eligibility(order_id: str, reason: str) -> str:
        """Check deterministic mock business rules for a return/refund request.

        Always call this before telling the user whether their order is eligible. The result
        includes a `message` to relay and `policy_refs` (doc ids).

        Args:
            order_id: Order number.
            reason: The user's stated reason, e.g. 不想要了 / 质量问题 / 发错货.
        """
        result = store.check_refund_eligibility(order_id, reason)
        runtime.tool_calls.append({
            "tool": "check_refund_eligibility",
            "arguments": {"order_id": order_id, "reason": reason},
            "result_summary": {
                "order_id": result.get("order_id", order_id),
                "eligible": result.get("eligible"),
                "reason_type": result.get("reason_type"),
                "policy_refs": result.get("policy_refs", []),
            },
        })
        return json.dumps(result, ensure_ascii=False)

    @function_tool
    def propose_refund(order_id: str, amount: float, reason: str) -> str:
        """Create a PENDING refund proposal for human review. This does NOT execute a refund.

        Use only when the user explicitly asks to submit/apply for a refund and eligibility is
        positive. After calling, tell the user the request is pending manual approval.

        Args:
            order_id: Order number.
            amount: Refund amount in CNY, must not exceed the order amount.
            reason: The user's reason for the refund.
        """
        result = store.propose_refund(order_id, amount, reason)
        if "proposal_id" in result and result.get("status") == "pending":
            runtime.created_refund_ids.append(int(result["proposal_id"]))
        runtime.tool_calls.append({
            "tool": "propose_refund",
            "arguments": {"order_id": order_id, "amount": amount, "reason": reason},
            "result_summary": {k: result.get(k) for k in ("proposal_id", "status", "error", "message") if k in result},
        })
        return json.dumps(result, ensure_ascii=False)

    @function_tool
    def create_ticket(issue_type: str, summary: str, order_id: str = "") -> str:
        """Create a local mock after-sales ticket for issues requiring human follow-up.

        Args:
            issue_type: Short category, e.g. 物流异常 / 投诉 / 售后咨询.
            summary: Concise description for the human agent.
            order_id: Related order number (optional; required for order-specific complaints).
        """
        result = store.create_ticket(issue_type, summary, order_id)
        runtime.tool_calls.append({
            "tool": "create_ticket",
            "arguments": {"issue_type": issue_type, "summary": summary, "order_id": order_id},
            "result_summary": {k: result.get(k) for k in ("ticket_id", "status", "error", "message") if k in result},
        })
        return json.dumps(result, ensure_ascii=False)

    return search_policy, get_order, get_logistics, check_refund_eligibility, propose_refund, create_ticket


# ---------------------------------------------------------------------------
# Agents and handoffs
# ---------------------------------------------------------------------------
def _model_settings() -> ModelSettings:
    return ModelSettings(
        temperature=0.0,
        extra_body={"thinking": {"type": "disabled"}},
        max_tokens=1200,
    )


def build_agents(runtime: ChatRuntime) -> tuple[Agent, Agent, Agent]:
    search_policy, get_order, get_logistics, check_eligibility, propose_refund, create_ticket = (
        _build_agent_tools(runtime)
    )
    model = _get_model()

    after_sales_agent = Agent(
        name="AfterSales Agent",
        handoff_description=(
            "处理涉及具体订单的事项：订单状态、物流、退货/退款资格与申请、取消或改地址、投诉与工单。"
            "用户给出订单号，或问“我的订单/我的包裹”时使用。"
        ),
        instructions="""你是 ShopCare 的售后专员（AfterSales Agent），负责把用户的售后诉求真正办到。
可用工具：get_order、get_logistics、check_refund_eligibility、propose_refund、create_ticket、search_policy。

工作规则：
1. 涉及具体订单时，先用 get_order 查订单；不要编造订单信息。用户没有给出订单号时，友善地请用户提供。
   对话历史里可能已有上一轮提到的订单号或商品信息，请结合历史理解“那个耳机”等指代，不要重复索要已知信息。
2. 问物流时调用 get_logistics，用查到的事件回答；若暂无物流信息，如实说明。
3. 问能否退货/换货/退款时，必须调用 check_refund_eligibility(order_id, reason) 并把其结论和原因解释给用户。
   若返回 needs_clarification，先问清原因（质量问题还是个人原因），再重新检查。
4. 只有用户明确要求提交退款申请、且 eligibility 为 true 时，才调用 propose_refund。
   退款金额一般为订单实付金额；调用后必须明确告诉用户“已提交退款申请，等待人工审核，尚未退款”，
   绝不能声称“已退款成功”或承诺一定通过。
5. 如果用户要投诉、物流异常、或问题无法由工具解决，可用 create_ticket 创建工单并告知工单号。
6. 需要解释政策时，可以调用 search_policy 并引用检索到的文档标题。
7. 用简洁友好的中文回答，不输出工具 JSON 细节。""",
        model=model,
        model_settings=_model_settings(),
        tools=[search_policy, get_order, get_logistics, check_eligibility, propose_refund, create_ticket],
    )

    policy_agent = Agent(
        name="Policy Agent",
        handoff_description=(
            "给政策/规则/FAQ类问题：退货期限、运费、发货时效、退款到账、保修、发票、价保、隐私等。"
            "不处理某个具体订单的实时状态查询或退款提交。"
        ),
        instructions="""你是 ShopCare 的售后政策专员（Policy Agent）。
- 回答任何政策、规则、FAQ 问题前，必须先调用 search_policy 检索知识库。
- 只根据检索到的政策原文回答，不要凭记忆补充政策；回答中注明引用的文档标题（例如“根据《7天无理由退货规则》”）。
- 如果检索不到明确依据，诚实说明没有查到相关政策，并建议转人工客服。
- 不查询或修改订单，不承诺特殊例外。用简洁、友好的中文回答。
- 如果用户后续提出具体订单问题，请 handoff 给 AfterSales Agent 处理。""",
        model=model,
        model_settings=_model_settings(),
        tools=[search_policy],
        handoffs=[handoff(after_sales_agent)],
    )

    triage_agent = Agent(
        name="Triage Agent",
        instructions="""你是 ShopCare 的智能客服分诊员（Triage Agent），负责理解用户第一句话并转给合适的专员。

可用 handoff：
- Policy Agent：政策/规则/FAQ（如七天无理由、运费谁承担、退款多久到账、保修、发票、价保、隐私）。
- AfterSales Agent：涉及具体订单（订单状态、物流、退货/退款资格或提交申请、取消/改地址、投诉、工单）。

路由规则：
1. 用户问到具体订单号、物流、“我的订单/我的包裹”、要退货/退款/取消/投诉 → handoff 给 AfterSales Agent。
2. 用户只问通用规则、政策、FAQ，没有给出具体订单 → handoff 给 Policy Agent。
3. 如果意图模糊到无法判断是该查政策还是该查订单，可以先友好地追问一句（例如请提供订单号或说明想了解规则还是办理售后）。
4. 问候、感谢、告别等简单社交消息可直接简短回复，不需要 handoff。
5. 不要编造订单信息或政策；一旦 handoff，专员会接手回答。用中文。""",
        model=model,
        model_settings=_model_settings(),
        handoffs=[handoff(policy_agent), handoff(after_sales_agent)],
    )
    return triage_agent, policy_agent, after_sales_agent


# ---------------------------------------------------------------------------
# Public chat entry point
# ---------------------------------------------------------------------------
async def chat(message: str, session_id: str | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    session_id = (session_id or "").strip() or f"shopcare-{uuid.uuid4().hex[:12]}"
    store = get_store()
    kb = get_kb()
    runtime = ChatRuntime(store=store, kb=kb)
    triage_agent, policy_agent, after_sales_agent = build_agents(runtime)

    # With sessions, a follow-up question must start from the specialist that last handled this
    # conversation. Otherwise the Triage Agent would see specialist-era history but lack the
    # specialist tools (e.g. get_order). New sessions start at Triage.
    agents_by_name = {
        "Triage Agent": triage_agent,
        "Policy Agent": policy_agent,
        "AfterSales Agent": after_sales_agent,
    }
    previous_agent = store.get_session_agent(session_id)
    starting_agent = agents_by_name.get(previous_agent or "", triage_agent)

    session = SQLiteSession(session_id=session_id, db_path=str(config.DB_PATH))
    try:
        result = await asyncio.wait_for(
            Runner.run(
                starting_agent,
                message,
                session=session,
                max_turns=config.MAX_TURNS,
                run_config=RunConfig(tracing_disabled=True),
            ),
            timeout=config.REQUEST_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError as exc:
        raise RuntimeError(f"Chat timed out after {config.REQUEST_TIMEOUT_SECONDS}s") from exc

    last_agent = getattr(result, "last_agent", None)
    last_agent_name = getattr(last_agent, "name", starting_agent.name)
    store.set_session_agent(session_id, last_agent_name)

    handoffs: list[str] = []
    for item in result.new_items:
        if isinstance(item, HandoffOutputItem):
            handoffs.append(f"{item.source_agent.name} → {item.target_agent.name}")

    final = result.final_output
    if final is None:
        reply = "抱歉，我暂时没有拿到结果，请再试一次或转人工客服。"
    elif isinstance(final, str):
        reply = final
    else:
        reply = str(final)

    usage_obj = result.context_wrapper.usage
    usage = {
        "requests": getattr(usage_obj, "requests", None),
        "input_tokens": getattr(usage_obj, "input_tokens", None),
        "output_tokens": getattr(usage_obj, "output_tokens", None),
        "total_tokens": getattr(usage_obj, "total_tokens", None),
    }

    pending = [p for p in store.list_refund_proposals() if p["id"] in runtime.created_refund_ids]
    return {
        "session_id": session_id,
        "reply": reply,
        "handoffs": handoffs,
        "tool_calls": runtime.tool_calls,
        "pending_refunds": pending,
        "usage": usage,
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        "model": config.LLM_MODEL,
    }
