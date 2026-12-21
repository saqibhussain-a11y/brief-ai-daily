import json

import pytest

from brief.llm.base import LLMClient, LLMError, extract_json
from brief.llm.factory import get_client
from brief.summarize import (MalformedOutput, build_prompt, heuristic_section, summarize_section,
                             validate_section_output)
from conftest import mk

IDS = {"a1", "b2", "c3"}


def good(**over):
    base = {"items": [
        {"id": "a1", "relevance_score": 9, "summary": "One. Two.", "category": "model-launch"},
        {"id": "b2", "relevance_score": 4, "summary": "Three. Four.", "category": "research"}],
        "top_picks": ["a1", "b2"], "daily_overview": "Three sentences."}
    base.update(over)
    return base


# ---- validation
def test_valid_output_passes():
    out = validate_section_output(good(), IDS, "ai")
    assert [i.id for i in out.items] == ["a1", "b2"] and out.top_picks == ["a1", "b2"]


def test_unknown_and_duplicate_ids_dropped():
    raw = good()
    raw["items"] += [{"id": "ghost", "relevance_score": 10, "summary": "x"}, {"id": "a1", "relevance_score": 1, "summary": "dup"}]
    raw["top_picks"] = ["ghost", "a1", "a1"]
    out = validate_section_output(raw, IDS, "ai")
    assert [i.id for i in out.items] == ["a1", "b2"] and out.top_picks == ["a1"]
    assert out.items[0].relevance_score == 9  # first occurrence wins


def test_invalid_category_becomes_other_and_score_is_clamped_and_coerced():
    raw = good()
    raw["items"][0].update(category="breakthrough!!", relevance_score="11")
    raw["items"][1].update(relevance_score=7.4)
    out = validate_section_output(raw, IDS, "ai")
    assert out.items[0].category == "other" and out.items[0].relevance_score == 10
    assert out.items[1].relevance_score == 7


def test_security_categories_and_severity_normalised():
    raw = {"items": [{"id": "a1", "relevance_score": 5, "summary": "s", "category": "Exploited", "severity": "SEVERE"},
                     {"id": "b2", "relevance_score": 5, "summary": "s", "category": "model-launch", "severity": "High"}]}
    out = validate_section_output(raw, IDS, "security")
    assert (out.items[0].category, out.items[0].severity) == ("exploited", None)
    assert (out.items[1].category, out.items[1].severity) == ("other", "high")


def test_top_picks_capped_at_five():
    ids = {f"i{n}" for n in range(8)}
    raw = {"items": [{"id": i, "relevance_score": 5, "summary": "s"} for i in ids], "top_picks": sorted(ids)}
    assert len(validate_section_output(raw, ids, "ai").top_picks) == 5


@pytest.mark.parametrize("raw", [{}, {"items": "nope"}, {"items": [{"id": "a1"}]},
                                 {"items": [{"id": "a1", "relevance_score": "high", "summary": "s"}]},
                                 {"items": [{"id": "zzz", "relevance_score": 5, "summary": "s"}]}])
def test_malformed_structures_rejected(raw):
    with pytest.raises(MalformedOutput):
        validate_section_output(raw, IDS, "ai")


def test_extract_json_handles_fences_and_prose():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Here you go: {"a": {"b": 2}} Hope it helps') == {"a": {"b": 2}}
    with pytest.raises(ValueError):
        extract_json("no json at all")
    with pytest.raises(ValueError):
        extract_json("[1, 2]")


# ---- orchestration with a scripted fake client
class FakeClient(LLMClient):
    provider = "fake"

    def __init__(self, replies):
        super().__init__("fake-model")
        self.replies, self.prompts = list(replies), []

    def complete_text(self, system, user):
        self.prompts.append(user)
        self.usage.add(10, 5)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)


def _items():
    return [mk("Model one launched today", "https://e.com/one", trusted=True, source="Lab"),
            mk("Paper two on agents", "https://e.com/two", source="arXiv"),
            mk("Third thing happened", "https://e.com/three", source="HN")]


def _reply_for(items):
    return {"items": [{"id": i.id, "relevance_score": 3 + n, "summary": f"S{n}.", "category": "research",
                       "url": "https://evil.example/hallucinated"} for n, i in enumerate(items)],
            "top_picks": [items[2].id], "daily_overview": "Overview."}


