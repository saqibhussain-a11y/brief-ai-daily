"""Anthropic has no RSS feed (all candidate URLs 404), so scrape the news index page."""
from __future__ import annotations

from bs4 import BeautifulSoup

from ..models import Item
from ..urlnorm import make_id
from .base import Collector, clean_text, parse_date_only

BASE = "https://www.anthropic.com"


def parse_news_page(html_text: str, source: str = "Anthropic") -> list[Item]:
    soup = BeautifulSoup(html_text, "html.parser")
    items: dict[str, Item] = {}
    for a in soup.select('a[href^="/news/"]'):
        h3 = a.find("h3")
        if not h3:
            continue
        # Walk up until the enclosing card contains a <time> element.
        row, time_tag = a.parent, None
        for _ in range(5):
            if row is None:
                break
            time_tag = row.find("time")
            if time_tag:
                break
            row = row.parent
        when = parse_date_only(time_tag.get_text()) if time_tag else None
        if not when:
            continue
        url = BASE + a["href"]
        p = row.find("p") if row else None
        items[url] = Item(
            id=make_id(url), title=clean_text(h3.get_text(), 300), url=url, source=source,
            section="ai", published_at=when, snippet=clean_text(p.get_text() if p else ""),
            date_only=True, trusted=True,
        )
    return list(items.values())


class AnthropicCollector(Collector):
    def fetch(self) -> list[Item]:
        items = parse_news_page(self.get(self.conf["url"]).text, self.name)
        if not items:
            raise ValueError("no articles parsed: page layout may have changed")
        return items
