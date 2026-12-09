# Local development

## Change the database schema

Supabase CLI owns the database schema. [`20261202163248_create_reports.sql`](../supabase/migrations/20261202163248_create_reports.sql) creates the reports table. [`20261205081551_checkpoints.sql`](../supabase/migrations/20261205081551_checkpoints.sql) creates the LangGraph checkpoint tables and records package migration versions 0 through 9. The project pins `langgraph-checkpoint-postgres` to version 3.2.1 to match that schema. Do not apply table changes through the SQL Editor; that would bypass migration history.

Install the CLI dependency from the project root with `bun install --frozen-lockfile`. For each later schema change:

```bash
bunx supabase start
bunx supabase migration new describe_change
# Edit the new SQL file in supabase/migrations/.
bunx supabase migration up
```

`db reset` deletes **local** Supabase data and reapplies all migrations. It does not reset the hosted project unless you add `--remote`. When local verification is complete, connect the CLI to the hosted project and preview the pending changes:

```bash
bunx supabase login
bunx supabase link --project-ref <project-ref>
bunx supabase migration list --remote
bunx supabase db push --dry-run --remote
bunx supabase db push --remote
```

Get the project ref from the Supabase Dashboard URL. Login and linking are one-time steps for each developer checkout. The CLI tracks applied migrations in `supabase_migrations.schema_migrations`; commit each migration file to Git. To reverse a hosted schema change, create a new migration with the corrective SQL. Do not use `db reset --remote` for rollback. Run `bunx supabase stop` when you finish using the local Supabase stack. The app's `dev.sh` continues to use the hosted Supabase project specified in `.env`.

## Run locally

The local app runs in Docker. You need Docker with Compose and the API keys listed below. The API container uses uv, and the frontend container uses Bun and Node.js. You can also install dependencies on Windows for Cursor; those are separate from the container dependencies.

Apply the `reports` and `checkpoints` migrations to the database you use before starting the API. The commands are in **Change the database schema** above. `bunx supabase start` and `bunx supabase migration up` affect only the local Supabase stack.

### Run the local stack with Compose

1. Copy `.env.example` to `.env`. Set the required API keys, Supabase values, and `DATABASE_URL`. Apply the database migrations first.

2. Start the separate frontend, API, Redis, and Bifrost containers:

   ```powershell
   docker compose up --build
   ```

3. Open `http://127.0.0.1:3000` for the frontend, `http://127.0.0.1:8000/docs` for the API, and `http://127.0.0.1:8080` for Bifrost. Edit frontend or Python source files on the host. Next.js and Uvicorn reload the changes inside their containers.

4. Press Ctrl+C to stop the foreground services. Run `docker compose down` to remove the stopped containers and network. Docker keeps the `api_venv` and `frontend_node_modules` named volumes for later starts.

Compose gives the containers a shared network. The API reaches Redis at `redis:6379` and can reach Bifrost at `http://bifrost:8080`. The browser reaches each service through its published host port. Bifrost settings persist in `data/bifrost/`, which Git ignores. The agent calls model providers through Bifrost when `BIFROST_ENABLED=true`. Redis still starts when `CACHE_ENABLED=false`, but the graph skips its cache nodes.

If you change `.env`, recreate the affected container. For API settings, run `docker compose up -d --force-recreate --no-deps api` while the stack is up. If you change a Dockerfile, run `docker compose up --build` again.

If the API container cannot reach a hosted Supabase database over IPv6, set `DATABASE_URL` to the project's **Session pooler** connection string from Supabase Dashboard → Connect. Use port 5432 and require SSL. Recreate the API container after changing `.env`. Keep the database password out of Git.

Compose mounts project source files into the API and frontend containers. Separate Docker named volumes hold their Linux `.venv/` and `node_modules/` folders. Docker stores these volumes outside the project directory and scopes their names to this Compose project. The host `.venv/` and `frontend/node_modules/` folders are for Windows tooling and are ignored by Git.

For Cursor on Windows, install host dependencies only if you want local code completion and an interpreter. From the project root in Git Bash, run `uv sync --frozen`. For frontend packages, run `cd frontend && bun install --frozen-lockfile`. These commands use disk space and package installation time. They do not change the Docker named volumes. In Cursor, select `.venv/Scripts/python.exe` as the Python interpreter. If the project folder previously held Linux dependencies, remove those host folders before installing Windows packages.

You can also start the stack from Git Bash with `bash dev.sh`. The script runs `docker compose up --build`.

### Add dependencies

For container development, run package commands inside the containers. The package files and lockfiles update in the project:

```powershell
docker compose exec api uv add <python-package>
docker compose exec frontend bun add <node-package>
```

Commit `pyproject.toml` with `uv.lock`, or `frontend/package.json` with `frontend/bun.lock`, after adding a package.

### Run the graph from the API container

Set `question` in [`agent.py`](../src/deep_research_agent/agent/agent.py). The runner does not accept a command-line question yet. Then run:

```powershell
docker compose exec api uv run python -m deep_research_agent.agent.agent
```

On success, read `src/deep_research_agent/output/research_report.md` and check the recipient mailbox. The email contains formatted HTML and a `research_report.md` attachment. The terminal shows `Cache: hit` for a reused report and `Cache: stored` for a newly researched report.

### Use the local API

Compose starts the API at `http://127.0.0.1:8000`.

