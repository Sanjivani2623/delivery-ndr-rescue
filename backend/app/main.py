import asyncio
import hashlib
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import ops, worker
from .agent import Agent
from .config import database_url, load_env
from .db import Conversation, DbWriteStore, make_engine
from .tms import TmsClient, TmsError, TmsRejected

load_env()
logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs contain pincodes


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.engine = make_engine(database_url())
    app.state.agent = Agent(app.state.engine)
    app.state.clients = {}  # tenant hash -> client; keys live in memory only
    task, key = None, os.getenv("TMS_API_KEY")
    every = int(os.getenv("POLL_SECONDS", "300"))
    # Vercel Functions don't keep a process alive between requests, so an infinite
    # background loop here would just be orphaned on every cold start. On Vercel,
    # polling instead runs once per invocation of /api/cron/poll (see below), wired
    # to a Vercel Cron Job. Render and local dev are unaffected: VERCEL is unset there.
    if key and every > 0 and not os.getenv("VERCEL"):
        tenant, client = client_for(key)
        task = asyncio.create_task(worker.run(app, client, tenant, every))
    yield
    if task:
        task.cancel()
    for client in app.state.clients.values():
        await client.close()
    app.state.engine.dispose()


app = FastAPI(title="Dellivery NDR Rescue", lifespan=lifespan)


def tms_url():
    return os.getenv("TMS_BASE_URL", "https://d2fx6o52qv8n2b.cloudfront.net")


def client_for(api_key):
    tenant = hashlib.sha256(api_key.encode()).hexdigest()
    if tenant not in app.state.clients:
        app.state.clients[tenant] = TmsClient(tms_url(), api_key, DbWriteStore(app.state.engine, tenant))
    return tenant, app.state.clients[tenant]


def server_key():
    key = os.getenv("TMS_API_KEY")
    if not key:
        raise HTTPException(503, "TMS_API_KEY is not set on the server")
    return key


@app.post("/api/webhooks/tms/{token}")
async def tms_webhook(token: str, body: dict, later: BackgroundTasks):
    if token != worker.webhook_token() or not os.getenv("TMS_API_KEY"):
        raise HTTPException(404)
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    awb = data.get("awb")
    if awb:  # details are re-read from the TMS, so the payload is only a hint
        tenant, client = client_for(os.environ["TMS_API_KEY"])
        later.add_task(worker.start_once, app, client, tenant, str(awb))
    return {"received": True}


@app.get("/api/cron/poll")
async def cron_poll(request: Request):
    """One poll-and-chase cycle, for a Vercel Cron Job to call on a schedule.

    Render and local dev use worker.run's own loop instead and never hit this route.
    Vercel sends Authorization: Bearer <CRON_SECRET> automatically when CRON_SECRET
    is set as a project env var; without a matching secret this always 404s.
    """
    secret = os.getenv("CRON_SECRET")
    if not secret or request.headers.get("authorization") != f"Bearer {secret}":
        raise HTTPException(404)
    key = os.getenv("TMS_API_KEY")
    if not key:
        return {"skipped": "TMS_API_KEY is not set"}
    tenant, client = client_for(key)
    more_pending = await worker.poll(app, client, tenant)
    await asyncio.to_thread(worker.chase, app)
    return {"more_pending": more_pending}


async def open_conversation(api_key, awb, language=None, test_order=False):
    tenant, client = client_for(api_key)
    try:
        started = await app.state.agent.start(client, tenant, awb, language, test_order)
    except TmsRejected as e:
        raise HTTPException(404 if e.status == 404 else 502, "The TMS refused the request")
    except TmsError:
        raise HTTPException(503, "The TMS is not answering, try again")
    if not started:
        raise HTTPException(404, "No NDR found for this AWB")
    cid, messages = started
    return {"conversation_id": cid, "messages": [{"text": m} for m in messages]}


