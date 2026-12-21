import json

from brief.models import BriefItem, DailyBrief, SectionBrief
from brief.store import rebuild_index, save_brief


def brief(date="2026-12-21", n=1):
    items = [BriefItem(id=f"i{k}", title="t", url="https://e.com", published_at="2026-12-21T00:00:00Z",
                       section="ai", sources=[{"name": "s", "url": "https://e.com"}]) for k in range(n)]
    return DailyBrief(date, "g", "ws", "we", None, None, {}, SectionBrief(items=items), SectionBrief())


def test_save_writes_day_and_index_newest_first(tmp_path):
    save_brief(brief("2026-12-19"), tmp_path)
    save_brief(brief("2026-12-21"), tmp_path)
    save_brief(brief("2026-12-20"), tmp_path)
    idx = json.loads((tmp_path / "index.json").read_text())
    assert idx["dates"] == ["2026-12-21", "2026-12-20", "2026-12-19"] and idx["latest"] == "2026-12-21"
    day = json.loads((tmp_path / "2026-12-21.json").read_text())
    assert set(day) >= {"date", "generated_at", "window_start", "window_end", "provider", "model",
                        "source_status", "ai", "security"}
    assert set(day["ai"]) == {"overview", "top_picks", "items"}


def test_never_overwrite_existing_day_with_empty_result(tmp_path):
    save_brief(brief(n=2), tmp_path)
    assert save_brief(brief(n=0), tmp_path) is None
    assert len(json.loads((tmp_path / "2026-12-21.json").read_text())["ai"]["items"]) == 2


def test_rerun_with_items_overwrites_and_empty_new_day_is_written(tmp_path):
    save_brief(brief(n=1), tmp_path)
    save_brief(brief(n=3), tmp_path)
    assert len(json.loads((tmp_path / "2026-12-21.json").read_text())["ai"]["items"]) == 3
    assert save_brief(brief("2026-12-22", n=0), tmp_path) is not None


def test_index_ignores_other_json_and_heals(tmp_path):
    (tmp_path / "2026-01-01.json").write_text("{}")
    (tmp_path / "notes.json").write_text("{}")
    assert rebuild_index(tmp_path) == ["2026-01-01"]
