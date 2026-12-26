import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from twiggy_genie.api import Db, Deps, StreamingUser, WebUser
from twiggy_genie.core import cart
from twiggy_genie.genie.agent import Conversation, Genie

router = APIRouter()


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


@router.post("/api/chat")
async def chat(body: Message, request: Request, user: StreamingUser, deps: Deps) -> StreamingResponse:
    llm = request.app.state.llm
    if llm is None:
        raise HTTPException(503, "Genie needs a GEMINI_API_KEY on the server")
    talk = request.app.state.conversations.setdefault(user.id, Conversation())

    async def stream():
        async for event in Genie(deps, llm).turn(user, talk, body.message):
            yield f"data: {json.dumps(event, default=str)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.post("/api/chat/reset", status_code=204)
async def reset(request: Request, user: WebUser, s: Db) -> None:
    request.app.state.conversations.pop(user.id, None)
    await cart.clear_limits(s, user)
