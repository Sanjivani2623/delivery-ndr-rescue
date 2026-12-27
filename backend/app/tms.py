"""TMS client: rate limiting, retries, pagination and idempotent writes."""
import asyncio
import hashlib
import json
import random
import time
from collections import deque
from dataclasses import dataclass

import httpx

# Requests allowed per minute by priority. Lower priorities leave headroom for writes.
WRITE, READ, POLL = 30, 28, 20


class TmsError(Exception):
    pass


class TmsRejected(TmsError):
    """The TMS refused the request and nothing was applied."""

    def __init__(self, status: int, body: str):
        super().__init__(f"TMS rejected ({status}): {body[:200]}")
        self.status = status


class TmsUnknownResult(TmsError):
    """Retries ran out. A write may or may not have been applied."""


class WriteConflict(TmsError):
    """A different write already exists for this NDR and action."""


class RateLimiter:
    """Sliding window over the last 60 seconds."""

    def __init__(self, clock=time.monotonic, sleep=asyncio.sleep):
        self.clock, self.sleep = clock, sleep
        self.sent: deque[float] = deque()

    async def acquire(self, limit: int) -> None:
        while True:
            now = self.clock()
            while self.sent and now - self.sent[0] >= 60:
                self.sent.popleft()
            if len(self.sent) < limit:
                self.sent.append(now)
                return
            await self.sleep(60 - (now - self.sent[len(self.sent) - limit]))


@dataclass
class WriteRecord:
    key: str
    status: str = "pending"  # pending | succeeded | unknown
    response: dict | None = None


class MemoryWriteStore:
    """One record per (awb, ndr_id, action). To be replaced by a database table."""

    def __init__(self):
        self.records: dict[tuple, WriteRecord] = {}

    async def get(self, slot):
        return self.records.get(slot)

    async def save(self, slot, record):
        self.records[slot] = record

    async def delete(self, slot):
        self.records.pop(slot, None)


class TmsClient:
    """One instance per API key, so each key has its own rate limit."""

    def __init__(self, base_url, api_key, store=None, *, transport=None,
                 limiter=None, sleep=asyncio.sleep, max_attempts=5):
        self.http = httpx.AsyncClient(
            base_url=base_url, transport=transport, timeout=10,
            headers={"Authorization": f"Bearer {api_key}"},
        )
        self.store = store or MemoryWriteStore()
        self.limiter = limiter or RateLimiter()
        self.sleep, self.max_attempts = sleep, max_attempts
        self._locks: dict[tuple, asyncio.Lock] = {}

    async def close(self):
        await self.http.aclose()

    async def _request(self, method, path, priority, **kwargs) -> dict:
        ambiguous = False  # True once an attempt may have reached the TMS
        for attempt in range(self.max_attempts):
            await self.limiter.acquire(priority)
            delay = min(0.5 * 2**attempt, 8) + random.random() / 4
            try:
                r = await self.http.request(method, path, **kwargs)
            except httpx.TransportError:
                ambiguous = True
            else:
                if r.status_code < 300:
                    try:
                        return r.json()
                    except ValueError:
                        ambiguous = True
                elif r.status_code == 429:
                    try:
                        delay = float(r.headers.get("Retry-After", delay))
                    except ValueError:
                        pass
                elif r.status_code >= 500:
                    ambiguous = True
                elif ambiguous:
                    raise TmsUnknownResult(f"{method} {path}: {r.status_code} after a lost attempt")
                else:
                    raise TmsRejected(r.status_code, r.text)
            if attempt < self.max_attempts - 1:
                await self.sleep(delay)
        if not ambiguous:  # only 429s, so nothing was applied
            raise TmsRejected(429, "rate limited")
        raise TmsUnknownResult(f"{method} {path}: no answer after {self.max_attempts} attempts")

    # Reads
    async def ndr_page(self, page=1, status="open", priority=POLL):
        params = {"status": status, "page": page, "per_page": 50}
        return await self._request("GET", "/v1/ndr", priority, params=params)

    async def iter_ndr(self, status="open"):
        page = 1
        while page:
            body = await self.ndr_page(page, status)
            for event in body["data"]:
                yield event
            page = body.get("next_page")

    async def ndr_for_awb(self, awb):
        body = await self._request("GET", "/v1/ndr", READ, params={"awb": awb})
        return body["data"][0] if body.get("data") else None

    async def shipment(self, awb):
        return await self._request("GET", f"/v1/shipments/{awb}", READ)

    async def pincode(self, code):
        return await self._request("GET", f"/v1/pincodes/{code}", READ)

    # Writes
    async def _write(self, awb, ndr_id, action, payload) -> dict:
        slot = (awb, ndr_id, action)
        canonical = json.dumps(payload, sort_keys=True)
        key = hashlib.sha256(f"{awb}|{ndr_id}|{action}|{canonical}".encode()).hexdigest()
        async with self._locks.setdefault(slot, asyncio.Lock()):
            record = await self.store.get(slot)
            if record and record.key != key:
                raise WriteConflict(f"{action} already recorded for {awb}")
            if record and record.status == "succeeded":
                return record.response
            earlier_attempt = record is not None
            record = record or WriteRecord(key)
            await self.store.save(slot, record)  # saved before sending
            try:
                response = await self._request(
                    "POST", f"/v1/shipments/{awb}/{action}", WRITE,
                    json=payload, headers={"Idempotency-Key": key},
                )
            except TmsRejected as e:
                if earlier_attempt:
                    record.status = "unknown"
                    await self.store.save(slot, record)
                    raise TmsUnknownResult(str(e)) from e
                await self.store.delete(slot)
                raise
            except TmsUnknownResult:
                record.status = "unknown"
                await self.store.save(slot, record)
                raise
            record.status, record.response = "succeeded", response
            await self.store.save(slot, record)
            return response

    async def reattempt(self, awb, ndr_id, date, slot, note=""):
        return await self._write(awb, ndr_id, "reattempt", {"date": date, "slot": slot, "note": note})

    async def update_address(self, awb, ndr_id, line1, landmark, city, pincode):
        payload = {"line1": line1, "landmark": landmark, "city": city, "pincode": pincode}
        return await self._write(awb, ndr_id, "address", payload)

    async def set_prepaid(self, awb, ndr_id):
        return await self._write(awb, ndr_id, "payment-mode", {"mode": "prepaid"})

    async def rto(self, awb, ndr_id, reason):
        return await self._write(awb, ndr_id, "rto", {"reason": reason})

    async def opt_out(self, awb, ndr_id):
        return await self._write(awb, ndr_id, "opt-out", {})
