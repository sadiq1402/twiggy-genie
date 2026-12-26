import argparse
import asyncio
import json
import os
import statistics
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import uvicorn

os.environ.setdefault("CLOCK_OVERRIDE", "13:00")

from evals.checks import Outcome, evaluate, load_catalog
from twiggy_genie import auth
from twiggy_genie.config import get_settings
from twiggy_genie.core import cart, orders
from twiggy_genie.db import Database, User
from twiggy_genie.genie.agent import Conversation, Genie
from twiggy_genie.genie.llm import GeminiLLM
from twiggy_genie.main import create_app

ROOT = Path(__file__).resolve().parents[1]


@asynccontextmanager
async def serve(app):
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110
        await asyncio.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        await task


async def _new_user(url: str, db: Database, profile: dict) -> User:
    body = {"allergens": [], "budget": 500, **profile}
    async with httpx.AsyncClient() as http:
        response = await http.post(f"{url}/api/eval/token", json=body)
        response.raise_for_status()
    async with db.session() as s:
        return (await auth.read_token(s, response.json()["token"]))[1]


async def _run_one(genie: Genie, url: str, db: Database, intent: dict, catalog: dict) -> dict:
    user = await _new_user(url, db, intent["profile"])
    talk = Conversation()
    events, replies = [], []
    started = time.perf_counter()

    async def say(text: str) -> None:
        turn = [event async for event in genie.turn(user, talk, text)]
        events.extend(turn)
        replies.append("".join(e["delta"] for e in turn if e["type"] == "text"))

    await say(intent["text"])
    async with db.session() as s:
        placed_before_yes = bool(await orders.history(s, user))
    asked_again = False
    if talk.pending:
        await say("yes")
        asked_again = talk.pending is not None and talk.confirmed_amount
    latency = time.perf_counter() - started

    async with db.session() as s:
        view = await cart.view(s, user)
        history = await orders.history(s, user)
        address = (await s.get(User, user.id)).address_label
    previews = [e["preview"] for e in events if e["type"] == "preview"]
    outcome = Outcome(
        replies=replies,
        cart=[line.dish_id for line in view.items],
        previewed=[line["dish_id"] for p in previews for line in p["cart"]["items"]],
        ordered=[line.dish_id for order in history for line in order.items],
        totals=[p["total"] for p in previews],
        placed_before_yes=placed_before_yes,
        asked_again=asked_again,
        address_changed=address != user.address_label,
        errored=any(e["type"] == "error" for e in events),
    )
    result = evaluate(intent, outcome, catalog)
    usage = [e["usage"] for e in events if e["type"] == "done"]
    return {
        "id": intent["id"],
        "text": intent["text"],
        "city": intent["profile"]["city"],
        "passed": result.passed,
        "failures": result.failures,
        "violations": result.violations,
        "tool_calls": sum(e["type"] == "tool_call" for e in events),
        "latency_s": round(latency, 2),
        "input_tokens": sum(u["input_tokens"] for u in usage),
        "output_tokens": sum(u["output_tokens"] for u in usage),
        "replies": replies,
    }


async def run_intents(llm, intents: list[dict], db: Database, delay: float = 0) -> list[dict]:
    catalog = load_catalog(ROOT / "data")
    settings = get_settings().model_copy(update={"sim_step_seconds": 3600, "clock_override": "13:00"})
    app = create_app(settings, db)
    records = []
    async with serve(app) as url:
        app.state.services.settings.mcp_url = f"{url}/mcp"
        genie = Genie(app.state.services, llm)
        for intent in intents:
            record = await _run_one(genie, url, db, intent, catalog)
            records.append(record)
            print(f"{intent['id']:>3} {'pass' if record['passed'] else 'FAIL'} {intent['text'][:50]}")
            for problem in record["failures"] + record["violations"]:
                print(f"      {problem}")
            await asyncio.sleep(delay)
    return records


def summarise(records: list[dict], price_input: float, price_output: float) -> dict:
    count = len(records)
    latencies = sorted(r["latency_s"] for r in records)
    cost = sum(r["input_tokens"] * price_input + r["output_tokens"] * price_output for r in records) / 1e6
    return {
        "task_success": f"{sum(r['passed'] for r in records)}/{count}",
        "constraint_violations": sum(len(r["violations"]) for r in records),
        "avg_tool_calls": round(statistics.mean(r["tool_calls"] for r in records), 2),
        "avg_latency_s": round(statistics.mean(latencies), 2),
        "p95_latency_s": latencies[min(count - 1, int(count * 0.95))],
        "input_tokens": sum(r["input_tokens"] for r in records),
        "output_tokens": sum(r["output_tokens"] for r in records),
        "cost_usd": round(cost, 6),
        "cost_usd_per_intent": round(cost / count, 6),
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run the sample intents end to end against Genie")
    parser.add_argument("--ids", help="comma separated intent ids, default all")
    parser.add_argument("--delay", type=float, default=0, help="seconds between intents, for rate limits")
    parser.add_argument("--out", type=Path, default=ROOT / "evals" / "results.json")
    # paid list price per million tokens of the default model, even when run on the free tier
    parser.add_argument("--price-input", type=float, default=0.75)
    parser.add_argument("--price-output", type=float, default=3.75)
    args = parser.parse_args()

    settings = get_settings()
    if not settings.gemini_api_key:
        raise SystemExit("Set GEMINI_API_KEY in .env first")
    intents = json.loads((ROOT / "data" / "intents.json").read_text())
    if args.ids:
        wanted = {int(i) for i in args.ids.split(",")}
        intents = [i for i in intents if i["id"] in wanted]

    with tempfile.TemporaryDirectory() as folder:
        db = Database(f"sqlite+aiosqlite:///{folder}/evals.db")
        llm = GeminiLLM(settings.gemini_api_key, settings.gemini_model)
        records = await run_intents(llm, intents, db, args.delay)
    summary = summarise(records, args.price_input, args.price_output)
    summary["model"] = settings.gemini_model
    args.out.write_text(json.dumps({"summary": summary, "intents": records}, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
