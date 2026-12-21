"""CISA Known Exploited Vulnerabilities: entries added in the window are always critical."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..models import Item, SourceLink
from ..urlnorm import make_id
from .base import Collector, clean_text

FEED = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
CATALOG = "https://www.cisa.gov/known-exploited-vulnerabilities-catalog?search_api_fulltext="


def parse_kev(data: dict[str, Any], source: str, since_date: datetime) -> list[Item]:
    items: list[Item] = []
    for v in data.get("vulnerabilities", []):
        added = datetime.strptime(v["dateAdded"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        if added.date() < since_date.date():
            continue
        cve = v["cveID"]
        url = f"https://nvd.nist.gov/vuln/detail/{cve}"  # same URL as NVD so the two merge
        snippet = f"{v.get('vendorProject', '')} {v.get('product', '')}: {v.get('shortDescription', '')}"
        if v.get("knownRansomwareCampaignUse") == "Known":
            snippet += " Known to be used in ransomware campaigns."
        items.append(
            Item(id=make_id(url), title=f"{cve}: {v.get('vulnerabilityName', '')}", url=url, source=source,
                 section="security", published_at=added, snippet=clean_text(snippet, 700), cve_id=cve,
                 kev=True, severity="critical", date_only=True,
                 links=[SourceLink(source, CATALOG + cve), SourceLink("NVD", url)])
        )
    return items


class CisaKevCollector(Collector):
    def fetch(self) -> list[Item]:
        return parse_kev(self.get(FEED).json(), self.name, self.window.start)
