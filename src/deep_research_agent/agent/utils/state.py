import os
from typing import NotRequired, TypedDict

MAX_RETRIES = 3


def cache_disabled() -> bool:
    return os.getenv("CACHE_ENABLED", "true").strip().lower() == "false"


class SearchResult(TypedDict):
    id: int
    url: str
    title: str
    content: str
    score: float


class SynthesizedReport(TypedDict):
    title: str
    content: str


class InputState(TypedDict):
    original_question: str
    research_prompt: str
    bypass_cache: NotRequired[bool]
    cache_status: NotRequired[str]
    send_email: NotRequired[bool]


class State(InputState):
    """Hold the data shared by research graph nodes.

    Fields:
        original_question: The user's question. Set at the start; read by every node.
        research_prompt: The search query. Set at the start and improved after a retry;
            read by the Research node.
        bypass_cache: Skip Redis lookup and storage for this run when true.
        send_email: Send report or error email when true; default is true.
        cache_hit: Whether the question matched an approved cached report.
        cache_status: Hit, miss, stored, or bypassed for the Redis cache.
        tried_questions: Search questions sent to Tavily, in the order tried.
        search_results: URLs and titles from Tavily Search. Research creates the list;
            Extract fills each result's content; Synthesis reads it.
        synthesized_report: Report written from search results by Synthesis;
            read by Quality Check.
        quality_decision: "good" or "not good". Written by Quality Check;
            read by the conditional edge.
        quality_feedback: Reason for a failed quality check, including length failures.
        safety_decision: Whether the report may be saved and emailed.
        retry_count: Number of completed retries. Updated during the quality loop;
            read by the conditional edge.
        final_report: Report to save and email. Set when quality is good;
            read by the Save and Email nodes.
        email_status: "sent", "failed", or "skipped" after email handling.
        email_error: Error message when email delivery fails; empty on success.
        error_kind: Node exception or quality retry limit.
        error_source: Node that raised an error or reached the retry limit.
        error_message: Reason sent to the general error handler.
    """

    search_results: list[SearchResult]
    cache_hit: bool
    cache_status: str
    tried_questions: list[str]
    synthesized_report: SynthesizedReport
    quality_decision: str
    quality_feedback: str
    safety_decision: str
    retry_count: int
    final_report: SynthesizedReport
    email_status: str
    email_error: str
    error_kind: str
    error_source: str
    error_message: str