def test_urls_and_sources_come_from_input_not_model(cfg):
    items = _items()
    sec = summarize_section(FakeClient([_reply_for(items)]), "ai", items, cfg)
    assert {b.url for b in sec.items} == {i.url for i in items}
    assert all(s["url"] != "https://evil.example/hallucinated" for b in sec.items for s in b.sources)
    assert sec.items[0].id == items[2].id and sec.top_picks[0] == items[2].id  # ordered by score
    assert sec.overview == "Overview."


def test_retry_once_then_success(cfg):
    items = _items()
    client = FakeClient(["this is not json", _reply_for(items)])
    sec = summarize_section(client, "ai", items, cfg)
    assert len(client.prompts) == 2 and "not valid" in client.prompts[1]
    assert sec.items[0].summary


def test_two_failures_fall_back_to_heuristics(cfg):
    items = _items()
    client = FakeClient(["garbage", '{"items": []}'])
    sec = summarize_section(client, "ai", items, cfg)
    assert len(client.prompts) == 2  # exactly one retry
    assert [b.id for b in sec.items] == [i.id for i in items]  # heuristic order preserved
    assert all(b.summary == "" for b in sec.items) and sec.overview == "" and len(sec.top_picks) == 3


def test_provider_error_does_not_crash_run(cfg):
    sec = summarize_section(FakeClient([LLMError("quota")]), "ai", _items(), cfg)
    assert len(sec.items) == 3 and all(b.summary == "" for b in sec.items)


def test_partial_output_keeps_missing_items(cfg):
    items = _items()
    reply = _reply_for(items)
    reply["items"] = reply["items"][:1]
    sec = summarize_section(FakeClient([reply]), "ai", items, cfg)
    assert len(sec.items) == 3 and sec.items[0].summary and sec.items[-1].summary == ""


def test_kev_is_always_critical_even_if_model_disagrees(cfg):
    kev = mk("CVE-1: bad", "https://nvd/1", section="security", cve_id="CVE-1", kev=True, severity="critical")
    other = mk("CVE-2: meh", "https://nvd/2", section="security", cve_id="CVE-2", cvss=5.0)
    reply = {"items": [{"id": kev.id, "relevance_score": 6, "summary": "s", "category": "exploited", "severity": "low"},
                       {"id": other.id, "relevance_score": 2, "summary": "s", "category": "vulnerability", "severity": "medium"}],
             "top_picks": [kev.id], "daily_overview": "o"}
    sec = summarize_section(FakeClient([reply]), "security", [kev, other], cfg)
    sev = {b.id: b.severity for b in sec.items}
    assert sev[kev.id] == "critical" and sev[other.id] == "medium"


def test_chunking_consolidates_top_picks(cfg):
    cfg.llm["chunk_size"] = 2
    items = _items()
    r1 = {"items": [{"id": i.id, "relevance_score": 5, "summary": "s", "category": "other"} for i in items[:2]],
          "top_picks": [], "daily_overview": "chunk1"}
    r2 = {"items": [{"id": items[2].id, "relevance_score": 9, "summary": "s", "category": "other"}],
          "top_picks": [], "daily_overview": "chunk2"}
    final = {"top_picks": [items[2].id, "ghost"], "daily_overview": "Final."}
    client = FakeClient([r1, r2, final])
    sec = summarize_section(client, "ai", items, cfg)
    assert len(client.prompts) == 3 and sec.overview == "Final." and sec.top_picks[0] == items[2].id


def test_heuristic_section_and_empty_input(cfg):
    sec = heuristic_section(_items())
    assert len(sec.items) == 3 and sec.overview == "" and sec.top_picks == [i.id for i in sec.items]
    assert summarize_section(FakeClient([]), "ai", [], cfg).items == []


def test_prompt_contains_guardrails_and_truncated_snippets():
    items = [mk("T", "https://e.com/x", snippet="z" * 1000)]
    system, user = build_prompt("security", items, snippet_chars=50)
    assert "Never invent" in system and "z" * 51 not in user and "why_it_matters" in user


# ---- factory
def test_factory_errors(cfg):
    cfg.llm_provider, cfg.llm_model = "", ""
    with pytest.raises(LLMError, match="LLM_PROVIDER"):
        get_client(cfg)
    cfg.llm_provider = "groq"
    with pytest.raises(LLMError, match="LLM_MODEL"):
        get_client(cfg)
    cfg.llm_model = "m"
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        get_client(cfg)
    cfg.llm_provider = "nope"
    with pytest.raises(LLMError, match="Unknown"):
        get_client(cfg)
