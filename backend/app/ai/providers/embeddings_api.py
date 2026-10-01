import httpx

from app.settings import Settings


class OpenAIEmbeddingClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        key = self.settings.embed_api_key or self.settings.llm_api_key
        if not key:
            raise RuntimeError("missing embedding API key")
        base = self.settings.llm_base_url or "https://api.openai.com/v1"
        async with httpx.AsyncClient(timeout=self.settings.embed_timeout_s) as client:
            response = await client.post(
                f"{base.rstrip('/')}/embeddings",
                headers={"Authorization": f"Bearer {key}"},
                json={"model": self.settings.embed_model, "input": texts},
            )
            response.raise_for_status()
            data = response.json()["data"]
            data.sort(key=lambda row: row["index"])
            return [row["embedding"] for row in data]
