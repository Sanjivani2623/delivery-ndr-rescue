# Discovery note: NDR rescue pilot

## Users
- **Customer** with a failed delivery. Replies in English, Hinglish, Hindi or Tamil; may be angry.
- **NDR desk** (40 people, Gurugram). Watches conversations and takes over.
- **Ops head** (Ritu). Needs rescued count and cost per rescue.
- **Brands**. Pay for RTOs; no unapproved promises.

## Today
About 18% of COD shipments fail on the first attempt. The desk calls from a spreadsheet and reaches about 35%, usually after the parcel is marked for return. Each RTO costs INR 150 to 200.

## Success metrics
| Metric | Definition | Target (4 weeks) |
|---|---|---|
| RTO rate | RTO / shipments on pilot brands | 31% to below 24% |
| Re-attempt success | delivered / re-attempts booked | above 70% |
| Time to resolve | median, first message to recorded outcome | under 2 hours |
| First contact | NDR to first message | within 30 minutes |
| Cost | LLM and channel spend / rescued shipment | under INR 10 |
| Reply rate | replied / contacted | baseline in week 1 |

Delivery result is needed for the first two; we will confirm whether the TMS exposes it.

## Scope
Chat agent for all failure reasons; new slot, address with pincode check, landmark, prepaid switch, RTO; one reminder; STOP; TMS write-back and timeline; ops console with takeover and metrics; eval on 300 samples.

**Not in scope:** voice calls, per-brand configuration, real WhatsApp numbers, discounts or refunds, changing courier routing.

## Assumptions
- A web chat stands in for WhatsApp in the pilot.
- "Never ordered" becomes RTO only after the customer confirms.
- No reply after one reminder goes to the desk, not to RTO.

## Risks
| Risk | Mitigation |
|---|---|
| Double-booked re-attempt | Saved idempotency key, one write per NDR and action |
| Write response lost | Retry with same key; if still unknown, desk checks; customer not told it succeeded |
| 30 requests/min limit | One queue per key; writes ahead of polling |
| Dropped webhooks | Poll as well |
| PII reaching the LLM or logs | Mask before prompts; extract addresses locally |
| Model invents a promise | Model returns intent only; replies are fixed templates |
| Wrong language or intent | Confirm before writing; hand to desk when unsure |

A full poll of 2,000 events is 40 pages, over one minute of quota, so the 30-minute target needs incremental polling plus the webhook.
