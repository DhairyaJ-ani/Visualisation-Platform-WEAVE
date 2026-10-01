from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class StoredChunk:
    id: str
    workspace_id: str
    node_id: str
    chunk_idx: int
    url: str
    title: str
    text: str
    hash: str
    kind: str = "page"
    embedding: list[float] = field(default_factory=list)
    note_id: str = ""
    score: float = 0.0


class VectorStore(Protocol):
    async def upsert(self, chunks: list[StoredChunk]) -> None: ...

    async def query(
        self,
        vec: list[float],
        workspace_id: str,
        k: int,
        node_ids: list[str] | None = None,
    ) -> list[StoredChunk]: ...

    async def delete_by_node(self, node_id: str, kind: str | None = None) -> None: ...

    async def delete_by_note(self, note_id: str) -> None: ...

    async def get_node_vectors(self, workspace_id: str) -> dict[str, list[float]]: ...

    async def list_chunks(self, workspace_id: str, node_ids: list[str]) -> list[StoredChunk]: ...

    async def ping(self) -> bool: ...
