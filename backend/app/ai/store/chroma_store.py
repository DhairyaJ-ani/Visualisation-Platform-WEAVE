from pathlib import Path

import numpy as np

from app.ai.store.vector_store import StoredChunk


class ChromaVectorStore:
    def __init__(self, path: str) -> None:
        import chromadb

        Path(path).mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=path)
        self.collection = self.client.get_or_create_collection(name="chunks", metadata={"hnsw:space": "cosine"})

    async def ping(self) -> bool:
        self.collection.count()
        return True

    async def upsert(self, chunks: list[StoredChunk]) -> None:
        if not chunks:
            return
        self.collection.upsert(
            ids=[chunk.id for chunk in chunks],
            embeddings=[chunk.embedding for chunk in chunks],
            documents=[chunk.text for chunk in chunks],
            metadatas=[_meta(chunk) for chunk in chunks],
        )

    async def query(self, vec: list[float], workspace_id: str, k: int, node_ids: list[str] | None = None) -> list[StoredChunk]:
        where: dict = {"workspace_id": workspace_id}
        if node_ids is not None:
            if not node_ids:
                return []
            where = {"$and": [{"workspace_id": workspace_id}, {"node_id": {"$in": list(node_ids)}}]}
        result = self.collection.query(query_embeddings=[vec], n_results=max(k, 1), where=where)
        return _rows(result, limit=k)

    async def delete_by_node(self, node_id: str, kind: str | None = None) -> None:
        where: dict = {"node_id": node_id}
        if kind is not None:
            where = {"$and": [{"node_id": node_id}, {"kind": kind}]}
        self.collection.delete(where=where)

    async def delete_by_note(self, note_id: str) -> None:
        self.collection.delete(where={"note_id": note_id})

    async def get_node_vectors(self, workspace_id: str) -> dict[str, list[float]]:
        result = self.collection.get(where={"workspace_id": workspace_id}, include=["embeddings", "metadatas"])
        grouped: dict[str, list[list[float]]] = {}
        embeddings = result.get("embeddings") or []
        metadatas = result.get("metadatas") or []
        for embedding, meta in zip(embeddings, metadatas):
            if not meta or meta.get("kind") != "page":
                continue
            grouped.setdefault(meta["node_id"], []).append(list(embedding))
        vectors: dict[str, list[float]] = {}
        for node_id, rows in grouped.items():
            mean = np.mean(np.asarray(rows, dtype=float), axis=0)
            norm = np.linalg.norm(mean)
            if norm > 0:
                mean = mean / norm
            vectors[node_id] = mean.tolist()
        return vectors

    async def list_chunks(self, workspace_id: str, node_ids: list[str]) -> list[StoredChunk]:
        if not node_ids:
            return []
        result = self.collection.get(
            where={"$and": [{"workspace_id": workspace_id}, {"node_id": {"$in": list(node_ids)}}]},
            include=["embeddings", "documents", "metadatas"],
        )
        return _from_get(result)


def _meta(chunk: StoredChunk) -> dict:
    return {
        "workspace_id": chunk.workspace_id,
        "node_id": chunk.node_id,
        "chunk_idx": chunk.chunk_idx,
        "url": chunk.url or "",
        "title": chunk.title or "",
        "hash": chunk.hash,
        "kind": chunk.kind,
        "note_id": chunk.note_id or "",
    }


def _chunk(meta: dict, text: str, embedding, score: float, chunk_id: str) -> StoredChunk:
    return StoredChunk(
        id=chunk_id,
        workspace_id=meta.get("workspace_id", ""),
        node_id=meta.get("node_id", ""),
        chunk_idx=int(meta.get("chunk_idx", 0)),
        url=meta.get("url", ""),
        title=meta.get("title", ""),
        text=text,
        hash=meta.get("hash", ""),
        kind=meta.get("kind", "page"),
        embedding=list(embedding) if embedding is not None else [],
        note_id=meta.get("note_id", ""),
        score=score,
    )


def _rows(result: dict, limit: int) -> list[StoredChunk]:
    ids = (result.get("ids") or [[]])[0]
    docs = (result.get("documents") or [[]])[0]
    metas = (result.get("metadatas") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]
    rows = []
    for chunk_id, doc, meta, distance in zip(ids, docs, metas, distances):
        score = 1.0 - float(distance) if distance is not None else 0.0
        rows.append(_chunk(meta or {}, doc or "", None, score, chunk_id))
    return rows[:limit]


def _from_get(result: dict) -> list[StoredChunk]:
    ids = result.get("ids") or []
    docs = result.get("documents") or []
    metas = result.get("metadatas") or []
    embeddings = result.get("embeddings") or []
    rows = [
        _chunk(meta or {}, doc or "", embedding, 0.0, chunk_id)
        for chunk_id, doc, meta, embedding in zip(ids, docs, metas, embeddings)
    ]
    rows.sort(key=lambda chunk: (chunk.node_id, chunk.chunk_idx))
    return rows
