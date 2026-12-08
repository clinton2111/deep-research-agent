import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from dotenv import load_dotenv
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.errors import NodeError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from deep_research_agent.agent.utils.nodes import (
    cache_lookup,
    cache_store,
    email_report,
    extract,
    handle_error,
    quality_control,
    research,
    rewrite_prompt,
    safety_check,
    save_file,
    save_report,
    synthesis,
)
from deep_research_agent.agent.utils.state import (
    MAX_RETRIES,
    InputState,
    State,
    cache_disabled,
)

builder = StateGraph(State, input_schema=InputState)


def route_node_error(
    state: State, error: NodeError
) -> Command[Literal["handle_error"]]:
    return Command(
        update={
            "error_kind": "node_exception",
            "error_source": error.node,
            "error_message": f"{type(error.error).__name__}: {error.error}",
        },
        goto="handle_error",
    )


# Nodes
builder.add_node("cache_lookup", cache_lookup, error_handler=route_node_error)
builder.add_node("cache_store", cache_store, error_handler=route_node_error)
builder.add_node("research", research, error_handler=route_node_error)
builder.add_node("extract", extract, error_handler=route_node_error)
builder.add_node("synthesis", synthesis, error_handler=route_node_error)
builder.add_node("quality_control", quality_control, error_handler=route_node_error)
builder.add_node("safety_check", safety_check, error_handler=route_node_error)
builder.add_node("rewrite_prompt", rewrite_prompt, error_handler=route_node_error)
builder.add_node("save_file", save_file, error_handler=route_node_error)
builder.add_node("save_report", save_report, error_handler=route_node_error)
builder.add_node("email_report", email_report, error_handler=route_node_error)
builder.add_node("handle_error", handle_error)


# Edges
def start_route(state: State) -> Literal["cache_lookup", "research"]:
    return (
        "research"
        if state.get("bypass_cache", False) or cache_disabled()
        else "cache_lookup"
    )


def cache_route(state: State) -> Literal["save_file", "research"]:
    return "save_file" if state["cache_hit"] else "research"


def quality_check_route(
    state: State,
) -> Literal["rewrite_prompt", "safety_check", "handle_error"]:
    if state["quality_decision"] == "GOOD":
        return "safety_check"
    if state.get("retry_count", 0) >= MAX_RETRIES:
        return "handle_error"
    return "rewrite_prompt"


def safety_route(state: State) -> Literal["save_report", "__end__"]:
    if state["safety_decision"] != "SAFE":
        return END
    return "save_report"


def save_route(state: State) -> Literal["cache_store", "save_file"]:
    return (
        "save_file"
        if state.get("bypass_cache", False) or cache_disabled()
        else "cache_store"
    )


def email_route(state: State) -> Literal["email_report", "__end__"]:
    return "email_report" if state.get("send_email", True) else END


builder.add_conditional_edges(START, start_route)
builder.add_conditional_edges("cache_lookup", cache_route)
builder.add_edge("research", "extract")
builder.add_edge("extract", "synthesis")
builder.add_edge("synthesis", "quality_control")
builder.add_conditional_edges("quality_control", quality_check_route)
builder.add_conditional_edges("safety_check", safety_route)
builder.add_edge("rewrite_prompt", "research")
builder.add_conditional_edges("save_report", save_route)
builder.add_edge("cache_store", "save_file")
builder.add_conditional_edges("save_file", email_route)
builder.add_edge("email_report", END)
builder.add_edge("handle_error", END)


@asynccontextmanager
async def open_graph() -> AsyncIterator[CompiledStateGraph]:
    """Keep the PostgreSQL checkpointer open while the graph runs."""

    load_dotenv()
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL is required for PostgreSQL checkpointing.")

    # Supabase migrations own the checkpoint tables; setup() would change the schema.
    async with AsyncPostgresSaver.from_conn_string(database_url) as checkpointer:
        yield builder.compile(checkpointer=checkpointer)
