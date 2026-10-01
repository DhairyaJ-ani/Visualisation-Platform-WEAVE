from app.ai.providers.registry import get_embedding_client, get_vector_store
from app.ai.store.vector_store import StoredChunk


async def retrieve(
    workspace_id: str,
    question: str,
    *,
    k: int = 12,
    node_ids: list[str] | None = None,
) -> list[StoredChunk]:
    vector = (await get_embedding_client().embed([question]))[0]
    return await get_vector_store().query(vector, workspace_id, k, node_ids)