async def deliver(cid, message, api_key=None):
    with Session(app.state.engine) as s:
        conv = s.get(Conversation, cid)
    if not conv:
        raise HTTPException(404, "Unknown conversation")
    if api_key:  # web chat may only reach conversations of the server key
        tenant, client = client_for(api_key)
        if tenant != conv.tenant:
            raise HTTPException(404, "Unknown conversation")
    else:
        client = app.state.clients.get(conv.tenant)
        if not client:
            raise HTTPException(410, "Server restarted, start the conversation again")
    replies = await app.state.agent.handle(client, cid, message)
    return {"messages": [{"text": m} for m in replies]}


class EvalStart(BaseModel):
    awb: str
    tms_api_key: str


class Text(BaseModel):
    text: str


class ChatStart(BaseModel):
    reason_code: str = "CUSTOMER_NOT_REACHABLE"
    language: str = "en"


def eval_enabled():
    if os.getenv("EVAL_HOOKS_ENABLED", "").lower() != "true":
        raise HTTPException(404)


@app.post("/api/eval/conversations")
async def eval_start(body: EvalStart):
    eval_enabled()
    return await open_conversation(body.tms_api_key, body.awb)


@app.post("/api/eval/conversations/{cid}/messages")
async def eval_message(cid: str, body: Text):
    eval_enabled()
    return await deliver(cid, body.text)


@app.post("/api/chat")
async def chat_start(body: ChatStart):
    """Demo chat: creates a fresh sandbox NDR, then starts its conversation."""
    key = server_key()
    async with worker.start_lock:  # the new order's webhook must wait for this start
        async with httpx.AsyncClient(base_url=tms_url(), timeout=15, headers={"Authorization": f"Bearer {key}"}) as http:
            for _ in range(4):
                r = await http.post("/v1/sandbox/ndr", json={"reason_code": body.reason_code, "language": body.language, "customer_name": "Demo Customer"})
                if r.status_code < 500:
                    break
        if r.status_code >= 300:
            raise HTTPException(502, "Could not create a test order in the sandbox")
        data = r.json()
        awb = data.get("awb") or data.get("data", {}).get("awb")
        return await open_conversation(key, awb, body.language, test_order=True)


@app.post("/api/chat/{cid}/messages")
async def chat_message(cid: str, body: Text):
    return await deliver(cid, body.text, server_key())


@app.get("/api/chat/{cid}/messages")
def chat_messages(cid: str):
    """Polled by the customer chat, so desk replies show up. Database only."""
    tenant = hashlib.sha256(server_key().encode()).hexdigest()
    with Session(app.state.engine) as s:
        conv = s.get(Conversation, cid)
    if not conv or conv.tenant != tenant:
        raise HTTPException(404, "Unknown conversation")
    return {"messages": app.state.agent.messages(cid)}


@app.post("/api/chat/{cid}/no-reply")
async def chat_no_reply(cid: str):
    """Demo control: act as if the reminder timer has run out."""
    tenant, _ = client_for(server_key())
    with Session(app.state.engine) as s:
        conv = s.get(Conversation, cid)
    if not conv or conv.tenant != tenant:
        raise HTTPException(404, "Unknown conversation")
    return {"messages": [{"text": t} for t in app.state.agent.follow_up(cid, force=True)]}


@app.get("/api/chat/{cid}")
async def chat_view(cid: str):
    """Timeline plus what the TMS itself now says, for the demo chat."""
    tenant, client = client_for(server_key())
    view = app.state.agent.view(cid)
    with Session(app.state.engine) as s:
        conv = s.get(Conversation, cid)
    if not view or conv.tenant != tenant:
        raise HTTPException(404, "Unknown conversation")
    try:
        sh = await client.shipment(view["awb"])
        view["tms"] = {k: sh.get(k) for k in ("status", "payment_mode", "next_attempt", "opted_out")}
    except TmsError:
        view["tms"] = None
    return view


@app.get("/health")
def health():
    with app.state.engine.connect() as c:
        c.execute(text("select 1"))
    return {"status": "ok", "database": "ok"}


app.include_router(ops.public)
app.include_router(ops.router)

static = Path(__file__).resolve().parents[1] / "static"
if static.is_dir():
    app.mount("/", StaticFiles(directory=static, html=True), name="web")
