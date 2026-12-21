"""Prompting, validation and heuristic fallback for the LLM ranking/summary step."""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .config import Config
from .llm.base import LLMClient
from .models import (AI_CATEGORIES, SECURITY_CATEGORIES, SEVERITIES, BriefItem, Item, SectionBrief, iso)

log = logging.getLogger(__name__)
TOP_N = 5

SYSTEM_PROMPT = """You are an editor producing a daily briefing for a technical reader. \
You rank and summarize news items.

Hard rules:
- Use ONLY the titles and snippets provided. Never invent facts, product names, version numbers, \
benchmarks, CVE details, affected products or attribution. If the snippet is thin, write a shorter, \
more general summary instead of guessing.
- Copy each item's "id" exactly as given. Do not add, drop, rename or merge items. Do not output URLs.
- Respond with a single JSON object and nothing else: no markdown, no code fences, no commentary."""

AI_TASK = """Section: AI news.
For EVERY input item return:
  "id": the input id
  "relevance_score": integer 1-10 (10 = major model launch / breakthrough / industry-shaping news; \
1 = marginal or off-topic)
  "summary": exactly 2 sentences, plain language
  "category": one of {categories}
Also return:
  "top_picks": the {top_n} most important item ids (fewer if fewer items), best first
  "daily_overview": exactly 3 sentences describing the day's most important themes

JSON shape:
{{"items": [{{"id": "...", "relevance_score": 7, "summary": "...", "category": "research"}}],
 "top_picks": ["id1"], "daily_overview": "..."}}"""

SECURITY_TASK = """Section: Security news and vulnerabilities.
For EVERY input item return:
  "id": the input id
  "relevance_score": integer 1-10 (10 = actively exploited / widespread critical impact; \
1 = niche or low impact)
  "summary": exactly 2 sentences, plain language
  "category": one of {categories}
  "severity": one of critical|high|medium|low (items with "kev": true are actively exploited: critical)
  "why_it_matters": one short line on practical impact for defenders
Also return:
  "top_picks": the {top_n} most important item ids (fewer if fewer items), best first
  "daily_overview": exactly 3 sentences describing the day's most important themes

JSON shape:
{{"items": [{{"id": "...", "relevance_score": 8, "summary": "...", "category": "vulnerability", \
"severity": "high", "why_it_matters": "..."}}], "top_picks": ["id1"], "daily_overview": "..."}}"""

CONSOLIDATE_TASK = """Below are the highest-scored items of the day, already summarized. Return JSON:
{{"top_picks": ["id", ...], "daily_overview": "exactly 3 sentences"}}
top_picks: the {top_n} most important ids from this list, best first. Use only this information."""


# ------------------------------------------------------------------ schema
class LLMItem(BaseModel):
    model_config = ConfigDict(extra="ignore")  # extra keys (e.g. a hallucinated "url") are discarded

    id: str
    relevance_score: int = Field(ge=1, le=10)
    summary: str = ""
    category: str = "other"
    severity: str | None = None
    why_it_matters: str = ""

    @field_validator("relevance_score", mode="before")
    @classmethod
    def _score(cls, v: Any) -> int:
        score = round(float(v))  # accepts 7, 7.0, "7"; rejects junk with ValueError
        return max(1, min(10, score))

    @field_validator("summary", "why_it_matters", mode="before")
    @classmethod
    def _text(cls, v: Any) -> str:
        return "" if v is None else str(v).strip()


class LLMSection(BaseModel):
    model_config = ConfigDict(extra="ignore")

    items: list[LLMItem]
    top_picks: list[str] = Field(default_factory=list)
    daily_overview: str = ""


class MalformedOutput(ValueError):
    pass


