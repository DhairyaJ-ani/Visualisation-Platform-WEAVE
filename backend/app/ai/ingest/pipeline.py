import hashlib
import json
from urllib.parse import urlparse

import httpx

from app.ai.ingest.chunker import chunk_text
from app.ai.ingest.extract import clean_text, html_to_text
from app.ai.providers.registry import get_embedding_client, get_vector_store
from app.ai.store.vector_store import StoredChunk
from app.models import AiNote, Group, Node, Workspace
from app.database import session


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _blocked(workspace: Workspace, url: str) -> str | None:
    if workspace.ai_excluded:
        return "excluded"
    try:
        domains = json.loads(workspace.ai_block_domains or "[]")
    except json.JSONDecodeError:
        domains = []
    host = (urlparse(url).hostname or "").lower()
    for domain in domains:
        domain = domain.lower().strip()
        if domain and (host == domain or host.endswith("." + domain)):
            return "blocked_domain"
    return None


async def index_page(node_id: str) -> None:
    db = session()
    try:
        node = db.get(Node, node_id)
        if node is None:
            return
        source = (node.content_text or "").strip()
        if not source:
            source = "\n".join(part for part in [node.title, node.preview, node.notes] if part and part.strip())
        if not source.strip():
            return
        workspace = db.get(Workspace, node.workspace_id)
        if workspace is None:
            return
        reason = _blocked(workspace, node.url or "")
        if reason:
            node.ai_status = "failed"
            node.ai_error = reason
            db.commit()
            return
        pieces = chunk_text(clean_text(source))
        records = await _embed_chunks(
            pieces,
            workspace_id=node.workspace_id,
            node_id=node.id,
            url=node.url or "",
            title=node.title,
            digest=content_hash(source),
            kind="page",
            note_id="",
        )
        store = get_vector_store()
        await store.delete_by_node(node.id, kind="page")
        if records:
            await store.upsert(records)
        node.ai_status = "indexed"
        node.ai_error = None
        db.commit()
    except Exception as exc:
        db.rollback()
        node = db.get(Node, node_id)
        if node is not None:
            node.ai_status = "failed"
            node.ai_error = str(exc)[:500]
            db.commit()
    finally:
        db.close()


async def index_note(note_id: str) -> None:
    db = session()
    try:
        note = db.get(AiNote, note_id)
        if note is None:
            return
        workspace = db.get(Workspace, note.workspace_id)
        if workspace is None or workspace.ai_excluded:
            return
        if note.node_id:
            node = db.get(Node, note.node_id)
            node_id = note.node_id
            title = node.title if node else "Note"
            url = node.url if node else ""
        else:
            group = db.get(Group, note.group_id) if note.group_id else None
            node_id = f"group:{note.group_id}"
            title = group.name if group else "Group note"
            url = ""
        pieces = chunk_text(clean_text(note.content)) or [note.content.strip()]
        records = await _embed_chunks(
            pieces,
            workspace_id=note.workspace_id,
            node_id=node_id,
            url=url,
            title=title,
            digest=content_hash(note.content),
            kind="note",
            note_id=note.id,
        )
        store = get_vector_store()
        await store.delete_by_note(note.id)
        if records:
            await store.upsert(records)
    finally:
        db.close()


async def delete_note_chunks(note_id: str) -> None:
    await get_vector_store().delete_by_note(note_id)


async def fetch_and_index(node_id: str) -> None:
    db = session()
    node = db.get(Node, node_id)
    if node is None:
        db.close()
        return
    url = node.url
    db.close()
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            text = html_to_text(response.text)[:50000]
        if not text.strip():
            raise RuntimeError("empty extract")
        db = session()
        node = db.get(Node, node_id)
        if node is None:
            db.close()
            return
        node.content_text = text
        node.content_hash = content_hash(text)
        node.ai_status = "pending"
        db.commit()
        db.close()
        await index_page(node_id)
    except Exception as exc:
        db = session()
        node = db.get(Node, node_id)
        if node is not None:
            node.ai_status = "failed"
            node.ai_error = str(exc)[:500]
            db.commit()
        db.close()


async def _embed_chunks(
    pieces: list[str],
    *,
    workspace_id: str,
    node_id: str,
    url: str,
    title: str,
    digest: str,
    kind: str,
    note_id: str,
) -> list[StoredChunk]:
    if not pieces:
        return []
    client = get_embedding_client()
    vectors: list[list[float]] = []
    for start in range(0, len(pieces), 32):
        vectors.extend(await client.embed(pieces[start : start + 32]))
    records: list[StoredChunk] = []
    for index, (piece, vector) in enumerate(zip(pieces, vectors)):
        chunk_id = f"{note_id or node_id}:{index}" if kind == "note" else f"{node_id}:{index}"
        if kind == "note":
            chunk_id = f"note:{note_id}:{index}"
        records.append(
            StoredChunk(
                id=chunk_id,
                workspace_id=workspace_id,
                node_id=node_id,
                chunk_idx=index,
                url=url,
                title=title,
                text=piece,
                hash=digest,
                kind=kind,
                embedding=vector,
                note_id=note_id,
            )
        )
    return records
