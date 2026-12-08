# Deep Research Agent

Deep Research Agent is a local application built with LangGraph. It takes a question, searches the web, reads source pages, writes a cited Markdown report, checks its quality, and saves it to Supabase and a local Markdown file. Email delivery is optional. It can reuse a recent approved report for a similar question. Use the Next.js frontend, the command line, or the FastAPI endpoint.

The Next.js frontend exports to static files. The FastAPI backend still runs separately.

## Local system and Bifrost

![Hand-drawn local system and Bifrost flow](assets/diagrams/local-bifrost-flow.svg)

When `BIFROST_ENABLED=true`, the agent sends model calls through Bifrost. Bifrost uses its configured provider keys and records the calls in its dashboard. Tavily, Redis, Supabase, LangSmith, and Resend do not pass through Bifrost. When the flag is `false`, the agent calls OpenAI and Gemini directly. `CACHE_ENABLED=false` or the request's **Bypass cache** option skips Redis and cache embedding calls.

## Workflow

![Hand-drawn research agent workflow](assets/diagrams/agent-workflow.svg)

The graph starts with `original_question` and `research_prompt` set to the same text. The original question stays fixed. The research prompt can change after a failed quality check. Nodes share results through a typed state.

### Nodes

| Node | What it does |
| --- | --- |
| `cache_lookup` | Looks for a similar approved report in Redis before research. A hit loads the report into state. |
| `research` | Searches Tavily with the current research prompt and records each prompt tried. |
| `extract` | Extracts Markdown content from the URLs returned by Tavily Search. |
| `synthesis` | Gives the original question and sources to an OpenAI model. It requests a structured title and report body. |
| `quality_control` | Uses a Google decision model to mark the report `GOOD` or `BAD` for the original question. |
| `safety_check` | Uses the same decision API to check a new report before caching, saving, or emailing it. |
| `rewrite_prompt` | Improves the research prompt after a `BAD` decision and increments the retry count. |
| `cache_store` | Stores a `GOOD` and `SAFE` report in Redis after the database save succeeds. |
| `save_report` | Upserts a newly approved report in Supabase under the graph thread UUID. Cache hits skip this node. |
| `save_file` | Calls the MCP `save_text` tool to write the approved report. |
| `email_report` | Calls the MCP `send_email` tool when email is selected. |
| `handle_error` | Handles the quality retry limit and node exceptions. It sends a notice when email is selected and records delivery errors. |

The graph allows **three prompt rewrites**: one initial research pass and up to three more passes. If quality is still `BAD`, `handle_error` sends a notice with the original question and all search prompts tried when email is selected. It does not save or attach that report.

## Design decisions

### Keep the question separate from the search prompt

The agent can change its search prompt to find better sources. It still writes and checks the report against the user's original question. This keeps each retry focused on the request.

### Check the cache before research

[`cache.py`](src/deep_research_agent/agent/utils/cache.py) uses `RedisSemanticCache` with OpenAI `text-embedding-3-small`. The library compares question meaning; the project does not implement its own similarity calculation. The distance threshold is `0.1`. Cached reports expire after `1800` seconds, or 30 minutes.

A hit skips search, extraction, synthesis, quality control, the safety check, and the Supabase save. It still embeds the new question and writes the Markdown file. It sends email only when selected. Only reports marked `GOOD` and `SAFE` enter the cache after they are saved in Supabase. A hit reuses both earlier decisions. It does not check whether the report answers every detail of the new question.

The frontend's **Bypass cache** checkbox skips both Redis lookup and storage for that run. The graph still performs research, quality control, and safety checks before saving or emailing the report.

Set `CACHE_ENABLED=false` in the backend `.env` to turn off Redis caching for all runs. Restart the backend after changing it. The graph skips both cache nodes and reports `cache_status: "bypassed"`. The request-level checkbox still works when caching is enabled.

The Redis index is named `deep-research-reports`. The cache uses `deep-research-report` as the stable identifier required by `RedisSemanticCache`. Entries can be reused across separate graph runs until they expire. Clear entries created before the safety check, or wait for their 30-minute expiry. Cache hits skip both quality control and safety checks.

### Limit report length before the decision API

The synthesis prompt asks for a report body of at most **3,000 characters**, including Markdown, citations, and Sources. The quality node also counts the body with Python `len()`. If the body exceeds 3,000 characters, it marks the report `BAD` before calling the Google decision API. It does not truncate the report. The rewrite node receives the measured length and asks for a more focused search query. A report that remains too long after the retry limit goes to the error node.

### Check safety before side effects

A new report that passes quality control goes through `safety_check` before entering the cache. It uses the same Google decision API as `quality_control`, in a separate call. An `UNSAFE` decision ends the graph before caching, saving to Supabase, writing a file, or sending an email. The check looks for actionable instructions for harmful, illegal, or dangerous activity. It allows informational discussion of those topics. Cached reports do not repeat the safety decision.

