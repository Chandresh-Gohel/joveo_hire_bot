"""Pydantic models for the final brief. Everything the UI/API returns goes through here."""
from __future__ import annotations
from typing import Any, Literal
from pydantic import BaseModel, Field


Confidence = Literal["High", "Medium", "Low"]
Outlook = Literal["Favourable", "Competitive", "Hard to fill"]


class Insight(BaseModel):
    text: str = Field(description="One finding, specific, with numbers where possible")
    confidence: Confidence
    posting_count: int = Field(ge=0, description="How many postings back this insight")
    reason: str = Field(default="", description="One line why this confidence")


class Compensation(BaseModel):
    currency: str = "INR"
    period: str = "annual"
    median: float | None = None
    p25: float | None = None
    p75: float | None = None
    disclosure_rate: float = 0.0
    posting_count: int = 0


class SkillStat(BaseModel):
    skill: str
    posting_count: int = 0
    share: float = 0.0  # 0..1, counted once per posting
    confidence: Confidence = "Low"


class EmployerStat(BaseModel):
    employer: str
    posting_count: int = 0
    share: float = 0.0


class DemandStats(BaseModel):
    total_postings: int = 0
    unique_employers: int = 0
    posted_last_7d: int = 0
    posted_last_14d: int = 0
    posted_last_30d: int = 0
    dated_postings: int = 0
    work_modes: dict[str, int] = Field(default_factory=dict)
    seniority_mix: dict[str, int] = Field(default_factory=dict)
    top_titles: list[str] = Field(default_factory=list)


class SamplePosting(BaseModel):
    title: str = ""
    company: str = ""
    location: str = ""
    url: str = ""
    posted_at: str = ""
    source: str = ""


class MarketBrief(BaseModel):
    role: str
    location: str
    summary: str = Field(description="3-4 sentences on the market, with volume, pay and skills")
    insights: list[Insight] = Field(default_factory=list)
    recommended_title: str = ""
    salary_band: str = ""
    top_skills: list[str] = Field(default_factory=list)
    compensation: Compensation = Field(default_factory=Compensation)
    hiring_outlook: Outlook = "Competitive"
    outlook_reason: str = ""
    questions_asked: list[str] = Field(default_factory=list)
    answers_given: dict[str, str] = Field(default_factory=dict)
    postings_analyzed: int = 0
    assumptions: list[str] = Field(default_factory=list)
    top_employers: list[str] = Field(default_factory=list)
    # richer, real-world sections (defaults keep LLM output backwards compatible)
    skills_breakdown: list[SkillStat] = Field(default_factory=list)
    employer_breakdown: list[EmployerStat] = Field(default_factory=list)
    demand: DemandStats = Field(default_factory=DemandStats)
    recommendations: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    sample_postings: list[SamplePosting] = Field(default_factory=list)
