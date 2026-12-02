"""Store and read completed research reports in Supabase."""

import os
from uuid import UUID

from dotenv import load_dotenv

from deep_research_agent.agent.utils.models import ResearchReport
from supabase import Client, create_client

load_dotenv()


def _client() -> Client:
    return create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SECRET_KEY"])


def save_report(report_id: UUID, question: str, report: ResearchReport) -> None:
    """Use the graph thread ID as the stable key for one completed run."""

    _client().table("reports").upsert(
        {
            "id": str(report_id),
            "question": question,
            "title": report.title,
            "content": report.content,
        },
        on_conflict="id",
    ).execute()


def list_reports() -> list[dict[str, str]]:
    response = (
        _client()
        .table("reports")
        .select("id,question,title,created_at")
        .order("created_at", desc=True)
        .limit(20)
        .execute()
    )
    return response.data


def get_report(report_id: UUID) -> dict[str, str] | None:
    response = (
        _client()
        .table("reports")
        .select("id,question,title,content,created_at")
        .eq("id", str(report_id))
        .maybe_single()
        .execute()
    )
    return response.data if response is not None else None


def delete_report(report_id: UUID) -> bool:
    response = (
        _client()
        .table("reports")
        .delete()
        .eq("id", str(report_id))
        .select("id")
        .execute()
    )
    return bool(response.data)
