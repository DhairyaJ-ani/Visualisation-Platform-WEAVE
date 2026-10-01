from app.ai.ingest.pipeline import index_page
from app.ai.providers.registry import get_vector_store
from app import hooks as events

_registered = False


async def _delete_node(node_id: str) -> None:
    await get_vector_store().delete_by_node(node_id)


async def _updated(node_id: str) -> None:
    await index_page(node_id)


def register_hooks() -> None:
    global _registered
    if _registered:
        return
    events.on_node_deleted(_delete_node)
    events.on_node_updated(_updated)
    _registered = True


def reset_registration() -> None:
    global _registered
    _registered = False
