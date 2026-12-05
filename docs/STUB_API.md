# Running the Frontend Without the Backend (Pure Stub Mode)

`scripts/stub_api.py` is a **zero-dependency, zero-key, zero-model** in-memory HTTP stub server built on Python 3's standard library. It lets **Person 3** (and anyone testing the UI) run and verify the full Next.js frontend without spinning up FastAPI, SQLite, or any AI provider.

## Prerequisites
- **Python 3** (standard library only — no `pip install`, no `.venv`, no `.env`, no API keys)
- **Node.js + npm** (`cd web && npm install`)

## Quickstart (Recommended — Default Port `8000`)

**Terminal 1 — Start the Stub API:**
```bash
python3 scripts/stub_api.py
# Or on Linux/macOS:
bash scripts/run-stub.sh
```
*(Listens on `http://127.0.0.1:8000` and pre-seeds a sample workspace with nodes, edges, groups, a stubbed experiment + results, agent tasks, and research memory.)*

**Terminal 2 — Start the Frontend:**
```bash
cd web
npm run dev
```
Open `http://localhost:3000`.

### Windows PowerShell One-Step
```powershell
.\scripts\run-stub.ps1
```

## Running on a Custom Port (e.g. if Port `8000` is Busy)
```bash
# Terminal 1
python3 scripts/stub_api.py --port 8001

# Terminal 2
cd web
API_ORIGIN=http://127.0.0.1:8001 npm run dev
```

## What the Stub Covers
- **Core Workspace**: `/health`, `/workspaces`, `/sample-workspace`, `/workspaces/{id}`, `/nodes`, `/edges`, `/groups`, `/layout`, `/search`, `/export/{json|md|obsidian|bibtex|apa}`, `/import`
- **AI Assistant (Zero-Key)**: `/ai/health`, `/ai/workspaces/{id}/agent`, `/suggestions` (+ accept/dismiss), `/insights`, `/report/latest`, `/notes/*`
- **Person 1 Experiments**: `/experiments`, `/experiments/{id}`, `/run`, `/cancel`, `/logs`, `/logs/stream` (SSE), `/results`, `/artifacts/{aid}`, `/debug`, `/recover`, `/rerun`, `/compare`
- **Person 2 Agent Orchestration & Memory**: `/agents`, `/agents/tasks`, `/agents/tasks/{id}/{pause|resume|cancel|approve|reject|redirect}`, `/agents/activity`, `/research-memory`

> **Note:** Stub data is stored in memory and resets whenever `stub_api.py` restarts.

