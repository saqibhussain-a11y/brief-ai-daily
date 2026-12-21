"""Hacker News top stories via the Firebase API."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from ..models import Item, SourceLink
from ..urlnorm import make_id
from .base import Collector, clean_text

log = logging.getLogger(__name__)
API = "https://hacker-news.firebaseio.com/v0"


def story_to_item(story: dict[str, Any], source: str, min_score: int) -> Item | None:
    if not story or story.get("type") != "story" or story.get("dead") or story.get("deleted"):
        return None
    score = int(story.get("score", 0))
    if score < min_score or not story.get("title"):
        return None
    discussion = f"https://news.ycombinator.com/item?id={story['id']}"
    url = story.get("url") or discussion
    links = [SourceLink(source, url)]
    if url != discussion:
        links.append(SourceLink("HN discussion", discussion))
    return Item(
        id=make_id(url), title=clean_text(story["title"], 300), url=url, source=source, section="ai",
        published_at=datetime.fromtimestamp(story["time"], tz=timezone.utc),
        snippet=clean_text(story.get("text")), score=score, links=links,
    )


class HackerNewsCollector(Collector):
    def _story(self, sid: int) -> dict[str, Any] | None:
        try:
            return self.get(f"{API}/item/{sid}.json").json()
        except Exception as exc:  # one bad story must not sink the source
            log.debug("HN item %s failed: %s", sid, exc)
            return None

    def fetch(self) -> list[Item]:
        ids = self.get(f"{API}/topstories.json").json()[: int(self.conf.get("top_n", 150))]
        with ThreadPoolExecutor(max_workers=12) as pool:
            stories = list(pool.map(self._story, ids))
        if not any(stories):
            raise ValueError("could not fetch any HN story")
        min_score = int(self.conf.get("min_score", 50))
        items = (story_to_item(s, self.name, min_score) for s in stories if s)
        return [i for i in items if i]
