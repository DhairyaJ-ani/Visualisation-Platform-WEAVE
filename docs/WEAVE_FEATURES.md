# Weave — Feature Set and Architecture

Weave is a visual research workspace. A Chrome extension collects the pages you have open into a graph you can arrange, connect, group, annotate, search and export. An optional AI layer sits on top of the graph: it reads the collected text, suggests connections and groups, answers questions with citations and writes reports. **The core never depends on AI.** Every AI feature can fail and the graph, notes, search and export keep working.

This document describes what is actually implemented. Where something is a limitation, it says so.

---

## 1. System overview

```
 Chrome tabs
     │  (user clicks, right-clicks, or auto-add)
     ▼
 Extension (MV3)  ── popup UI + background service worker
     │  POST JSON  (title, url, favicon, text, quote, dates…)
     ▼
 Backend (FastAPI + SQLite)
     │  dedupe by canonical URL → store node → background tasks:
     │     enrich (arXiv / GitHub / YouTube / PDF)  →  auto-organize  →  backdrops
     ▼
 Web app (Next.js + React Flow)   ◄── GET /workspaces/{id}
     │
     └── AI panel ── POST /ai/workspaces/{id}/agent ──► Orchestrator ──► Agents ──► Tools ──► DB / vector store / LLM
```

There are three programs: the **backend** (port 8000), the **web app** (port 3000, proxies `/api/*` to the backend) and the **extension** (loaded unpacked in Chrome). They communicate only over HTTP/JSON.

---

## 2. Tech stack

| Layer | Technology | Why it is used |
| --- | --- | --- |
| Backend | Python 3.12, **FastAPI**, Pydantic v2, **SQLAlchemy 2** | Typed REST API, validation, ORM |
| Storage | **SQLite** (`backend/data/research.db`) | Local, zero setup. Columns are added automatically on startup (`_ensure_ai_columns`) so old databases upgrade in place |
| HTTP client | **httpx** (async) | LLM calls, public APIs, server-side page fetch |
| Numerics | NumPy, scikit-learn, NetworkX | Similarity maths, graph metrics (isolated pages, hubs, components) |
| Document parsing | **pypdf**, `youtube-transcript-api` | PDF text and page count; YouTube captions |
| LLM providers | Gemini, Anthropic, OpenAI, Ollama, or the built-in offline model | Pluggable via `LLM_PROVIDER` |
| Embeddings | `hash` (offline lexical), Gemini, OpenAI, or local sentence-transformers | Pluggable via `EMBED_PROVIDER` |
| Vector store | In-memory (default) or **Chroma** | Chunk retrieval |
| Web app | **Next.js 15**, React 19, TypeScript, **Tailwind 3** | UI shell and routing |
| Graph | **@xyflow/react** (React Flow 12) | 2D canvas: pan, zoom, drag, connect, group |
| 3D view | `react-force-graph-3d` + `three` + `three-spritetext` | Neuron-style 3D graph |
| State | **Zustand** (`store/workspace.ts`, `store/ai.ts`) | Client state |
| Charts / PDF | Plain SVG, `html2pdf.js` | Report charts, PDF download |
| Extension | **Manifest V3**, Vite, React 19, TypeScript | Popup + service worker |

Theme: a single light theme defined as CSS variables in `web/app/globals.css` and mapped to Tailwind tokens in `web/tailwind.config.ts`. Fonts: Fraunces (titles) and Outfit (interface).

---

## 3. The core workspace (works with no AI)

- **Multiple independent workspaces**, each with its own graph, notes and session.
- **Nodes**: title, URL, domain, favicon, preview, category, tags, notes, position, group.
- **Edges**: relationship type (related, reference, parent, child, supports, custom), optional label, direction.
- **Groups**: resizable frames; dragging a node into one assigns it. Removing a group keeps its pages.
- **Views**: 2D graph, **3D neurons** (click a neuron to see its data), **DNA sequence list** (animated double helix, one "sequence" per group), grid.
- **Layout**: Arrange tidies the map with wide spacing so connection labels stay readable.
- **Edge labels**: placed along each edge with collision avoidance (not always at 50%), truncated pills, full text on hover, hidden when zoomed far out. Parallel edges between the same pair get different curves.
- **Search** across titles, URLs, domains, notes, tags, groups, AI topics and captured page text. Choosing a result focuses the node.
- **Filters**: All / Web / Videos / PDFs / Repos / Papers.
- **Session tracking**: each workspace has a session with an event log (page added/updated, tracking paused/resumed, exported). Pausing tracking stops automatic collection.
- **Persistence**: everything is in SQLite; reopening the app restores the graph.
- **Export**: JSON (round-trips through import and preserves types, metadata and quotes), Markdown, **Obsidian vault** (zip with `[[wiki links]]`, highlights, BibTeX), **BibTeX**, **APA**, and report downloads (.md, .html, PDF).
- **Research health meter**: "N sources, N isolated, N unanswered questions, coverage N%", all plain counts computed from the graph.