### Use one local MCP server for file and email actions

[`mcp_server.py`](src/deep_research_agent/mcp_server.py) provides `save_text` and `send_email`. The FastMCP client imports the server in-process, so the local graph does not need a separate MCP server process.

`save_text` writes `src/deep_research_agent/output/research_report.md`. Each successful run replaces that file. When email is selected, `send_email` renders the Markdown as HTML through MarkdownIt and sends a Markdown attachment through Resend. It builds the attachment from the report content; it does not read the saved file. The error node reuses the email tool without an attachment when email is selected.

### Keep completed reports in Supabase

Each run already has a random UUID thread ID. For a new report, the `save_report` node uses that UUID as the primary key and upserts the row. The primary key provides the UUID lookup index. A separate index on `created_at` supports the recent research list. A cache hit reuses an existing report and does not create another row with its new thread ID.

The row also stores the original question, report title, Markdown content, and creation time. FastAPI reads the 20 most recent rows without loading every report body. When you select one in the left sidebar, the frontend requests its full content by UUID. New reports appear in the list after a run. Redis remains the 30-minute reuse cache. Supabase save happens before cache storage, the local file, and optional email steps. A database error uses the graph's error route.

The current app is single-user. The frontend never receives the Supabase secret key. FastAPI and the graph use it on the server. The reports table has Row Level Security enabled with no browser access policy. The local FastAPI read routes have no user authentication. Add authentication and per-user filtering before exposing this API publicly.

### Change the database schema

Supabase CLI owns the database schema. [`20261202163248_create_reports.sql`](supabase/migrations/20261202163248_create_reports.sql) creates the reports table. [`20261205081551_checkpoints.sql`](supabase/migrations/20261205081551_checkpoints.sql) creates the LangGraph checkpoint tables and records package migration versions 0 through 9. The project pins `langgraph-checkpoint-postgres` to version 3.2.1 to match that schema. Do not apply table changes through the SQL Editor; that would bypass migration history.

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

### Use one error route

LangGraph node error handlers route node exceptions to `handle_error`. The quality retry limit also routes there. The state records the error source and message. When email is off, the error node does not send a notice. If sending the report email fails, the error node records that failure and does not try to send a second email through the same path. If a failure notice cannot be sent, the node records a known MCP delivery error in `email_error`. An unexpected error inside `handle_error` still stops the run.

### Keep tracing and checkpoints separate from the cache

When enabled, LangSmith records the graph run and its nodes. The runner also prints node progress, total duration, the question, cache result, report title, quality decision, and email status.

The graph uses `AsyncPostgresSaver` with a new UUID thread ID for each command-line run or API request. It saves checkpoints in PostgreSQL before the next node starts. FastAPI keeps the checkpointer connection open for its lifetime; the command-line runner opens one for its run. The Supabase migration creates the checkpoint tables, so the app does not call the package's schema-changing `setup()` method. Redis is separate and can hold cached reports across runs. The app does not yet expose a way to resume an interrupted run by thread ID.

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

Set `question` in [`agent.py`](src/deep_research_agent/agent/agent.py). The runner does not accept a command-line question yet. Then run:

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

Compose sets `NEXT_PUBLIC_API_URL` to `http://127.0.0.1:8000`. To use a different backend in Compose, change that value in [`compose.yaml`](compose.yaml) and recreate the frontend container. For a frontend started outside Compose, copy [`frontend/.env.example`](frontend/.env.example) to `frontend/.env.local` and set `NEXT_PUBLIC_API_URL`. Next.js embeds this value at build time.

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

## Observed cache results

Four local runs on 27 November 2026 showed two new reports and two cache hits. These runs predate `safety_check`; current research runs make one more decision API call, while cache hits do not. LangSmith recorded:

| Question | Cache | Latency | Tokens shown | Cost shown |
| --- | --- | ---: | ---: | ---: |
| What is LangGraph? | Stored | 21.55 s | 95.08K | $0.01375 |
| What is LangGraph in simple terms? | Hit | 5.70 s | None | None |
| What is LangGraph used for? | Hit | 6.06 s | None | None |
| How do I install LangGraph? | Stored | 23.65 s | 87.71K | $0.01133 |

The research runs averaged **22.60 seconds**. The hits averaged **5.88 seconds**. In this small sample, a hit took **16.72 seconds less**, a **74% reduction in elapsed time**. These runs do not establish a general performance rate.

The research runs showed **182.79K tokens** and **$0.02508** combined in LangSmith. The hit rows showed no token or cost values. That does not prove hits are free: each hit still embeds its question and sends an email. The table does not separate all provider charges. Use provider billing data to measure monetary savings.


