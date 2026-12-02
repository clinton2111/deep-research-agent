from typing import Literal

from pydantic import BaseModel, Field


class ResearchReport(BaseModel):
    """Structured report returned by the synthesis model."""

    title: str = Field(description="A descriptive title for the research report")
    content: str = Field(
        description="The Markdown report body, including citations and sources"
    )


class ResearchRequest(BaseModel):
    question: str = Field(min_length=1)
    bypass_cache: bool = False
    send_email: bool = True


class ResearchResponse(BaseModel):
    id: str | None = None
    status: Literal["completed", "failed", "blocked"]
    report: ResearchReport | None = None
    error: str | None = None
    cache_status: str | None = None
    email_status: str | None = None


class RecentReport(BaseModel):
    id: str
    question: str
    title: str
    created_at: str


class StoredReport(RecentReport):
    content: str
