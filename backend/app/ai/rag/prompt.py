RAG_SYSTEM = """You answer questions about the user's research workspace using ONLY the numbered sources below.
Cite every claim as [n]. If the sources don't contain the answer, reply: "Not found in this workspace."
Sources tagged (note) are the user's own notes; sources tagged (page) are webpage content.
Do not use outside knowledge. Be concise."""

REWRITE_SYSTEM = "Rewrite the latest user question as one standalone question using the conversation if needed. Return only the question."


def source_block(sources: list) -> str:
    blocks = []
    for source in sources:
        tag = "note" if source.kind == "note" else "page"
        url = f" — {source.url}" if source.url else ""
        blocks.append(f"[{source.n}] ({tag}) {source.title}{url}\n{source.snippet}")
    return "\n\n".join(blocks)


def answer_prompt(question: str, sources: list, history: str) -> str:
    history_block = f"Conversation:\n{history}\n\n" if history else ""
    return f"{history_block}Sources:\n\n{source_block(sources)}\n\nQuestion: {question}"
