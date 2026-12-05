# Experiment Reproduction Engine — API & Service Contract

> **Owner:** Person 1 (`backend/app/experiments/`)  
> **For:** Person 2 (AI Agent Orchestration) & Person 3 (Research Workspace UI)

---

## 1. Router Registration (for Person 2 in `backend/app/main.py`)

When ready to mount the experiment routes into the main FastAPI server:

```python
from app.experiments import ensure_experiment_tables, reconcile_orphaned_runs, router as experiments_router

# Inside startup():
ensure_experiment_tables()
reconcile_orphaned_runs()
app.include_router(experiments_router)
```

Because `web/next.config.mjs` rewrites `/api/:path*` → `http://127.0.0.1:8000/:path*`, FastAPI endpoints mounted at `/experiments...` are automatically reachable from the frontend as `/api/experiments...`.

---

## 2. REST & SSE Endpoints (for Person 3)

| Method | FastAPI Path | Frontend Proxy Path | Purpose |
| :--- | :--- | :--- | :--- |
| `POST` | `/experiments` | `/api/experiments` | Create experiment from paper, question, note, dataset, repo, or custom files |
| `GET` | `/experiments?workspace_id=...` | `/api/experiments?workspace_id=...` | List workspace experiments with latest run summary |
| `GET` | `/experiments/{id}` | `/api/experiments/{id}` | Full experiment detail, runs, results, errors, fixes, what-if children |
| `POST` | `/experiments/{id}/run` | `/api/experiments/{id}/run` | Start run (or approve a run in `awaiting_approval`) |
| `POST` | `/experiments/{id}/cancel` | `/api/experiments/{id}/cancel` | Cancel active/pending run (`{run_id?}`) |
| `GET` | `/experiments/{id}/logs` | `/api/experiments/{id}/logs` | Paginated logs (`?run_id=&offset=0&limit=500&stream=all\|stdout\|stderr`) |
| `GET` | `/experiments/{id}/logs/stream` | `/api/experiments/{id}/logs/stream` | SSE live log stream (`event: log`, `event: status`, `event: done`) |
| `GET` | `/experiments/{id}/results` | `/api/experiments/{id}/results` | Metrics, preview tables, artifacts, and parent comparison |
| `GET` | `/experiments/{id}/artifacts/{aid}` | `/api/experiments/{id}/artifacts/{aid}` | Download generated artifact file |
| `GET` | `/experiments/{id}/debug` | `/api/experiments/{id}/debug` | Structured error classification, traceback, proposed fixes |
| `POST` | `/experiments/{id}/recover` | `/api/experiments/{id}/recover` | Apply proposed `fix_id` or explicit `patch` (`approved: true` if code/deps/env) & retry |
| `POST` | `/experiments/{id}/rerun` | `/api/experiments/{id}/rerun` | Duplicate as immutable what-if experiment with modified `params`/`files` |
| `GET` | `/experiments/{id}/compare` | `/api/experiments/{id}/compare` | Parameter diffs and numeric metric deltas vs. parent experiment |

### Run Status Values
`draft` | `awaiting_approval` | `queued` | `preparing` | `running` | `succeeded` | `failed` | `cancelled` | `timed_out`

### Error Categories (`debug.error_report.category`)
`missing_dependency` | `missing_input_file` | `incorrect_configuration` | `invalid_parameters` | `syntax_error` | `runtime_exception` | `timeout` | `resource_limit` | `setup_failed`

### Graph Node Kinds Created
Experiments sync automatically to Weave's existing `Node` and `Edge` tables using `kind`:
- `"experiment"` (linked from sources via `"reproduces"`, or to parent via `"what-if rerun of"`)
- `"result"` (linked from experiment via `"produced result"`)
- `"error"` (linked from experiment via `"encountered error"`)
- `"fix"` (linked from error via `"fixed by"`, and to experiment via `"applied to rerun"`)

---

## 3. Python Service Interface (for Person 2 in `backend/app/experiments/interface.py`)

```python
from app.experiments import interface

exp = interface.create_experiment(db, payload)
run = await interface.run_experiment(db, exp["id"], approved=False, sync=False)
debug = interface.get_debug_context(db, exp["id"])
recovered = await interface.apply_fix_and_retry(db, exp["id"], fix_id=..., approved=True)
what_if = await interface.rerun_what_if(db, exp["id"], params={...}, auto_run=True)
results = interface.get_results(db, exp["id"])
comparison = interface.compare_experiment(db, what_if["id"])
```

---

## 4. Running a Sample Experiment (with `curl` once mounted)

```bash
# 1. Create a workspace (or reuse an existing workspace_id)
WID=$(curl -s -X POST http://127.0.0.1:8000/workspaces \
  -H "Content-Type: application/json" \
  -d '{"name":"Demo Lab"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")

# 2. Create an experiment with an inline CSV dataset
EID=$(curl -s -X POST http://127.0.0.1:8000/experiments \
  -H "Content-Type: application/json" \
  -d "{
    \"workspace_id\": \"$WID\",
    \"title\": \"CPU Linear Mean\",
    \"dataset_refs\": [{\"name\": \"nums.csv\", \"inline_content\": \"v\\n10\\n20\\n30\\n\"}],
    \"files\": {\"main.py\": \"import csv, json, os\\np=json.load(open(os.environ['WEAVE_PARAMS_PATH']))\\nvals=[float(r['v'])*p['scale'] for r in csv.DictReader(open('data/nums.csv'))]\\nmean=sum(vals)/len(vals)\\nopen('metrics.json','w').write(json.dumps({'mean': mean}))\\nprint('mean =', mean)\"},
    \"params\": {\"scale\": 1}
  }" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")

# 3. Execute synchronously (or omit sync for async + /logs/stream)
curl -s -X POST http://127.0.0.1:8000/experiments/$EID/run \
  -H "Content-Type: application/json" -d '{"sync": true}'

# 4. Inspect logs & results
curl -s http://127.0.0.1:8000/experiments/$EID/logs
curl -s http://127.0.0.1:8000/experiments/$EID/results

# 5. Run a what-if experiment (scale=3) and compare
curl -s -X POST http://127.0.0.1:8000/experiments/$EID/rerun \
  -H "Content-Type: application/json" -d '{"params": {"scale": 3}, "auto_run": true, "sync": true}'
```