def validate_section_output(raw: dict[str, Any], valid_ids: set[str], section: str) -> LLMSection:
    """Validate against the schema, then drop unknown/duplicate ids and normalise enums.

    Raises MalformedOutput if the structure is wrong or no valid item survives.
    """
    try:
        parsed = LLMSection.model_validate(raw)
    except ValidationError as exc:
        raise MalformedOutput(f"schema violation: {exc.error_count()} errors, first: {exc.errors()[0]['msg']}") from exc
    categories = AI_CATEGORIES if section == "ai" else SECURITY_CATEGORIES
    seen: set[str] = set()
    items: list[LLMItem] = []
    for it in parsed.items:
        if it.id not in valid_ids or it.id in seen:
            continue
        seen.add(it.id)
        it.category = it.category.strip().lower() if it.category.strip().lower() in categories else "other"
        sev = (it.severity or "").strip().lower()
        it.severity = sev if sev in SEVERITIES else None
        items.append(it)
    if not items:
        raise MalformedOutput("no valid items in model output")
    parsed.items = items
    parsed.top_picks = list(dict.fromkeys(p for p in parsed.top_picks if p in valid_ids))[:TOP_N]
    parsed.daily_overview = parsed.daily_overview.strip()
    return parsed


# ------------------------------------------------------------------ prompt
def item_payload(item: Item, snippet_chars: int) -> dict[str, Any]:
    d: dict[str, Any] = {
        "id": item.id, "title": item.title, "source": ", ".join(dict.fromkeys(l.name for l in item.links)),
        "published": iso(item.published_at), "snippet": item.snippet[:snippet_chars],
    }
    if item.score is not None:
        d["community_score"] = item.score
    if item.section == "security":
        d.update({k: v for k, v in {"cve_id": item.cve_id, "cvss": item.cvss,
                                    "kev": item.kev or None, "source_severity": item.severity}.items() if v})
    return d


def build_prompt(section: str, items: list[Item], snippet_chars: int = 400) -> tuple[str, str]:
    task = AI_TASK if section == "ai" else SECURITY_TASK
    cats = AI_CATEGORIES if section == "ai" else SECURITY_CATEGORIES
    task = task.format(categories="|".join(cats), top_n=TOP_N)
    payload = json.dumps([item_payload(i, snippet_chars) for i in items], ensure_ascii=False)
    return SYSTEM_PROMPT, f"{task}\n\nINPUT ITEMS ({len(items)}):\n{payload}"


# ------------------------------------------------------------------ assembly
def _security_severity(item: Item, llm_sev: str | None) -> str:
    if item.kev:
        return "critical"  # KEV is always critical regardless of what the model says
    if llm_sev:
        return llm_sev
    if item.severity in SEVERITIES:
        return item.severity  # type: ignore[return-value]
    c = item.cvss or 0
    return "critical" if c >= 9 else "high" if c >= 7 else "medium" if c >= 4 else "low"


def to_brief_item(item: Item, llm: LLMItem | None) -> BriefItem:
    """Build the stored item. URLs/sources always come from the input, never from the model."""
    is_sec = item.section == "security"
    heuristic_cat = ("exploited" if item.kev else "vulnerability" if item.cve_id else "other") if is_sec else (
        "research" if "arxiv.org" in item.url else "other")
    return BriefItem(
        id=item.id, title=item.title, url=item.url, published_at=iso(item.published_at), section=item.section,
        sources=[{"name": l.name, "url": l.url} for l in item.links], snippet=item.snippet[:400],
        summary=llm.summary if llm else "", category=llm.category if llm else heuristic_cat,
        relevance_score=llm.relevance_score if llm else None,
        severity=_security_severity(item, llm.severity if llm else None) if is_sec else None,
        why_it_matters=(llm.why_it_matters if llm else "") if is_sec else "",
        cve_id=item.cve_id, kev=item.kev, cvss=item.cvss, score=item.score,
    )


