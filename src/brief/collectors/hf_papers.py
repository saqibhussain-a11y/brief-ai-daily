"""Hugging Face Daily Papers: community upvotes as a popularity signal for arXiv papers."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from ..models import Item
from ..urlnorm import make_id
from .base import Collector, clean_text

API = "https://huggingface.co/api/daily_papers"


def parse_daily_papers(data: list[dict[str, Any]], source: str, min_upvotes: int) -> list[Item]:
    items: list[Item] = []
    for row in data:
        paper = row.get("paper", {})
        pid, upvotes = paper.get("id"), int(paper.get("upvotes") or 0)
        if not pid or upvotes < min_upvotes:
            continue
        url = f"https://arxiv.org/abs/{pid}"
        when = datetime.fromisoformat(row["publishedAt"].replace("Z", "+00:00"))
        items.append(
            Item(id=make_id(url), title=clean_text(row.get("title") or paper.get("title"), 300), url=url,
                 source=source, section="ai", published_at=when,
                 snippet=clean_text(paper.get("summary") or row.get("summary"), 800), score=upvotes)
        )
    return items


class HfPapersCollector(Collector):
    def fetch(self) -> list[Item]:
        data = self.get(API).json()
        return parse_daily_papers(data, self.name, int(self.conf.get("min_upvotes", 5)))
