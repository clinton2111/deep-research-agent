from uuid import uuid4

from fastapi import FastAPI, HTTPException

from deep_research_agent.agent.graph import graph
from deep_research_agent.agent.utils.models import (
    ResearchReport,
    ResearchRequest,
    ResearchResponse,
)
from deep_research_agent.agent.utils.state import InputState

app = FastAPI(title="Deep Research Agent")


@app.post("/research", response_model=ResearchResponse)
async def research(request: ResearchRequest) -> ResearchResponse:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be blank.")

    initial_state: InputState = {
        "original_question": question,
        "research_prompt": question,
    }
    config = {"configurable": {"thread_id": str(uuid4())}}
    result = await graph.ainvoke(initial_state, config=config)

    if result.get("safety_decision") == "UNSAFE":
        return ResearchResponse(
            status="blocked", error="Report did not pass the safety check."
        )

    if result.get("error_kind"):
        report = None
        if result.get("error_source") == "email_report":
            report = ResearchReport.model_validate(result["final_report"])
        return ResearchResponse(
            status="failed",
            report=report,
            error=f"Research failed in {result['error_source']}.",
        )

    final_report = result.get("final_report")
    if not final_report or not final_report.get("content"):
        return ResearchResponse(status="failed", error="No report was produced.")

    return ResearchResponse(
        status="completed",
        report=ResearchReport.model_validate(final_report),
    )
