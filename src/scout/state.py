"""Typed graph state. Keep this as the single source of truth."""
from __future__ import annotations
import operator
from typing import Annotated, Any, TypedDict


class Posting(TypedDict, total=False):
    title: str
    company: str
    location: str
    salary_min: float | None
    salary_max: float | None
    salary_period: str
    currency: str
    description: str
    url: str
    posted_at: str
    source: str


class SearchPlan(TypedDict, total=False):
    title_variants: list[str]
    location_query: str
    country: str
    seniority: str
    work_mode: str
    target_count: int
    date_range: str


class ScoutState(TypedDict, total=False):
    # intake
    role: str
    location: str
    details: dict[str, Any]  # seniority, work_mode, currency
    user_id: str

    # clarity routing
    needs_clarification: bool
    clarification_questions: list[str]
    clarification_answers: Annotated[dict[str, str], lambda a, b: {**a, **b}]

    # search plan + second pause
    search_plan: SearchPlan
    plan_feedback: str
    plan_approved: bool

    # fetching + retry loop
    postings: list[Posting]
    fetch_attempt: int
    enough_postings: bool
    fetch_notes: Annotated[list[str], operator.add]

    # analysis (Send fan-out writes here)
    batch_summaries: Annotated[list[dict[str, Any]], operator.add]
    batch_input: list[Posting]  # transient, used by Send workers

    # output
    brief_json: dict[str, Any]
    brief_markdown: str
    assumptions: Annotated[list[str], operator.add]