### 3.1 Smart node types

The type is detected from the URL (`backend/app/smart/detect.py`) and the extension mirrors the same logic to show a badge before you add a tab.

| Type | Identity (one source = one node) | Enrichment (public data only) | Card shape |
| --- | --- | --- | --- |
| Web page | host + path + query (no scheme, `www.`, trailing slash, `#fragment`) | none | rounded card |
| YouTube | video id (`watch?v=`, `youtu.be`, `/shorts/`, `/embed/`, `/live/` all match) | oEmbed (title, channel, thumbnail); timestamped transcript via captions | 16:9 thumbnail with play badge |
| PDF | host + path | page count, title/author metadata, text per page; "No extractable text" for scans | folded-corner document |
| GitHub | `owner/repo` (sub-pages and `.git` collapse to the repo) | GitHub REST API: stars, forks, language, license, topics, README | dark monospace header |
| arXiv | arXiv id without version (`abs`, `pdf`, versioned URLs collapse) | arXiv Atom API: authors, abstract, categories, dates | left accent border, italic title |

Adding a source that already exists **updates** it instead of duplicating it. Your own title, notes, tags, group and position are never overwritten. The Duplicate button still lets you copy a node on purpose.

Enrichment runs **after** the node exists. If it fails (offline, rate limit, private repo, no captions) the node stays valid and shows a small "partial" state with the reason.

### 3.2 Source credibility signals (heuristics)

For each page: **domain type** (academic, government, news, reference, code, forum/social, video, organisation, commercial/other), **publish date** (page metadata captured by the extension, or arXiv date), and **whether it appears to cite sources** (a references/bibliography section, citation markers, or many outbound links). These are guesses from the domain name and page text. The UI labels them "heuristic, not a verdict".

### 3.3 Quotes, highlights and video moments

A quote is stored with a **text-fragment link** (`https://page#:~:text=…`). Clicking it reopens the page scrolled to and highlighting that passage (Chrome, Edge, Safari, recent Firefox). Long quotes use the `start,end` form so the link stays short. A YouTube "moment" stores the playback time and links to `watch?v=ID&t=SECONDS`. Quotes appear on the card and in the Details panel.

### 3.4 Themed group backdrops

