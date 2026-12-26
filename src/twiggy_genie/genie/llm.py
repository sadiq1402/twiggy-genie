import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from google import genai
from google.genai import errors, types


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
    def __init__(self, api_key: str, model: str, retries: int = 4):
        self.client = genai.Client(api_key=api_key)
        self.model_name = model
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
        for attempt in range(self.retries + 1):
            parts, calls, usage, started = [], [], None, False
            try:
                chunks = await self.client.aio.models.generate_content_stream(
                    model=self.model_name, contents=history, config=self._config(system, tools)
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
            except errors.APIError as error:
                if started or error.code not in (429, 500, 503) or attempt == self.retries:
                    raise
                await asyncio.sleep(min(60, 5 * 2**attempt))
        yield ModelTurn(
            content=types.Content(role="model", parts=parts),
            calls=calls,
            input_tokens=(usage and usage.prompt_token_count) or 0,
            output_tokens=((usage and usage.candidates_token_count) or 0)
            + ((usage and usage.thoughts_token_count) or 0),
        )
