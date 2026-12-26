import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import delete

from twiggy_genie import auth
from twiggy_genie.core import cart, orders
from twiggy_genie.core.rules import Limits
from twiggy_genie.core.schemas import CartView, Preview
from twiggy_genie.db import Token, User
from twiggy_genie.genie.approval import is_approval
from twiggy_genie.genie.language import is_hinglish
from twiggy_genie.genie.limits_scan import scan_limits
from twiggy_genie.genie.llm import ToolCall, ToolResult, ToolSpec
from twiggy_genie.genie.prompt import system_prompt
from twiggy_genie.services import Services

log = logging.getLogger(__name__)

MAX_STEPS = 8
HIDDEN_TOOLS = {"place_order"}
CART_TOOLS = {"add_to_cart", "update_cart_item"}
NOTHING_TO_SAY = (
    "I couldn't find anything that fits. Try another dish, cuisine or budget.",
    "Is hisaab se kuch nahi mila. Koi aur dish, cuisine ya budget try karein.",
)
SAY_YES = ("Reply yes to place this order.", "Order karne ke liye 'haan' likhein.")


@dataclass
class Conversation:
    history: list = field(default_factory=list)
    pending: Preview | None = None
    confirmed_amount: bool = False
    hinglish: bool = False
    # an allergy or diet said once holds for the whole chat, even after an order clears the cart
    limits: Limits = field(default_factory=Limits)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def _in(talk: Conversation, english: str, hinglish: str) -> str:
    return hinglish if talk.hinglish else english


def _cart_key(view: CartView) -> list:
    return [(line.dish_id, line.quantity) for line in view.items]


