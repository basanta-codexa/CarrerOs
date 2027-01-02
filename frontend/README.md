# CareerOS Frontend

React + Vite + TypeScript UI for the CareerOS backend. See the root
`README.md` for the full project overview.

```powershell
npm install
npm run dev      # http://127.0.0.1:5173 (proxies /api to the backend on :8000)
npm run build    # type-check + production build into dist/
npm run lint
```

Frontend `VITE_*` variables are read from the repo-root `.env` (see
`.env.example`). In particular, set `VITE_API_TOKEN` to the same value as the
backend's `CAREEROS_API_TOKEN` before building if API token auth is enabled.

Start the backend separately (from the repo root):

```powershell
uvicorn app.main:create_app --factory --app-dir backend --reload
```
