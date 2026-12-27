# Architecture

One deployed service (FastAPI serving the React build) and one Postgres database.

```mermaid
flowchart LR
  TMS[(Mock TMS)] -- webhook --> API
  Poller -- every 5 min --> TMS
  Poller --> Agent
  Chat[Customer web chat] --> API[FastAPI]
  Eval[Eval hooks] --> API
  Console[Ops console] --> API
  API --> Agent[Agent state machine]
  Agent -- masked text --> Gemini
  Agent -- writes with Idempotency-Key --> Client[TMS client: rate limit, retries]
  Client --> TMS
  Agent --> DB[(Postgres)]
  Console -. list, metrics, cost: database only .-> DB
```

## How a message is handled
1. STOP is checked in code, before anything else.
2. During human takeover the agent sends nothing.
3. Addresses and bare yes/no are handled locally. Other text is masked and sent to Gemini, which returns intent only.
4. Code validates the slot or pincode and asks the customer to confirm.
5. On "yes", the write goes to the TMS. Success is reported only when the TMS confirms it.

States: `open -> confirm -> done | closed | handoff | opted_out`.

## Data model
| Table | Key | Holds |
|---|---|---|
| `shipments` | tenant, awb | NDR id, brand, reason, COD amount |
| `conversations` | id | tenant, awb, language, state, takeover flag |
| `conversation_context` | conversation id | pending action, phone hash, values to mask (name, address line, city) |
| `messages` | id | sender (agent, customer, desk), text, time |
| `events` | id | per-shipment timeline |
| `writes` | tenant, awb, NDR id, action | idempotency key, status, response |
| `opt_outs` | tenant, phone hash | opted-out phones |
| `llm_usage` | id | Gemini token counts |

`tenant` is a hash of the TMS key. Keys are never stored. New tables are created at start-up; there are no column migrations yet.

## Trade-offs
| Choice | Gain | Cost |
|---|---|---|
| Model returns intent, replies are templates | No invented promises | Stiff replies, limited understanding |
| Confirm before every write | Fewer wrong reschedules | One extra message |
| Polling plus webhook | Survives dropped webhooks | A 2,000 backlog takes over an hour at 30 requests/min |
| Console refreshes by polling | Simple, one service | A few seconds of delay |
| One shared desk password, signed token | No user tables | No per-agent audit; changing the password logs everyone out |
| In-process rate limiter and locks | No extra infrastructure | Only correct with one instance |
| Vercel as a second deployment target | A link that doesn't depend on Render staying up | Breaks the "only correct with one instance" assumption above: Vercel can run concurrent requests on separate, short-lived function instances with no shared memory, so the in-process rate limiter and locks stop being globally correct there. Acceptable for a demo; a real multi-instance deployment would need the rate limiter and locks moved into Postgres or Redis. |
| Customer chat identified by a random conversation id | No customer login | Anyone with the link can read and reply |
| Message text stored as typed | The desk can read the chat | Addresses are in the database; needs a retention rule before a real rollout |
