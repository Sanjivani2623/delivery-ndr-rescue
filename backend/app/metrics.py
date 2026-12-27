"""Console metrics, counted per shipment (AWB) from the database."""
from datetime import datetime, timezone
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from .agent import Context
from .db import Conversation, Event, Message

DEFINITIONS = {
    "contacted": "Shipments where the agent sent at least one message.",
    "replied": "Contacted shipments where the customer sent at least one message.",
    "resolved": "Contacted shipments with a customer-confirmed outcome written to the TMS "
                "(re-attempt, address, prepaid or RTO). Handoffs, opt-outs and polite closes do not count.",
    "rescued": "Resolved shipments whose latest outcome is not RTO. It means a delivery was saved on paper, "
               "not that the parcel has been delivered.",
    "rescued_percent": "Rescued / contacted.",
    "median_minutes": "Median minutes from the first agent message to the first TMS write, over resolved shipments.",
}


def _utc(at):
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def compute(engine, tenant):
    first_sent, replied, demo, outcomes, resolved_at = {}, set(), set(), {}, {}
    with Session(engine) as s:
        rows = s.execute(select(Conversation.awb, Message.sender, Message.at)
                         .join(Message, Message.conversation_id == Conversation.id)
                         .where(Conversation.tenant == tenant).order_by(Message.id))
        for awb, sender, at in rows:
            if sender == "agent":
                first_sent.setdefault(awb, _utc(at))
            elif sender == "customer":
                replied.add(awb)
        writes = s.scalars(select(Event).where(Event.tenant == tenant, Event.kind == "tms_updated").order_by(Event.id))
        for e in writes:
            outcomes[e.awb] = e.detail.get("action")
            resolved_at.setdefault(e.awb, _utc(e.at))
        for awb, data in s.execute(select(Conversation.awb, Context.data)
                                   .join(Context, Context.conversation_id == Conversation.id)
                                   .where(Conversation.tenant == tenant)):
            if data.get("test_order"):
                demo.add(awb)
    contacted = set(first_sent)
    resolved = contacted & set(outcomes)
    rescued = {a for a in resolved if outcomes[a] != "rto"}
    minutes = [(resolved_at[a] - first_sent[a]).total_seconds() / 60 for a in resolved]
    return {"contacted": len(contacted), "replied": len(replied & contacted), "resolved": len(resolved),
            "rescued": len(rescued), "demo_orders": len(demo & contacted),
            "rescued_percent": round(100 * len(rescued) / len(contacted), 1) if contacted else None,
            "median_minutes": round(median(minutes), 1) if minutes else None,
            "definitions": DEFINITIONS}
