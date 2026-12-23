from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import config
from app.db import ShopStore, get_store
import app.main as main


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "api_test.db")
    monkeypatch.setattr(config, "TODAY", date(2026, 12, 23))
    get_store().initialize()
    return TestClient(main.app)


def test_health_orders_and_refunds(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "ok" and j["stats"]["orders"] == 12 and j["kb"]["articles"] == 9
    orders = client.get("/api/orders").json()["orders"]
    assert len(orders) == 12
    assert client.get("/api/refunds").json()["refunds"] == []
    assert "ShopCare" in client.get("/").text


def test_chat_route_uses_agent(monkeypatch, client):
    async def fake_chat(message, session_id=None):
        return {
            "session_id": session_id or "test-session",
            "reply": "回显：" + message,
            "handoffs": ["Triage Agent → Policy Agent"],
            "tool_calls": [{"tool": "search_policy", "arguments": {"query": "x"}, "result_summary": {"count": 1}}],
            "pending_refunds": [],
            "usage": {"requests": 1, "total_tokens": 10},
            "latency_ms": 1.0,
            "model": "fake-model",
        }
    monkeypatch.setattr(main, "agent_chat", fake_chat)
    r = client.post("/api/chat", json={"message": "你好", "session_id": "s1"})
    assert r.status_code == 200
    assert r.json()["reply"] == "回显：你好"
    assert r.json()["handoffs"] == ["Triage Agent → Policy Agent"]


def test_refund_approval_api(client):
    store = ShopStore(config.DB_PATH)
    p = store.propose_refund("ORD-20261219-002", 159, "不想要了")
    pid = p["proposal_id"]
    assert client.get("/api/refunds?status=pending").json()["refunds"][0]["id"] == pid
    r = client.post(f"/api/refunds/{pid}/review", json={"decision": "approved", "reviewer": "qa", "note": "ok"})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    again = client.post(f"/api/refunds/{pid}/review", json={"decision": "rejected"})
    assert again.status_code == 409
    assert client.post("/api/refunds/9999/review", json={"decision": "approved"}).status_code == 404
    assert client.post(f"/api/refunds/{pid}/review", json={"decision": "bad"}).status_code == 422