def assemble(items: list[Item], llm_by_id: dict[str, LLMItem], top_picks: list[str], overview: str) -> SectionBrief:
    brief_items = [to_brief_item(i, llm_by_id.get(i.id)) for i in items]
    order = {i.id: n for n, i in enumerate(items)}  # heuristic order from processing.rank
    brief_items.sort(key=lambda b: (-(b.relevance_score or 0), order[b.id]))
    valid = {b.id for b in brief_items}
    picks = [p for p in top_picks if p in valid]
    picks += [b.id for b in brief_items if b.id not in picks]
    return SectionBrief(overview=overview, top_picks=picks[:TOP_N], items=brief_items)


def heuristic_section(items: list[Item]) -> SectionBrief:
    """No-LLM fallback: processing.rank order, empty summaries, top picks = first five."""
    return assemble(items, {}, [], "")


# ------------------------------------------------------------------ LLM calls
def _call_validated(client: LLMClient, system: str, user: str, valid_ids: set[str], section: str) -> LLMSection | None:
    """One call plus a single retry on malformed output. None if both attempts fail."""
    prompt = user
    for attempt in (1, 2):
        try:
            return validate_section_output(client.complete_json(system, prompt), valid_ids, section)
        except (ValueError, MalformedOutput) as exc:  # JSONDecodeError is a ValueError
            log.warning("%s: malformed LLM output (attempt %d/2): %s", section, attempt, exc)
            prompt = user + "\n\nYour previous reply was not valid. Reply with ONLY the JSON object described above."
    return None


def _consolidate(client: LLMClient, section: str, items: list[Item], llm_by_id: dict[str, LLMItem]) -> tuple[list[str], str]:
    """Pick top items and write the overview when the section was processed in several chunks."""
    top = sorted(llm_by_id.values(), key=lambda x: -x.relevance_score)[:25]
    by_id = {i.id: i for i in items}
    listing = json.dumps([{"id": t.id, "title": by_id[t.id].title, "summary": t.summary, "score": t.relevance_score}
                          for t in top], ensure_ascii=False)
    user = CONSOLIDATE_TASK.format(top_n=TOP_N) + f"\n\nITEMS:\n{listing}"
    try:
        data = client.complete_json(SYSTEM_PROMPT, user)
        picks = [p for p in data.get("top_picks", []) if p in llm_by_id][:TOP_N]
        return picks, str(data.get("daily_overview", "")).strip()
    except Exception as exc:
        log.warning("%s: consolidation failed, using computed top picks: %s", section, exc)
        return [], ""


def summarize_section(client: LLMClient, section: str, items: list[Item], cfg: Config) -> SectionBrief:
    """Rank + summarize one section. Never raises: falls back to heuristics per chunk."""
    if not items:
        return SectionBrief()
    chunk_size = max(1, int(cfg.llm.get("chunk_size", 80)))
    snippet_chars = int(cfg.llm.get("summary_snippet_chars", 400))
    pause = float(cfg.llm.get("sleep_between_calls", 0))
    chunks = [items[i : i + chunk_size] for i in range(0, len(items), chunk_size)]
    llm_by_id: dict[str, LLMItem] = {}
    picks: list[str] = []
    overview = ""
    for n, chunk in enumerate(chunks):
        if n and pause:
            time.sleep(pause)
        system, user = build_prompt(section, chunk, snippet_chars)
        try:
            result = _call_validated(client, system, user, {i.id for i in chunk}, section)
        except Exception as exc:  # provider failure (auth, network, quota): keep the run alive
            log.error("%s: LLM call failed, falling back to heuristics for chunk %d: %s", section, n + 1, exc)
            result = None
        if result is None:
            continue
        llm_by_id.update({i.id: i for i in result.items})
        if len(chunks) == 1:
            picks, overview = result.top_picks, result.daily_overview
        elif n == 0:
            overview = result.daily_overview
    if len(chunks) > 1 and llm_by_id:
        if pause:
            time.sleep(pause)
        picks, new_overview = _consolidate(client, section, items, llm_by_id)
        overview = new_overview or overview
    if not llm_by_id:
        log.error("%s: no LLM output usable, using heuristic ordering with empty summaries", section)
    return assemble(items, llm_by_id, picks, overview)
