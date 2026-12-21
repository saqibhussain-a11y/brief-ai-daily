"""r/MachineLearning via the public JSON endpoint. Frequently 403s from cloud IPs."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..models import Item, SourceLink
from ..urlnorm import make_id
from .base import Collector, clean_text


def parse_listing(data: dict[str, Any], source: str, min_score: int) -> list[Item]:
    items: list[Item] = []
    for child in data["data"]["children"]:
        d = child["data"]
        if d.get("stickied") or int(d.get("score", 0)) < min_score:
            continue
        permalink = "https://www.reddit.com" + d["permalink"]
        url = permalink if d.get("is_self") else d["url"]
        links = [SourceLink(source, url)]
        if url != permalink:
            links.append(SourceLink("Reddit discussion", permalink))
        items.append(
            Item(id=make_id(url), title=clean_text(d["title"], 300), url=url, source=source, section="ai",
                 published_at=datetime.fromtimestamp(d["created_utc"], tz=timezone.utc),
                 snippet=clean_text(d.get("selftext")), score=int(d["score"]), links=links)
        )
    return items


class RedditCollector(Collector):
    def fetch(self) -> list[Item]:
        sub = self.conf.get("subreddit", "MachineLearning")
        resp = self.session.get(f"https://www.reddit.com/r/{sub}/top.json",
                                params={"t": "day", "limit": 50}, headers={"Accept": "application/json"})
        resp.raise_for_status()
        if "json" not in resp.headers.get("content-type", ""):
            raise ValueError(f"Reddit returned non-JSON ({resp.headers.get('content-type')}): likely blocked")
        return parse_listing(resp.json(), self.name, int(self.conf.get("min_score", 50)))
