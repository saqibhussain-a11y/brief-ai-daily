"""Window filter, URL dedupe, fuzzy title merge, heuristic pre-filter, ranking and caps."""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from datetime import timedelta
from typing import Any, Iterable
from urllib.parse import urlsplit

from rapidfuzz import fuzz

from .collectors.base import Window
from .config import Config
from .models import Item, SourceLink
from .urlnorm import normalize_url

log = logging.getLogger(__name__)
SEV_RANK = {"low": 1, "medium": 2, "moderate": 2, "high": 3, "critical": 4}
CLOCK_SKEW = timedelta(minutes=10)
MIN_FUZZY_TITLE_LEN = 20

__all__ = ["normalize_url", "in_window", "filter_window", "dedupe", "prefilter", "rank", "process"]


# ---------------------------------------------------------------- window
def in_window(item: Item, window: Window) -> bool:
    """True if the item falls in [start, end]. Date-only sources are compared by calendar day."""
    if item.date_only:
        return window.start.date() <= item.published_at.date() <= window.end.date()
    return window.start <= item.published_at <= window.end + CLOCK_SKEW


def filter_window(items: Iterable[Item], window: Window) -> list[Item]:
    return [i for i in items if in_window(i, window)]


# ---------------------------------------------------------------- dedupe
def _title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", title.lower()).strip()


