import asyncio

import httpx
import pytest

from app.db import DbWriteStore, make_engine
from app.tms import POLL, RateLimiter, TmsClient, TmsRejected, TmsUnknownResult, WriteConflict

class FakeTms:
    """Dedupes by Idempotency-Key. `plan` scripts one outcome per request."""

    def __init__(self, *plan):
        self.plan, self.keys, self.applied = list(plan), [], {}

    def __call__(self, request):
        step = self.plan.pop(0) if self.plan else "ok"
        if isinstance(step, int):
            return httpx.Response(step, headers={"Retry-After": "7"})
        key = request.headers.get("Idempotency-Key")
        self.keys.append(key)
        self.applied.setdefault(key, request.content)
        if step == "lost":  # applied, but the response never arrives
            raise httpx.ReadTimeout("lost", request=request)
        return httpx.Response(200, json={"ok": True})

def client(fake, store=None, slept=None):
    async def sleep(seconds):
        if slept is not None:
            slept.append(seconds)
    return TmsClient("http://tms", "k", store, transport=httpx.MockTransport(fake), sleep=sleep)

def book(c, date="2026-12-22"):
    return c.reattempt("AWB1", "NDR1", date, "morning")

run = asyncio.run

def test_500s_are_retried():
    fake = FakeTms(500, 503)
    assert run(book(client(fake))) == {"ok": True}
    assert len(fake.applied) == 1

def test_429_waits_for_retry_after():
    slept = []
    run(book(client(FakeTms(429), slept=slept)))
    assert slept == [7.0]

def test_only_429s_means_not_applied_and_free_to_rebook():
    c = client(FakeTms(429, 429, 429, 429, 429))
    with pytest.raises(TmsRejected):
        run(book(c))
    assert run(book(c, "2026-12-23")) == {"ok": True}

def test_lost_response_books_once_with_same_key():
    fake = FakeTms("lost")
    run(book(client(fake)))
    assert len(fake.keys) == 2 and len(fake.applied) == 1

def test_unknown_result_survives_restart_and_reuses_key(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path}/t.db")
    fake = FakeTms(*["lost"] * 5)
    with pytest.raises(TmsUnknownResult):
        run(book(client(fake, DbWriteStore(engine, "t"))))
    second = client(fake, DbWriteStore(engine, "t"))  # same database, new process
    assert run(book(second)) == {"ok": True}
    assert len(fake.applied) == 1
    with pytest.raises(WriteConflict):
        run(book(second, "2026-12-23"))

def test_concurrent_duplicates_send_once():
    fake = FakeTms()
    async def both():
        c = client(fake)
        await asyncio.gather(book(c), book(c))
    run(both())
    assert len(fake.keys) == 1

def test_4xx_is_not_retried():
    fake = FakeTms(422)
    with pytest.raises(TmsRejected):
        run(book(client(fake)))
    assert fake.keys == []

def test_rate_limit_and_priority():
    time = [0.0]
    async def sleep(seconds):
        time[0] += seconds
    async def scenario():
        limiter = RateLimiter(lambda: time[0], sleep)
        for _ in range(20):
            await limiter.acquire(POLL)
        await limiter.acquire(30)  # a write still has headroom
        assert time[0] == 0
        for _ in range(9):
            await limiter.acquire(30)
        await limiter.acquire(30)  # 31st request waits
        assert time[0] == 60
    run(scenario())

def test_pagination():
    def handler(request):
        page = int(request.url.params["page"])
        return httpx.Response(200, json={"data": [page], "next_page": page + 1 if page < 3 else None})
    async def collect():
        return [e async for e in client(handler).iter_ndr()]
    assert run(collect()) == [1, 2, 3]
