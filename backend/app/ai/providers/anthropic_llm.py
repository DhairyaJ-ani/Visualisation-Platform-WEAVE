import httpx

from app.ai.providers.base import Msg
from app.settings import Settings


class AnthropicLLM:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _headers(self) -> dict[str, str]:
        if not self.settings.llm_api_key:
            raise RuntimeError("missing LLM_API_KEY")
        return {
            "x-api-key": self.settings.llm_api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

    def _body(self, system: str, messages: list[Msg], max_tokens: int, stream: bool) -> dict:
        return {
            "model": self.settings.llm_model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": messages,
            "stream": stream,
        }

    async def complete(self, system: str, messages: list[Msg], *, json_schema: dict | None = None, max_tokens: int = 1000) -> str:
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_s) as client:
            response = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers=self._headers(),
                json=self._body(system, messages, max_tokens, False),
            )
            response.raise_for_status()
            blocks = response.json().get("content", [])
            return "".join(block.get("text", "") for block in blocks if block.get("type") == "text")

    async def stream(self, system: str, messages: list[Msg], max_tokens: int = 1000):
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_s) as client:
            async with client.stream(
                "POST",
                "https://api.anthropic.com/v1/messages",
                headers=self._headers(),
                json=self._body(system, messages, max_tokens, True),
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    import json

                    payload = json.loads(line.removeprefix("data: "))
                    if payload.get("type") == "content_block_delta":
                        text = payload.get("delta", {}).get("text")
                        if text:
                            yield text
