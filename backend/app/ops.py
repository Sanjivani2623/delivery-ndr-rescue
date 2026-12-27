"""Ops console API. Every route except login needs a token signed with OPS_PASSWORD."""
import asyncio
import hashlib
import hmac
import os
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from . import cost, metrics
from .agent import Context
from .db import Conversation, Event, Message, Shipment

TOKEN_SECONDS = 12 * 3600


def _password():
    value = os.getenv("OPS_PASSWORD")
    if not value:
        raise HTTPException(503, "OPS_PASSWORD is not set on the server")
    return value.encode()


def _sign(expires):
    return hmac.new(_password(), str(expires).encode(), hashlib.sha256).hexdigest()


def require_ops(authorization: str = Header("")):
    expires, _, signature = authorization.removeprefix("Bearer ").partition(".")
    good = _sign(expires)
    if not (expires.isdigit() and int(expires) > time.time() and hmac.compare_digest(signature.encode(), good.encode())):
        raise HTTPException(401, "Please log in again")


public = APIRouter(prefix="/api/ops")
router = APIRouter(prefix="/api/ops", dependencies=[Depends(require_ops)])


class Login(BaseModel):
    password: str


@public.post("/login")
async def login(body: Login):
    if not hmac.compare_digest(body.password.encode(), _password()):
        await asyncio.sleep(1)  # slows guessing
        raise HTTPException(401, "Wrong password")
    expires = int(time.time()) + TOKEN_SECONDS
    return {"token": f"{expires}.{_sign(expires)}"}


@router.get("/me")
def me():
    return {"ok": True}


def tenant():
    """The console shows the server key's orders only, not other eval tenants."""
    key = os.getenv("TMS_API_KEY")
    if not key:
        raise HTTPException(503, "TMS_API_KEY is not set on the server")
    return hashlib.sha256(key.encode()).hexdigest()


@router.get("/conversations")
def conversations(request: Request, q: str = "", state: str = "", reason: str = "", language: str = "",
                  brand: str = "", takeover: bool = False, page: int = Query(1, ge=1),
                  per_page: int = Query(50, ge=1, le=100)):
    """Database only: no TMS call, per row or otherwise."""
    mine = tenant()
    where = [Conversation.tenant == mine]
    if q:
        where.append(Conversation.awb.contains(q.strip().upper(), autoescape=True))
    for column, value in ((Conversation.state, state), (Conversation.language, language),
                          (Shipment.reason_code, reason), (Shipment.brand, brand)):
        if value:
            where.append(column == value)
    if takeover:
        where.append(Conversation.human_takeover.is_(True))
    on = and_(Shipment.tenant == Conversation.tenant, Shipment.awb == Conversation.awb)
    last = (select(Message.conversation_id, func.max(Message.at).label("at"))
            .group_by(Message.conversation_id).subquery())
    activity = func.coalesce(last.c.at, Conversation.created_at)
    with Session(request.app.state.engine) as s:
        total = s.scalar(select(func.count()).select_from(Conversation).join(Shipment, on).where(*where))
        rows = s.execute(select(Conversation, Shipment, activity).join(Shipment, on)
                         .outerjoin(last, last.c.conversation_id == Conversation.id).where(*where)
                         .order_by(activity.desc(), Conversation.id)
                         .offset((page - 1) * per_page).limit(per_page)).all()
        ids = [c.id for c, _, _ in rows]
        demo = {x.conversation_id for x in s.scalars(select(Context).where(Context.conversation_id.in_(ids)))
                if x.data.get("test_order")}
        brands = s.scalars(select(Shipment.brand).where(Shipment.tenant == mine).distinct().order_by(Shipment.brand)).all()
    return {"total": total, "page": page, "per_page": per_page, "brands": brands, "rows": [{
        "id": c.id, "awb": c.awb, "brand": sh.brand, "reason": sh.reason_code, "language": c.language,
        "state": c.state, "takeover": c.human_takeover, "demo": c.id in demo, "last_at": stamp(at)} for c, sh, at in rows]}


def stamp(at):
    """Times are stored in UTC; SQLite drops the zone, so put it back."""
    if isinstance(at, str):
        at = datetime.fromisoformat(at)
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).isoformat()


def owned(request: Request, cid: str):
    with Session(request.app.state.engine) as s:
        conv = s.get(Conversation, cid)
        if not conv or conv.tenant != tenant():
            raise HTTPException(404, "Unknown conversation")
    return cid


@router.get("/conversations/{cid}")
def conversation(request: Request, cid: str = Depends(owned)):
    with Session(request.app.state.engine) as s:
        conv = s.get(Conversation, cid)
        sh = s.get(Shipment, (conv.tenant, conv.awb))
        events = s.scalars(select(Event).where(Event.tenant == conv.tenant, Event.awb == conv.awb).order_by(Event.id))
        timeline = [{"at": stamp(e.at), "kind": e.kind, "detail": e.detail} for e in events]
    messages = [{**m, "at": stamp(m["at"])} for m in request.app.state.agent.messages(cid)]
    return {"id": cid, "awb": conv.awb, "state": conv.state, "takeover": conv.human_takeover, "language": conv.language,
            "brand": sh.brand, "reason": sh.reason_code, "cod_amount": sh.data.get("cod_amount"),
            "messages": messages, "timeline": timeline}


class Takeover(BaseModel):
    on: bool


class Reply(BaseModel):
    text: str


@router.post("/conversations/{cid}/takeover")
async def takeover(request: Request, body: Takeover, cid: str = Depends(owned)):
    await request.app.state.agent.set_takeover(cid, body.on)
    return {"takeover": body.on}


@router.post("/conversations/{cid}/messages")
async def reply(request: Request, body: Reply, cid: str = Depends(owned)):
    text = body.text.strip()[:1000]
    if not text:
        raise HTTPException(422, "Write a message first")
    refused = await request.app.state.agent.desk_send(cid, text)
    if refused:
        raise HTTPException(409, refused)
    return {"sent": True}


@router.get("/metrics")
def metric_values(request: Request):
    return metrics.compute(request.app.state.engine, tenant())


@router.get("/cost")
def cost_per_rescue(request: Request, monthly_ndrs: int = Query(2000, ge=1, le=1_000_000),
                    rescue_percent: float = Query(35, ge=1, le=100)):
    engine, mine = request.app.state.engine, tenant()
    return cost.compute(engine, mine, metrics.compute(engine, mine)["rescued"], monthly_ndrs, rescue_percent / 100)
