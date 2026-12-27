"""Background work: poll the TMS for new NDRs, take webhooks, chase silence."""
import asyncio
import hashlib
import logging
import os
import time

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Conversation, Shipment
from .tms import TmsError

log = logging.getLogger("worker")
_starting = set()
# Held while a conversation is being started, so a webhook or poll cannot start the same NDR twice.
start_lock = asyncio.Lock()


def webhook_token():
    return hashlib.sha256(("webhook:" + os.getenv("TMS_API_KEY", "")).encode()).hexdigest()[:32]


async def start_once(app, client, tenant, awb, ndr=None):
    """One first message per NDR, however we hear about it."""
    ndr = ndr or await client.ndr_for_awb(awb)
    if not ndr or ndr.get("status", "open") != "open" or (tenant, awb) in _starting:
        return False
    async with start_lock:
        with Session(app.state.engine) as s:
            row = s.get(Shipment, (tenant, awb))
            if row and row.ndr_id == ndr["ndr_id"]:
                return False
        _starting.add((tenant, awb))
        try:
            await app.state.agent.start(client, tenant, awb, ndr=ndr)
        finally:
            _starting.discard((tenant, awb))
    return True


async def poll(app, client, tenant, budget=600, clock=time.monotonic):
    """Starts unseen NDRs, newest first. Returns True if it stopped early to list again.

    A large backlog takes over an hour at the TMS rate limit, so new NDRs must not wait behind it.
    """
    items = [n async for n in client.iter_ndr("open")]
    with Session(app.state.engine) as s:
        seen = set(s.execute(select(Shipment.awb, Shipment.ndr_id).where(Shipment.tenant == tenant)).all())
    fresh = [n for n in items if (n["awb"], n["ndr_id"]) not in seen]
    fresh.sort(key=lambda n: str(n.get("attempted_at")), reverse=True)  # newest first
    began = clock()
    for n in fresh:
        if clock() - began >= budget:
            return True
        try:
            await start_once(app, client, tenant, n["awb"], n)
        except TmsError as e:
            log.warning("Could not start a conversation: %s", type(e).__name__)
    return False


async def keep_awake(url, every=600, *, transport=None, sleep=asyncio.sleep):
    """Free hosting sleeps after 15 idle minutes, which would stop the poller."""
    async with httpx.AsyncClient(transport=transport, timeout=60) as http:
        while True:
            await sleep(every)
            try:
                await http.get(f"{url}/health")
            except httpx.HTTPError as e:
                log.warning("Keep-awake ping failed: %s", type(e).__name__)


def chase(app):
    with Session(app.state.engine) as s:
        ids = s.scalars(select(Conversation.id).where(Conversation.state.in_(["open", "confirm"]))).all()
    minutes = int(os.getenv("REMINDER_MINUTES", "120"))
    for cid in ids:
        app.state.agent.follow_up(cid, remind_after=minutes, handoff_after=minutes)


async def run(app, client, tenant, every):
    url = os.getenv("RENDER_EXTERNAL_URL")
    pinger = asyncio.create_task(keep_awake(url)) if url else None
    if url:
        try:
            await client._request("POST", "/v1/webhooks", 20, json={"url": f"{url}/api/webhooks/tms/{webhook_token()}"})
        except TmsError as e:
            log.warning("Webhook registration failed, polling only: %s", type(e).__name__)
    try:
        while True:
            more = False
            try:
                more = await poll(app, client, tenant)
                await asyncio.to_thread(chase, app)
            except Exception as e:  # the loop must survive anything
                log.warning("Poll cycle failed: %s", type(e).__name__)
            await asyncio.sleep(0 if more else every)
    finally:
        if pinger:
            pinger.cancel()