def _numbers(title_key: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", title_key))


def merge_items(a: Item, b: Item) -> Item:
    """Merge b into a copy of the better primary, keeping every source link."""
    primary, other = (a, b) if (a.trusted, -a.published_at.timestamp()) >= (b.trusted, -b.published_at.timestamp()) else (b, a)
    seen = {(l.name, normalize_url(l.url)) for l in primary.links}
    links = list(primary.links) + [l for l in other.links if (l.name, normalize_url(l.url)) not in seen]
    sev = max((s for s in (primary.severity, other.severity) if s), key=lambda s: SEV_RANK.get(s, 0), default=None)
    return Item(
        id=primary.id, title=primary.title, url=primary.url, source=primary.source, section=primary.section,
        published_at=min(a.published_at, b.published_at),
        snippet=max(primary.snippet, other.snippet, key=len),
        score=max((s for s in (a.score, b.score) if s is not None), default=None),
        cvss=max((c for c in (a.cvss, b.cvss) if c is not None), default=None),
        cve_id=primary.cve_id or other.cve_id, kev=a.kev or b.kev,
        severity="critical" if (a.kev or b.kev) else sev,
        date_only=primary.date_only and other.date_only, is_update=primary.is_update and other.is_update,
        trusted=a.trusted or b.trusted, links=links,
    )


def dedupe(items: Iterable[Item], title_threshold: int = 88) -> list[Item]:
    """Merge by CVE id / normalized URL first, then by fuzzy title similarity (same section)."""
    by_key: dict[tuple[str, str], Item] = {}
    for item in items:
        key = (item.section, item.cve_id or normalize_url(item.url))
        by_key[key] = merge_items(by_key[key], item) if key in by_key else item
    merged = list(by_key.values())

    out: list[Item] = []
    keys: list[str] = []
    for item in merged:
        tk = _title_key(item.title)
        match = None
        if not item.cve_id and len(tk) >= MIN_FUZZY_TITLE_LEN:
            for idx, other in enumerate(out):
                if other.section == item.section and not other.cve_id and len(keys[idx]) >= MIN_FUZZY_TITLE_LEN \
                        and _numbers(tk) == _numbers(keys[idx]) \
                        and fuzz.token_sort_ratio(tk, keys[idx]) >= title_threshold:
                    match = idx
                    break
        if match is None:
            out.append(item)
            keys.append(tk)
        else:
            out[match] = merge_items(out[match], item)
    return out


# ---------------------------------------------------------------- pre-filter
def _kw_hits(text: str, keywords: list[str]) -> int:
    text = text.lower()
    hits = 0
    for kw in keywords:
        if len(kw) <= 3:
            hits += bool(re.search(rf"\b{re.escape(kw)}\b", text))
        else:
            hits += kw in text
    return hits


def _is_arxiv(item: Item) -> bool:
    return urlsplit(item.url).netloc.endswith("arxiv.org")


def _keep_ai(item: Item, f: dict[str, Any]) -> bool:
    text = f"{item.title} {item.snippet}"
    if item.trusted:
        return True
    if _is_arxiv(item):
        return item.score is not None or _kw_hits(text, f.get("arxiv_keywords", [])) > 0
    return _kw_hits(text, f.get("ai_keywords", [])) > 0


def _keep_security(item: Item, cfg: Config) -> bool:
    if item.kev or item.trusted:
        return True
    min_cvss = float(cfg.sources.get("security", {}).get("nvd", {}).get("min_cvss", 7.0))
    min_sev = SEV_RANK[cfg.sources.get("security", {}).get("github_advisories", {}).get("min_severity", "high")]
    if item.cvss is not None and item.cvss >= min_cvss:
        return True
    return SEV_RANK.get(item.severity or "", 0) >= min_sev


def prefilter(items: Iterable[Item], cfg: Config) -> list[Item]:
    return [i for i in items if (_keep_ai(i, cfg.filters) if i.section == "ai" else _keep_security(i, cfg))]


# ---------------------------------------------------------------- ranking
def priority(item: Item, cfg: Config, now_ts: float) -> float:
    extra_sources = (len(item.links) - 1) * 8
    age_h = max(0.0, (now_ts - item.published_at.timestamp()) / 3600)
    recency = max(0.0, 10 - age_h / 2.4)
    if item.section == "ai":
        text = f"{item.title} {item.snippet}"
        base = 50 if item.trusted else 0
        base += min(40, (item.score or 0) / (10 if not _is_arxiv(item) else 1))
        base += 3 * _kw_hits(text, cfg.filters.get("ai_keywords", []))
        return base + extra_sources + recency
    if item.kev:
        return 100 + extra_sources
    base = 55 if item.trusted else 0
    base += (item.cvss or 0) * 6
    base += {"critical": 20, "high": 10}.get(item.severity or "", 0)
    base -= 20 if item.is_update else 0
    return base + extra_sources + recency


def rank(items: list[Item], cfg: Config, now_ts: float) -> list[Item]:
    for i in items:
        i.priority = round(priority(i, cfg, now_ts), 2)
    return sorted(items, key=lambda i: i.priority, reverse=True)


# ---------------------------------------------------------------- orchestration
def process(items: list[Item], cfg: Config, window: Window) -> dict[str, list[Item]]:
    """Full cheap pipeline. Returns capped, ranked items per section."""
    windowed = filter_window(items, window)
    deduped = dedupe(windowed, float(cfg.filters.get("dedupe_title_threshold", 88)))
    kept = prefilter(deduped, cfg)
    log.info("processing: %d collected -> %d in window -> %d deduped -> %d after pre-filter",
             len(items), len(windowed), len(deduped), len(kept))

    now_ts = window.end.timestamp()
    out: dict[str, list[Item]] = {}
    caps = {"ai": int(cfg.limits.get("ai_items_to_llm", 80)), "security": int(cfg.limits.get("security_items_to_llm", 60))}
    for section in ("ai", "security"):
        ranked = rank([i for i in kept if i.section == section], cfg, now_ts)
        if section == "ai":  # arXiv is high-volume: cap it separately so it cannot crowd out news
            max_arxiv, n = int(cfg.filters.get("arxiv_max_items", 30)), 0
            capped = []
            for i in ranked:
                if _is_arxiv(i):
                    n += 1
                    if n > max_arxiv:
                        continue
                capped.append(i)
            ranked = capped
        out[section] = ranked[: caps[section]]
        log.info("section %-8s %d items go forward (cap %d)", section, len(out[section]), caps[section])
    return out
