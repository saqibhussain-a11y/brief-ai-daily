"""Shared HTTP session: User-Agent, default timeout, retry with backoff."""
from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .config import Config


class TimeoutSession(requests.Session):
    """requests.Session that applies a default timeout to every call."""

    def __init__(self, timeout: float) -> None:
        super().__init__()
        self._timeout = timeout

    def request(self, method, url, **kwargs):  # type: ignore[no-untyped-def]
        kwargs.setdefault("timeout", self._timeout)
        return super().request(method, url, **kwargs)


def make_session(cfg: Config) -> requests.Session:
    http = cfg.http
    session = TimeoutSession(float(http.get("timeout", 20)))
    session.headers["User-Agent"] = cfg.user_agent
    retry = Retry(
        total=int(http.get("retries", 3)),
        backoff_factor=float(http.get("backoff", 1.5)),
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_maxsize=32)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session
