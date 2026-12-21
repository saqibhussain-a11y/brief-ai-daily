"""GitHub Security Advisories (reviewed) published in the window."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from ..models import Item
from ..urlnorm import make_id
from .base import Collector, clean_text

API = "https://api.github.com/advisories"
MAX_PAGES = 5


def advisory_to_item(adv: dict[str, Any], source: str) -> Item:
    url = adv["html_url"]
    cvss = (adv.get("cvss") or {}).get("score")
    return Item(
        id=make_id(url), title=clean_text(f"{adv.get('cve_id') or adv['ghsa_id']}: {adv['summary']}", 300),
        url=url, source=source, section="security",
        published_at=datetime.fromisoformat(adv["published_at"].replace("Z", "+00:00")),
        snippet=clean_text(adv.get("description"), 700), cvss=float(cvss) if cvss else None,
        cve_id=adv.get("cve_id"), severity=adv.get("severity"),
    )


class GithubAdvisoriesCollector(Collector):
    def fetch(self) -> list[Item]:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if self.ctx.cfg.github_token:
            headers["Authorization"] = f"Bearer {self.ctx.cfg.github_token}"
        params: dict[str, Any] | None = {
            "type": "reviewed", "per_page": 100, "sort": "published", "direction": "desc",
            "published": f">={self.window.start.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        }
        url: str | None = API
        items: list[Item] = []
        for _ in range(MAX_PAGES):
            resp = self.get(url, params=params, headers=headers)
            items += [advisory_to_item(a, self.name) for a in resp.json()]
            url, params = resp.links.get("next", {}).get("url"), None
            if not url:
                break
        return items
