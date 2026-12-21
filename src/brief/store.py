"""Persist the daily brief and maintain data/index.json."""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import ROOT
from .models import DailyBrief

log = logging.getLogger(__name__)
DEFAULT_DATA_DIR = ROOT / "data"
DAY_FILE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")


def _atomic_write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def is_empty(brief: DailyBrief) -> bool:
    return not brief.ai.items and not brief.security.items


def _existing_has_items(path: Path) -> bool:
    try:
        data = json.loads(path.read_text())
        return bool(data.get("ai", {}).get("items") or data.get("security", {}).get("items"))
    except (OSError, ValueError):
        return False


def rebuild_index(data_dir: Path) -> list[str]:
    """Regenerate index.json from the day files on disk (newest first). Self-healing."""
    dates = sorted((p.stem for p in data_dir.glob("*.json") if DAY_FILE.match(p.name)), reverse=True)
    _atomic_write(data_dir / "index.json", {
        "dates": dates, "latest": dates[0] if dates else None,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    return dates


def save_brief(brief: DailyBrief, data_dir: Path = DEFAULT_DATA_DIR) -> Path | None:
    """Write data/YYYY-MM-DD.json and refresh the index.

    Never replaces an existing day that has items with an empty result. Returns the path
    written, or None if the write was skipped for that reason.
    """
    path = data_dir / f"{brief.date}.json"
    if is_empty(brief) and _existing_has_items(path):
        log.warning("empty result for %s: keeping the existing file untouched", brief.date)
        return None
    _atomic_write(path, brief.to_dict())
    dates = rebuild_index(data_dir)
    log.info("saved %s (%d AI, %d security items); index has %d dates", path.name,
             len(brief.ai.items), len(brief.security.items), len(dates))
    return path
