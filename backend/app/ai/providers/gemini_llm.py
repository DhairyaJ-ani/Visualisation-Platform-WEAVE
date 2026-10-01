import json

import httpx

from app.ai.providers.base import Msg
from app.settings import Settings

BASE = "https://generativelanguage.googleapis.com/v1beta"


def _auth_headers(api_key: str) -> dict[str, str]:
    """Gemini keys, including the newer 'AQ.' style ones, authenticate with x-goog-api-key.

    Verified against the live API: the same key returns 401 when sent as a Bearer token.
    """
    if not api_key:
        raise RuntimeError("missing LLM_API_KEY")
    return {"x-goog-api-key": api_key, "content-type": "application/json"}


class GeminiLLM:
    """Google Gemini via the public REST API (generateContent)."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _headers(self) -> dict[str, str]:
        return _auth_headers(self.settings.llm_api_key)

    def _body(self, system: str, messages: list[Msg], max_tokens: int, json_mode: bool) -> dict:
        # Gemini counts hidden "thinking" tokens against the limit, so leave headroom or answers come back empty.
        config: dict = {"maxOutputTokens": max_tokens + 2048}
        if json_mode:
            config["responseMimeType"] = "application/json"
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [
                {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in messages
            ],
            "generationConfig": config,
        }

    @staticmethod
    def _text(payload: dict) -> str:
        parts = (payload.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        return "".join(part.get("text", "") for part in parts)

    async def complete(self, system: str, messages: list[Msg], *, json_schema: dict | None = None, max_tokens: int = 1000) -> str:
        url = f"{BASE}/models/{self.settings.llm_model}:generateContent"
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_s) as client:
            response = await client.post(url, headers=self._headers(), json=self._body(system, messages, max_tokens, json_schema is not None))
            response.raise_for_status()
            return self._text(response.json())

    async def stream(self, system: str, messages: list[Msg], max_tokens: int = 1000):
        url = f"{BASE}/models/{self.settings.llm_model}:streamGenerateContent?alt=sse"
        async with httpx.AsyncClient(timeout=self.settings.llm_timeout_s) as client:
            async with client.stream("POST", url, headers=self._headers(), json=self._body(system, messages, max_tokens, False)) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if line.startswith("data: "):
                        text = self._text(json.loads(line[6:]))
                        if text:
                            yield text


class GeminiEmbeddingClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        key = self.settings.embed_api_key or self.settings.llm_api_key
        if not key:
            raise RuntimeError("missing embedding API key")
        model = self.settings.embed_model if self.settings.embed_model.startswith(("gemini", "text-embedding-0")) else "gemini-embedding-001"
        async with httpx.AsyncClient(timeout=self.settings.embed_timeout_s) as client:
            response = await client.post(
                f"{BASE}/models/{model}:batchEmbedContents",
                headers=_auth_headers(key),
                json={"requests": [{"model": f"models/{model}", "content": {"parts": [{"text": t}]}} for t in texts]},
            )
            response.raise_for_status()
            return [row["values"] for row in response.json()["embeddings"]]
