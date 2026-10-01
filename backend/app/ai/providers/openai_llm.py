import json

import httpx

from app.ai.providers.base import Msg
from app.settings import Settings


class OpenAILLM:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _headers(self) -> dict[str, str]:
        if not self.settings.llm_api_key:
            raise RuntimeError("missing LLM_API_KEY")
        return {"Authorization": f"Bearer {self.settings.llm_api_key}"}

    def _url(self) -> str:
        base = self.settings.llm_base_url or "https://api.openai.com/v1"
        return f"{base.rstrip('/')}/chat/completions"

    def _payload(self, system: str, messages: list[Msg], max_tokens: int, json_schema: dict | None, stream: bool) -> dict:
        payload: dict = {
            "model": self.settings.llm_model,
            "messages": [{"role": "system", "content": system}, *messages],
            "max_tokens": max_tokens,
            "stream": stream,
        }
        if json_schema is not None:
            payload["response_format"] = {"type": "json_object"}
        return payload

    async def complete(self, system: str, messages: list[Msg], *, json_schema: dict | None = None, max_tokens: int = 1000) -> str:
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_s) as client:
            response = await client.post(
                self._url(),
                headers=self._headers(),
                json=self._payload(system, messages, max_tokens, json_schema, False),
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]

    async def stream(self, system: str, messages: list[Msg], max_tokens: int = 1000):
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_s) as client:
            async with client.stream(
                "POST",
                self._url(),
                headers=self._headers(),
                json=self._payload(system, messages, max_tokens, None, True),
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line.removeprefix("data: ").strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    delta = chunk["choices"][0].get("delta", {}).get("content")
                    if delta:
                        yield delta
