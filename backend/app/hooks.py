"""Core emits these. The AI layer registers handlers only when it is enabled."""

from collections.abc import Awaitable, Callable
from inspect import isawaitable

Handler = Callable[..., Awaitable[None] | None]

_node_deleted: list[Handler] = []
_node_updated: list[Handler] = []


def on_node_deleted(fn: Handler) -> None:
    if fn not in _node_deleted:
        _node_deleted.append(fn)


def on_node_updated(fn: Handler) -> None:
    if fn not in _node_updated:
        _node_updated.append(fn)


def reset_hooks() -> None:
    _node_deleted.clear()
    _node_updated.clear()


async def _run(handlers: list[Handler], *args: str) -> None:
    for fn in list(handlers):
        result = fn(*args)
        if isawaitable(result):
            await result


async def emit_node_deleted(node_id: str) -> None:
    await _run(_node_deleted, node_id)


async def emit_node_updated(node_id: str) -> None:
    await _run(_node_updated, node_id)
