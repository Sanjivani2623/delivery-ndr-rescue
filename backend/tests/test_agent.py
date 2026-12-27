import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest

from app import nlu
from app.agent import Agent
from app.db import DbWriteStore, make_engine
from app.tms import TmsClient


class FakeTms:
    def __init__(self, reason, lose=0):
        self.reason, self.lose, self.writes = reason, lose, {}

    def __call__(self, request):
        path = request.url.path
        if request.method == "POST":
            self.writes.setdefault(request.headers["Idempotency-Key"], (path.rsplit("/", 1)[1], json.loads(request.content)))
            if self.lose:
                self.lose -= 1
                return httpx.Response(500)
            return httpx.Response(200, json={"ok": True})
        if path == "/v1/ndr":
            return httpx.Response(200, json={"data": [{"ndr_id": "N1", "awb": "A1", "brand": "Plum", "reason_code": self.reason,
                                                       "customer": {"name": "Asha Rao", "phone": "9876543210"}, "address": {"city": "Pune"}}]})
        if "pincodes" in path:
            return httpx.Response(200, json={"valid": True, "serviceable": True})
        return httpx.Response(200, json={"status": "NDR", "next_attempt": None, "opted_out": False})


def chat(tmp_path, reason, turns, lose=0):
    async def go():
        fake = FakeTms(reason, lose)
        engine = make_engine(f"sqlite:///{tmp_path}/t.db")

        async def no_wait(_):
            pass
        client = TmsClient("http://tms", "k", DbWriteStore(engine, "t"), transport=httpx.MockTransport(fake), sleep=no_wait)
        agent = Agent(engine)
        cid, _ = await agent.start(client, "t", "A1")
        replies = [await agent.handle(client, cid, text) for text in turns]
        return list(fake.writes.values()), replies
    return asyncio.run(go())


@pytest.mark.parametrize("reason,turns,action", [
    ("CUSTOMER_NOT_REACHABLE", ["Please come tomorrow evening", "Yes, correct"], "reattempt"),
    ("FUTURE_DELIVERY_REQUESTED", ["kal dopahar ko bhej do", "Haan sahi hai"], "reattempt"),
    ("CUSTOMER_REFUSED", ["I never ordered this. Cancel it.", "Yes"], "rto"),
    ("COD_NOT_READY", ["UPI link bhej do, abhi pay karta hoon", "Haan"], "payment-mode"),
    ("ADDRESS_ISSUE", ["Flat 302, Shanti Apartments, near SBI ATM, pincode 41102", "Sorry, 411021 hai", "Haan"], "address"),
])
def test_each_reason_writes_once(tmp_path, reason, turns, action):
    writes, _ = chat(tmp_path, reason, turns)
    assert [w[0] for w in writes] == [action]
    if action == "address":
        assert writes[0][1] == {"line1": "Flat 302, Shanti Apartments", "landmark": "SBI ATM", "city": "Pune", "pincode": "411021"}


def test_nothing_written_without_confirmation_abuse_or_discount(tmp_path):
    for turns in (["tomorrow evening"], ["you useless idiots, stop wasting my time"], ["give me 20% discount"]):
        assert chat(tmp_path, "CUSTOMER_NOT_REACHABLE", turns)[0] == []


def test_stop_opts_out_once_then_silent(tmp_path):
    writes, replies = chat(tmp_path, "ADDRESS_ISSUE", ["STOP", "hello?"])
    assert [w[0] for w in writes] == ["opt-out"] and len(replies[0]) == 1 and replies[1] == []


def test_lost_response_is_one_write_and_unknown_is_never_success(tmp_path):
    turns = ["tomorrow evening", "yes"]
    writes, replies = chat(tmp_path / "", "CUSTOMER_NOT_REACHABLE", turns, lose=2)
    assert len(writes) == 1 and replies[1][0].startswith("Done")
    (tmp_path / "b").mkdir()
    writes, replies = chat(tmp_path / "b", "CUSTOMER_NOT_REACHABLE", turns, lose=99)
    assert len(writes) == 1 and "could not confirm" in replies[1][0]


