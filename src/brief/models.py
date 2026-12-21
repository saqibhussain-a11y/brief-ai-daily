"""Data models shared across the pipeline."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

Section = Literal["ai", "security"]
SEVERITIES = ("critical", "high", "medium", "low")
AI_CATEGORIES = ("model-launch", "research", "product", "tooling", "policy", "other")
SECURITY_CATEGORIES = ("vulnerability", "exploited", "breach", "malware", "patch", "other")


def iso(dt: datetime) -> str:
    """UTC ISO-8601 with a trailing Z."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class SourceLink:
    name: str
    url: str


@dataclass
class Item:
    """A raw collected item, before LLM enrichment."""

    id: str
    title: str
    url: str
    source: str
    section: Section
    published_at: datetime
    snippet: str = ""
    score: int | None = None          # HN points, Reddit score, HF upvotes
    cvss: float | None = None
    cve_id: str | None = None
    kev: bool = False
    severity: str | None = None       # source-provided severity (GHSA, KEV)
    date_only: bool = False           # source only gives a calendar date
    is_update: bool = False           # NVD: modified in window but published earlier
    trusted: bool = False             # first-party/curated feed: bypasses keyword filter
    links: list[SourceLink] = field(default_factory=list)
    priority: float = 0.0             # heuristic rank, set in processing

    def __post_init__(self) -> None:
        if not self.links:
            self.links = [SourceLink(self.source, self.url)]


@dataclass
class BriefItem:
    """An item as stored in the daily JSON."""

    id: str
    title: str
    url: str
    published_at: str
    section: Section
    sources: list[dict[str, str]]
    snippet: str = ""
    summary: str = ""
    category: str = "other"
    relevance_score: int | None = None
    severity: str | None = None
    why_it_matters: str = ""
    cve_id: str | None = None
    kev: bool = False
    cvss: float | None = None
    score: int | None = None


@dataclass
class SectionBrief:
    overview: str = ""
    top_picks: list[str] = field(default_factory=list)
    items: list[BriefItem] = field(default_factory=list)


@dataclass
class DailyBrief:
    date: str
    generated_at: str
    window_start: str
    window_end: str
    provider: str | None
    model: str | None
    source_status: dict[str, Any]
    ai: SectionBrief
    security: SectionBrief

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
