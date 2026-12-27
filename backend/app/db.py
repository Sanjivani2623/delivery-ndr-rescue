"""Tables. `tenant` is a hash of the TMS key; the key itself is never stored."""
import asyncio
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .tms import WriteRecord

def now():
    return datetime.now(timezone.utc)

class Base(DeclarativeBase):
    pass

class Shipment(Base):
    __tablename__ = "shipments"
    tenant: Mapped[str] = mapped_column(String(64), primary_key=True)
    awb: Mapped[str] = mapped_column(String(32), primary_key=True)
    ndr_id: Mapped[str] = mapped_column(String(32))
    brand: Mapped[str] = mapped_column(String(64))
    reason_code: Mapped[str] = mapped_column(String(48))
    status: Mapped[str] = mapped_column(String(32), default="open")
    data: Mapped[dict] = mapped_column(JSON, default=dict)

class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(64), index=True)
    awb: Mapped[str] = mapped_column(String(32), index=True)
    language: Mapped[str] = mapped_column(String(12), default="en")
    state: Mapped[str] = mapped_column(String(32), default="started")
    human_takeover: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    sender: Mapped[str] = mapped_column(String(12))
    text: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant: Mapped[str] = mapped_column(String(64))
    awb: Mapped[str] = mapped_column(String(32), index=True)
    kind: Mapped[str] = mapped_column(String(48))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class Write(Base):
    __tablename__ = "writes"
    tenant: Mapped[str] = mapped_column(String(64), primary_key=True)
    awb: Mapped[str] = mapped_column(String(32), primary_key=True)
    ndr_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    action: Mapped[str] = mapped_column(String(24), primary_key=True)
    key: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12))
    response: Mapped[dict | None] = mapped_column(JSON, nullable=True)

class OptOut(Base):
    __tablename__ = "opt_outs"
    tenant: Mapped[str] = mapped_column(String(64), primary_key=True)
    phone_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

class LlmUsage(Base):
    """Token counts per Gemini call. A new table, so create_all adds it without touching live data."""
    __tablename__ = "llm_usage"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant: Mapped[str] = mapped_column(String(64), index=True)
    awb: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(48))
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)

def make_engine(url):
    engine = create_engine(url, pool_pre_ping=True)
    Base.metadata.create_all(engine)
    return engine

class DbWriteStore:
    """Persists idempotency keys so a restart reuses them."""

    def __init__(self, engine, tenant):
        self.engine, self.tenant = engine, tenant

    def _get(self, slot):
        with Session(self.engine) as s:
            row = s.get(Write, (self.tenant, *slot))
            return row and WriteRecord(row.key, row.status, row.response)

    def _save(self, slot, record):
        awb, ndr_id, action = slot
        with Session(self.engine) as s, s.begin():
            s.merge(Write(tenant=self.tenant, awb=awb, ndr_id=ndr_id, action=action,
                          key=record.key, status=record.status, response=record.response))

    def _delete(self, slot):
        with Session(self.engine) as s, s.begin():
            row = s.get(Write, (self.tenant, *slot))
            if row:
                s.delete(row)

    async def get(self, slot):
        return await asyncio.to_thread(self._get, slot)

    async def save(self, slot, record):
        await asyncio.to_thread(self._save, slot, record)

    async def delete(self, slot):
        await asyncio.to_thread(self._delete, slot)
