import json
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from postgrest.exceptions import APIError

from deep_research_agent.agent.graph import open_graph
from deep_research_agent.agent.utils.models import (
    RecentReport,
    ResearchReport,
    ResearchRequest,
    ResearchResponse,
    StoredReport,
)
from deep_research_agent.agent.utils.state import InputState, cache_disabled
from deep_research_agent.reports import delete_report, get_report, list_reports


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with open_graph() as graph:
        app.state.graph = graph
        yield


app = FastAPI(title="Deep Research Agent", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "FRONTEND_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        ).split(",")
        if origin.strip()
    ],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)


def _question(request: ResearchRequest) -> str:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be blank.")
    return question


def _initial_state(question: str, bypass_cache: bool, send_email: bool) -> InputState:
    bypass_cache = bypass_cache or cache_disabled()
    state: InputState = {
        "original_question": question,
        "research_prompt": question,
        "bypass_cache": bypass_cache,
        "send_email": send_email,
    }
    if bypass_cache:
        state["cache_status"] = "bypassed"
    return state


def _response(result: Mapping[str, Any], report_id: UUID) -> ResearchResponse:
    cache_status = result.get("cache_status")
    persisted_id = None if result.get("cache_hit") else str(report_id)
    email_status = result.get("email_status")
    if email_status is None and result.get("send_email") is False:
        email_status = "skipped"

    if result.get("safety_decision") == "UNSAFE":
        return ResearchResponse(
            status="blocked",
            error="Report did not pass the safety check.",
            cache_status=cache_status,
            email_status=email_status,
        )

    if result.get("error_kind"):
        report = None
        if result.get("error_source") == "email_report":
            report = ResearchReport.model_validate(result["final_report"])
        return ResearchResponse(
            id=persisted_id
            if result.get("error_source")
            in ("cache_store", "save_file", "email_report")
            else None,
            status="failed",
            report=report,
            error=f"Research failed in {result['error_source']}.",
            cache_status=cache_status,
            email_status=email_status,
        )

    final_report = result.get("final_report")
    if not final_report or not final_report.get("content"):
        return ResearchResponse(
            status="failed",
            error="No report was produced.",
            cache_status=cache_status,
            email_status=email_status,
        )

    return ResearchResponse(
        id=persisted_id,
        status="completed",
        report=ResearchReport.model_validate(final_report),
        cache_status=cache_status,
        email_status=email_status,
    )


@app.get("/reports", response_model=list[RecentReport])
def recent_reports() -> list[RecentReport]:
    try:
        return [RecentReport.model_validate(row) for row in list_reports()]
    except APIError as error:
        if error.code == "PGRST205":
            raise HTTPException(
                status_code=503,
                detail="Reports table is not set up. Apply the create_reports migration with Supabase CLI.",
            ) from error
        raise


@app.get("/reports/{report_id}", response_model=StoredReport)
def report_by_id(report_id: UUID) -> StoredReport:
    try:
        row = get_report(report_id)
    except APIError as error:
        if error.code == "PGRST205":
            raise HTTPException(
                status_code=503,
                detail="Reports table is not set up. Apply the create_reports migration with Supabase CLI.",
            ) from error
        raise
    if row is None:
        raise HTTPException(status_code=404, detail="Report not found.")
    return StoredReport.model_validate(row)


@app.delete("/reports/{report_id}", status_code=204)
def delete_report_by_id(report_id: UUID) -> Response:
    try:
        deleted = delete_report(report_id)
    except APIError as error:
        if error.code == "PGRST205":
            raise HTTPException(
                status_code=503,
                detail="Reports table is not set up. Apply the create_reports migration with Supabase CLI.",
            ) from error
        raise
    if not deleted:
        raise HTTPException(status_code=404, detail="Report not found.")
    return Response(status_code=204)


@app.post("/research", response_model=ResearchResponse)
async def research(request: ResearchRequest, http_request: Request) -> ResearchResponse:
    question = _question(request)
    initial_state = _initial_state(question, request.bypass_cache, request.send_email)
    report_id = uuid4()
    config = {"configurable": {"thread_id": str(report_id)}}
    result = await http_request.app.state.graph.ainvoke(
        initial_state, config=config, durability="sync"
    )
    return _response(result, report_id)


@app.post("/research/stream")
async def research_stream(
    request: ResearchRequest, http_request: Request
) -> StreamingResponse:
    question = _question(request)
    initial_state = _initial_state(question, request.bypass_cache, request.send_email)
    report_id = uuid4()
    config = {"configurable": {"thread_id": str(report_id)}}

    graph = http_request.app.state.graph

    async def events() -> AsyncIterator[str]:
        async for part in graph.astream(
            initial_state,
            config=config,
            stream_mode="tasks",
            version="v2",
            durability="sync",
        ):
            if part["type"] != "tasks" or part["ns"]:
                continue

            task = part["data"]
            node = task["name"]
            if node.startswith("__"):
                continue

            if "input" in task:
                status = "running"
            else:
                status = "failed" if task["error"] else "completed"

            yield json.dumps({"type": "node", "node": node, "status": status}) + "\n"

        snapshot = await graph.aget_state(config)
        yield (
            json.dumps(
                {
                    "type": "result",
                    "data": _response(snapshot.values, report_id).model_dump(),
                }
            )
            + "\n"
        )

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache"},
    )
