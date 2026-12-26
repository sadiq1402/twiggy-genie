import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
import httpx2
from google import genai
from google.genai import errors, types

BUSY = (429, 500, 503)
# the client library uses either of these, depending on what is installed
NETWORK = (httpx.TimeoutException, httpx.ConnectError, httpx2.TimeoutException, httpx2.ConnectError)
TIMEOUT_MS = 30_000


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict


@dataclass
class ToolCall:
    id: str | None
    name: str
    args: dict


@dataclass
class ToolResult:
    call: ToolCall
    content: Any
    ok: bool


@dataclass
class ModelTurn:
    content: Any
    calls: list[ToolCall]
    input_tokens: int
    output_tokens: int


class GeminiLLM:
    def __init__(self, api_key: str, models: str, retries: int = 3):
        self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=TIMEOUT_MS))
        # comma separated, tried in order, so one busy or rate limited model does not stall the chat
        self.models = [name.strip() for name in models.split(",") if name.strip()]
        self.retries = retries

    def user(self, text: str) -> types.Content:
        return types.Content(role="user", parts=[types.Part(text=text)])

    def model(self, text: str) -> types.Content:
        return types.Content(role="model", parts=[types.Part(text=text)])

    def tool_results(self, results: list[ToolResult]) -> types.Content:
        parts = [
            types.Part(
                function_response=types.FunctionResponse(
                    id=r.call.id,
                    name=r.call.name,
                    response={"result": r.content} if r.ok else {"error": r.content},
                )
            )
            for r in results
        ]
        return types.Content(role="user", parts=parts)

    def _config(self, system: str, tools: list[ToolSpec]) -> types.GenerateContentConfig:
        declarations = [
            types.FunctionDeclaration(
                name=t.name, description=t.description, parameters_json_schema=t.input_schema
            )
            for t in tools
        ]
        return types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=declarations)],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
        )

    async def stream(
        self, system: str, history: list, tools: list[ToolSpec]
    ) -> AsyncIterator[str | ModelTurn]:
        config = self._config(system, tools)
        turns = [(attempt, name) for attempt in range(self.retries + 1) for name in self.models]
        for index, (attempt, model) in enumerate(turns):
            parts, calls, usage, started = [], [], None, False
            try:
                chunks = await self.client.aio.models.generate_content_stream(
                    model=model, contents=history, config=config
                )
                async for chunk in chunks:
                    usage = chunk.usage_metadata or usage
                    candidate = chunk.candidates[0] if chunk.candidates else None
                    for part in (candidate and candidate.content and candidate.content.parts) or []:
                        # parts are kept whole because Gemini rejects history without its thought signatures
                        parts.append(part)
                        if part.function_call:
                            call = part.function_call
                            calls.append(ToolCall(call.id, call.name, dict(call.args or {})))
                        elif part.text and not part.thought:
                            started = True
                            yield part.text
                break
            except (errors.APIError, *NETWORK) as error:
                busy = not isinstance(error, errors.APIError) or error.code in BUSY
                if started or not busy or index == len(turns) - 1:
                    raise
                if model == self.models[-1]:
                    await asyncio.sleep(min(30, 5 * 2**attempt))
        yield ModelTurn(
            # an empty reply would be rejected when sent back as history
            content=types.Content(role="model", parts=parts or [types.Part(text="-")]),
            calls=calls,
            input_tokens=(usage and usage.prompt_token_count) or 0,
            output_tokens=((usage and usage.candidates_token_count) or 0)
            + ((usage and usage.thoughts_token_count) or 0),
        )
