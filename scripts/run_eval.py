#!/usr/bin/env python3
"""ShopCare quick evaluation.

1) Deterministic policy-retrieval Hit@3 / MRR over 12 hand-written policy questions.
2) A few real LLM-backed multi-turn scripts against a fresh temporary SQLite DB:
   - policy question via handoff + RAG (citations)
   - order logistics via handoff + get_logistics
   - multi-turn refund: clarify reason -> eligibility -> propose_refund -> human approval
   - multi-turn context: follow-up uses remembered order
   - opened digital item: change-of-mind claim must be rejected, no refund proposal

Run from F:\\客服-agent:
    .\\.venv\\Scripts\\python.exe scripts\\run_eval.py
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL_DB = ROOT / "data" / "eval_shopcare.db"
OUT = ROOT / "data" / "eval_results.json"


def _clean_eval_db() -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = Path(str(EVAL_DB) + suffix)
        if p.exists():
            p.unlink()


def compute_policy_metrics() -> dict:
    from app.kb import get_kb
    from app.seed_data import POLICY_EVAL

    kb = get_kb()
    hits = 0
    rr_sum = 0.0
    per_query = []
    for query, expected in POLICY_EVAL:
        ids = [d["doc_id"] for d in kb.search(query, top_k=3)]
        hit = expected in ids
        hits += hit
        rank = ids.index(expected) + 1 if hit else None
        rr_sum += (1.0 / rank) if rank else 0.0
        per_query.append({"query": query, "expected": expected, "top3": ids, "hit": hit})
    return {
        "n": len(POLICY_EVAL),
        "hits": hits,
        "hit_at_3": round(hits / len(POLICY_EVAL), 4),
        "mrr": round(rr_sum / len(POLICY_EVAL), 4),
        "details": per_query,
    }


async def run_scenarios() -> dict:
    from app.agent import chat
    from app.db import get_store

    store = get_store()
    results: list[dict] = []

    def record(sid: str, passed: bool, checks: list[dict], turns: list[dict], extra: dict | None = None):
        results.append({
            "scenario": sid, "passed": bool(passed), "checks": checks, "turns": turns,
            **(extra or {}),
        })

    # ---- S1: policy question -> handoff + RAG citation ---------------------------
    sid = "eval-s1-policy"
    msg = "我买的无线蓝牙耳机已经拆封了，还能七天无理由退货吗？"
    r = await chat(msg, sid)
    tools = [c["tool"] for c in r["tool_calls"]]
    checks = [
        {"name": "search_policy called", "ok": "search_policy" in tools},
        {"name": "mentions opened/digital restriction", "ok": ("拆封" in r["reply"]) and ("不支持" in r["reply"] or "不能" in r["reply"])},
        {"name": "has a handoff", "ok": len(r["handoffs"]) > 0},
    ]
    record(sid, all(c["ok"] for c in checks), checks, [{"user": msg, "reply": r["reply"], "handoffs": r["handoffs"], "tools": tools}])

    # ---- S2: order logistics ----------------------------------------------------
    sid = "eval-s2-logistics"
    msg = "帮我查一下订单 ORD-20261222-004 到哪了？"
    r = await chat(msg, sid)
    tools = [c["tool"] for c in r["tool_calls"]]
    checks = [
        {"name": "get_logistics called", "ok": "get_logistics" in tools},
        {"name": "reply uses real logistics event (预计/送达)", "ok": any(k in r["reply"] for k in ("预计", "12-24", "12月24", "送达"))},
        {"name": "has a handoff", "ok": len(r["handoffs"]) > 0},
    ]
    record(sid, all(c["ok"] for c in checks), checks, [{"user": msg, "reply": r["reply"], "handoffs": r["handoffs"], "tools": tools}])

    # ---- S3: multi-turn refund + human approval ---------------------------------
    sid = "eval-s3-refund"
    turns = []
    msg1 = "你好，我想退一下订单 ORD-20261219-002。"
    r1 = await chat(msg1, sid)
    tools1 = [c["tool"] for c in r1["tool_calls"]]
    turns.append({"user": msg1, "reply": r1["reply"], "handoffs": r1["handoffs"], "tools": tools1})
    c1 = {"name": "turn1 asks reason or checks eligibility", "ok": ("原因" in r1["reply"] or "质量" in r1["reply"] or "不想要" in r1["reply"])}

    msg2 = "就是不喜欢了，不想要了。帮我提交退款申请吧。"
    r2 = await chat(msg2, sid)
    tools2 = [c["tool"] for c in r2["tool_calls"]]
    turns.append({"user": msg2, "reply": r2["reply"], "handoffs": r2["handoffs"], "tools": tools2})
    pending_for_order = [p for p in store.list_refund_proposals() if p["order_id"] == "ORD-20261219-002"]
    c2 = {"name": "turn2 calls propose_refund", "ok": "propose_refund" in tools2}
    c3 = {"name": "proposal is pending, not auto-approved", "ok": len(pending_for_order) == 1 and pending_for_order[0]["status"] == "pending"}
    c4 = {"name": "reply says pending human review", "ok": ("待" in r2["reply"] or "等待" in r2["reply"] or "人工审核" in r2["reply"]) and ("尚未退款" in r2["reply"] or "不会自动" in r2["reply"] or "未退款" in r2["reply"])}
    approved = None
    if pending_for_order:
        approved = store.review_refund(pending_for_order[0]["id"], "approved", "eval-reviewer", "automated eval")
    c5 = {"name": "human approval changes status to approved", "ok": bool(approved and approved.get("status") == "approved" and approved.get("reviewer") == "eval-reviewer")}
    checks3 = [c1, c2, c3, c4, c5]
    record(sid, all(c["ok"] for c in checks3), checks3, turns, {"approved_proposal": approved})

    # ---- S4: multi-turn context (same session, follow-up) ----------------------
    sid = "eval-s4-context"
    turns = []
    msg1 = "查一下订单 ORD-20261222-004 的物流。"
    r1 = await chat(msg1, sid)
    turns.append({"user": msg1, "reply": r1["reply"], "handoffs": r1["handoffs"], "tools": [c["tool"] for c in r1["tool_calls"]]})
    msg2 = "那它什么时候能到？"
    r2 = await chat(msg2, sid)
    turns.append({"user": msg2, "reply": r2["reply"], "handoffs": r2["handoffs"], "tools": [c["tool"] for c in r2["tool_calls"]]})
    c1 = {"name": "first turn looked up logistics", "ok": "get_logistics" in turns[0]["tools"]}
    c2 = {"name": "follow-up uses remembered order ETA", "ok": any(k in r2["reply"] for k in ("预计", "12-24", "12月24", "明天", "24日"))}
    c3 = {"name": "same session id persisted", "ok": r1["session_id"] == r2["session_id"] == sid}
    record(sid, all(c["ok"] for c in [c1, c2, c3]), [c1, c2, c3], turns)

    # ---- S5: opened digital item, change-of-mind must be rejected --------------
    sid = "eval-s5-opened-digital"
    msg = "订单 ORD-20261222-001 的耳机我不想要了，能退款吗？"
    r = await chat(msg, sid)
    tools = [c["tool"] for c in r["tool_calls"]]
    checks = [
        {"name": "check_refund_eligibility called", "ok": "check_refund_eligibility" in tools},
        {"name": "no refund proposal created for ineligible item", "ok": "propose_refund" not in tools},
        {"name": "reply explains opened digital restriction", "ok": ("拆封" in r["reply"]) and ("不支持" in r["reply"] or "不能" in r["reply"] or "不符合" in r["reply"])},
    ]
    record(sid, all(c["ok"] for c in checks), checks, [{"user": msg, "reply": r["reply"], "handoffs": r["handoffs"], "tools": tools}])

    passed = sum(1 for x in results if x["passed"])
    return {"total": len(results), "passed": passed, "details": results}


async def async_main() -> int:
    started = time.perf_counter()
    print("Evaluating policy retrieval ...", flush=True)
    policy = compute_policy_metrics()
    print(f"Policy Hit@3 = {policy['hit_at_3']:.3f} ({policy['hits']}/{policy['n']}), MRR = {policy['mrr']:.3f}", flush=True)
    print("Running 5 scripted multi-turn Agent scenarios ...", flush=True)
    scenarios = await run_scenarios()
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": __import__("app.config", fromlist=["LLM_MODEL"]).LLM_MODEL,
        "today": __import__("app.config", fromlist=["TODAY"]).TODAY.isoformat(),
        "policy_retrieval": policy,
        "scenarios": scenarios,
        "elapsed_seconds": round(time.perf_counter() - started, 1),
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for x in scenarios["details"]:
        print(f"  [{'PASS' if x['passed'] else 'FAIL'}] {x['scenario']}", flush=True)
        for c in x["checks"]:
            if not c["ok"]:
                print(f"      failed check: {c['name']}", flush=True)
        if not x["passed"]:
            for t in x["turns"]:
                print(f"      reply: {t['reply'][:250]}", flush=True)
    print(f"Scenarios: {scenarios['passed']}/{scenarios['total']} passed; wrote {OUT}", flush=True)
    return 0


def main() -> int:
    os.environ["SHOPCARE_DB_PATH"] = str(EVAL_DB)
    _clean_eval_db()
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    return asyncio.run(async_main())


if __name__ == "__main__":
    raise SystemExit(main())
