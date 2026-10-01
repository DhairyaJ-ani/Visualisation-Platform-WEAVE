import hashlib
import re

import numpy as np


_STOP = frozenset(
    "the and for with that this from have are was were will your you not but can all any has had its they their about into than then there which "
    "what when where how why who also more most some such only other over very just like been being would could should these those them our out use used using "
    "let lets before after each both many much make makes made via per".split()
)


def _stem(token: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: -len(suffix)]
    return token


class HashEmbeddingClient:
    """Offline lexical embedding: stop-words removed, light stemming, hashed term counts.

    Deterministic and good enough to rank pages that share vocabulary, but it is not a semantic
    model. Set EMBED_PROVIDER=openai or local for real semantic similarity.
    """

    dim = 512
    lexical = True

    def __init__(self) -> None:
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [_hash_embed(text, self.dim) for text in texts]


def _hash_embed(text: str, dim: int) -> list[float]:
    vector = np.zeros(dim, dtype=float)
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        if token in _STOP or len(token) < 3:
            continue
        digest = hashlib.sha256(_stem(token).encode()).digest()
        vector[int.from_bytes(digest[:4], "little") % dim] += 1.0
    vector = np.sqrt(vector)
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
