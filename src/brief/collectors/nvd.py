"""NVD CVE API 2.0: CVEs modified in the window, paginated, with rate-limit backoff."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

from ..models import Item
from ..urlnorm import make_id
from .base import Collector, clean_text

log = logging.getLogger(__name__)
API = "https://services.nvd.nist.gov/rest/json/cves/2.0"
PAGE = 2000


def _parse_dt(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


def best_cvss(metrics: dict[str, Any]) -> tuple[float | None, str | None]:
    for key in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
        for m in metrics.get(key, []):
            data = m.get("cvssData", {})
            if "baseScore" in data:
                sev = data.get("baseSeverity") or m.get("baseSeverity")
                return float(data["baseScore"]), (sev or "").lower() or None
    return None, None


def cve_to_item(cve: dict[str, Any], source: str, window_start: datetime) -> Item:
    cve_id = cve["id"]
    desc = next((d["value"] for d in cve.get("descriptions", []) if d.get("lang") == "en"), "")
    published, modified = _parse_dt(cve["published"]), _parse_dt(cve["lastModified"])
    is_new = published >= window_start
    score, severity = best_cvss(cve.get("metrics", {}))
    url = f"https://nvd.nist.gov/vuln/detail/{cve_id}"
    return Item(
        id=make_id(url), title=f"{cve_id}: {clean_text(desc, 110)}", url=url, source=source,
        section="security", published_at=published if is_new else modified,
        snippet=clean_text(desc, 700), cvss=score, cve_id=cve_id, severity=severity, is_update=not is_new,
    )


class NvdCollector(Collector):
    def _page(self, params: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        for attempt in range(5):
            resp = self.session.get(API, params=params, headers=headers)
            if resp.status_code in (403, 429, 503):  # NVD signals rate limiting with 403
                wait = float(resp.headers.get("Retry-After", 6 * (attempt + 1)))
                log.warning("NVD rate-limited (%s), sleeping %.0fs", resp.status_code, wait)
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
        raise RuntimeError("NVD still rate-limiting after 5 attempts")

    def fetch(self) -> list[Item]:
        key = self.ctx.cfg.nvd_api_key
        headers = {"apiKey": key} if key else {}
        delay = 0.7 if key else 6.5  # 50 req/30s with a key, 5 req/30s without
        fmt = "%Y-%m-%dT%H:%M:%S.000"
        params: dict[str, Any] = {
            "lastModStartDate": self.window.start.strftime(fmt),
            "lastModEndDate": self.window.end.strftime(fmt),
            "resultsPerPage": PAGE, "startIndex": 0,
        }
        items: list[Item] = []
        while True:
            data = self._page(params, headers)
            items += [cve_to_item(v["cve"], self.name, self.window.start) for v in data.get("vulnerabilities", [])]
            params["startIndex"] += data.get("resultsPerPage", PAGE)
            if params["startIndex"] >= data.get("totalResults", 0):
                return items
            time.sleep(delay)
