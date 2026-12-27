# DeliveryNDRRescue
Dellivery NDR Rescue: an agent that rescues failed deliveries over a WhatsApp-style chat and writes outcomes back to the TMS.

- Customer chat: https://dellivery-ndr-rescue-qmvg.onrender.com
- Ops console: https://dellivery-ndr-rescue-qmvg.onrender.com/#ops
- Health: https://dellivery-ndr-rescue-qmvg.onrender.com/health
- Vercel mirror: see "Deploying to Vercel" below (same code, a separate deployment target)

See [ARCHITECTURE.md](ARCHITECTURE.md) and [docs/discovery.md](docs/discovery.md).

## Setup (Python 3.12, Node 22 or later)
    py -3.12 -m venv .venv
    .venv\Scripts\activate
    pip install -r backend/requirements.txt
    copy .env.example .env        # then fill in the values
    cd frontend
    npm ci
    npm run build                 # writes backend/static
    cd ..\backend
    python -m pytest
    uvicorn app.main:app --reload

Open http://localhost:8000. Without `DATABASE_URL` the app uses local SQLite.

| Variable | Purpose |
|---|---|
| `TMS_API_KEY`, `TMS_BASE_URL` | TMS sandbox tenant the app polls and writes to |
| `OPS_PASSWORD` | Ops console login. Without it the console is closed |
| `GEMINI_API_KEY_1..3`, `GEMINI_MODEL` | Intent parsing; rules are used if unset |
| `EVAL_HOOKS_ENABLED` | `true` turns on the `/api/eval` test hooks |
| `DATABASE_URL` | Postgres in production |
| `POLL_SECONDS`, `REMINDER_MINUTES` | Optional, default 300 and 120 |

## Test logins
- Customer chat: no login. Pick a failure reason and language, then "Start test order".
- Ops console: password only. It is the `OPS_PASSWORD` value of the deployment and is shared with reviewers privately, not stored in this repo.

To try takeover: start a test order, open the console, open that AWB, press "Take over", reply, and watch the reply arrive in the chat.

## Feature status
| Item | Status |
|---|---|
| M1 Discovery note | Done |
| M2 TMS client: retries, rate limit, pagination, idempotent writes | Done |
| M3 Conversation agent: 5 reasons, English, Hinglish, Hindi, Tamil, one reminder, abuse | Done |
| M4 Write-back and timeline | Done |
| M5 Console: list, filters, conversation, takeover, metrics | Done |
| M6 PII masking, no promises, STOP opt-out | Done |
| Eval hooks and eval harness | Done |
| Cost per rescued shipment | Done (projection, assumptions on screen) |
| Per-brand config, voice calls | Not built |

Known limits
- The first message goes out within 30 minutes for new NDRs, not for the seeded backlog of 2,000, because of the TMS limit of 30 requests a minute.
- Eval accuracy on the 300 samples: rules only 300/300, on samples the fixes were tuned on. With Gemini 299/300, measured before the last fix, with 156 failed Gemini attempts.
- The console shows the server's own TMS tenant only. Eval runs with other keys are not listed.
- "Rescued" means a delivery-saving outcome was written to the TMS, not that the parcel was delivered.
- A customer who says STOP while the desk has the chat is opted out without an automatic reply.

## Run the eval harness
    cd backend
    python -m eval.run eval/samples.jsonl

`eval/run.py` takes the samples file as its first argument (not zero arguments, as
earlier revisions of this README said) and must be run as a module so `app` imports
correctly. The 300-sample file the "Eval accuracy" numbers below are based on isn't
checked into this repo; `eval/run.py` scores whatever JSONL file you point it at, so
you can verify the harness itself against a small file of your own in the same
`{"conversation_id", "brand", "reason_code", "language", "city", "customer_turns",
"gold": {"action": ...}}` shape.

## Deploying to Vercel
This app also deploys to Vercel, as a second target alongside Render, using Vercel's
native Python runtime (not the Dockerfile above, which assumes a long-running process
and isn't how Vercel Functions execute code):

- `pyproject.toml` at the repo root points Vercel at the nested entrypoint
  (`backend.app.main:app`) and defines the build step that compiles the frontend
  into `backend/static` before the Python function is packaged.
- `requirements.txt` at the repo root is a hand-kept mirror of
  `backend/requirements.txt`, since Vercel's installer looks for it at the project
  root rather than inside `backend/`.
- **Postgres is required**, not optional, for the chat flow to actually work on
  Vercel: each HTTP request can land on a different, short-lived function instance,
  so the local SQLite file used by default has nothing to persist to between a
  conversation's messages. Render already works this way too (see `render.yaml`);
  Vercel just has no default of its own, so `DATABASE_URL` must be set explicitly,
  e.g. via Vercel's Neon or Supabase integration.
- The continuous TMS poller (`worker.run`'s loop) only starts when the `VERCEL` env
  var is unset, since an infinite loop makes no sense inside a function that's
  expected to return and freeze. On Vercel, `GET /api/cron/poll` runs one poll-and-
  chase cycle instead, meant to be hit by a Vercel Cron Job (configured in
  `vercel.json`, currently once a day, which is the minimum interval the Hobby plan
  allows). It checks the `Authorization: Bearer <CRON_SECRET>` header Vercel adds
  automatically when a `CRON_SECRET` project env var is set, and 404s otherwise.
  This polling path isn't needed for the demo itself: "Start test order" creates and
  drives a conversation synchronously, with no dependency on the background poller.
- Required env vars are the same ones in the table above, plus `CRON_SECRET` if you
  want the scheduled poll to run at all (optional for just trying the chat and ops
  console).

## Known test flakiness
`tests/test_agent.py` has two cases that hardcode the word "tomorrow" ("kal") in a
customer reply. The app correctly refuses Sunday delivery slots, so on any Saturday,
"tomorrow" resolves to a blocked Sunday and those two tests fail — not because the
agent is broken, but because the test's relative date collides with a real business
rule. `eval/run.py` already avoids this by freezing `now_ist()` to a fixed time;
`test_agent.py` doesn't yet use the same fixture.

## AI usage log
- Day 1: Claude wrote the TMS client, schema, tests, deploy files and discovery draft.
- Day 2: AI wrote the agent, NLU, templates, endpoints, web chat and tests; ran the sandbox end-to-end script.
- Day 3: AI added Hindi and Tamil, reminders, polling, webhook and the eval harness, then fixed backlog blocking and idle sleep.
- Day 4: Claude built the ops login, list, conversation view, takeover, metrics, cost figure and docs, and looked up the prices used.
- Day 5: Claude redesigned the frontend (color system, typography, status pills, tabs), cloned and ran the app end-to-end to verify it, found and documented the eval-command and flaky-test issues above, and added the Vercel deployment path (pyproject.toml entrypoint, root requirements.txt, guarded poller, cron endpoint).