In a second terminal, submit a question:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/research -ContentType application/json -Body '{"question":"What is LangGraph?"}'
```

`POST /research` runs the full graph. It can call paid APIs and overwrite the local report file. It sends an email when `send_email` is `true`, the default. Set `send_email` to `false` to skip report emails and error notices. A completed response contains `status: "completed"`, the report UUID in `id`, and a `report` object with `title` and Markdown `content`. A blocked report returns `status: "blocked"` and no report. A failed run returns `status: "failed"`; it includes the report only if email delivery failed after the report was produced. Open `http://127.0.0.1:8000/docs` for the API form.

`POST /research/stream` accepts the same JSON body and streams node start and finish events as newline-delimited JSON. The frontend uses this endpoint to show live progress. Both endpoints accept `bypass_cache`, which defaults to `false`, and `send_email`, which defaults to `true`.

`GET /reports` returns the 20 most recent report IDs, questions, titles, and creation times. `GET /reports/{id}` returns one report with its Markdown content. `DELETE /reports/{id}` removes one saved row and returns HTTP 204. The sidebar uses these routes to list, open, and delete reports.

### Run the frontend

Compose starts the frontend at `http://127.0.0.1:3000`.

Open `http://localhost:3000`. The site starts in dark mode; use the navigation toggle for light mode. The left panel holds the question, options, and recent research from Supabase. Select a recent question to load its saved report. Hover over a recent report to reveal its delete button. Confirm to remove that row from Supabase. Deleting a row does not remove its local Markdown file or Redis cache entry; a cache hit can still return the report until its 30-minute expiry. Enter another question to start new research. Select **Bypass cache** for a fresh run without Redis reads or writes. Clear **Email me the report** to skip email for that run. The question field becomes read-only while the graph runs. The center panel shows the report and a Thinking Orb during research. The right panel shows each node's state, repeat count, and report status. Select **Export .md** to download a local copy. Press Ctrl+C to stop the frontend.

Compose sets `NEXT_PUBLIC_API_URL` to `http://127.0.0.1:8000`. To use a different backend in Compose, change that value in [`compose.yaml`](../compose.yaml) and recreate the frontend container. For a frontend started outside Compose, copy [`frontend/.env.example`](../frontend/.env.example) to `frontend/.env.local` and set `NEXT_PUBLIC_API_URL`. Next.js embeds this value at build time.

To export the frontend as a static web app, run `docker compose exec frontend bun run build`. Next.js writes the site to `frontend/out`. Serve that folder with a static file server. The browser still needs access to the FastAPI backend. Set `FRONTEND_ORIGINS` in the backend `.env` to the static site's origin so the browser may call the API.

### Environment variables

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Direct report synthesis, prompt rewriting, and question embeddings when Bifrost is disabled. |
| `GOOGLE_API_KEY` | Direct quality and safety decisions when Bifrost is disabled. |
| `TAVILY_API_KEY` | Web search and page extraction. |
| `RESEND_API_KEY` | Email delivery. |
| `RECEPIENT_EMAIL` | Email recipient. This spelling matches the current code. |
| `MAX_SEARCH_RESULTS` | Tavily results per research pass. |
| `REDIS_URL` | Redis connection for semantic caching. |
| `CACHE_ENABLED` | Set to `false` to skip cache lookup and storage for all runs. Defaults to `true`. |
| `BIFROST_ENABLED` | Set to `true` to send chat, classifier, and embedding calls through the local Bifrost container. Defaults to `false`. |
| `BIFROST_VIRTUAL_KEY` | Gateway virtual key required when `BIFROST_ENABLED=true`. Keep it private. |
| `BIFROST_SETUP_TOKEN` | One-time Bifrost dashboard setup token. It is not the agent's virtual key. |
| `SUPABASE_URL` | Supabase project URL used by the backend. |
| `SUPABASE_SECRET_KEY` | Server-only key for saving and reading reports. Never expose it in the frontend. |
| `DATABASE_URL` | PostgreSQL connection string used by the LangGraph checkpointer. Required by the API and command-line runner. |
| `FRONTEND_ORIGINS` | Comma-separated browser origins allowed to call the API. Defaults to local port 3000. |
| `LANGSMITH_TRACING` | Set to `true` to record traces. |
| `LANGSMITH_API_KEY` | LangSmith authentication. |
| `LANGSMITH_PROJECT` | LangSmith project name. |
| `LANGSMITH_ENDPOINT` | LangSmith API endpoint. |

Keep `.env` private.

When Bifrost is enabled, the API sends `ChatOpenAI` and `OpenAIEmbeddings` to `http://bifrost:8080/langchain`. `GoogleGenAIClassifier` uses `http://bifrost:8080/genai_passthrough` because it calls Gemini's Decisions API. Configure access to `gpt-6-luna`, `gemini-decision-1`, and OpenAI's `text-embedding-3-small` in Bifrost. The embedding request uses the explicit model name `openai/text-embedding-3-small` so Bifrost can select its provider. When Bifrost is disabled, the clients use their direct provider connections. The cache makes embedding calls only when `CACHE_ENABLED=true` and the run does not bypass the cache.

### Inspect Redis

Run these commands from the project root:

```powershell
docker compose exec redis redis-cli PING
docker compose exec redis redis-cli DBSIZE
docker compose exec redis redis-cli --scan
docker compose exec redis redis-cli FT._LIST
docker compose exec redis redis-cli FT.INFO deep-research-reports
```

`PING` should return `PONG`. `FT.INFO` shows the index's `num_docs` count. Entries expire after 30 minutes. Redis writes its append-only files under `data/redis/`. That folder stays on the host after `docker compose down` and is ignored by Git. When `CACHE_ENABLED=false`, the agent does not write new cache entries.
