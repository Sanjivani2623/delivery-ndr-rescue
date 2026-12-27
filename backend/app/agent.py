"""Conversation state machine. The model only supplies intent; this code decides and acts.

States: open -> confirm -> done | closed | handoff | opted_out
"""
import asyncio
import hashlib
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import JSON, String, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from . import nlu
from .db import Base, Conversation, Event, LlmUsage, Message, OptOut, Shipment
from .templates import day_name, say, slot_name
from .tms import TmsError, TmsUnknownResult, WriteConflict

IST = ZoneInfo("Asia/Kolkata")
SLOT_ENDS = {"morning": 12, "afternoon": 16, "evening": 20}
REASONS = {"CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "CUSTOMER_REFUSED", "COD_NOT_READY", "FUTURE_DELIVERY_REQUESTED"}


class Context(Base):
    __tablename__ = "conversation_context"
    conversation_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)


def now_ist():
    return datetime.now(IST)


def last_day():
    day = now_ist().date() + timedelta(days=3)
    return day - timedelta(days=1) if day.weekday() == 6 else day


def valid_slot(day, slot=None):
    now = now_ist()
    if not 0 <= (day - now.date()).days <= 3 or day.weekday() == 6:
        return False
    return not (slot and day == now.date() and now.hour >= SLOT_ENDS[slot])


