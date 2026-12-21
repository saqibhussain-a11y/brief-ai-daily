"""arXiv cs.AI / cs.LG submissions in the window via the arXiv API."""
from __future__ import annotations

import time

import feedparser

from ..models import Item
from ..urlnorm import make_id
from .base import Collector, clean_text
from .rss import entry_datetime

API = "https://export.arxiv.org/api/query"


class ArxivCollector(Collector):
    def fetch(self) -> list[Item]:
        cats = " OR ".join(f"cat:{c}" for c in self.conf.get("categories", ["cs.AI", "cs.LG"]))
        fmt = "%Y%m%d%H%M"
        query = f"({cats}) AND submittedDate:[{self.window.start.strftime(fmt)} TO {self.window.end.strftime(fmt)}]"
        params = {
            "search_query": query, "sortBy": "submittedDate", "sortOrder": "descending",
            "start": 0, "max_results": int(self.conf.get("max_results", 300)),
        }
        for attempt in range(3):  # arXiv asks for polite pacing and sometimes 429s
            resp = self.session.get(API, params=params)
            if resp.status_code == 200:
                break
            time.sleep(3 * (attempt + 1))
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
        items: list[Item] = []
        for e in feed.entries:
            when, url = entry_datetime(e), e.get("link")
            if not (when and url):
                continue
            items.append(
                Item(id=make_id(url), title=clean_text(e.title, 300), url=url, source=self.name,
                     section="ai", published_at=when, snippet=clean_text(e.get("summary"), 800))
            )
        return items
