"""Entry point: python -m brief.main [--date YYYY-MM-DD] [--dry-run] [--no-llm]."""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .collectors import Context, Window, collect_all
from .config import Config, load_config
from .http import make_session
from .llm import LLMClient, get_client
from .models import DailyBrief, Item, SectionBrief, iso
from .processing import process
from .store import DEFAULT_DATA_DIR, save_brief
from .summarize import heuristic_section, summarize_section

log = logging.getLogger("brief")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="brief", description="Build the daily AI + security brief.")
    p.add_argument("--date", help="Brief date YYYY-MM-DD (window ends 02:00 UTC that day). Default: now.")
    p.add_argument("--dry-run", action="store_true", help="Full pipeline with --no-llm; prints a report, writes nothing.")
    p.add_argument("--no-llm", action="store_true", help="Skip the LLM: heuristic ranking, empty summaries, JSON is written.")
    p.add_argument("--window-hours", type=int, help="Override the window length (testing).")
    p.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Where to write the JSON files.")
    p.add_argument("--config", help="Path to config.yaml")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def make_window(date: str | None, hours: int) -> Window:
    end = (datetime.strptime(date, "%Y-%m-%d").replace(hour=2, tzinfo=timezone.utc) if date
           else datetime.now(timezone.utc).replace(microsecond=0))
    return Window(end - timedelta(hours=hours), end)


def summarize_all(cfg: Config, sections: dict[str, list[Item]], use_llm: bool,
                  status: dict) -> tuple[dict[str, SectionBrief], LLMClient | None]:
    """LLM path with graceful degradation to heuristics; records LLM health in source_status."""
    if not use_llm:
        return {k: heuristic_section(v) for k, v in sections.items()}, None
    try:
        client = get_client(cfg)
    except Exception as exc:
        log.error("LLM unavailable, falling back to heuristics: %s", exc)
        status["llm"] = {"name": "LLM summaries", "section": "all", "ok": False, "count": 0, "optional": False,
                         "error": str(exc)[:300]}
        return {k: heuristic_section(v) for k, v in sections.items()}, None
    briefs = {k: summarize_section(client, k, v, cfg) for k, v in sections.items()}
    u = client.usage
    log.info("LLM usage: %d calls, %d input tokens, %d output tokens (%s/%s)",
             u.calls, u.input_tokens, u.output_tokens, client.provider, client.model)
    wanted = sum(len(v) for v in sections.values())
    summarized = sum(1 for b in briefs.values() for i in b.items if i.summary)
    ok = summarized > 0 or wanted == 0
    status["llm"] = {"name": "LLM summaries", "section": "all", "ok": ok, "count": summarized, "optional": False,
                     **({} if ok else {"error": "model output unusable; showing heuristic ranking only"})}
    return briefs, client


def log_report(brief: DailyBrief) -> None:
    for name in ("ai", "security"):
        sec: SectionBrief = getattr(brief, name)
        log.info("=== %s: %d items, top picks %s ===", name.upper(), len(sec.items), sec.top_picks)
        for i in sec.items[:10]:
            tags = " ".join(filter(None, [i.severity and i.severity.upper(), "KEV" if i.kev else "", i.category]))
            log.info("  %-24s %s  (%d link%s)", tags[:24], i.title[:80], len(i.sources), "" if len(i.sources) == 1 else "s")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    cfg = load_config(args.config)
    window = make_window(args.date, args.window_hours or cfg.window_hours)
    log.info("window %s -> %s", iso(window.start), iso(window.end))

    items, status = collect_all(Context(make_session(cfg), cfg, window))
    if not items:
        log.error("nothing could be collected from any source")
        return 1
    sections = process(items, cfg, window)

    use_llm = not (args.no_llm or args.dry_run)
    briefs, client = summarize_all(cfg, sections, use_llm, status)
    brief = DailyBrief(
        date=window.end.strftime("%Y-%m-%d"), generated_at=iso(datetime.now(timezone.utc)),
        window_start=iso(window.start), window_end=iso(window.end),
        provider=client.provider if client else None, model=client.model if client else None,
        source_status=status, ai=briefs["ai"], security=briefs["security"],
    )
    failed = [k for k, v in status.items() if not v["ok"] and not v.get("optional")]
    if failed:
        log.warning("sources failed: %s", ", ".join(failed))

    if args.dry_run:
        log_report(brief)
        log.info("dry run: nothing written")
        return 0
    try:
        path = save_brief(brief, args.data_dir)
    except OSError as exc:
        log.error("could not save brief: %s", exc)
        return 2
    if path is None and not (args.data_dir / f"{brief.date}.json").exists():
        return 2
    log_report(brief)
    return 0


if __name__ == "__main__":
    sys.exit(main())
