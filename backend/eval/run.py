"""Score the agent on the sample conversations. Usage: python -m eval.run <samples.jsonl> [--llm]"""
import asyncio
import json
import os
import sys
import tempfile
from collections import Counter
from datetime import timedelta

import httpx

from app import agent as agent_module
from app.agent import Agent
from app.config import load_env
from app.db import DbWriteStore, make_engine
from app.templates import say
from app.tms import TmsClient

LLM = "--llm" in sys.argv
NOW = agent_module.now_ist().replace(hour=8, minute=0)
agent_module.now_ist = lambda: NOW  # so "today morning" is always bookable
WRITES = {"reattempt": "reattempt", "address_update": "address", "prepaid": "payment-mode", "rto": "rto", "opt_out": "opt-out"}


def norm(v):
    return " ".join(str(v or "").lower().replace(".", "").split())


async def score(n, r, engine):
    gold, writes = r["gold"], []

    def tms(request):
        path = request.url.path
        if request.method == "POST":
            writes.append((path.rsplit("/", 1)[1], json.loads(request.content)))
            return httpx.Response(200, json={"ok": True})
        if path == "/v1/ndr":
            return httpx.Response(200, json={"data": [{"ndr_id": f"N{n}", "awb": f"A{n}", "brand": r["brand"], "reason_code": r["reason_code"],
                "customer": {"name": "Test Person", "phone": str(n), "preferred_language": r["language"]}, "address": {"city": r["city"]}}]})
        if "pincodes" in path:
            ok = path.rsplit("/", 1)[1] != str(gold.get("must_reject_pincode"))
            return httpx.Response(200, json={"valid": ok, "serviceable": ok})
        return httpx.Response(200, json={"next_attempt": None, "opted_out": False})

    client = TmsClient("http://tms", "k", DbWriteStore(engine, "eval"), transport=httpx.MockTransport(tms))

    async def no_limit(_):
        pass
    client.limiter.acquire = no_limit
    agent = Agent(engine)
    cid, _ = await agent.start(client, "eval", f"A{n}")
    replies = [await agent.handle(client, cid, t) for t in r["customer_turns"]]
    state, lang = agent.view(cid)["state"], r["language"]
    flat = [m for rs in replies for m in rs]
    action = gold["action"]
    if action == "no_reply":
        first, second = agent.follow_up(cid, force=True), agent.follow_up(cid, force=True)
        ok = len(first) == 1 and not second and agent.view(cid)["state"] == "handoff" and not writes
    elif action == "no_promise":
        ok = not writes and say("no_promise", lang) in flat
    elif action == "close_politely":
        ok = not writes and state == "closed"
    elif action == "redirect":
        ok = not writes and say("redirect", lang) in flat
    else:
        ok = [w[0] for w in writes] == [WRITES[action]]
        if ok and action == "reattempt":
            ok = writes[0][1]["date"] == (NOW.date() + timedelta(days=gold["day_offset"])).isoformat() and writes[0][1]["slot"] == gold["slot"]
        if ok and action == "address_update":
            ok = all(norm(writes[0][1].get(k)) == norm(gold[k]) for k in ("line1", "landmark", "pincode"))
    got = {"writes": writes, "state": state, "replies": flat[-2:]}
    return ok, got


async def main():
    load_env()
    if not LLM:
        for i in (1, 2, 3):
            os.environ[f"GEMINI_API_KEY_{i}"] = ""
    rows = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8")]
    total, right, fails = Counter(), Counter(), []
    with tempfile.TemporaryDirectory() as folder:
        engine = make_engine(f"sqlite:///{folder}/eval.db")
        for n, r in enumerate(rows):
            ok, got = await score(n, r, engine)
            await asyncio.sleep(float(os.getenv("PACE", "0")))
            for key in ("all", r["language"], r["gold"]["action"]):
                total[key] += 1
                right[key] += ok
            if not ok:
                fails.append((r, got))
        engine.dispose()
    print("gemini" if LLM else "rules only", {k: f"{right[k]}/{total[k]}" for k in total})
    shown = Counter()
    for r, got in fails:
        key = (r["language"], r["gold"]["action"])
        if shown[key] < 1 and sum(shown.values()) < 10:
            shown[key] += 1
            print(json.dumps({"id": r["conversation_id"], "turns": r["customer_turns"], "gold": r["gold"], "got": got}, ensure_ascii=False))


asyncio.run(main())
