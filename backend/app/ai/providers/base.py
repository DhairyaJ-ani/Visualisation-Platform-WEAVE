from collections.abc import AsyncIterator
from typing import Protocol, TypedDict


class Msg(TypedDict):
    role: str
    content: str


class LLMClient(Protocol):
    async def complete(
        self,
        system: str,
        messages: list[Msg],
        *,
        json_schema: dict | None = None,
        max_tokens: int = 1000,
    ) -> str: ...

    async def stream(
        self,
        system: str,
        messages: list[Msg],
        max_tokens: int = 1000,
    ) -> AsyncIterator[str]: ...


class EmbeddingClient(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