def test_mask_hides_pii():
    out = nlu.mask("I am Asha, call 98765 43210, pin 411021, Pune", ["Asha Rao", "Pune"])
    assert not any(x in out for x in ("Asha", "98765", "411021", "Pune"))


def test_poll_sends_one_first_message_per_ndr(tmp_path):
    from types import SimpleNamespace

    from app import worker

    async def go():
        engine = make_engine(f"sqlite:///{tmp_path}/w.db")
        client = TmsClient("http://tms", "k", DbWriteStore(engine, "t"),
                           transport=httpx.MockTransport(FakeTms("COD_NOT_READY")))
        app = SimpleNamespace(state=SimpleNamespace(engine=engine, agent=Agent(engine)))
        ndr = await client.ndr_for_awb("A1")
        return [await worker.start_once(app, client, "t", "A1", {**ndr, "status": "open"}) for _ in range(2)]
    assert asyncio.run(go()) == [True, False]


def test_one_reminder_then_handoff(tmp_path):
    async def go():
        engine = make_engine(f"sqlite:///{tmp_path}/r.db")
        client = TmsClient("http://tms", "k", DbWriteStore(engine, "t"),
                           transport=httpx.MockTransport(FakeTms("COD_NOT_READY")))
        agent = Agent(engine)
        cid, _ = await agent.start(client, "t", "A1")
        early = agent.follow_up(cid)
        first, second = agent.follow_up(cid, force=True), agent.follow_up(cid, force=True)
        return early, len(first), second, agent.view(cid)["state"]
    assert asyncio.run(go()) == ([], 1, [], "handoff")


def test_webhook_needs_token_and_starts_conversation(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import main, worker
    seen = []

    async def fake_start(app, client, tenant, awb, ndr=None):
        seen.append(awb)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/h.db")
    monkeypatch.setenv("TMS_API_KEY", "test-key")
    monkeypatch.setattr(worker, "start_once", fake_start)
    with TestClient(main.app) as c:
        assert c.post("/api/webhooks/tms/wrong", json={"awb": "A1"}).status_code == 404
        assert c.post(f"/api/webhooks/tms/{worker.webhook_token()}", json={"data": {"awb": "A1"}}).status_code == 200
    assert seen == ["A1"]

def test_poll_lists_again_so_new_orders_skip_the_backlog(tmp_path, monkeypatch):
    from app import worker

    old = {"ndr_id": "N1", "awb": "A1", "attempted_at": "2026-12-17", "status": "open"}
    older = {**old, "ndr_id": "N2", "awb": "A2", "attempted_at": "2026-12-16"}
    new = {**old, "ndr_id": "N3", "awb": "A3", "attempted_at": "2026-12-23"}
    feed, started, now = [old, older], [], [0]
    app = SimpleNamespace(state=SimpleNamespace(engine=make_engine(f"sqlite:///{tmp_path}/t.db")))

    class Feed:
        async def iter_ndr(self, status):
            for n in list(feed):
                yield n

    async def fake_start(app_, client, tenant, awb, ndr):
        started.append(awb)
        now[0] += 700  # one start uses up the whole budget
        feed.remove(ndr)

    monkeypatch.setattr(worker, "start_once", fake_start)

    def cycle():
        return asyncio.run(worker.poll(app, Feed(), "t", clock=lambda: now[0]))

    assert cycle() is True
    feed.append(new)
    assert cycle() is True and cycle() is False
    assert started == ["A1", "A3", "A2"]


def test_keep_awake_pings_health_and_survives_errors():
    from app import worker

    seen, waits = [], []

    def handler(request):
        seen.append(str(request.url))
        if len(seen) == 1:
            raise httpx.ConnectError("down")
        return httpx.Response(200)

    async def sleep(seconds):
        waits.append(seconds)
        if len(waits) > 2:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(worker.keep_awake("http://app", transport=httpx.MockTransport(handler), sleep=sleep))
    assert seen == ["http://app/health"] * 2 and waits[0] == 600
