"""SQLite-backed mock OMS / after-sales store.

This is deliberately a *mock* store: approving a refund changes a local record only. No payment
provider, carrier or real customer data is connected.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

from . import config
from .seed_data import LOGISTICS, ORDERS

_SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    product TEXT NOT NULL,
    category TEXT NOT NULL,
    amount REAL NOT NULL,
    ordered_at TEXT NOT NULL,
    delivered_at TEXT,
    status TEXT NOT NULL,
    opened INTEGER NOT NULL DEFAULT 0,
    phone_last4 TEXT,
    return_window_days INTEGER NOT NULL DEFAULT 7
);
CREATE TABLE IF NOT EXISTS logistics_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL,
    time TEXT NOT NULL,
    location TEXT,
    description TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT,
    issue_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS refund_proposals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL,
    amount REAL NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    reviewer TEXT,
    review_note TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_session_meta (
    session_id TEXT PRIMARY KEY,
    last_agent TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

_QUALITY_WORDS = (
    "质量问题", "质量", "坏了", "坏掉", "损坏", "破损", "故障", "不能用", "无法使用",
    "没法用", "漏发", "错发", "发错", "过期", "变质", "异常", "无法开机", "不工作",
    "defect", "broken", "not working", "faulty",
)
_CHANGE_WORDS = (
    "不想要", "不喜欢", "不需要", "无理由", "买错", "买重", "不合适", "尺码",
    "颜色不喜欢", "change my mind", "don't want", "don’t want", "no reason",
)


def classify_reason(reason: str) -> str:
    """Classify free-text refund reasons into quality_issue / change_of_mind / unknown."""
    text = (reason or "").lower()
    if any(w.lower() in text for w in _QUALITY_WORDS):
        return "quality_issue"
    if any(w.lower() in text for w in _CHANGE_WORDS):
        return "change_of_mind"
    return "unknown"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class ShopStore:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else config.DB_PATH

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(str(self.path), timeout=15)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    # ------------------------------------------------------------------ setup
    def initialize(self, force_seed: bool = False) -> None:
        with self.connect() as con:
            con.executescript(_SCHEMA)
            count = con.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
            if count == 0 or force_seed:
                if force_seed:
                    con.execute("DELETE FROM refund_proposals")
                    con.execute("DELETE FROM tickets")
                    con.execute("DELETE FROM logistics_events")
                    con.execute("DELETE FROM orders")
                con.executemany(
                    """INSERT INTO orders
                       (order_id, product, category, amount, ordered_at, delivered_at, status,
                        opened, phone_last4, return_window_days)
                       VALUES (:order_id, :product, :category, :amount, :ordered_at, :delivered_at,
                               :status, :opened, :phone_last4, :return_window_days)""",
                    ORDERS,
                )
                events = []
                for order_id, rows in LOGISTICS.items():
                    for time_str, location, desc in rows:
                        events.append((order_id, time_str, location, desc))
                con.executemany(
                    "INSERT INTO logistics_events (order_id, time, location, description) VALUES (?,?,?,?)",
                    events,
                )
                con.execute(
                    "INSERT INTO audit_log (action, detail, created_at) VALUES (?,?,?)",
                    ("seed_mock_store", f"{len(ORDERS)} fake orders + {len(events)} logistics events", _now()),
                )

    # ------------------------------------------------------------------ reads
    @staticmethod
    def _norm(order_id: str) -> str:
        return (order_id or "").strip().upper()

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        with self.connect() as con:
            row = con.execute("SELECT * FROM orders WHERE order_id = ?", (self._norm(order_id),)).fetchone()
            return dict(row) if row else None

    def list_orders(self) -> list[dict[str, Any]]:
        with self.connect() as con:
            rows = con.execute("SELECT * FROM orders ORDER BY ordered_at DESC, order_id").fetchall()
            return [dict(r) for r in rows]

    def get_logistics(self, order_id: str) -> list[dict[str, Any]]:
        with self.connect() as con:
            rows = con.execute(
                "SELECT time, location, description FROM logistics_events WHERE order_id = ? ORDER BY time, id",
                (self._norm(order_id),),
            ).fetchall()
            return [dict(r) for r in rows]

    def stats(self) -> dict[str, int]:
        with self.connect() as con:
            return {
                "orders": con.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
                "pending_refunds": con.execute(
                    "SELECT COUNT(*) FROM refund_proposals WHERE status='pending'"
                ).fetchone()[0],
                "tickets": con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0],
            }

    # ------------------------------------------------------------------ business rules
    def check_refund_eligibility(self, order_id: str, reason: str) -> dict[str, Any]:
        """Deterministic mock policy rules. The Agent must call this instead of guessing."""
        order = self.get_order(order_id)
        if not order:
            return {
                "eligible": False,
                "error": "order_not_found",
                "message": f"未找到订单 {self._norm(order_id)}，请核对订单号。",
            }
        reason_type = classify_reason(reason)
        base: dict[str, Any] = {
            "order_id": order["order_id"],
            "product": order["product"],
            "category": order["category"],
            "order_status": order["status"],
            "opened": bool(order["opened"]),
            "reason": reason,
            "reason_type": reason_type,
            "policy_refs": [],
        }
        if reason_type == "unknown":
            return {
                **base,
                "eligible": None,
                "status": "needs_clarification",
                "message": "退货原因不明确：是商品质量问题，还是个人原因不想要了？请先说明原因。",
                "policy_refs": ["KB-001", "KB-004"],
            }

        status = order["status"]
        if status in {"paid", "pending_ship", "pending_payment"}:
            return {
                **base,
                "eligible": True,
                "message": "订单尚未发货，可申请取消订单退款；需要人工审批，审批前不会自动退款。",
                "policy_refs": ["KB-009", "KB-003"],
            }
        if status == "shipped":
            return {
                **base,
                "eligible": False,
                "message": "包裹运输中，不能直接退款；可联系快递拒收，或签收后按退货流程申请。",
                "policy_refs": ["KB-002", "KB-009"],
            }
        if status == "cancelled":
            return {**base, "eligible": False, "message": "订单已取消。", "policy_refs": []}
        if status != "delivered":
            return {**base, "eligible": False, "message": f"当前订单状态为 {status}，请转人工客服确认。", "policy_refs": []}

        delivered = date.fromisoformat(order["delivered_at"])
        days = (config.TODAY - delivered).days
        base["days_since_delivery"] = days
        base["return_window_days"] = order["return_window_days"]

        if reason_type == "change_of_mind":
            if order["category"] == "生鲜":
                return {**base, "eligible": False,
                        "message": "生鲜类商品不支持7天无理由退货；如果是质量问题，请说明具体问题并提供凭证。",
                        "policy_refs": ["KB-001"]}
            if order["category"] == "数码" and order["opened"]:
                return {**base, "eligible": False,
                        "message": "数码商品已拆封，不支持7天无理由退货；如存在质量问题，请说明具体故障并申请质量保障。",
                        "policy_refs": ["KB-001", "KB-004"]}
            if order["category"] == "食品" and order["opened"]:
                return {**base, "eligible": False,
                        "message": "食品类商品拆封后不支持7天无理由退货；如存在质量问题，请说明并申请质量保障。",
                        "policy_refs": ["KB-001", "KB-004"]}
            if days > order["return_window_days"]:
                return {**base, "eligible": False,
                        "message": f"已签收 {days} 天，超过7天无理由退货期限，无法按无理由退货办理。",
                        "policy_refs": ["KB-001"]}
            return {**base, "eligible": True,
                    "message": "符合7天无理由退货条件：商品完好且已签收不超过7天。无理由退货运费一般由买家承担；需提交退款申请并等待人工审批。",
                    "policy_refs": ["KB-001", "KB-003"]}

        # quality_issue
        if days <= 15:
            return {**base, "eligible": True,
                    "message": "签收15天内出现质量问题，符合退货/换货/维修条件；需要提供照片或视频等凭证，并由人工审核。",
                    "policy_refs": ["KB-004", "KB-003"]}
        return {**base, "eligible": False,
                "message": "签收已超过15天，超过质量问题退换期限；建议按保修条款处理或转人工确认。",
                "policy_refs": ["KB-004"]}

    # ------------------------------------------------------------------ writes
    def create_ticket(self, issue_type: str, summary: str, order_id: str = "") -> dict[str, Any]:
        issue_type = (issue_type or "").strip()
        summary = (summary or "").strip()
        if not issue_type or not summary:
            return {"error": "issue_type and summary are required"}
        if order_id:
            order_id = self._norm(order_id)
            if not self.get_order(order_id):
                return {"error": f"order_not_found: {order_id}"}
        now = _now()
        with self.connect() as con:
            cur = con.execute(
                "INSERT INTO tickets (order_id, issue_type, summary, status, created_at) VALUES (?,?,?,?,?)",
                (order_id or None, issue_type, summary, "open", now),
            )
            ticket_id = cur.lastrowid
            con.execute(
                "INSERT INTO audit_log (action, detail, created_at) VALUES (?,?,?)",
                ("create_ticket", f"ticket_id={ticket_id}; order_id={order_id or '-'}; type={issue_type}", now),
            )
        return {"ticket_id": ticket_id, "order_id": order_id or None, "issue_type": issue_type,
                "summary": summary, "status": "open", "message": "工单已创建，客服会尽快跟进。"}

    def propose_refund(self, order_id: str, amount: float, reason: str) -> dict[str, Any]:
        order = self.get_order(order_id)
        if not order:
            return {"error": "order_not_found", "message": f"未找到订单 {order_id}。"}
        try:
            amount = round(float(amount), 2)
        except (TypeError, ValueError):
            return {"error": "invalid_amount", "message": "退款金额必须是数字。"}
        if amount <= 0:
            return {"error": "invalid_amount", "message": "退款金额必须大于 0。"}
        if amount > float(order["amount"]) + 0.001:
            return {"error": "amount_exceeds_order", "message": f"退款金额不能超过订单金额 {order['amount']}。"}
        eligibility = self.check_refund_eligibility(order_id, reason)
        if eligibility.get("eligible") is not True:
            return {"error": "not_eligible", "message": eligibility.get("message"), "eligibility": eligibility}
        with self.connect() as con:
            existing = con.execute(
                "SELECT id, status FROM refund_proposals WHERE order_id = ? AND status IN ('pending', 'approved') "
                "ORDER BY id DESC",
                (order["order_id"],),
            ).fetchone()
            if existing:
                return {"error": "existing_proposal", "proposal_id": existing["id"], "status": existing["status"],
                        "message": "该订单已有待审批或已批准的退款申请，不能重复提交。"}
            cur = con.execute(
                "INSERT INTO refund_proposals (order_id, amount, reason, status, created_at) VALUES (?,?,?,?,?)",
                (order["order_id"], amount, reason, "pending", _now()),
            )
            proposal_id = cur.lastrowid
            con.execute(
                "INSERT INTO audit_log (action, detail, created_at) VALUES (?,?,?)",
                ("propose_refund", f"proposal_id={proposal_id}; order_id={order['order_id']}; amount={amount}", _now()),
            )
        return {
            "proposal_id": proposal_id,
            "order_id": order["order_id"],
            "amount": amount,
            "status": "pending",
            "requires_human_approval": True,
            "message": "已创建退款申请，状态为待人工审批；尚未退款。",
        }

    # ------------------------------------------------------------------ approval queue
    def list_refund_proposals(self, status: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as con:
            if status:
                rows = con.execute(
                    "SELECT * FROM refund_proposals WHERE status = ? ORDER BY id DESC", (status,)
                ).fetchall()
            else:
                rows = con.execute("SELECT * FROM refund_proposals ORDER BY id DESC").fetchall()
            return [dict(r) for r in rows]

    def get_refund_proposal(self, proposal_id: int) -> dict[str, Any] | None:
        with self.connect() as con:
            row = con.execute("SELECT * FROM refund_proposals WHERE id = ?", (proposal_id,)).fetchone()
            return dict(row) if row else None

    def review_refund(self, proposal_id: int, decision: str, reviewer: str = "demo-reviewer", note: str = "") -> dict[str, Any]:
        """Approve/reject a pending proposal. This is the only place a pending refund changes state."""
        if decision not in {"approved", "rejected"}:
            return {"error": "invalid_decision", "message": "decision 必须是 approved 或 rejected。"}
        reviewer = (reviewer or "demo-reviewer").strip()[:60]
        note = (note or "").strip()[:500]
        with self.connect() as con:
            row = con.execute("SELECT * FROM refund_proposals WHERE id = ?", (proposal_id,)).fetchone()
            if not row:
                return {"error": "not_found", "message": "退款申请不存在。"}
            if row["status"] != "pending":
                return {"error": "already_reviewed", "message": f"该申请已处理，当前状态：{row['status']}。"}
            now = _now()
            con.execute(
                "UPDATE refund_proposals SET status=?, reviewed_at=?, reviewer=?, review_note=? WHERE id=?",
                (decision, now, reviewer, note, proposal_id),
            )
            con.execute(
                "INSERT INTO audit_log (action, detail, created_at) VALUES (?,?,?)",
                ("review_refund", f"proposal_id={proposal_id}; decision={decision}; reviewer={reviewer}; note={note}", now),
            )
            updated = con.execute("SELECT * FROM refund_proposals WHERE id = ?", (proposal_id,)).fetchone()
        result = dict(updated)
        result["message"] = "已批准（演示环境：仅更新本地记录，未发生真实支付）。" if decision == "approved" else "已拒绝该退款申请。"
        return result

    # ------------------------------------------------------------------ session metadata
    def get_session_agent(self, session_id: str) -> str | None:
        """Return the name of the specialist that handled this session's last turn (if any)."""
        with self.connect() as con:
            row = con.execute(
                "SELECT last_agent FROM chat_session_meta WHERE session_id = ?", (session_id,)
            ).fetchone()
            return row["last_agent"] if row else None

    def set_session_agent(self, session_id: str, agent_name: str) -> None:
        with self.connect() as con:
            con.execute(
                """INSERT INTO chat_session_meta (session_id, last_agent, updated_at)
                   VALUES (?,?,?)
                   ON CONFLICT(session_id) DO UPDATE SET last_agent=excluded.last_agent,
                                                         updated_at=excluded.updated_at""",
                (session_id, agent_name, _now()),
            )

    def list_tickets(self) -> list[dict[str, Any]]:
        with self.connect() as con:
            return [dict(r) for r in con.execute("SELECT * FROM tickets ORDER BY id DESC").fetchall()]

    def list_audit(self, limit: int = 20) -> list[dict[str, Any]]:
        with self.connect() as con:
            return [dict(r) for r in con.execute(
                "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()]


def get_store(path: str | Path | None = None) -> ShopStore:
    """Return a store for the configured DB path (seed on first use)."""
    store = ShopStore(path)
    store.initialize()
    return store