For a group the backend searches Openverse and Wikimedia Commons at request time for a wide, large, openly licensed image (the subject, the group's own page titles and a Wikipedia search are used to build queries), downloads it once to `backend/data/wallpapers/`, and shows it behind that group only under frosted-glass layers, with attribution. Nothing is bundled. It runs automatically for new groups (`AUTO_BACKGROUNDS=false` disables it). Limitation: openly licensed sources have little art for many franchises, so results can be loosely related.

---

## 4. Browser extension

### 4.1 Parts

| Part | File | Role |
| --- | --- | --- |
| Popup (React) | `extension/src/App.tsx` | Workspace selector, tab list with type badges, add buttons, tracking toggle, options, connection settings |
| Background service worker | `extension/src/background.ts` | Right-click menus, automatic collection as you browse, toolbar badge |
| Capture | `extension/src/collect.ts` | Reads the page and builds the payload |
| API client | `extension/src/api.ts` | Settings in `chrome.storage.local`, REST calls, URL identity logic |

### 4.2 Permissions (and why)

| Permission | Reason |
| --- | --- |
| `tabs` | Read title, URL and favicon of open tabs |
| `storage` | Remember active workspace, tracking state, options |
| `contextMenus` | The right-click entries |
| `scripting` | Run the page-reading function in a tab |
| host `http://127.0.0.1:8000/*`, `http://localhost:8000/*` | Talk to the local backend |
| **optional** host `http(s)://*/*` | Requested only when you enable "Save readable page text"; if you decline, only title and URL are saved |

### 4.3 What the popup offers

- **Active workspace** selector (pages go only to the selected workspace) and **View graph**, which opens `/w/<workspace id>`.
- **Add current tab**, **Add selected**, **Add all relevant**. The tab list covers every window; likely non-research tabs (video, social, mail, search results) start unchecked; pages already saved show "already in workspace".
- **Save this moment** (YouTube), **Save selection as quote**.
- **Pause / Resume tracking** with an ON/OFF badge on the toolbar icon. Pausing stops all automatic collection; manual adds still work.
- **Automatic collection**: when tracking is on, relevant tabs are added when you open the popup and as you browse (a 5-minute cooldown per URL prevents repeats). It can be switched off.

### 4.4 What is captured, and what never is

Captured: title, URL, domain, favicon, tab id, timestamp, and (with permission) the page heading, meta description, main readable text (up to 20,000 characters), your selected text, the published date from page metadata, the number of outbound link hosts, and whether a references section exists.

**Never captured:** passwords, form field values, cookies, tokens, or any page containing a password field (treated as a login page, so no text is read). The reader strips scripts, styles, navigation, headers, footers, forms, inputs, buttons, iframes and hidden elements before taking text.

Limitation: Chrome does not allow extensions to read `chrome://` pages, the Web Store or the built-in PDF viewer; those save title and URL only.

---

## 5. How selected text travels: extension → backend → frontend

Two entry points, one pipeline.

**A. Right-click on a selection** — "Add page with selected text to Weave"

1. Chrome gives the background worker the event `info.selectionText` (the highlighted text) and the `tab`. No page-reading permission is needed for this.
2. `background.ts → send()` builds the page payload (`capturePage`), sets `selected_text = info.selectionText` (trimmed to 2,000 characters) and calls `POST {api}/workspaces/{workspaceId}/nodes/bulk`. It only runs if tracking is on and a workspace is chosen. The badge flashes OK / ERR.

**B. Popup button "Save selection as quote"**

1. The popup injects `extractInPage()` into the active tab (`chrome.scripting.executeScript`), which returns `window.getSelection()` along with the heading, description and text.
2. The result is placed in the same payload field, `selected_text`, and sent to the same endpoint.

**Backend**

3. `main.py → _upsert_node()` finds an existing node by canonical URL (`smart/detect.py`) or creates one. Then `_anchor()` calls `smart/quotes.add_quote()`.
4. `add_quote` normalises whitespace, ignores duplicates, builds the text-fragment link (`text_fragment_url`) and appends `{id, kind:"quote", text, link, at}` to the node's `quotes` column (a JSON list). It records a `page_added` or `page_updated` event with the tab id, timestamp and source (`context-menu`, `extension`, `auto`).

**Frontend**

5. `GET /workspaces/{id}` returns each node with `quotes`. The web store holds them in `nodes`.
6. `lib/flow.ts` copies the count and the latest quote onto the React Flow node data; `PageNode.tsx` renders the ❝ strip on the card. `SourceInfo.tsx → QuotesPanel` lists every quote in the Details panel, each as a link to the fragment URL.
7. The web app re-fetches the workspace whenever the browser tab regains focus, so quotes saved from the extension appear when you return to the graph tab.

A quote's text-fragment link is built by the backend, not the extension, so every client gets the same link.

---

## 6. Web scraping and data acquisition

Weave has **no general crawler**. Data enters in five ways:

1. **In-browser DOM reading (primary).** The extension reads the page you already have open, using your own logged-in session where the page is public to you. This avoids server-side blocking and needs no cookies to be shared.
2. **Server-side fetch (fallback).** If a node has no stored text and you ask for notes or indexing, `fetch_and_index` does a plain HTTP GET (10-second timeout, redirects followed) and converts the HTML to text (`ingest/extract.py → html_to_text`), capped at 50,000 characters. It does not run JavaScript, so single-page apps may return little, and it cannot see login-gated content.
3. **Public APIs for typed sources**: arXiv Atom API, GitHub REST API (unauthenticated, so rate limits apply and are reported as "partial"), YouTube oEmbed, `youtube-transcript-api` for captions, direct PDF download parsed with pypdf (30 MB cap, first 80 pages).
4. **Report data lookups**: Wikipedia's search and extract API, only for entities that have no figure in your own sources.
5. **Image search** for backdrops: Openverse and Wikimedia Commons.

All outbound requests send a descriptive User-Agent. The privacy rule is the same everywhere: no cookies, tokens or form values are sent to any service.

---

## 7. The AI layer

### 7.1 Principles

1. **Suggest, never overwrite.** AI-created connections and groups are stored with `origin=ai, status=suggested` and shown dashed until you press Accept. User connections, notes, tags and positions are never edited by AI. AI notes are separate drafts you edit and then choose to save.
2. **Core independence.** If the model fails, the graph, search, notes and export are unaffected.
3. **Grounding.** Answers come only from retrieved workspace text, with numbered citations. If the sources do not contain the answer the reply is "Not found in this workspace."
4. **Honest provenance.** AI content is labelled as AI; heuristics are labelled as heuristics.
5. **Privacy controls.** A workspace can be excluded from AI, and domains can be blocked (`PATCH /ai/workspaces/{id}/privacy`).

### 7.2 Agents

Everything lives in `backend/app/ai/agents/`. The agents are ordinary asynchronous Python functions coordinated by one orchestrator. They are **not** separate processes or services.

| Agent | What it does | Tools it calls | Output |
| --- | --- | --- | --- |
| **Research Orchestrator** (`orchestrator.py`) | Reads the request, decides which agents to run and in what order, runs them, merges the results | all of them, indirectly | One structured result: plan, per-step status, answer, citations, suggestions, report, tool trace, `changed`, `fallback` |
| **Page Understanding** (`page_understanding.py`) | Turns page text into JSON: main topic, keywords, page type, summary, concepts, entities. Cached by content hash and stored on the node | `analyze_page`, `get_nodes` | `{main_topic, keywords[], page_type, summary, concepts[], entities[]}` |
| **Graph Organization** (`graph_organization.py`) | Finds related pages, topic clusters and relationship types; "Find related" for one page | `organize_graph`, `suggest_relationship`, `suggest_cluster`, `create_group` | Suggested edges (with reason and similarity score) and suggested groups |
| **Research Assistant** (`research_assistant.py`) | Answers questions from the workspace using RAG plus a structured "card" per page (topic, keywords, tags, your notes, group, connections) | `get_nodes`, `get_edges`, `get_notes`, `search_research`, `analyze_page` | Answer text with `[n]` citations |
| **Report Agent** (`report_agent.py`) | Writes Research Objective, Executive Summary, Major Topics, Key Findings, Source Relationships, Research Insights, Open Questions, Conclusion, References. For a comparison request it also gathers figures and adds a sourced data table | `generate_report`, plus metric extraction (`report/metrics.py`) | Markdown report, source map (footnote → node) and comparison data |

Two supporting components make decisions without being "agents" in the chat sense:

- **Relevance scorer** (`organize/relevance.py`). Builds a workspace topic profile (name, description, notes, and the titles, keywords and text of other pages, weighted by how connected they are), scores each page with TF-IDF after removing stop-words and platform boilerplate, and marks weak matches "possibly off-topic". Borderline cases can be sent to a hosted LLM for a one-sentence yes/no.
- **Auto-organizer** (`organize/auto.py`). Runs in the background after collection (see autonomy below).

### 7.3 Tools

Defined in `agents/tools.py`; each call is logged in the result's trace with its arguments, duration and success.

`get_workspace_info`, `get_nodes`, `get_edges`, `get_groups`, `get_notes`, `search_research`, `get_page_content`, `analyze_page`, `suggest_relationship`, `suggest_cluster`, `create_group`, `organize_graph`, `create_note`, `generate_notes`, `generate_report`. `GET /ai/agents` lists them.

Tools that change the graph can only create **suggestions** or AI notes. Content tools respect the workspace privacy settings.

### 7.4 Planning and autonomy

**Planning.** With a hosted model configured, the orchestrator asks the model for a plan (`{"steps":[{"agent":…,"reason":…}]}`, 1–3 steps, only known agent names). Otherwise, or if planning fails, deterministic rules choose the agents, for example:

| Request pattern | Plan |
| --- | --- |
| "report", "write up" | Report |
| "summarize everything" | Research Assistant → Report |
| "organize…" | Page Understanding → Graph Organization |
| "relationships", "related", "cluster", "group" (not a question) | Graph Organization |
| "analyze", "extract", "keywords" | Page Understanding |
| anything else | Research Assistant |

**How autonomous the system is.**

| Behaviour | Autonomy |
| --- | --- |
| Choosing which agents and tools to run for a request | Autonomous within a fixed list: a plan of at most 3 steps, no loops, no self-spawned agents, no open-ended tool use |
| Indexing and analysing pages | Automatic after collection |
| Creating **groups** for related pages, setting a page's category from its type, finding backdrops | **Automatic** (background, after collection). Only pages not already in a group are touched, groups are marked as AI-made and can be deleted without losing pages |
| Creating **connections** | **Suggestion only**; needs your Accept |
| Marking a page off-topic | Automatic label only; the page is left ungrouped and unlinked. You choose Keep anyway, Move to another workspace or Remove |
| Editing your notes, tags, titles, positions, your own groups or connections | **Never** |
| Saving an AI note into your notes | Only when you press Save |
| Fetching web data for a report comparison | Automatic, but only for entities with no figure in your sources, and every figure is shown with its source and quote |

If one agent step fails, the other steps still run. If every step fails because the model is unavailable, the API answers `503` with "AI service unavailable. Your research workspace is still fully available." — **unless fallback is on** (the default), in which case structured tasks and answers are produced by the offline extractive model and flagged `fallback: true`.

### 7.5 Communication protocol between agents

There is no network protocol, message bus or free-text conversation between agents. Communication is **direct in-process calls with a shared context object**:

1. **Request.** The client sends `POST /ai/workspaces/{id}/agent` with `{message, conversation_id?, node_ids?}`.
2. **Context.** The orchestrator creates a `ToolContext` containing the database session, the workspace id, a `trace` list and a `changed` flag. Every agent and tool receives this same object.
3. **Calls.** Agents call tools through `call_tool(ctx, name, **args)`. Each call is timed and appended to `ctx.trace`; a failure is recorded and re-raised to the agent that made the call.
4. **Results.** Each agent returns a plain dictionary (`summary`, plus `answer`, `citations`, `suggestions`, `report`, `data`, `analyses`, …). The orchestrator copies the parts it needs into one response.
5. **Shared state.** Agents hand work to each other through the database and the vector store. For example, Page Understanding writes `node.analysis`, and Graph Organization and the Research Assistant read it later. Graph Organization writes suggested edges and groups as database rows, and the UI reads them back.
6. **Order.** Steps run sequentially so later agents see earlier writes.
7. **Hand-off to the human.** Suggestions are the protocol boundary between AI and user: `GET /ai/workspaces/{id}/suggestions`, `POST /ai/suggestions/{id}/accept|dismiss`, `accept-all`, `dismiss-all`.
8. **Context flags.** A context variable `fallback_used` records whether the offline model was used, and is returned as `fallback`.

Response shape (abridged):

```json
{
  "plan": {"planner": "rules|llm", "steps": [{"agent": "...", "reason": "..."}]},
  "steps": [{"agent": "...", "status": "ok|error", "summary": "..."}],
  "answer": "...", "citations": [{"n": 1, "node_id": "...", "title": "...", "snippet": "..."}],
  "suggestions": {"edges": [...], "groups": [...]},
  "report": "markdown", "report_data": {...}, "report_sources": [{"n":1,"node_id":"..."}],
  "tools": ["get_nodes", "search_research"], "changed": true, "fallback": false
}
```

### 7.6 Language models

`LLM_PROVIDER` is `auto`, `gemini`, `anthropic`, `openai`, `ollama` or `fake`. In `auto` mode the key decides: `AIza…` → Gemini, `sk-ant…` → Anthropic, other keys → OpenAI, no key → the **offline model**. Gemini keys, including the newer `AQ.` style, are sent as `x-goog-api-key`.

The **offline extractive model** (`providers/fake_llm.py → ExtractiveLLM`) needs no network and never invents content. It computes keywords by frequency, builds relationship reasons from shared terms, writes notes from the page's most representative sentences, and answers questions by quoting the best-matching passages. It is heuristic, not a language model, and the assistant panel says so.

Resilience (`ai/guard.py`): a timeout (20 s default), up to 3 attempts with backoff, JSON-schema validation with one repair retry, and the offline fallback described above. AI routes are rate limited (30 requests/minute per IP by default).

---

## 8. RAG (retrieval-augmented generation)

**Pipeline**

1. **Capture** page text (extension) or fetch it (server).
2. **Clean** (`clean_text`): normalise whitespace and strip markup.
3. **Chunk** (`ingest/chunker.py`): split on paragraph and heading boundaries, pack to about 500 tokens with 50 tokens of overlap, carrying the nearest heading into each chunk.
4. **Embed** in batches of 32 with the configured provider. The default is an offline lexical embedding (stop-words removed, light stemming, hashed term counts, 512 dimensions). Gemini, OpenAI or a local model give semantic similarity.
5. **Store** chunks with metadata (workspace, node, title, URL, kind page/note) in the in-memory store or Chroma.
6. **Retrieve**: embed the question and query the top 12 chunks **within that workspace only**, optionally limited to chosen nodes or a group.
7. **Expand along the graph**: for the top three pages, add chunks from pages they are actively connected to.
8. **Add cards**: one structured card per page (topic, keywords, summary, tags, your notes, group, connections) so broad questions ("main topics", "what is missing") are answerable.
9. **Pack** the sources into the token budget (6,000 tokens by default), numbering them `[1]…[n]`.
10. **Generate**: the model must answer only from the numbered sources and cite every claim; if the sources do not contain the answer it must say so.
11. **Map citations**: `[n]` markers become citation objects that focus the cited node when clicked.

**Details**

- **Question rewriting** and a short **conversation memory** let follow-up questions work.
- **Lazy, self-healing indexing**: pages are indexed when added and again before any agent run, so a restart (which empties the in-memory store) loses nothing.
- **Notes are retrievable** as their own source type.
- **Typed sources**: transcripts carry `[mm:ss]` markers and PDFs carry `[p.N]` markers in the indexed text so citations can point to a time or page.
- **Privacy**: excluded workspaces and blocked domains are never indexed.
- **Fallback**: when the model fails, the offline model returns the retrieved passages as the answer, still with citations.

---

## 9. Reports

- Built by the Report Agent from sources, graph structure, topics, notes, tags and any earlier conversation. Reports are cached by a hash of the graph, notes and tags so they regenerate when those change.
- **Footnotes link back to the graph.** Each `[n]` maps to a node id (stored with the report) and links to `/w/<workspace>?focus=<node>`; in the app clicking it focuses that node.
- **Charts** are computed from the workspace, not written by a model: sources by type, by category, top domains, most connected pages, group sizes, relevance to the topic.
- **Comparison charts.** Asking "compare WinRAR and OpenAI by profit" finds a figure per entity: the workspace's own pages first (the LLM extracts it when a hosted model is configured, otherwise a pattern matcher), then a Wikipedia lookup for entities without one. The matcher refuses figures that belong to a different metric (for example revenue when profit was asked) and keeps a stated loss negative. Each bar lists the quoted sentence and source, and a missing figure is reported as missing. The report notes that periods and definitions may differ between sources.
- **Downloads**: Markdown, HTML (with charts), PDF.

---

## 10. API summary

Core: `GET/POST /workspaces`, `GET/PATCH/DELETE /workspaces/{id}`, `POST /workspaces/{id}/nodes` and `/nodes/bulk` (merge by URL; returns `existing`), `PATCH/DELETE /nodes/{id}`, `POST /nodes/{id}/duplicate|refresh|keep|move`, `POST/DELETE /nodes/{id}/quotes`, edges and groups CRUD, `POST /workspaces/{id}/layout`, `PATCH /workspaces/{id}/session`, `GET /search`, `POST /groups/{id}/background`, `POST /workspaces/{id}/backgrounds`, `GET /workspaces/{id}/export/{json|md|obsidian|bibtex|apa}`, `POST /import`.

AI (`/ai/...`): `health`, `agents`, `workspaces/{id}/agent`, `chat` (streaming), `analyze`, `suggestions` (+ accept/dismiss/all), `notes/generate`, `insights`, `report`, `report/latest`, `report/data`, `reindex`, `privacy`, `nodes/{id}/analyze|related|notes/generate`, `notes/{id}` (edit, accept, discard).

## 11. Configuration

`backend/.env` (loaded from any working directory): `AI_ENABLED`, `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL`, `EMBED_PROVIDER`, `VECTOR_BACKEND`, `MAX_CONTEXT_TOKENS`, `AI_RATE_LIMIT`, `AUTO_ORGANIZE`, `AUTO_BACKGROUNDS`, `AI_FALLBACK`. All relevance, linking and clustering thresholds and word lists are in `backend/app/ai/organize/config.py`.

## 12. Known limitations

- The offline model is heuristic, and hash embeddings match shared vocabulary rather than meaning; use a hosted model and semantic embeddings for real summaries and similarity.
- Server-side fetching does not run JavaScript or log in.
- GitHub requests are unauthenticated and can be rate limited.
- YouTube transcripts depend on page and caption availability and may be unavailable.
- Credibility signals are heuristics.
- Backdrop images come from openly licensed sources and can be loosely related.
- Report comparison figures are extracted from text; the web lookup is Wikipedia only.
- The extension has been type-checked, built and its capture code run against real pages, but it must be loaded into Chrome manually.
