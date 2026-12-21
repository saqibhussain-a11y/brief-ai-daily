from brief.processing import prefilter, process
from conftest import mk


def test_ai_keyword_filter_applies_only_to_untrusted(cfg):
    kept = prefilter([
        mk("New LLM beats benchmark", "https://a/1", source="Hacker News"),
        mk("Show HN: my todo app", "https://a/2", source="Hacker News"),
        mk("Company picnic photos", "https://a/3", source="Lab blog", trusted=True),
        mk("I waited for the train", "https://a/4", source="Hacker News"),  # "ai" must not match inside "waited"/"train"
    ], cfg)
    assert [i.url for i in kept] == ["https://a/1", "https://a/3"]


def test_arxiv_needs_keyword_or_popularity(cfg):
    kept = prefilter([
        mk("Reasoning in large language model agents", "https://arxiv.org/abs/2612.1"),
        mk("A note on elliptic curves", "https://arxiv.org/abs/2612.2"),
        mk("A note on elliptic curves, but popular", "https://arxiv.org/abs/2612.3", score=40),
    ], cfg)
    assert [i.url[-1] for i in kept] == ["1", "3"]


def test_security_cvss_threshold_and_kev(cfg):
    s = dict(section="security")
    kept = prefilter([
        mk("hi", "https://n/1", cvss=9.0, **s), mk("lo", "https://n/2", cvss=4.0, **s),
        mk("unscored", "https://n/3", **s), mk("kev low", "https://n/4", cvss=3.0, kev=True, **s),
        mk("ghsa high", "https://n/5", severity="high", **s), mk("news", "https://n/6", trusted=True, **s),
    ], cfg)
    assert sorted(i.url[-1] for i in kept) == ["1", "4", "5", "6"]


def test_process_caps_and_ranks(cfg, window):
    cfg.limits["ai_items_to_llm"] = 3
    items = [mk(f"{w} LLM release shipped", f"https://e.com/{n}", score=n, source="HN")
             for n, w in enumerate("Alpha Bravo Charlie Delta Echo Foxtrot Golf Hotel India Juliet".split())]
    out = process(items, cfg, window)
    assert len(out["ai"]) == 3
    assert out["ai"][0].priority >= out["ai"][1].priority >= out["ai"][2].priority
