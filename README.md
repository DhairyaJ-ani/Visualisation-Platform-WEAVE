<div align="center">

# 🕸️ Weave Research

### A Visual Research Workspace & Knowledge Graph for Your Browser Tabs

[![Python](https://img.shields.io/badge/Python-3.12-3776AB.svg?style=flat&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg?style=flat&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-15-black.svg?style=flat&logo=next.js&logoColor=white)](https://nextjs.org)
[![React Flow](https://img.shields.io/badge/XYFlow-React_Flow_12-FF0072.svg?style=flat&logo=react&logoColor=white)](https://reactflow.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.0+-3178C6.svg?style=flat&logo=typescript&logoColor=white)](https://typescriptlang.org)
[![SQLite](https://img.shields.io/badge/SQLite-Local_Storage-003B57.svg?style=flat&logo=sqlite&logoColor=white)](https://sqlite.org)
[![Chrome MV3](https://img.shields.io/badge/Chrome_Extension-Manifest_V3-4285F4.svg?style=flat&logo=googlechrome&logoColor=white)](https://developer.chrome.com/docs/extensions/mv3/intro/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

*Turn open browser tabs into an interactive, spatial map you can arrange, connect, group, annotate, search, query, and export — backed by local SQLite and an optional multi-agent AI system.*

[Quickstart](#-quickstart) • [Feature Tour](#-feature-tour) • [Extension](#-browser-extension) • [Agentic AI](#-agentic-ai-architecture) • [Smart Nodes](#-smart-node-enrichment) • [Export & Citations](#-exports--citations) • [Configuration](#-configuration)

---

</div>

```
Browser Tabs  ──►  Chrome Extension (MV3)  ──►  FastAPI Backend (Port 8000)
                        │                              │
         Right-click or 1-click add            Deduplicate by URL
         Capture quote & text fragment         Extract arXiv / GitHub / YouTube / PDF
         Choose active workspace               Store in SQLite (Local-first)
                                                       │
                                        ┌──────────────┴──────────────┐
                                        ▼                             ▼
                            Interactive Web App (3000)      Agentic AI Layer
                            • 2D React Flow Canvas          • Research Orchestrator
                            • 3D Neuron Graph View          • Page Understanding Agent
                            • DNA Sequence List             • Graph Organizer
                            • Themed Group Backdrops        • RAG Assistant (Citations)
                            • Health & Credibility Stats    • Synthesis Report Builder
```

---

## 🌟 Highlights

- **🔒 Local-First & Zero AI Lock-In**: Everything is saved to a local SQLite database (`backend/data/research.db`). If you don't configure an AI key, Weave runs completely offline with extractive heuristics. AI is 100% optional.
- **🗺️ Spatial Research Canvas**: Move beyond flat bookmark lists. Freely pan, zoom, drag, cluster into resizable groups, and connect sources with labeled, directed relationship edges.
- **🧠 3D Neuron & DNA Views**: Switch seamlessly between a 2D interactive canvas, an immersive **3D force-directed neuron graph**, a **DNA helix sequence list**, and a clean structured grid.
- **⚡ Smart Source Enrichment**: Drop in YouTube videos (get timestamped transcripts), arXiv papers (abstracts & authors), GitHub repos (stars, languages, READMEs), or PDFs (page counts & text extraction) with zero manual data entry.
- **📌 Precision Anchored Quotes**: Highlight any sentence on the web or right-click to clip — Weave generates scroll-and-highlight Text Fragment links (`#:~:text=`) that bring you right back to the original sentence.
- **🤖 Autonomous Multi-Agent AI**: A modular agent team suggests connections, categorizes research, clusters topics, answers natural language questions with source citations, and writes publication-ready synthesis reports with comparison bar charts.
- **🛡️ Privacy by Design**: The browser extension **never** reads passwords, form inputs, session cookies, or pages containing password fields. Workspace-level privacy controls let you exclude private desks or block specific domains from AI analysis.
- **📦 PKM & Academic Export**: Export your entire research graph into an **Obsidian Vault** (`.zip` complete with `[[wikilinks]]`, highlighted passages, and BibTeX), formatted **BibTeX**, **APA references**, Markdown, HTML, or printable PDFs.

---

## 🚀 Quickstart

Weave consists of three lightweight components:
1. **Backend**: Python 3.12+ FastAPI server (Port `8000`)
2. **Web App**: Next.js 15 + React 19 interface (Port `3000`)
3. **Extension**: Chrome Manifest V3 popup & context-menu collector

### 1. Prerequisites

- Python `3.11` or `3.12`
- Node.js `18+` or `20+` (and `npm`)
- Google Chrome, Brave, Arc, or any Chromium-based browser

---

### 2. Backend Setup

```bash
# Clone the repository
git clone https://github.com/DhairyaJ-ani/Minithon-26-Visualisation-Platform.git
cd Minithon-26-Visualisation-Platform

# Create and activate virtual environment
python3 -m venv backend/.venv
source backend/.venv/bin/activate  # On Windows: backend\.venv\Scripts\activate

# Install dependencies
pip install -r backend/requirements.txt

# (Optional) Setup environment configuration
cp .env.example backend/.env

# Launch the API server
cd backend && python -m uvicorn app.main:app --port 8000 --reload
```
*The backend will automatically initialize `backend/data/research.db` and apply schema migrations.*

---

### 3. Web App Setup

Open a new terminal window:

```bash
cd web

# Install dependencies
npm install

# Start the dev server
npm run dev
```

Visit [http://localhost:3000](http://localhost:3000) to open your research desk.

> [!TIP]
> Next.js automatically proxies API calls from `/api/*` to `http://127.0.0.1:8000`. You can customize this by setting `API_ORIGIN` in your environment.

---

### 4. Chrome Extension Setup

Open a new terminal window:

```bash
cd extension

# Install dependencies and build bundle
npm install
npm run build
```

1. Open your browser and navigate to `chrome://extensions/`
2. Toggle on **Developer mode** in the top-right corner.
3. Click **Load unpacked** and select the `extension/dist` folder.
4. Pin the **Weave** extension icon to your browser toolbar!

---

## 🎯 Feature Tour

### 1. Visual Research Canvas & Layouts

- **Freeform 2D Graph (@xyflow/react)**: Drag nodes, connect them with customizable edge types (`related`, `supports`, `parent`, `child`, `reference`, `custom`), and resize groups.
- **Smart Edge Routing & Labels**: Edge labels are dynamically positioned to avoid collisions, collapse to neat pill tags, show full relationship context on hover, and calculate distinct curve paths for parallel edges.
- **3D Neuron Graph View**: Powered by `Three.js` and `react-force-graph-3d`, explore your research space as a glowing neural network. Nodes pulse with activity and clicking any neuron focuses its metadata.
- **DNA Sequence View**: An animated double-helix list layout grouping nodes by topic sequence — ideal for linear reading, timeline comprehension, or review sessions.
- **Automated Layouts**: Click **Arrange** to automatically tidy crowded graphs using force-directed spacing that preserves edge readability.
- **Deep Search & Filtering**: Instant full-text search across titles, URLs, domains, personal notes, tags, groups, AI-extracted topics, and ingested full page text. Filter in one click by *Web*, *Videos*, *PDFs*, *Repos*, or *Papers*.

---

### 2. Smart Node Enrichment

When you add a link, Weave automatically detects its format and fetches structured public metadata:

| Node Type | Icon | Automatic Public Enrichment | Visual Treatment |
|:---|:---:|:---|:---|
| **Webpage** | 🌐 | Title, domain, favicon, meta description, readable text | Clean rounded card |
| **YouTube** | 📺 | Channel, video title, 16:9 thumbnail, **timestamped caption transcript** | Thumbnail card with play overlay & "Save Moment" |
| **arXiv Paper** | 📄 | Paper title, authors, publication date, abstract, category tags | Folded document card with academic accents |
| **GitHub Repo** | 💻 | Repository owner/name, stars, forks, primary language, license, README snippet | Monospace code header with live stats |
| **PDF Document** | 📑 | Page count, document metadata, per-page extracted text (via `pypdf`) | Page counter, deep page link generator (`#page=N`) |

*URL canonicalization ensures that adding the same paper, video, or repository never creates annoying duplicate cards.*

---

### 3. Precision Quotes & Anchored Video Moments

- **Text Fragment Links (`#:~:text=`)**: Highlight any excerpt on a webpage and click **Save selection as quote** (or right-click → *Add to Weave*). When you click the quote on your canvas, your browser reopens the original page directly scrolled to and highlighting the exact phrase.
- **YouTube Playback Moments**: Click **Save this moment** while watching a video to clip a node with the exact timestamp link (`watch?v=...&t=84s`).
- **Quote Cards**: Quotes are pinned directly on the node's visual card and cataloged under the *Source Info* inspector panel.

---

### 4. Source Credibility Signals (Heuristics)

Weave computes non-invasive, transparent heuristics on every ingested source:
- **Domain Category**: Tagged as *Academic* (`.edu`, arXiv), *Government* (`.gov`), *News*, *Reference* (Wikipedia), *Code* (GitHub, StackOverflow), *Video*, *Community/Forum*, or *Commercial*.
- **Publication Date**: Harvested from OpenGraph / schema metadata.
- **Citations Found**: Detects whether the article contains bibliographies, formal citations, or outbound scholarly references.

---

### 5. Themed Group Backdrops

Organizing a cluster of research on a topic? Enable **Themed Background** on any group:
- Searches **Openverse** and **Wikimedia Commons** for high-resolution, openly-licensed photography matching your group's subject and page titles.
- Caches the wallpaper locally into `backend/data/wallpapers/` to prevent broken links.
- Applies a frosted-glass acrylic backdrop behind the cluster with full creator attribution.

---

## 🧩 Browser Extension

The Chrome Extension (Manifest V3) acts as the primary capture surface:

- **Active Workspace Picker**: Route new tabs into specific research workspaces on the fly.
- **Open Tabs Inspection**: Lists every open tab across all windows. Irrelevant tabs (social media, search engines, webmail) are automatically deselected.
- **Bulk Import**: Click **Add all relevant** to instantly ingest your entire research session.
- **Capture Modes**:
  - *Full Readable Text*: Reads semantic HTML (headings, paragraphs, text) up to 20,000 characters.
  - *Metadata Only*: Quick link, title, and favicon.
  - *Quote Only*: Selected text fragment.
- **Privacy Protection**: Never reads input fields, cookies, passwords, or pages containing a password input.

---

## 🤖 Agentic AI Architecture

Weave includes a multi-agent AI system designed with a strict rule: **AI can only suggest, never overwrite.**

```
                               ┌────────────────────────┐
                               │  Research Orchestrator │
                               └───────────┬────────────┘
                                           │
                ┌──────────────────────────┼──────────────────────────┐
                ▼                          ▼                          ▼
     ┌──────────────────────┐   ┌──────────────────────┐   ┌──────────────────────┐
     │  Page Understanding  │   │  Graph Organization  │   │  Research Assistant  │
     └──────────┬───────────┘   └──────────┬───────────┘   └──────────┬───────────┘
                │                          │                          │
                ▼                          ▼                          ▼
       Structured JSON &          Topic Clusters &           Grounded RAG &
       Entity Extraction          Suggested Edges            Numbered Citations
                │                          │                          │
                └──────────────────────────┼──────────────────────────┘
                                           ▼
                               ┌──────────────────────┐
                               │     Report Agent     │
                               └──────────────────────┘
                               Detailed Synthesis &
                               Comparison Bar Charts
```

### The Agent Team (`backend/app/ai/agents/` & `backend/app/ai/orchestration/`)

1. **Stateful Research Orchestrator (`orchestration/engine.py`)**: Evaluates research tasks, assigns specialist agents, tracks step-by-step progress in SQLite, supports pause/resume/cancel/redirect, and enforces human-in-the-loop approval before sensitive operations.
2. **Page Understanding Agent (`page_understanding.py`)**: Reads full-text captures to produce concise structured summaries, primary topics, concepts, and named entities. Results are cached by SHA-256 content hashes.
3. **Graph Organization Agent (`graph_organization.py`)**: Analyzes cross-page relevance, discovers topic clusters, and generates **suggested edges** (shown with dashed lines on the canvas with clear similarity scores and rationale). They only become permanent when you click **Accept**.
4. **Research Assistant (`research_assistant.py`)**: Answers questions about your research using workspace-scoped vector retrieval (RAG). Every answer provides clickable `[n]` citations that focus the corresponding node on your canvas.
5. **Dataset Analysis Agent (`dataset_analysis.py`)**: Inspects workspace sources, notes, and research memory to identify available datasets, formats, and constraints.
6. **Experiment Planning Agent (`experiment_planning.py`)**: Proposes reproducible experiment specifications (code, entry command, parameters, dataset references) for researcher approval before execution.
7. **Results Analysis Agent (`results_analysis.py`)**: Interprets Experiment Engine outcomes, separates verified sandbox metrics from AI commentary, and records verified outcomes, errors, and suggested fixes to Research Memory.
8. **Report Agent (`report_agent.py`)**: Synthesizes the entire workspace into a structured research briefing: *Objective, Executive Summary, Key Findings, Relationships, Insights, Open Questions, and References*. For comparative requests (e.g. *"Compare WinRAR and 7-Zip by performance"*), it automatically gathers sourced figures and draws interactive bar charts.

### Persistent Research Memory, Activity & Human Control

- **Human-in-the-Loop Controls**: Pause, resume, cancel, redirect with new instructions, or approve/reject proposed experiment plans via `/api/agents/tasks/{id}/*`.
- **Activity & Performance Tracking**: Every agent step, approval request, error, and outcome is logged to SQLite (`GET /api/agents/activity`) alongside per-agent completion, approval, and timing metrics (`GET /api/agents`).
- **Persistent Research Memory (`GET /api/research-memory`)**: Stores and retrieves past experiment configurations, errors, fixes, datasets, and researcher feedback, explicitly distinguishing `verified` empirical outcomes from `ai_suggestion` entries.
- **Experiment Engine Integration**: Connects to the sandboxed Experiment Reproduction Engine (`/experiments/*`) through a clean gateway interface after explicit researcher approval.

---

### Pluggable AI Providers

Configure your favorite model in `.env`:

| Provider | Supported Models | Configuration |
|:---|:---|:---|
| **Offline (Default)** | Built-in TF-IDF / Extractive | *No key needed — 100% offline & private* |
| **Google Gemini** | `gemini-1.5-flash`, `gemini-1.5-pro` | `LLM_API_KEY=AIzaSy...` |
| **Anthropic** | `claude-3-5-sonnet`, `claude-3-opus` | `LLM_API_KEY=sk-ant-...` |
| **OpenAI** | `gpt-4o`, `gpt-4o-mini` | `LLM_API_KEY=sk-...` |
| **Groq / OpenRouter** | Any OpenAI-compatible model | `LLM_BASE_URL=https://api.groq.com/openai/v1` |
| **Ollama** | `llama3.1`, `mistral`, `deepseek-r1` | `LLM_PROVIDER=ollama`, `LLM_BASE_URL=http://127.0.0.1:11434` |

---

## 📤 Exports & Citations

Share your findings or continue your work in your favorite knowledge management tools:

- **Obsidian Vault (.zip)**: Exports complete markdown files for every node, preserved tags, quotes, bidirectional `[[wikilinks]]` representing your graph edges, and an integrated `references.bib` file.
- **BibTeX (`.bib`)**: Formatted citation entries with DOIs, URLs, and arXiv IDs for academic writing with LaTeX or Overleaf.
- **APA Reference List**: Clean, formatted bibliography ready to paste into essays or literature reviews.
- **Markdown / HTML / PDF**: Download synthesized research reports with interactive comparison tables and footnotes.
- **JSON Import / Export**: Complete workspace backup that fully round-trips nodes, positions, groups, quotes, and metadata.

---

## ⚙️ Configuration

Environment variables can be placed in either the repository root `.env` or in `backend/.env`.

```bash
# ==========================================
# Weave Research - Configuration Template
# ==========================================

# Database (Leave unset for default SQLite at backend/data/research.db)
# DATABASE_URL=sqlite:///./data/research.db

# AI Layer Toggle (true | false)
AI_ENABLED=true

# LLM Provider (auto | gemini | anthropic | openai | ollama | fake)
LLM_PROVIDER=auto
LLM_API_KEY=
LLM_MODEL=
LLM_BASE_URL=

# Embeddings (hash | gemini | openai | local)
EMBED_PROVIDER=hash
EMBED_MODEL=text-embedding-3-small
EMBED_API_KEY=

# Vector Store (memory | chroma)
VECTOR_BACKEND=memory
CHROMA_PATH=./data/chroma
MAX_CONTEXT_TOKENS=6000

# Automation & Safety
AUTO_ORGANIZE=true
AUTO_BACKGROUNDS=true
AI_FALLBACK=true
AI_RATE_LIMIT=30

# CORS Allowed Origins (* for local dev, or comma-separated domains)
CORS_ORIGINS=*

# Frontend API Proxy Target
API_ORIGIN=http://127.0.0.1:8000
```

---

## ⌨️ Shortcuts & Navigation

| Action | Shortcut / Gesture |
|:---|:---|
| **Pan Canvas** | Click & drag empty canvas space |
| **Zoom In / Out** | Scroll wheel / trackpad pinch |
| **Create Connection** | Drag from any node edge handle to another |
| **Group Nodes** | Drag a selection of nodes into a Group frame |
| **Focus Search** | Click search bar in toolbar (or press `/`) |
| **Switch Views** | Toggle `2D Graph` / `3D Neuron` / `DNA Helix` / `Grid` in top toolbar |
| **Toggle Assistant** | Click `Assistant` in the toolbar |
| **Inspect Details** | Click any node to open the side inspector |

---

## 🧪 Testing

Weave features comprehensive unit, agent, and property tests:

```bash
# Run backend pytest suite
cd backend
python -m pytest tests

# Run frontend type checking & label unit tests
cd web
npx tsc --noEmit
node --experimental-strip-types --test lib/labels.test.ts

# Run extension type check & build validation
cd extension
npx tsc --noEmit
npm run build
```

---

## 🛡️ Privacy & Security Guarantees

1. **Zero Secret Leaks**: No API keys or tokens are stored in the database or client-side bundles. All keys remain on your machine in `.env`.
2. **Non-Invasive Page Collector**: Passwords, form inputs, session cookies, and authorization headers are never captured or sent across the wire.
3. **Workspace Isolation**: Workspaces can be individually flagged as private with `PATCH /ai/workspaces/{id}/privacy`, ensuring sensitive workspaces are never processed by the vector store or LLM.
4. **Honest Labeling**: AI-generated notes are always marked with an `ai` tag, and heuristic signals are explicitly identified as non-definitive indicators.

---

## 📜 License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
