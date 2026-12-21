"""Entry point: python -m brief.main [--date YYYY-MM-DD] [--dry-run] [--no-llm]."""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timedelta, timezone

from .collectors import Context, Window, collect_all
from .config import load_config
from .http import make_session
from .processing import process

log = logging.getLogger("brief")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="brief", description="Build the daily AI + security brief.")
    p.add_argument("--date", help="Brief date YYYY-MM-DD (window ends 02:00 UTC that day). Default: now.")
    p.add_argument("--dry-run", action="store_true", help="Full pipeline, heuristics only, writes nothing.")
    p.add_argument("--no-llm", action="store_true", help="Skip the LLM; rank by heuristics and write the JSON.")
    p.add_argument("--window-hours", type=int, help="Override window length (testing).")
    p.add_argument("--config", help="Path to config.yaml")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def make_window(date: str | None, hours: int) -> Window:
    if date:
        end = datetime.strptime(date, "%Y-%m-%d").replace(hour=2, tzinfo=timezone.utc)
    else:
        end = datetime.now(timezone.utc)
    return Window(end - timedelta(hours=hours), end)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    cfg = load_config(args.config)
    window = make_window(args.date, args.window_hours or cfg.window_hours)
    log.info("window %s -> %s", window.start.isoformat(timespec="minutes"), window.end.isoformat(timespec="minutes"))

    items, status = collect_all(Context(make_session(cfg), cfg, window))
    if not items:
        log.error("nothing could be collected from any source")
        return 1
    sections = process(items, cfg, window)

    for name, rows in sections.items():
        print(f"\n=== {name.upper()} ({len(rows)} items) ===")
        for i in rows[:15]:
            extra = " ".join(filter(None, ["KEV" if i.kev else "", f"cvss={i.cvss}" if i.cvss else "",
                                           f"score={i.score}" if i.score is not None else "",
                                           f"+{len(i.links) - 1} links" if len(i.links) > 1 else ""]))
            print(f"{i.priority:6.1f}  [{i.source}] {i.title[:88]}  {extra}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
