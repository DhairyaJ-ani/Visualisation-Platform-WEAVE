# Poyon

A browser extension and visual research workspace. Pages become a map you can arrange, connect, group, annotate, search, and export. The map is stored locally and does not depend on an AI service.

## Run it

From the repository root, in two terminals:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000
```

```powershell
cd web
npm install
npm run dev
```

If `npm install` fails with `UNABLE_TO_VERIFY_LEAF_SIGNATURE`, Node is not using the machine certificate store. Run the install with:

```powershell
$env:NODE_OPTIONS="--use-system-ca"
npm install
```

Open http://localhost:3000. Create a workspace, or choose **Open a sample map**.

The extension talks to `http://127.0.0.1:8000`. The site proxies `/api` to that same process.

## Browser extension

```powershell
cd extension
npm install
npm run build
```

In Chrome, open `chrome://extensions`, turn on Developer mode, and load `extension/dist`.

The popup can add the current tab or a selection of open tabs, pause collection, and open the map. A right-click on a page also adds it to the active workspace when tracking is on.

## Tests

```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests
```

## What is included

- Chromium extension for collecting tabs and choosing the active workspace
- Multiple research workspaces
- Draggable graph, manual relationships, groups, notes, tags, and categories
- Search, graph / list / grid views, and a focused group view
- SQLite persistence, JSON and Markdown export, and JSON import
- Session activity and a pause control for collection

The desk works with no model attached. Set `AI_ENABLED=true` to mount research chat, suggested links, suggested notes, insights, and reports. Those stay off the canvas until you accept them. Copy `.env.example` for the provider settings. The default `fake` model and hash embeddings run offline.
