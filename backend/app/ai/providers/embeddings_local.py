import hashlib
import re

import numpy as np


class HashEmbeddingClient:
    """Offline bag-of-words projection. Deterministic, not a semantic model."""

    dim = 64

    def __init__(self) -> None:
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [_hash_embed(text, self.dim) for text in texts]


def _hash_embed(text: str, dim: int) -> list[float]:
    vector = np.zeros(dim, dtype=float)
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        digest = hashlib.sha256(token.encode()).digest()
        index = int.from_bytes(digest[:2], "little") % dim
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vector[index] += sign
    norm = np.linalg.norm(vector)
    if norm > 0:
        vector /= norm
    return vector.tolist()


class LocalModelEmbeddingClient:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        vectors = self.model.encode(texts, normalize_embeddings=True)
        return [row.tolist() for row in vectors]
