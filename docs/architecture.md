# Architecture

## Local system and Bifrost

![Hand-drawn local system and Bifrost flow](../assets/diagrams/local-bifrost-flow.svg)

When `BIFROST_ENABLED=true`, the agent sends model calls through Bifrost. Bifrost uses its configured provider keys and records the calls in its dashboard. Tavily, Redis, Supabase, LangSmith, and Resend do not pass through Bifrost. When the flag is `false`, the agent calls OpenAI and Gemini directly. `CACHE_ENABLED=false` or the request's **Bypass cache** option skips Redis and cache embedding calls.

## Workflow

![Hand-drawn research agent workflow](../assets/diagrams/agent-workflow.svg)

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

[`cache.py`](../src/deep_research_agent/agent/utils/cache.py) uses `RedisSemanticCache` with OpenAI `text-embedding-3-small`. The library compares question meaning; the project does not implement its own similarity calculation. The distance threshold is `0.1`. Cached reports expire after `1800` seconds, or 30 minutes.

A hit skips search, extraction, synthesis, quality control, the safety check, and the Supabase save. It still embeds the new question and writes the Markdown file. It sends email only when selected. Only reports marked `GOOD` and `SAFE` enter the cache after they are saved in Supabase. A hit reuses both earlier decisions. It does not check whether the report answers every detail of the new question.

The frontend's **Bypass cache** checkbox skips both Redis lookup and storage for that run. The graph still performs research, quality control, and safety checks before saving or emailing the report.

Set `CACHE_ENABLED=false` in the backend `.env` to turn off Redis caching for all runs. Restart the backend after changing it. The graph skips both cache nodes and reports `cache_status: "bypassed"`. The request-level checkbox still works when caching is enabled.

The Redis index is named `deep-research-reports`. The cache uses `deep-research-report` as the stable identifier required by `RedisSemanticCache`. Entries can be reused across separate graph runs until they expire. Clear entries created before the safety check, or wait for their 30-minute expiry. Cache hits skip both quality control and safety checks.

### Limit report length before the decision API

The synthesis prompt asks for a report body of at most **3,000 characters**, including Markdown, citations, and Sources. The quality node also counts the body with Python `len()`. If the body exceeds 3,000 characters, it marks the report `BAD` before calling the Google decision API. It does not truncate the report. The rewrite node receives the measured length and asks for a more focused search query. A report that remains too long after the retry limit goes to the error node.

### Check safety before side effects

A new report that passes quality control goes through `safety_check` before entering the cache. It uses the same Google decision API as `quality_control`, in a separate call. An `UNSAFE` decision ends the graph before caching, saving to Supabase, writing a file, or sending an email. The check looks for actionable instructions for harmful, illegal, or dangerous activity. It allows informational discussion of those topics. Cached reports do not repeat the safety decision.

### Use one local MCP server for file and email actions

[`mcp_server.py`](../src/deep_research_agent/mcp_server.py) provides `save_text` and `send_email`. The FastMCP client imports the server in-process, so the local graph does not need a separate MCP server process.

`save_text` writes `src/deep_research_agent/output/research_report.md`. Each successful run replaces that file. When email is selected, `send_email` renders the Markdown as HTML through MarkdownIt and sends a Markdown attachment through Resend. It builds the attachment from the report content; it does not read the saved file. The error node reuses the email tool without an attachment when email is selected.

### Keep completed reports in Supabase

Each run already has a random UUID thread ID. For a new report, the `save_report` node uses that UUID as the primary key and upserts the row. The primary key provides the UUID lookup index. A separate index on `created_at` supports the recent research list. A cache hit reuses an existing report and does not create another row with its new thread ID.

The row also stores the original question, report title, Markdown content, and creation time. FastAPI reads the 20 most recent rows without loading every report body. When you select one in the left sidebar, the frontend requests its full content by UUID. New reports appear in the list after a run. Redis remains the 30-minute reuse cache. Supabase save happens before cache storage, the local file, and optional email steps. A database error uses the graph's error route.

The current app is single-user. The frontend never receives the Supabase secret key. FastAPI and the graph use it on the server. The reports table has Row Level Security enabled with no browser access policy. The local FastAPI read routes have no user authentication. Add authentication and per-user filtering before exposing this API publicly.

### Use one error route

LangGraph node error handlers route node exceptions to `handle_error`. The quality retry limit also routes there. The state records the error source and message. When email is off, the error node does not send a notice. If sending the report email fails, the error node records that failure and does not try to send a second email through the same path. If a failure notice cannot be sent, the node records a known MCP delivery error in `email_error`. An unexpected error inside `handle_error` still stops the run.

### Keep tracing and checkpoints separate from the cache

When enabled, LangSmith records the graph run and its nodes. The runner also prints node progress, total duration, the question, cache result, report title, quality decision, and email status.

The graph uses `AsyncPostgresSaver` with a new UUID thread ID for each command-line run or API request. It saves checkpoints in PostgreSQL before the next node starts. FastAPI keeps the checkpointer connection open for its lifetime; the command-line runner opens one for its run. The Supabase migration creates the checkpoint tables, so the app does not call the package's schema-changing `setup()` method. Redis is separate and can hold cached reports across runs. The app does not yet expose a way to resume an interrupted run by thread ID.
