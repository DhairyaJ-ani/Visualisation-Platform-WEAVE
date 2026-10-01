import numpy as np

from app.ai.store.vector_store import StoredChunk


def cosine(left: list[float], right: list[float]) -> float:
    a = np.asarray(left, dtype=float)
    b = np.asarray(right, dtype=float)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(a @ b / denom)


class MemoryVectorStore:
    def __init__(self) -> None:
        self.chunks: dict[str, StoredChunk] = {}

    async def ping(self) -> bool:
        return True

    async def upsert(self, chunks: list[StoredChunk]) -> None:
        for chunk in chunks:
            self.chunks[chunk.id] = chunk

    async def query(
        self,
        vec: list[float],
        workspace_id: str,
        k: int,
        node_ids: list[str] | None = None,
    ) -> list[StoredChunk]:
        allowed = set(node_ids) if node_ids is not None else None
        scored: list[StoredChunk] = []
        for chunk in self.chunks.values():
            if chunk.workspace_id != workspace_id:
                continue
            if allowed is not None and chunk.node_id not in allowed:
                continue
            if not chunk.embedding:
                continue
            scored.append(
                StoredChunk(
                    id=chunk.id,
                    workspace_id=chunk.workspace_id,
                    node_id=chunk.node_id,
                    chunk_idx=chunk.chunk_idx,
                    url=chunk.url,
                    title=chunk.title,
                    text=chunk.text,
                    hash=chunk.hash,
                    kind=chunk.kind,
                    embedding=chunk.embedding,
                    note_id=chunk.note_id,
                    score=cosine(vec, chunk.embedding),
                )
            )
        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:k]

    async def delete_by_node(self, node_id: str, kind: str | None = None) -> None:
        self.chunks = {
            key: chunk
            for key, chunk in self.chunks.items()
            if chunk.node_id != node_id or (kind is not None and chunk.kind != kind)
        }

    async def delete_by_note(self, note_id: str) -> None:
        self.chunks = {key: chunk for key, chunk in self.chunks.items() if chunk.note_id != note_id}

    async def get_node_vectors(self, workspace_id: str) -> dict[str, list[float]]:
        grouped: dict[str, list[list[float]]] = {}
        for chunk in self.chunks.values():
            if chunk.workspace_id != workspace_id or chunk.kind != "page" or not chunk.embedding:
                continue
            grouped.setdefault(chunk.node_id, []).append(chunk.embedding)
        vectors: dict[str, list[float]] = {}
        for node_id, rows in grouped.items():
            mean = np.mean(np.asarray(rows, dtype=float), axis=0)
            norm = np.linalg.norm(mean)
            if norm > 0:
                mean = mean / norm
            vectors[node_id] = mean.tolist()
        return vectors

    async def list_chunks(self, workspace_id: str, node_ids: list[str]) -> list[StoredChunk]:
        allowed = set(node_ids)
        rows = [
            chunk
            for chunk in self.chunks.values()
            if chunk.workspace_id == workspace_id and chunk.node_id in allowed
        ]
        rows.sort(key=lambda chunk: (chunk.node_id, chunk.chunk_idx))
        return rows
