import json
import os
from collections.abc import AsyncIterator, Mapping
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from deep_research_agent.agent.graph import graph
from deep_research_agent.agent.utils.models import (
    ResearchReport,
    ResearchRequest,
    ResearchResponse,
)
from deep_research_agent.agent.utils.state import InputState

app = FastAPI(title="Deep Research Agent")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in os.getenv(
            "FRONTEND_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        ).split(",")
        if origin.strip()
    ],
    allow_methods=["POST"],
    allow_headers=["Content-Type"],
)


def _question(request: ResearchRequest) -> str:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be blank.")
    return question


def _initial_state(
    question: str, bypass_cache: bool, send_email: bool
) -> InputState:
    return {
        "original_question": question,
        "research_prompt": question,
        "bypass_cache": bypass_cache,
        "send_email": send_email,
    }


def _response(result: Mapping[str, Any]) -> ResearchResponse:
    cache_status = result.get("cache_status")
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
        status="completed",
        report=ResearchReport.model_validate(final_report),
        cache_status=cache_status,
        email_status=email_status,
    )


@app.post("/research", response_model=ResearchResponse)
async def research(request: ResearchRequest) -> ResearchResponse:
    question = _question(request)
    initial_state = _initial_state(question, request.bypass_cache, request.send_email)
    config = {"configurable": {"thread_id": str(uuid4())}}
    result = await graph.ainvoke(initial_state, config=config)
    return _response(result)


@app.post("/research/stream")
async def research_stream(request: ResearchRequest) -> StreamingResponse:
    question = _question(request)
    initial_state = _initial_state(question, request.bypass_cache, request.send_email)
    config = {"configurable": {"thread_id": str(uuid4())}}

    async def events() -> AsyncIterator[str]:
        async for part in graph.astream(
            initial_state, config=config, stream_mode="tasks", version="v2"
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
        yield json.dumps(
            {"type": "result", "data": _response(snapshot.values).model_dump()}
        ) + "\n"

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache"},
    )
