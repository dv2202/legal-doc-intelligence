# Web UI

React + TypeScript (Vite) front end for the prototype. Four screens:

| Screen | Route | What it shows |
| --- | --- | --- |
| Ask | `/#/` | question → cited answer; click a citation to see the quote on its page; "How this was answered" trace (cache, router, metadata filter, gates, hybrid search, citation check, cost) |
| Schema decisions | `/#/schemas` | family templates (written by people), per-type changes proposed by the type agent with proof quotes and test numbers, accepted or rejected by code; before/after the list-field fix |
| Documents | `/#/docs` | one file's stored metadata (value, status, page, layer) next to its text; click a field to highlight its quote |
| Results & scale | `/#/results` | eval numbers against targets, spend by stage, OCR queue, 100,000-file projection |

The org switch in the header sets the `X-Org-Id` header on every request (in production the API gateway sets it from SSO). Hash routing is used because `/schemas`, `/results` and `/doc` are API paths on the same server.

## Run

Production-style (one server):
```bash
cd web && npm install && npm run build      # writes web/dist
cd .. && uv run uvicorn api.app:app --port 8000
open http://localhost:8000                  # restart uvicorn after a new build: dist is mounted at startup
```

Development (hot reload; `/api/*` is proxied to the backend on :8000):
```bash
uv run uvicorn api.app:app --port 8000
cd web && npm run dev                       # http://localhost:5173
```

Mock mode (no backend, no model calls; data are snapshots of the real endpoints):
```bash
cd web && VITE_MOCK=1 npm run dev
```

Deep link that asks straight away: `http://localhost:8000/#/?q=Which%20documents%20mention%20makhana%3F&org=org_b`.

## Files

- `src/api.ts`: typed client for the contract in `../docs/API.md`
- `src/demoQuestions.ts`: the sample-question chips (edit before a demo)
- `src/pages/`: the four screens; `src/components/`: trace timeline, citation drawer, quote highlighting
- `src/mocks/`: snapshots of `/schemas`, `/results`, `/docs/search`, `/doc` and scripted `/ask` answers mirroring real smoke-test runs

Refresh the snapshots with the backend running:
```bash
M=web/src/mocks
curl -s localhost:8000/schemas > $M/schemas.json
curl -s localhost:8000/results > $M/results.json
curl -s -H 'X-Org-Id: org_a' "localhost:8000/docs/search?q=&limit=25" > $M/docs_search.json
```