class Genie:
    def __init__(self, services: Services, llm):
        self.services = services
        self.llm = llm

    async def turn(self, user: User, talk: Conversation, text: str) -> AsyncIterator[dict]:
        usage = {"input_tokens": 0, "output_tokens": 0}
        async with talk.lock:
            try:
                async with self._mcp(user) as client:
                    approved = talk.pending is not None and is_approval(text)
                    # a bare "yes" keeps the language of the chat it confirms
                    talk.hinglish = is_hinglish(text) or (approved and talk.hinglish)
                    before = await self._view(user)
                    said = scan_limits(text)
                    talk.limits = talk.limits.tighten(said.model_copy(update={"max_total": None}))
                    async with self.services.db.session() as s:
                        await cart.add_limits(s, user, talk.limits.tighten(said))
                    step = (
                        self._approve(client, talk, text)
                        if approved
                        else self._chat(client, user, talk, text, before, usage)
                    )
                    async for event in step:
                        yield event
            except Exception:
                log.exception("chat turn failed")
                yield {"type": "error", "message": "Genie could not finish that. Nothing was ordered."}
        yield {"type": "done", "usage": usage}

    @asynccontextmanager
    async def _mcp(self, user: User):
        async with self.services.db.session() as s:
            token = await auth.issue_token(s, user.id, "genie", ttl=600)
        try:
            async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=60) as http:
                url = self.services.settings.genie_mcp_url
                async with Client(streamable_http_client(url, http_client=http)) as client:
                    yield client
        finally:
            async with self.services.db.session() as s:
                await s.execute(delete(Token).where(Token.hash == auth.token_hash(token)))
                await s.commit()

    async def _view(self, user: User) -> CartView:
        async with self.services.db.session() as s:
            return await cart.view(s, user)

    async def _call(self, client: Client, call: ToolCall, results: list) -> AsyncIterator[dict]:
        yield {"type": "tool_call", "id": call.id, "name": call.name, "args": call.args}
        response = await client.call_tool(call.name, call.args)
        ok = not response.is_error
        content = response.structured_content if ok else response.content[0].text
        results.append(ToolResult(call, content, ok))
        yield {"type": "tool_result", "id": call.id, "name": call.name, "ok": ok, "result": content}

    async def _approve(self, client: Client, talk: Conversation, text: str) -> AsyncIterator[dict]:
        pending = talk.pending
        if pending.high_value and not talk.confirmed_amount:
            talk.confirmed_amount = True
            ask = _in(
                talk,
                f"This order is ₹{pending.total}, above ₹2,000. Reply yes once more to place it.",
                f"Order ₹{pending.total} ka hai, ₹2,000 se zyada. Ek baar aur haan likhein.",
            )
            yield self._say(talk, text, ask)
            return
        talk.pending = None
        results: list[ToolResult] = []
        args = {"confirmation_id": pending.confirmation_id, "acknowledge_high_value": pending.high_value}
        async for event in self._call(client, ToolCall("approve", "place_order", args), results):
            yield event
        placed = results[0]
        if placed.ok:
            order = placed.content
            yield {"type": "order", "order": order}
            name, total, eta = order["restaurant_name"], order["total"], order["eta_minutes"]
            done = _in(
                talk,
                f"Ordered from {name}: ₹{total}, arriving in about {eta} minutes.",
                f"Order ho gaya: {name} se ₹{total}, lagbhag {eta} minute mein pahunchega.",
            )
            yield self._say(talk, text, done)
            return
        # the preview is stale, so show a fresh one and ask again
        async for event in self._preview(client, talk):
            yield event
        message = (
            _in(
                talk,
                "That preview was no longer valid, so here is a new one. Reply yes to place it.",
                "Purana preview valid nahi tha, yeh naya hai. Place karne ke liye haan likhein.",
            )
            if talk.pending
            else _in(talk, "I could not place the order.", "Order place nahi ho paya.") + f" {placed.content}"
        )
        yield self._say(talk, text, message)

    def _say(self, talk: Conversation, user_text: str, reply: str) -> dict:
        talk.history += [self.llm.user(user_text), self.llm.model(reply)]
        return {"type": "text", "delta": reply}

    async def _preview(self, client: Client, talk: Conversation) -> AsyncIterator[dict]:
        results: list[ToolResult] = []
        async for event in self._call(client, ToolCall("preview", "preview_order", {}), results):
            yield event
        if results[0].ok:
            yield self._show(talk, results[0].content)

    def _show(self, talk: Conversation, content: dict) -> dict:
        talk.pending = Preview.model_validate(content)
        talk.confirmed_amount = False
        return {"type": "preview", "preview": content}

    async def _chat(
        self, client: Client, user: User, talk: Conversation, text: str, before: CartView, usage: dict
    ) -> AsyncIterator[dict]:
        # anything but a yes withdraws the pending preview
        talk.pending = None
        listed = (await client.list_tools()).tools
        tools = [
            ToolSpec(t.name, t.description, t.input_schema) for t in listed if t.name not in HIDDEN_TOOLS
        ]
        allowed = {t.name for t in tools}
        history = talk.history + [self.llm.user(text)]
        async with self.services.db.session() as s:
            past = await orders.history(s, user, limit=3)
        preview, said = None, False
        for _ in range(MAX_STEPS):
            system = system_prompt(user, await self._view(user), past, talk.hinglish)
            turn = None
            async for item in self.llm.stream(system, history, tools):
                if isinstance(item, str):
                    said = said or bool(item.strip())
                    yield {"type": "text", "delta": item}
                else:
                    turn = item
            usage["input_tokens"] += turn.input_tokens
            usage["output_tokens"] += turn.output_tokens
            history.append(turn.content)
            if not turn.calls:
                break
            results: list[ToolResult] = []
            for call in turn.calls:
                if call.name not in allowed:
                    results.append(ToolResult(call, f"{call.name} is not available to you", False))
                    continue
                async for event in self._call(client, call, results):
                    yield event
                if results[-1].ok and call.name == "preview_order":
                    preview = results[-1].content
                elif results[-1].ok and call.name in CART_TOOLS:
                    preview = None
            history.append(self.llm.tool_results(results))
        talk.history = history

        # the user must always see the cart before ordering, whether or not the model remembered
        after = await self._view(user)
        if preview:
            yield self._show(talk, preview)
        elif after.items and _cart_key(after) != _cart_key(before):
            async for event in self._preview(client, talk):
                yield event
        if talk.pending:
            yield {"type": "text", "delta": "\n\n" + _in(talk, *SAY_YES)}
        elif not said:
            yield {"type": "text", "delta": _in(talk, *NOTHING_TO_SAY)}
