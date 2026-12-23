from __future__ import annotations

import pytest

from app import config
from app.db import ShopStore, classify_reason


@pytest.fixture()
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "TODAY", __import__("datetime").date(2026, 12, 23))
    s = ShopStore(tmp_path / "test.db")
    s.initialize()
    return s


def test_seed_and_orders(store):
    assert store.stats()["orders"] == 12
    order = store.get_order(" ord-20261222-001 ")
    assert order and order["product"] == "无线蓝牙耳机"
    events = store.get_logistics("ORD-20261222-004")
    assert len(events) == 2 and "预计" in events[-1]["description"]


@pytest.mark.parametrize(
    "order_id,reason,expected,reason_type",
    [
        ("ORD-20261222-001", "不想要了", False, "change_of_mind"),   # opened digital: no change-of-mind
        ("ORD-20261222-001", "耳机有质量问题", True, "quality_issue"),
        ("ORD-20261219-002", "不想要了", True, "change_of_mind"),     # unopened clothing, 3 days
        ("ORD-20261222-004", "不想要了", False, "change_of_mind"),    # in transit
        ("ORD-20261220-005", "不想要了", False, "change_of_mind"),    # fresh food
        ("ORD-20261223-007", "不想要了", True, "change_of_mind"),     # not shipped yet
        ("ORD-20261201-008", "不想要了", False, "change_of_mind"),    # > 7 days
        ("ORD-20261213-011", "不想要了", False, "change_of_mind"),    # opened food
        ("ORD-20261210-003", "质量问题", True, "quality_issue"),       # within 15 days quality
        ("ORD-20261221-010", "随便看看", None, "unknown"),
    ],
)
def test_refund_rules(store, order_id, reason, expected, reason_type):
    r = store.check_refund_eligibility(order_id, reason)
    assert r["eligible"] is expected
    assert r["reason_type"] == reason_type


def test_missing_order(store):
    assert store.check_refund_eligibility("ORD-NOT-EXIST", "不想要了")["error"] == "order_not_found"


def test_propose_review_flow(store):
    # ineligible -> no proposal
    bad = store.propose_refund("ORD-20261222-001", 299, "不想要了")
    assert bad["error"] == "not_eligible"
    # eligible -> pending proposal; no money is actually refunded
    p = store.propose_refund("ORD-20261219-002", 159, "不想要了")
    assert p["status"] == "pending" and p["requires_human_approval"] is True
    pid = p["proposal_id"]
    assert store.list_refund_proposals("pending")[0]["id"] == pid
    # duplicate pending proposal is rejected
    dup = store.propose_refund("ORD-20261219-002", 159, "不想要了")
    assert dup["error"] == "existing_proposal" and dup["status"] == "pending"
    # amount validation
    assert store.propose_refund("ORD-20261221-010", 999, "不想要了")["error"] == "amount_exceeds_order"
    # human review changes state only via review_refund
    approved = store.review_refund(pid, "approved", "tester", "ok")
    assert approved["status"] == "approved" and approved["reviewer"] == "tester"
    assert store.review_refund(pid, "rejected")["error"] == "already_reviewed"
    assert store.get_refund_proposal(pid)["status"] == "approved"
    # an approved refund cannot be submitted again for the same order
    again = store.propose_refund("ORD-20261219-002", 159, "不想要了")
    assert again["error"] == "existing_proposal" and again["status"] == "approved"
    assert any(a["action"] == "review_refund" for a in store.list_audit())


def test_invalid_review_inputs(store):
    p = store.propose_refund("ORD-20261219-002", 159, "不想要了")
    assert store.review_refund(p["proposal_id"], "maybe")["error"] == "invalid_decision"
    assert store.review_refund(99999, "approved")["error"] == "not_found"


def test_tickets_and_audit(store):
    t = store.create_ticket("物流异常", "包裹三天没有更新", "ORD-20261222-004")
    assert t["ticket_id"] == 1 and t["status"] == "open"
    assert store.create_ticket("物流异常", "x", "ORD-NOT-EXIST")["error"].startswith("order_not_found")
    assert len(store.list_tickets()) == 1
    assert store.list_audit()


def test_classify_reason():
    assert classify_reason("商品破损，无法使用") == "quality_issue"
    assert classify_reason("不喜欢了") == "change_of_mind"
    assert classify_reason("不知道") == "unknown"
