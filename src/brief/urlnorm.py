"""URL normalization and stable id generation."""
from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {
    "fbclid", "gclid", "mc_cid", "mc_eid", "ref", "ref_src", "ref_url", "source",
    "igshid", "yclid", "_hsenc", "_hsmi", "mkt_tok", "cmpid", "ncid", "feature",
    "output", "s", "spm",
}
_ARXIV = re.compile(r"^(?:www\.)?arxiv\.org$")


def normalize_url(url: str) -> str:
    """Lower-case host, drop fragments, tracking params, trailing slashes and arXiv versions."""
    url = url.strip()
    parts = urlsplit(url)
    scheme = "https" if parts.scheme in ("http", "https", "") else parts.scheme
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path
    if _ARXIV.match(parts.netloc.lower()):
        path = re.sub(r"^/(pdf|html)/", "/abs/", path)
        path = re.sub(r"(\.pdf)$", "", path)
        path = re.sub(r"v\d+$", "", path)
        host = "arxiv.org"
    path = path.rstrip("/") or "/"
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    query.sort()
    return urlunsplit((scheme, host, path, urlencode(query), ""))


def make_id(url: str) -> str:
    """Stable short id derived from the normalized URL."""
    return hashlib.sha1(normalize_url(url).encode()).hexdigest()[:12]
