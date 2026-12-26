import asyncio
from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors, types

from twiggy_genie.genie.llm import GeminiLLM, ModelTurn


def busy(code=503):
    return errors.APIError(code, {"error": {"message": "busy"}})


def scripted(llm, **outcomes):
    """Replace the network call: each model name raises its exception or answers with its name."""
    asked = []

    async def generate_content_stream(model, contents, config):
        asked.append(model)
        outcome = outcomes.get(model.replace("-", "_"))
        if outcome:
            raise outcome

        async def chunks():
            content = SimpleNamespace(parts=[types.Part(text=model)])
            yield SimpleNamespace(usage_metadata=None, candidates=[SimpleNamespace(content=content)])

        return chunks()

    stream = SimpleNamespace(generate_content_stream=generate_content_stream)
    llm.client = SimpleNamespace(aio=SimpleNamespace(models=stream))
    return asked


async def reply(llm):
    return [e async for e in llm.stream("system", [llm.user("hi")], []) if not isinstance(e, ModelTurn)]


@pytest.fixture
def pauses(monkeypatch):
    waited = []

    async def sleep(seconds):
        waited.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    return waited


@pytest.mark.parametrize("problem", [busy(429), busy(503), busy(500), httpx.ReadTimeout("slow")])
async def test_a_busy_model_is_skipped_at_once(pauses, problem):
    llm = GeminiLLM("key", "model-a, model-b")
    asked = scripted(llm, model_a=problem)
    assert await reply(llm) == ["model-b"]
    assert asked == ["model-a", "model-b"] and pauses == []


async def test_a_bad_request_is_not_retried(pauses):
    llm = GeminiLLM("key", "model-a,model-b")
    asked = scripted(llm, model_a=busy(400))
    with pytest.raises(errors.APIError):
        await reply(llm)
    assert asked == ["model-a"]


async def test_it_waits_only_when_every_model_is_busy(pauses):
    llm = GeminiLLM("key", "model-a,model-b", retries=2)
    asked = scripted(llm, model_a=busy(), model_b=busy(429))
    with pytest.raises(errors.APIError):
        await reply(llm)
    assert asked == ["model-a", "model-b"] * 3
    assert len(pauses) == 2 and max(pauses) <= 30
