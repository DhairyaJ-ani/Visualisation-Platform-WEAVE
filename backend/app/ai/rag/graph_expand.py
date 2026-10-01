from sqlalchemy.orm import Session

from app.ai.providers.registry import get_vector_store
from app.ai.store.vector_store import StoredChunk
from app.models import Edge


async def expand(db: Session, workspace_id: str, hits: list[StoredChunk], cap: int = 4) -> list[StoredChunk]:
    top_nodes: list[str] = []
    for hit in hits:
        if hit.node_id not in top_nodes:
            top_nodes.append(hit.node_id)
        if len(top_nodes) == 3:
            break
    if not top_nodes:
        return hits
    edges = [
        edge
        for edge in db.query(Edge).filter(Edge.workspace_id == workspace_id).all()
        if (edge.status or "active") == "active"
    ]
    neighbors: list[str] = []
    for edge in edges:
        if edge.source_id in top_nodes and edge.target_id not in top_nodes:
            neighbors.append(edge.target_id)
        elif edge.target_id in top_nodes and edge.source_id not in top_nodes:
            neighbors.append(edge.source_id)
    ordered: list[str] = []
    for node_id in neighbors:
        if node_id not in ordered:
            ordered.append(node_id)
    extra: list[StoredChunk] = []
    if ordered:
        chunks = await get_vector_store().list_chunks(workspace_id, ordered)
        seen_nodes: set[str] = set()
        for chunk in chunks:
            if chunk.node_id in seen_nodes:
                continue
            extra.append(chunk)
            seen_nodes.add(chunk.node_id)
            if len(extra) >= cap:
                break
    merged: list[StoredChunk] = []
    seen_ids: set[str] = set()
    for chunk in [*hits, *extra]:
        if chunk.id in seen_ids:
            continue
        seen_ids.add(chunk.id)
        merged.append(chunk)
    return merged
