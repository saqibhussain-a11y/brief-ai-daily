"""Meta AI has no usable feed (/blog/rss/ returns HTML), so scrape the blog index page."""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from ..models import Item
from ..urlnorm import make_id
from .base import Collector, clean_text, parse_date_only

_POST = re.compile(r"^https://ai\.meta\.com/blog/[^/?#]+/?$")
_DATE = re.compile(r"[A-Z][a-z]{2,8} \d{1,2}, \d{4}")


def parse_blog_page(html_text: str, source: str = "Meta AI") -> list[Item]:
    """Meta's class names are obfuscated, so anchor on post URLs and the first date after each."""
    soup = BeautifulSoup(html_text, "html.parser")
    found: dict[str, str] = {}
    for a in soup.find_all("a", href=_POST):
        title = (a.get("aria-label") or a.get_text(" ")).strip()
        title = re.sub(r"^Read\s+", "", title).strip()
        if title and len(title) > len(found.get(a["href"], "")):
            found[a["href"]] = title
    items: list[Item] = []
    for url, title in found.items():
        anchor = soup.find("a", href=url)
        when = None
        for el in anchor.find_all_next(string=_DATE, limit=3) if anchor else []:
            when = parse_date_only(_DATE.search(el).group(0))  # type: ignore[union-attr]
            if when:
                break
        if when:
            items.append(
                Item(id=make_id(url), title=clean_text(title, 300), url=url, source=source,
                     section="ai", published_at=when, date_only=True, trusted=True)
            )
    return items


class MetaAiCollector(Collector):
    def fetch(self) -> list[Item]:
        items = parse_blog_page(self.get(self.conf["url"]).text, self.name)
        if not items:
            raise ValueError("no posts parsed: page layout may have changed")
        return items
