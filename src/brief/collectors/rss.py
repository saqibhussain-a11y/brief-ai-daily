"""Generic RSS/Atom collector (OpenAI, DeepMind, Hugging Face blog, BleepingComputer, The Hacker News)."""
from __future__ import annotations

import calendar
from datetime import datetime, timezone

import feedparser

from ..models import Item
from ..urlnorm import make_id
from .base import Collector, clean_text


def entry_datetime(entry: feedparser.FeedParserDict) -> datetime | None:
    for attr in ("published_parsed", "updated_parsed"):
        parsed = entry.get(attr)
        if parsed:
            return datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
    return None


def parse_feed(content: bytes, *, source: str, section: str, trusted: bool) -> list[Item]:
    feed = feedparser.parse(content)
    if feed.bozo and not feed.entries:
        raise ValueError(f"unparseable feed: {feed.bozo_exception}")
    items: list[Item] = []
    for e in feed.entries:
        url, title, when = e.get("link"), e.get("title"), entry_datetime(e)
        if not (url and title and when):
            continue
        items.append(
            Item(
                id=make_id(url), title=clean_text(title, 300), url=url, source=source,
                section=section, published_at=when,  # type: ignore[arg-type]
                snippet=clean_text(e.get("summary") or e.get("description")), trusted=trusted,
            )
        )
    return items


class RssCollector(Collector):
    def fetch(self) -> list[Item]:
        resp = self.get(self.conf["url"])
        items = parse_feed(resp.content, source=self.name, section=self.section, trusted=True)
        if not items:
            raise ValueError("feed parsed but contained no usable entries")
        return items
