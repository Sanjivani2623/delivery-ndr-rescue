import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from sqlalchemy.orm import Session

from app import ops, worker
from app.agent import Context
from app.tms import TmsClient
from app.db import Conversation, Event, LlmUsage, Message, Shipment
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/ops.db")
    monkeypatch.setenv("OPS_PASSWORD", "test-pass")
    monkeypatch.setenv("TMS_API_KEY", "test-key")
    monkeypatch.setenv("POLL_SECONDS", "0")
    with TestClient(app) as c:
        yield c


def auth(client):
    token = client.post("/api/ops/login", json={"password": "test-pass"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_console_needs_login(client, monkeypatch):
    assert ops.router.routes
    for route in ops.router.routes:  # every console route, including ones added later
        for method in route.methods:
            url = route.path.replace("{cid}", "x")
            assert client.request(method, url, json={}).status_code == 401, url
    assert client.post("/api/ops/login", json={"password": "nope"}).status_code == 401
    assert client.get("/api/ops/me", headers={"Authorization": "Bearer 9999999999.bad"}).status_code == 401
    assert client.get("/api/ops/me", headers=auth(client)).status_code == 200
    monkeypatch.delenv("OPS_PASSWORD")
    assert client.post("/api/ops/login", json={"password": ""}).status_code == 503


def seed(rows):
    with Session(app.state.engine) as s, s.begin():
        for i in range(rows):
            awb = f"AWB{i:05d}"
            s.add(Shipment(tenant=ops.tenant(), awb=awb, ndr_id=f"N{i}", brand="Plum" if i % 2 else "Mamaearth",
                           reason_code="COD_NOT_READY", data={}))
            s.add(Conversation(id=f"c{i}", tenant=ops.tenant(), awb=awb, state="open"))
        s.add(Conversation(id="other", tenant="someone-else", awb="AWB00000", state="open"))


def test_list_filters_and_pages_without_the_tms(client):
    seed(2100)
    get = lambda **p: client.get("/api/ops/conversations", params=p, headers=auth(client)).json()
    first, last = get(), get(page=42)
    assert first["total"] == 2100 and len(first["rows"]) == 50 and len(last["rows"]) == 50
    assert get(brand="Plum")["total"] == 1050 and get(q="awb00007")["total"] == 1
    assert get(state="done")["total"] == 0
    assert app.state.clients == {}  # no TMS client was even created


def test_takeover_silences_agent_and_customer_sees_desk_replies(client):
    seed(1)
    with Session(app.state.engine) as s, s.begin():
        s.add(Context(conversation_id="c0", data={"ndr_id": "N0", "reason": "COD_NOT_READY", "phone": "p",
                                                  "private": [], "pending": {"action": "rto"}}))
    h, base = auth(client), "/api/ops/conversations/c0"
    assert client.post(f"{base}/messages", json={"text": "hi"}, headers=h).status_code == 409
    client.post(f"{base}/takeover", json={"on": True}, headers=h)
    assert client.post(f"{base}/messages", json={"text": "This is the desk"}, headers=h).status_code == 200
    assert client.post("/api/chat/c0/messages", json={"text": "yes"}).json() == {"messages": []}
    seen = client.get("/api/chat/c0/messages").json()["messages"]
    assert [(m["sender"], m["text"]) for m in seen] == [("desk", "This is the desk"), ("customer", "yes")]
    client.post(f"{base}/takeover", json={"on": False}, headers=h)
    with Session(app.state.engine) as s:
        assert "pending" not in s.get(Context, "c0").data
    kinds = [e["kind"] for e in client.get(base, headers=h).json()["timeline"]]
    assert kinds == ["takeover_started", "desk_message", "customer_replied", "takeover_ended"]
    assert client.get("/api/ops/conversations/other", headers=h).status_code == 404


def test_stop_during_takeover_opts_out_without_an_agent_reply(client, monkeypatch):
    seed(1)
    with Session(app.state.engine) as s, s.begin():
        s.add(Context(conversation_id="c0", data={"ndr_id": "N0", "reason": "COD_NOT_READY", "phone": "p", "private": []}))
    told = []

    async def opt_out(self, awb, ndr_id):
        told.append(awb)
    monkeypatch.setattr(TmsClient, "opt_out", opt_out)
    h, base = auth(client), "/api/ops/conversations/c0"
    client.post(f"{base}/takeover", json={"on": True}, headers=h)
    assert client.post("/api/chat/c0/messages", json={"text": "STOP"}).json() == {"messages": []}
    assert told == ["AWB00000"] and client.get(base, headers=h).json()["state"] == "opted_out"
    assert client.post(f"{base}/messages", json={"text": "hi"}, headers=h).status_code == 409


def test_metrics_count_each_shipment_once(client):
    seed(4)
    start = datetime(2026, 12, 24, 10, tzinfo=timezone.utc)
    with Session(app.state.engine) as s, s.begin():
        for i in range(3):
            s.add(Message(conversation_id=f"c{i}", sender="agent", text="hi", at=start))
        s.add(Message(conversation_id="c0", sender="customer", text="ok", at=start))
        s.add(Message(conversation_id="other", sender="agent", text="hi", at=start))
        for awb, action, minutes in (("AWB00000", "reattempt", 10), ("AWB00001", "rto", 30)):
            s.add(Event(tenant=ops.tenant(), awb=awb, kind="tms_updated", detail={"action": action},
                        at=start + timedelta(minutes=minutes)))
    m = client.get("/api/ops/metrics", headers=auth(client)).json()
    assert [m[k] for k in ("contacted", "replied", "resolved", "rescued", "rescued_percent", "median_minutes")] == [3, 1, 2, 1, 33.3, 20]


def test_cost_uses_recorded_tokens(client):
    seed(1)
    with Session(app.state.engine) as s, s.begin():
        s.add(LlmUsage(tenant=ops.tenant(), awb="AWB00000", model="m", input_tokens=1_000_000, output_tokens=0))
    c = client.get("/api/ops/cost", params={"monthly_ndrs": 1000, "rescue_percent": 50}, headers=auth(client)).json()
    assert c["measured"]["gemini_inr"] == 27.87 and c["parts"]["gemini"] == 55.74
    assert c["parts"]["hosting"] == 2.47 and c["measured"]["usage_inr_per_rescued"] is None


def test_webhook_during_a_start_does_not_start_twice(client, monkeypatch):
    started = []

    async def slow_start(client_, tenant, awb, ndr=None):
        await asyncio.sleep(0.05)
        started.append(awb)
        with Session(app.state.engine) as s, s.begin():
            s.merge(Shipment(tenant=tenant, awb=awb, ndr_id=ndr["ndr_id"], brand="b", reason_code="r", data={}))
    monkeypatch.setattr(app.state.agent, "start", slow_start)
    ndr = {"ndr_id": "N1", "status": "open"}

    async def both():
        return await asyncio.gather(*(worker.start_once(app, None, "t", "A1", ndr) for _ in range(2)))
    assert sorted(asyncio.run(both())) == [False, True] and started == ["A1"]
