"""Rupees per rescued shipment at paid list prices. Prices checked 24 Dec 2026."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import Conversation, LlmUsage, Message

INR_PER_USD = 92.9                    # RBI reference rate, 23 Dec 2026
GEMINI_IN_USD, GEMINI_OUT_USD = 0.30, 2.50   # gemini-3.5-flash-lite, per 1M tokens
MESSAGE_INR, GST = 0.115, 0.18        # WhatsApp India utility and service rate, per delivered message
WEB_USD, DB_USD, DISK_USD = 7.0, 6.0, 0.30   # Render Starter, Postgres basic-256mb, 1 GB disk, per month
FALLBACK_MESSAGES = 4
FALLBACK_TOKENS = (500, 60)           # two calls of 250 in, 30 out


def gemini_inr(input_tokens, output_tokens):
    return (input_tokens * GEMINI_IN_USD + output_tokens * GEMINI_OUT_USD) / 1e6 * INR_PER_USD


def compute(engine, tenant, rescued, monthly_ndrs, rescue_rate):
    message = MESSAGE_INR * (1 + GST)
    hosting = (WEB_USD + DB_USD + DISK_USD) * INR_PER_USD
    sent = select(Conversation.awb, Message.sender).join(Message, Message.conversation_id == Conversation.id) \
        .where(Conversation.tenant == tenant)
    with Session(engine) as s:
        rows = s.execute(sent).all()
        tokens_in, tokens_out, calls = s.execute(select(
            func.coalesce(func.sum(LlmUsage.input_tokens), 0), func.coalesce(func.sum(LlmUsage.output_tokens), 0),
            func.count(LlmUsage.id)).where(LlmUsage.tenant == tenant)).one()
        used_by = set(s.scalars(select(LlmUsage.awb).where(LlmUsage.tenant == tenant)))
    outbound = [awb for awb, sender in rows if sender != "customer"]
    replied = {awb for awb, sender in rows if sender == "customer"}
    # Priced as if every contacted shipment chats as much as one that replies, which overstates it.
    per_messages = sum(a in replied for a in outbound) / len(replied) if replied else FALLBACK_MESSAGES
    per_gemini = gemini_inr(tokens_in, tokens_out) / len(used_by) if used_by else gemini_inr(*FALLBACK_TOKENS)
    spend = gemini_inr(tokens_in, tokens_out) + len(outbound) * message
    parts = {"gemini": per_gemini / rescue_rate, "messaging": per_messages * message / rescue_rate,
             "hosting": hosting / (monthly_ndrs * rescue_rate)}
    return {
        "projected_inr": round(sum(parts.values()), 2), "parts": {k: round(v, 2) for k, v in parts.items()},
        "measured": {"gemini_calls": calls, "input_tokens": tokens_in, "output_tokens": tokens_out,
                     "gemini_inr": round(gemini_inr(tokens_in, tokens_out), 2), "messages_sent": len(outbound),
                     "messaging_inr": round(len(outbound) * message, 2), "rescued": rescued,
                     "usage_inr_per_rescued": round(spend / rescued, 2) if rescued else None},
        "assumptions": [
            f"Volume: {monthly_ndrs} failed deliveries a month, {rescue_rate:.0%} of them rescued. Both are assumptions, not results.",
            f"Messages per shipment: {per_messages:.1f} ({'measured' if replied else 'assumed'}), at Rs {MESSAGE_INR} plus {GST:.0%} GST. The free monthly allowance is ignored.",
            f"Gemini per shipment: Rs {per_gemini:.4f} ({'measured' if used_by else 'assumed'}), at ${GEMINI_IN_USD} input and ${GEMINI_OUT_USD} output per 1M tokens.",
            f"Hosting: Rs {hosting:.0f} a month (Render Starter ${WEB_USD:.0f}, Postgres ${DB_USD:.0f}, 1 GB disk ${DISK_USD:.2f}).",
            f"Exchange rate Rs {INR_PER_USD} per US dollar. Excludes staff time, WhatsApp provider markup and tax on hosting.",
            "Token counts are recorded from 24 Dec 2026. Spend so far is priced at paid rates even where a free tier was used.",
        ],
    }
