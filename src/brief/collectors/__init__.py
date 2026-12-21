"""Collector registry and the isolated runner."""
from __future__ import annotations

import logging
import time
from typing import Any

from ..models import Item
from .anthropic import AnthropicCollector
from .arxiv import ArxivCollector
from .base import Collector, Context, Window
from .cisa_kev import CisaKevCollector
from .github_advisories import GithubAdvisoriesCollector
from .hackernews import HackerNewsCollector
from .hf_papers import HfPapersCollector
from .meta_ai import MetaAiCollector
from .nvd import NvdCollector
from .reddit import RedditCollector
from .rss import RssCollector

log = logging.getLogger(__name__)

REGISTRY: dict[str, type[Collector]] = {
    "rss": RssCollector,
    "scrape_anthropic": AnthropicCollector,
    "scrape_meta": MetaAiCollector,
    "hackernews": HackerNewsCollector,
    "arxiv": ArxivCollector,
    "hf_papers": HfPapersCollector,
    "reddit": RedditCollector,
    "nvd": NvdCollector,
    "cisa_kev": CisaKevCollector,
    "github_advisories": GithubAdvisoriesCollector,
}

__all__ = ["Context", "Window", "Collector", "REGISTRY", "collect_all"]


def collect_all(ctx: Context) -> tuple[list[Item], dict[str, Any]]:
    """Run every enabled collector in isolation. Returns (items, source_status)."""
    items: list[Item] = []
    status: dict[str, Any] = {}
    for section in ("ai", "security"):
        for key, conf in ctx.cfg.enabled_sources(section).items():
            optional = bool(conf.get("optional", False))
            started = time.monotonic()
            try:
                collector = REGISTRY[conf["kind"]](key, conf, ctx, section)
                got = collector.fetch()
                status[key] = {"name": collector.name, "section": section, "ok": True, "count": len(got),
                               "optional": optional}
                items += got
                log.info("%-18s ok    %4d items (%.1fs)", key, len(got), time.monotonic() - started)
            except Exception as exc:  # isolation: never let one source break the run
                msg = f"{type(exc).__name__}: {exc}"[:300]
                status[key] = {"name": conf.get("name", key), "section": section, "ok": False, "count": 0,
                               "optional": optional, "error": msg}
                (log.warning if optional else log.error)("%-18s FAILED %s", key, msg)
    return items, status
