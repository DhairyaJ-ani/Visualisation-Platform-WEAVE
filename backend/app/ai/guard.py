import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Callable

from pydantic import BaseModel, ValidationError

from app.ai.errors import AIUnavailable
from app.ai.providers.base import Msg
from app.settings import get_settings

log = logging.getLogger(__name__)


def extract_json(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()
    start_obj = cleaned.find("{")
    start_arr = cleaned.find("[")
    starts = [index for index in (start_obj, start_arr) if index >= 0]
    if not starts:
        return cleaned
    start = min(starts)
    return cleaned[start:]


async def call_with_resilience(factory: Callable[[], object], *, timeout: float | None = None, retries: int = 2):
    settings = get_settings()
    limit = settings.llm_timeout_s if timeout is None else timeout
    delay = settings.ai_retry_base_s
    for attempt in range(retries + 1):
        try:
            return await asyncio.wait_for(factory(), timeout=limit)
        except Exception as exc:
            log.warning("[AI] call_with_resilience attempt %d failed: %s", attempt, exc)
            if attempt >= retries:
                raise AIUnavailable() from None
            await asyncio.sleep(delay)
            delay *= 2
    raise AIUnavailable()


async def complete_json(llm, system: str, messages: list[Msg], model: type[BaseModel]) -> BaseModel:
    schema = model.model_json_schema()

    async def once(prompt: list[Msg]):
        return await llm.complete(system, prompt, json_schema=schema, max_tokens=1200)

    raw = await call_with_resilience(lambda: once(messages))
    try:
        return model.model_validate(json.loads(extract_json(str(raw))))
    except (ValidationError, json.JSONDecodeError, TypeError) as exc:
        retry = [
            *messages,
            {"role": "user", "content": f"Validation error: {exc}. Return only valid JSON matching the schema."},
        ]
        raw_retry = await call_with_resilience(lambda: once(retry))
        try:
            return model.model_validate(json.loads(extract_json(str(raw_retry))))
        except (ValidationError, json.JSONDecodeError, TypeError):
            raise AIUnavailable() from None


async def stream_with_resilience(llm, system: str, messages: list[Msg], max_tokens: int = 1000) -> AsyncIterator[str]:
    settings = get_settings()
    delay = settings.ai_retry_base_s
    for attempt in range(3):
        try:
            agen = llm.stream(system, messages, max_tokens=max_tokens)
            iterator = agen.__aiter__()
            first = await asyncio.wait_for(iterator.__anext__(), timeout=settings.llm_timeout_s)
        except StopAsyncIteration:
            return
        except Exception as exc:
            log.warning("[AI] stream_with_resilience attempt %d failed: %s", attempt, exc)
            if attempt >= 2:
                raise AIUnavailable() from None
            await asyncio.sleep(delay)
            delay *= 2
            continue
        yield first
        try:
            async for chunk in iterator:
                yield chunk
        except Exception:
            raise AIUnavailable() from None
        return
