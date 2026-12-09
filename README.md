# Deep Research Agent

Deep Research Agent is a local LangGraph app. It searches the web for a question, reads sources, writes a cited Markdown report, and checks the report's quality and safety. It saves approved reports in Supabase and a local file. Email delivery is optional. Redis can reuse a recent approved report for a similar question.

## Workflow

![Research agent workflow](assets/diagrams/agent-workflow.svg)

The graph researches the question and improves its search prompt when report quality is low. New reports pass quality and safety checks before saving. A cache hit reuses an earlier approved report. See [architecture](docs/architecture.md) for the nodes and design decisions.

## Quick start

You need Docker with Compose, a Supabase project, and the provider keys in [`.env.example`](.env.example).

1. Copy `.env.example` to `.env`. Set the API keys, Supabase values, and `DATABASE_URL`. Set `RECEPIENT_EMAIL` if you want email delivery. The spelling matches the code. Keep `.env` private.
2. Apply the `reports` and `checkpoints` database migrations. Follow [database setup](docs/development.md#change-the-database-schema).
3. Start the local stack:

   ```powershell
   docker compose up --build
   ```

4. Open the [frontend](http://127.0.0.1:3000). The [API docs](http://127.0.0.1:8000/docs) and [Bifrost dashboard](http://127.0.0.1:8080) also run locally.

Press Ctrl+C to stop the stack. Run `docker compose down` to remove its containers and network.

## Run research with Docker Compose

Enter a question in the frontend, or set `question` in [`agent.py`](src/deep_research_agent/agent/agent.py) and run the graph from the API container:

```powershell
docker compose exec api uv run python -m deep_research_agent.agent.agent
```

The command-line runner does not accept a question argument. A successful run writes `src/deep_research_agent/output/research_report.md`. The frontend can also export a report as Markdown.

## Configuration and limits

- The API defaults `send_email` to `true`. Set it to `false` in a request to skip report emails and error notices. Research may call paid provider APIs.
- Set `CACHE_ENABLED=false` to disable Redis caching for all runs. The frontend also has a **Bypass cache** option for one run.
- Set `BIFROST_ENABLED=true` and configure its provider keys and virtual key to route model calls through Bifrost. Search, storage, tracing, and email do not pass through it.
- The frontend can export static files, but it still needs the FastAPI backend.
- The local API has no user authentication. Add authentication and per-user filtering before exposing it publicly.

## Detailed guides

- [Architecture and design decisions](docs/architecture.md)
- [Local development, database changes, API, and troubleshooting](docs/development.md)
- [Observed cache results](docs/performance.md)
