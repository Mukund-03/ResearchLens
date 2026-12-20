# ResearchLens frontend

The supported research workspace uses React 19, Vite 8, TypeScript and Tailwind CSS v4. It connects to FastAPI for document ingestion, structured reading, Jina semantic retrieval, Groq grounded answers and evaluation tools. Supabase Auth controls access to the library and workspace.

Copy `.env.example` to `.env` only if no local configuration exists, then set `VITE_API_BASE_URL`, `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY`. All Vite values are public; embedding, generation, database and Storage secrets belong on the backend. See [the project README](../README.md) and [Supabase setup](../docs/deployment/SUPABASE_SETUP.md) for backend and worker configuration.

From this directory:

```powershell
npm install
npm run dev
```

The development application opens at `http://localhost:5173`. Verify changes with:

```powershell
npm test
npm run lint
./node_modules/.bin/tsc.cmd -b --pretty false
npm run build
```

Jina `jina-embeddings-v5-text-small` with 1024 dimensions is the only embedding provider. Missing configuration and upstream failures are reported visibly in the existing ingestion and search flows.
