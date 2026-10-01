# Weave

A browser extension and visual research workspace. Open tabs become nodes on a map you can arrange, connect, group, annotate, search and export. The map is stored locally in SQLite and **does not depend on an AI service**. An optional agentic AI layer sits on top of the graph and only ever *suggests* changes.

```
Browser tabs → Extension (collect, choose workspace) → Backend (dedupe by URL, store)
             → Workspace graph (web app)  ←→  AI agents (suggest, answer, summarise)
```

## Run it

Three things run: the backend, the web app, and the extension (loaded into Chrome).

### Backend (port 8000)

```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
cd backend && .venv/bin/python -m uvicorn app.main:app --port 8000
```

(Windows: `backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000`.)

### Web app (port 3000)

```bash
cd web && npm install && npm run dev
```

If `npm install` fails with `UNABLE_TO_VERIFY_LEAF_SIGNATURE`, run it with `NODE_OPTIONS=--use-system-ca`.
The site proxies `/api` to `http://127.0.0.1:8000` (override with `API_ORIGIN`).

### Browser extension

```bash
cd extension && npm install && npm run build
```

In Chrome open `chrome://extensions`, enable **Developer mode**, **Load unpacked**, choose `extension/dist`.

## Using the extension

Open the popup on any page:

| Control | What it does |
| --- | --- |
| **Active workspace** | Every page you add goes to this workspace (and only this one). `＋` creates a new one. |
| **View graph** | Opens `/w/<workspace id>` in the web app for the selected workspace. |
| **Add current tab** | Saves the active tab. Text you highlighted on the page is saved as a quote; the optional note goes on the node. |
| **Open tabs list** | Every http(s) tab in every window. Tabs that are probably not research (video, social, mail, search results) start unchecked; pages already in the workspace show "saved". |
| **Add selected / Add all relevant** | Saves the checked tabs / all tabs that look like research. |
| **Pause tracking** | Stops all automatic collection (right-click menu and "collect as I browse"). Manual adds from the popup keep working. The ON/OFF badge on the toolbar icon shows the state. |
| **Save readable page text** | Captures the page heading, meta description and main text so search, RAG and AI can use them. Needs a one-time browser permission to read pages; if you decline, only titles and links are saved. |
| **Collect pages as I browse** | Off by default. When on (and tracking is on) pages you visit are added automatically. |

Collected per page: title, URL, domain, favicon, tab id, timestamp, workspace/session, and (with permission) heading, description, main text, selected text. **Never collected:** passwords, form field values, cookies, tokens, or any page that contains a password field (treated as a login page, so no text is taken).

Adding a URL that is already in the workspace **updates** that node (title, favicon, text, selected quote) instead of creating a duplicate. URL identity ignores `www.`, the scheme, a trailing slash and `#fragment`. Your own title, notes, tags, group and position are never overwritten. You can still duplicate a node deliberately with **Duplicate** in the graph.

Limits: Chrome does not let extensions read `chrome://` pages, the Web Store or the built-in PDF viewer, so those save title and URL only.

## The workspace

Pan, zoom, drag, connect (drag between handles), relationship types and labels, groups with resize, notes, tags, categories, **graph / list / grid** views, focused group view, search over titles, URLs, domains, notes, tags, groups, AI topics **and captured page text**, JSON / Markdown export, JSON import, session activity feed. The UI is a single light theme defined in `web/app/globals.css` (CSS variables) and mapped to Tailwind tokens in `web/tailwind.config.ts`.

## AI layer

All AI routes live under `/ai/*` and are optional (`AI_ENABLED=false` removes them). If the model is unreachable the API answers `503` with *"AI service unavailable. Your research workspace is still fully available."* and nothing else is affected.

### Configure the model

Copy `.env.example` to `backend/.env`, then set a key:

```bash
LLM_API_KEY=sk-ant-...        # Anthropic (default model claude-sonnet-5-5)
# or LLM_API_KEY=sk-...       # OpenAI (default gpt-4o-mini)
# or LLM_PROVIDER=ollama      # local Ollama
EMBED_PROVIDER=openai         # optional: semantic embeddings (needs EMBED_API_KEY or LLM_API_KEY)
```

With no key the **offline model** is used: page analysis, keywords, relationship reasons, notes and reports are computed from your pages with plain heuristics, and answers quote the best-matching passages of your own sources. It never invents content, but it is not an LLM; the assistant panel says so.

### Agents (`backend/app/ai/agents`)

* **Research Orchestrator** (`orchestrator.py`) reads the request, picks agents (an LLM plan when a hosted model is configured; deterministic rules otherwise or if planning fails), runs them in order against the workspace tools, and returns one structured result with the plan, per-step status, tool trace and anything it created. A failing agent does not discard the others.
* **Page Understanding** (`page_understanding.py`) returns JSON `{main_topic, keywords, page_type, summary, concepts, entities}` per page, cached by content hash and stored on the node.
* **Graph Organization** (`graph_organization.py`) finds related pages, topics, clusters and relationship types. **Everything it makes is a suggestion** (`origin=ai`, `status=suggested`), shown dashed on the canvas, and does nothing until the user presses Accept. User connections always win; AI never edits or removes them.
* **Research Assistant** (`research_assistant.py`) answers from RAG chunks plus one structured "card" per page (topic, keywords, tags, your notes, group, connections), with numbered citations that focus the node.
* **Report** (`report_agent.py`) writes Research Objective, Executive Summary, Major Topics, Key Findings, Source Relationships, Research Insights, Open Questions, Conclusion and References.

