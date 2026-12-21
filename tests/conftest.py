from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from brief.collectors.base import Window
from brief.config import load_config
from brief.models import Item

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 21, 2, 0, tzinfo=timezone.utc)


@pytest.fixture
def window() -> Window:
    return Window(NOW - timedelta(hours=24), NOW)


@pytest.fixture
def cfg():
    return load_config()


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text()


def mk(title: str, url: str, *, hours_ago: float = 1, source: str = "Src", section: str = "ai", **kw) -> Item:
    return Item(id=url[-8:], title=title, url=url, source=source, section=section,  # type: ignore[arg-type]
                published_at=NOW - timedelta(hours=hours_ago), **kw)
