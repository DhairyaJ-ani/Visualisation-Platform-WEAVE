import json

import httpx

from app.ai.providers.base import Msg
from app.settings import Settings


class OllamaLLM:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _url(self) -> str:
        base = self.settings.llm_base_url or "http://127.0.0.1:11434"
        return f"{base.rstrip('/')}/api/chat"

    def _body(self, system: str, messages: list[Msg], stream: bool) -> dict:
        return {
            "model": self.settings.llm_model,
            "messages": [{"role": "system", "content": system}, *messages],
            "stream": stream,
        }

    async def complete(self, system: str, messages: list[Msg], *, json_schema: dict | None = None, max_tokens: int = 1000) -> str:
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_s) as client:
            response = await client.post(self._url(), json=self._body(system, messages, False))
            response.raise_for_status()
            return response.json()["message"]["content"]

    async def stream(self, system: str, messages: list[Msg], max_tokens: int = 1000):
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_s) as client:
            async with client.stream("POST", self._url(), json=self._body(system, messages, True)) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    payload = json.loads(line)
                    chunk = payload.get("message", {}).get("content")
                    if chunk:
                        yield chunk