Tools (`tools.py`, callable by agents and visible in each response's trace): `get_workspace_info`, `get_nodes`, `get_edges`, `get_groups`, `get_notes`, `search_research`, `get_page_content`, `analyze_page`, `suggest_relationship`, `suggest_cluster`, `create_group` (suggested), `organize_graph`, `create_note`, `generate_notes`, `generate_report`. `GET /ai/agents` lists agents and tools.

### RAG

Captured text → cleaning → chunking (`ingest/`) → embeddings (`providers/`) → vector store (`store/`, in-memory by default, Chroma optional) → top-k retrieval scoped to the workspace → expansion along your connections → numbered sources → LLM. Pages are indexed in the background when added and lazily before any agent run, so a backend restart (which empties the in-memory store) costs nothing. Per-workspace privacy: `PATCH /ai/workspaces/{id}/privacy` can exclude a workspace or block domains from AI.

### AI in the UI

Toolbar **Assistant** opens a panel with *Assistant* (chat with sources and the agents used), *Suggestions* (Accept / Reject / Accept all), *Insights* (clusters, hubs and isolated pages computed from your graph, plus clearly-labelled unverified AI suggestions), and *Report* (generate, copy, download). The selected node has **Summarize / Find related / Generate note**; groups, multi-selections and the workspace can also generate notes. Generated notes are editable drafts and only join your notes when you press **Save to my notes**.

## Relevance, linking and grouping

New pages are scored against a **workspace topic profile** (workspace name, description, notes, and the titles/keywords/text of the other pages, central pages weighted higher) using TF-IDF over title + description + captured text, after removing stop-words and platform boilerplate ("watch", "subscribe", "added", site names). A page that shares too little with the topic is marked **Possibly off-topic**: it is not linked or grouped, and its Details panel offers **Keep anyway**, **Move to another workspace** or **Remove**. Links need a minimum similarity *and* shared meaningful terms or named entities, are labelled by the shared topic ("Both about Hsin"), and carry their similarity score and reason in the edge details. Groups are formed by topic only; content type or domain alone never groups pages. With a hosted LLM configured, borderline pages get a one-sentence relevance check. All thresholds and word lists are in `backend/app/ai/organize/config.py`; the scorer is `relevance.py`.

## Themed group backdrop

Select a group, turn on **Themed background**, type a subject and press Find. The backend searches Openverse and Wikimedia Commons for a wide, large, openly licensed image (the subject is also resolved through Wikipedia search and the group's page titles), downloads it once into `backend/data/wallpapers/`, and shows it behind that group only, under frosted-glass layers, with attribution. Nothing is bundled. Limit: openly licensed sources may have little art for a given game or franchise, so results can be loosely related photos.

## Sources, quotes, exports and reports

* **Smart nodes:** YouTube (channel, thumbnail, timestamped transcript when captions exist, "Transcript not available" otherwise), PDF (page count, title/author, per-page text, "No extractable text" for scans; page links open `#page=N`), GitHub (stars, language, license, topics, README), arXiv (authors, abstract, categories). Fetched from public sources only.
* **Source signals (heuristics):** domain type, publish date (from page metadata), and whether the page seems to cite sources. Shown as guesses, never as a verdict.
* **Anchored highlights:** "Save selection as quote" in the extension stores the passage with a text-fragment link (`#:~:text=`) that reopens the page at that passage (Chrome, Edge, Safari, recent Firefox). "Save this moment" on YouTube stores the playback time as a link.
* **Research health:** sources, isolated, unanswered questions and coverage, computed from the graph.
* **Export:** toolbar *Export* gives an Obsidian vault (.zip with `[[links]]`, highlights and a BibTeX file), BibTeX and APA. JSON import keeps types, metadata and quotes.
* **Reports:** footnotes link to the source node in the graph; download as .md, .html or PDF. Ask the report to compare things ("compare WinRAR and OpenAI by profit"): figures are pulled from your sources first, then Wikipedia, and drawn as a bar chart with the quoted sentence and source for every bar.

## API additions

`POST /workspaces/{id}/nodes` and `/nodes/bulk` now accept `description`, `heading`, `content_text`, `selected_text`, `tab_id`, `captured_at`, `source`, merge by URL and return `existing: true|false` per page. New AI routes: `POST /ai/workspaces/{id}/agent`, `GET /ai/agents`, `POST /ai/nodes/{id}/analyze`, `POST /ai/nodes/{id}/related`, `POST /ai/workspaces/{id}/notes/generate`, `GET /ai/workspaces/{id}/notes`, `PATCH|DELETE /ai/notes/{id}`, `POST /ai/notes/{id}/accept`, `POST /ai/workspaces/{id}/suggestions/accept-all|dismiss-all`. Existing: chat (SSE), suggestions, insights, report, reindex, privacy.

Data model: `nodes.analysis` (JSON page analysis) was added (existing databases are migrated automatically); session events now record `tab_id`, `captured_at` and `source`, and a `page_updated` event for merges.

## Tests

```bash
cd backend && .venv/bin/python -m pytest tests
cd web && npx tsc --noEmit && node --experimental-strip-types --test lib/labels.test.ts
cd extension && npx tsc --noEmit && npm run build
```

## Known limitations

* The offline model is heuristic. For real summaries and comparisons configure an LLM key.
* Hash embeddings match shared vocabulary, not meaning; use `EMBED_PROVIDER=openai` or `local` for semantic links.
* Page text is read from the rendered DOM at the moment you add the tab. Pages that load content later, or sit behind a login form, may give little or no text.
* The extension needs Chrome (Manifest V3). It has been type-checked and built, and its capture code was run against real pages, but loading it into Chrome is a manual step.
