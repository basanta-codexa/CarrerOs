# CareerOS Frontend

React + Vite + TypeScript UI for the CareerOS backend. See the root
`README.md` for the full project overview.

```powershell
npm install
npm run dev      # http://127.0.0.1:5173 (proxies /api to the backend on :8000)
npm run build    # type-check + production build into dist/
npm run lint
```

Start the backend separately (from the repo root):

```powershell
uvicorn app.main:create_app --factory --app-dir backend --reload
```
