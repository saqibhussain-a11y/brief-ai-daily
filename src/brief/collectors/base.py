"""Common collector base class and helpers."""
from __future__ import annotations

import html
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import requests
from bs4 import BeautifulSoup

from ..config import Config
from ..models import Item

log = logging.getLogger(__name__)


@dataclass
class Window:
    start: datetime
    end: datetime


@dataclass
class Context:
    session: requests.Session
    cfg: Config
    window: Window


class Collector(ABC):
    """One source. Subclasses implement fetch() and return Items (any age; processing filters)."""

    def __init__(self, key: str, conf: dict[str, Any], ctx: Context, section: str) -> None:
        self.section = section
        self.key = key
        self.conf = conf
        self.ctx = ctx
        self.name: str = conf.get("name", key)
        self.session = ctx.session
        self.window = ctx.window

    @abstractmethod
    def fetch(self) -> list[Item]: ...

    def get(self, url: str, **kwargs: Any) -> requests.Response:
        resp = self.session.get(url, **kwargs)
        resp.raise_for_status()
        return resp


def clean_text(raw: str | None, limit: int = 600) -> str:
    """Strip HTML tags/entities and collapse whitespace, truncating to *limit* chars."""
    if not raw:
        return ""
    text = BeautifulSoup(raw, "html.parser").get_text(" ")
    text = re.sub(r"\s+", " ", html.unescape(text)).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def parse_date_only(text: str, fmts: tuple[str, ...] = ("%b %d, %Y", "%B %d, %Y", "%Y-%m-%d")) -> datetime | None:
    text = text.strip()
    for fmt in fmts:
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None