class Agent:
    def __init__(self, engine):
        self.engine = engine
        self.locks: dict[str, asyncio.Lock] = {}

    def record(self, tenant, awb, kind, **detail):
        with Session(self.engine) as s, s.begin():
            s.add(Event(tenant=tenant, awb=awb, kind=kind, detail=detail))

    def record_usage(self, tenant, awb, model, input_tokens, output_tokens):
        with Session(self.engine) as s, s.begin():
            s.add(LlmUsage(tenant=tenant, awb=awb, model=model, input_tokens=input_tokens, output_tokens=output_tokens))

    async def start(self, client, tenant, awb, language=None, test_order=False, ndr=None):
        """Returns (conversation_id, messages), or None if the TMS has no NDR for this AWB."""
        ndr = ndr or await client.ndr_for_awb(awb)
        if not ndr:
            return None
        shipment = await client.shipment(awb)
        customer = ndr.get("customer") or {}
        address = ndr.get("address") or {}
        reason = ndr["reason_code"] if ndr["reason_code"] in REASONS else "CUSTOMER_NOT_REACHABLE"
        lang = language or customer.get("preferred_language")
        lang = lang if lang in ("hinglish", "hi", "ta") else "en"
        phone = hashlib.sha256(str(customer.get("phone")).encode()).hexdigest()
        cid = str(uuid.uuid4())
        with Session(self.engine) as s, s.begin():
            # Sandbox test orders all share one phone, so the demo chat checks the shipment only.
            opted = shipment.get("opted_out") or (not test_order and s.get(OptOut, (tenant, phone)))
            s.add(Conversation(id=cid, tenant=tenant, awb=awb, language=lang,
                               state="opted_out" if opted else "open"))
            s.merge(Shipment(tenant=tenant, awb=awb, ndr_id=ndr["ndr_id"], brand=ndr["brand"],
                             reason_code=reason, data={"cod_amount": ndr.get("cod_amount")}))
            s.add(Context(conversation_id=cid, data={
                "ndr_id": ndr["ndr_id"], "reason": reason, "phone": phone, "test_order": test_order, "city": address.get("city"),
                "private": [customer.get("name"), address.get("line1"), address.get("city")]}))
        self.record(tenant, awb, "conversation_started", reason=reason, opted_out=bool(opted))
        if opted:
            return cid, []
        text = f"{say('open_' + reason, lang, brand=ndr['brand'], awb=awb)} {say('stop_hint', lang)}"
        with Session(self.engine) as s, s.begin():
            s.add(Message(conversation_id=cid, sender="agent", text=text))
        return cid, [text]

    async def handle(self, client, cid, text):
        async with self.locks.setdefault(cid, asyncio.Lock()):
            with Session(self.engine, expire_on_commit=False) as s, s.begin():
                conv = s.get(Conversation, cid)
                ctx = dict(s.get(Context, cid).data)
                s.add(Message(conversation_id=cid, sender="customer", text=text))
            if conv.state == "opted_out":
                return []
            if conv.human_takeover:  # the agent says nothing, but STOP still opts out
                if nlu.STOP.search(text):
                    await self._opt_out(client, conv, ctx)
                    with Session(self.engine) as s, s.begin():
                        s.get(Conversation, cid).state = conv.state
                else:
                    self.record(conv.tenant, conv.awb, "customer_replied", to="desk")
                return []
            replies = await self._turn(client, conv, ctx, text.strip()[:1000])
            with Session(self.engine) as s, s.begin():
                row = s.get(Conversation, cid)
                row.state, row.language = conv.state, conv.language
                s.get(Context, cid).data = ctx
                s.add_all(Message(conversation_id=cid, sender="agent", text=r) for r in replies)
            return replies

    async def _turn(self, client, conv, ctx, text):
        if nlu.script_language(text):
            conv.language = nlu.script_language(text)
        elif nlu.HINGLISH.search(text):
            conv.language = "hinglish"
        elif len(text.split()) > 3 and not nlu.ADDRESS.search(text):
            conv.language = "en"
        lang = conv.language
        if nlu.STOP.search(text):
            return await self._opt_out(client, conv, ctx)

        today = now_ist().date()
        pending = ctx.get("pending")
        collecting = ctx.get("address") is not None or (ctx["reason"] == "ADDRESS_ISSUE" and not pending and conv.state == "open")
        offset, slot = nlu.parse_when(text, today)
        intent = nlu.rule_intent(text)
        has_address = bool(nlu.ADDRESS.search(text))

        if ctx.pop("asked_landmark", False) and not nlu.ABUSE.search(text):
            if not nlu.NO.search(text):
                ctx["address"]["landmark"] = text[:80]
            return self._address_step(conv, ctx)

        # Address-like text and bare yes/no are settled locally; everything else goes to Gemini.
        bare = intent in ("yes", "no") and len(text.split()) <= 4
        if not (collecting or has_address or bare):
            llm = await nlu.gemini_intent(nlu.mask(text, ctx["private"]), f"reason {ctx['reason']}, awaiting confirmation: {bool(pending)}", today,
                                          on_usage=lambda *used: self.record_usage(conv.tenant, conv.awb, *used))
            if llm:
                if llm["intent"] != "unclear" and intent not in ("abuse", "discount", "prepaid"):
                    intent = llm["intent"]
                if offset is None:
                    offset = llm.get("day_offset")
                slot = slot or llm.get("slot")
        self.record(conv.tenant, conv.awb, "customer_replied", intent=intent)
        when = offset is not None or slot is not None

        if intent == "discount" and not has_address:
            return [say("no_promise", lang)]
        if intent == "off_topic" and slot is None and not has_address:  # "who won today's match?"
            return [say("redirect", lang)]
        if intent == "abuse" and not when:
            conv.state = "closed"
            ctx.pop("pending", None)
            self.record(conv.tenant, conv.awb, "closed_politely")
            return [say("close", lang)]

        found = nlu.extract_address(text) if has_address else {}
        if found or (ctx.get("address") is not None and not when and intent not in ("cancel", "prepaid", "off_topic", "yes", "no")):
            if ctx.get("address") is None:
                ctx["address"] = {}
            ctx.pop("pending", None)
            conv.state = "open"
            if found.get("pincode"):
                pin = found["pincode"]
                if not await self._serviceable(client, pin):
                    found.pop("pincode")
                    ctx["address"].update(found)
                    ctx["address"].pop("pincode", None)
                    self.record(conv.tenant, conv.awb, "pincode_rejected")
                    return [say("bad_pin", lang, pin=pin)]
            ctx["address"].update(found)
            return self._address_step(conv, ctx)

        if when:
            return self._schedule_step(conv, ctx, offset, slot)
        if pending and intent == "yes":
            return await self._execute(client, conv, ctx)
        if pending and intent == "no":
            ctx.pop("pending")
            conv.state = "open"
            return [say("change", lang)]
        if intent == "prepaid":
            return self._ask_confirm(conv, ctx, {"action": "prepaid"})
        if intent == "cancel" or (intent == "no" and ctx["reason"] == "CUSTOMER_REFUSED"):
            return self._ask_confirm(conv, ctx, {"action": "rto"})
        if intent == "address_change":
            ctx["address"] = {}
            return [say("ask_address", lang)]
        if conv.state == "done":
            return [say("already", lang)]
        if intent in ("reschedule", "yes"):
            return self._schedule_step(conv, ctx, None, None)
        ctx["misses"] = ctx.get("misses", 0) + 1
        if ctx["misses"] >= 3:
            conv.state = "handoff"
            self.record(conv.tenant, conv.awb, "handoff", why="not understood")
            return [say("handoff", lang)]
        return [say("redirect", lang)]

    async def _serviceable(self, client, pin):
        if len(pin) != 6:
            return False
        try:
            result = await client.pincode(pin)
        except TmsUnknownResult:
            return True  # the TMS validates again on write
        except TmsError:
            return False
        return bool(result.get("valid") and result.get("serviceable"))

    def _address_step(self, conv, ctx):
        a, lang = ctx["address"], conv.language
        if not a.get("line1"):
            return [say("ask_line", lang)]
        if not a.get("pincode"):
            return [say("ask_pin", lang)]
        if "landmark" not in a:
            a["landmark"] = ""
            ctx["asked_landmark"] = True
            return [say("ask_landmark", lang)]
        return self._ask_confirm(conv, ctx, {"action": "address", **a})

    def _schedule_step(self, conv, ctx, offset, slot):
        lang, draft = conv.language, ctx.get("draft", {})
        day = now_ist().date() + timedelta(days=offset) if offset is not None else None
        day = day or (date.fromisoformat(draft["date"]) if draft.get("date") else None)
        slot = slot or draft.get("slot")
        last = day_name(last_day(), lang)
        ctx.pop("pending", None)
        ctx.pop("address", None)
        conv.state = "open"
        if day and not valid_slot(day, slot):
            ctx["draft"] = {}
            return [say("bad_day", lang, last=last)]
        ctx["draft"] = {"date": day and day.isoformat(), "slot": slot}
        if not day:
            return [say("ask_day", lang, last=last)]
        if not slot:
            return [say("ask_slot", lang)]
        return self._ask_confirm(conv, ctx, {"action": "reattempt", "date": day.isoformat(), "slot": slot})

    def _describe(self, pending, lang):
        if pending["action"] == "reattempt":
            slot = slot_name(pending["slot"], lang)
            return {"date": day_name(date.fromisoformat(pending['date']), lang), "slot": slot}
        if pending["action"] == "address":
            parts = [pending["line1"], pending.get("landmark"), pending["pincode"]]
            return {"address": ", ".join(p for p in parts if p)}
        return {}

    def _ask_confirm(self, conv, ctx, pending):
        ctx["pending"], conv.state = pending, "confirm"
        self.record(conv.tenant, conv.awb, "confirmation_requested", action=pending["action"])
        return [say("confirm_" + pending["action"], conv.language, **self._describe(pending, conv.language))]

    async def _execute(self, client, conv, ctx):
        p, lang, awb, ndr = ctx["pending"], conv.language, conv.awb, ctx["ndr_id"]
        action = p["action"]
        if action == "reattempt" and not valid_slot(date.fromisoformat(p["date"]), p["slot"]):
            ctx.pop("pending")
            ctx["draft"], conv.state = {}, "open"
            return [say("bad_day", lang, last=day_name(last_day(), lang))]
        try:
            if action == "reattempt":
                if not await client.store.get((awb, ndr, action)) and (await client.shipment(awb)).get("next_attempt"):
                    raise WriteConflict("already booked")
                await client.reattempt(awb, ndr, p["date"], p["slot"], "Confirmed by customer on chat")
            elif action == "address":
                await client.update_address(awb, ndr, p["line1"], p.get("landmark", ""), ctx["city"], p["pincode"])
            elif action == "prepaid":
                await client.set_prepaid(awb, ndr)
            else:
                await client.rto(awb, ndr, "Customer confirmed on chat they do not want the order")
        except WriteConflict:
            conv.state = "handoff"
            self.record(conv.tenant, awb, "handoff", why="conflicting request", action=action)
            return [say("conflict", lang)]
        except TmsError as e:
            unknown = isinstance(e, TmsUnknownResult)
            conv.state = "handoff"
            try:
                seen = (await client.shipment(awb)).get("status")
            except TmsError:
                seen = None
            self.record(conv.tenant, awb, "write_unknown" if unknown else "write_rejected", action=action, tms_status=seen)
            return [say("unknown" if unknown else "handoff", lang)]
        ctx.pop("pending")
        ctx.pop("draft", None)
        ctx.pop("address", None)
        conv.state = "done"
        detail = {k: p[k] for k in ("date", "slot") if k in p}
        self.record(conv.tenant, awb, "tms_updated", action=action, **detail)
        return [say("done_" + action, lang, **(self._describe(p, lang) if action == "reattempt" else {}))]

    async def _opt_out(self, client, conv, ctx):
        conv.state = "opted_out"
        with Session(self.engine) as s, s.begin():
            s.merge(OptOut(tenant=conv.tenant, phone_hash=ctx["phone"]))
        try:
            await client.opt_out(conv.awb, ctx["ndr_id"])
            self.record(conv.tenant, conv.awb, "opted_out")
        except (TmsError, WriteConflict):
            self.record(conv.tenant, conv.awb, "opt_out_needs_ops")
        return [say("opted_out", conv.language)]

    def follow_up(self, cid, force=False, remind_after=120, handoff_after=120):
        """One reminder for silence, then hand to ops. Returns the messages sent."""
        with Session(self.engine) as s, s.begin():
            conv, row = s.get(Conversation, cid), s.get(Context, cid)
            if not conv or conv.state not in ("open", "confirm") or conv.human_takeover:
                return []
            ctx = dict(row.data)
            last = s.scalars(select(Message).where(Message.conversation_id == cid).order_by(Message.id.desc()).limit(1)).first()
            if not last or last.sender != "agent":
                return []
            if not ctx.get("test_order") and s.get(OptOut, (conv.tenant, ctx["phone"])):
                return []
            at = last.at if last.at.tzinfo else last.at.replace(tzinfo=timezone.utc)
            wait = handoff_after if ctx.get("reminded") else remind_after
            if not force and datetime.now(timezone.utc) - at < timedelta(minutes=wait):
                return []
            if ctx.get("reminded"):
                conv.state, text, kind = "handoff", None, "handoff"
            else:
                text = f"{say('reminder', conv.language, awb=conv.awb)} {say('stop_hint', conv.language)}"
                s.add(Message(conversation_id=cid, sender="agent", text=text))
                row.data = {**ctx, "reminded": True}
                kind = "reminder_sent"
            tenant, awb = conv.tenant, conv.awb
        self.record(tenant, awb, kind, **({"why": "no reply"} if kind == "handoff" else {}))
        return [text] if text else []

    def messages(self, cid):
        with Session(self.engine) as s:
            rows = s.scalars(select(Message).where(Message.conversation_id == cid).order_by(Message.id))
            return [{"id": m.id, "sender": m.sender, "text": m.text, "at": m.at.isoformat()} for m in rows]

    def lock(self, cid):
        return self.locks.setdefault(cid, asyncio.Lock())

    async def set_takeover(self, cid, on):
        async with self.lock(cid):  # waits for a reply or TMS write already in progress
            with Session(self.engine) as s, s.begin():
                conv, row = s.get(Conversation, cid), s.get(Context, cid)
                if conv.human_takeover == on:
                    return
                conv.human_takeover = on
                if not on:  # a half-made confirmation must not be executed after the desk has talked
                    row.data = {k: v for k, v in row.data.items() if k not in ("pending", "draft", "address", "asked_landmark")}
                    if conv.state in ("confirm", "handoff"):
                        conv.state = "open"
                tenant, awb = conv.tenant, conv.awb
            self.record(tenant, awb, "takeover_started" if on else "takeover_ended")

    async def desk_send(self, cid, text):
        """Returns why the message was refused, or None once it is saved."""
        async with self.lock(cid):
            with Session(self.engine) as s, s.begin():
                conv, ctx = s.get(Conversation, cid), s.get(Context, cid).data
                if not conv.human_takeover:
                    return "Take over the conversation first"
                if conv.state == "opted_out" or (not ctx.get("test_order") and s.get(OptOut, (conv.tenant, ctx["phone"]))):
                    return "The customer has opted out"
                s.add(Message(conversation_id=cid, sender="desk", text=text))
                tenant, awb = conv.tenant, conv.awb
            self.record(tenant, awb, "desk_message")

    def view(self, cid):
        with Session(self.engine) as s:
            conv = s.get(Conversation, cid)
            if not conv:
                return None
            events = s.scalars(select(Event).where(Event.tenant == conv.tenant, Event.awb == conv.awb).order_by(Event.id))
            return {"awb": conv.awb, "state": conv.state,
                    "timeline": [{"at": e.at.isoformat(), "kind": e.kind, "detail": e.detail} for e in events]}
