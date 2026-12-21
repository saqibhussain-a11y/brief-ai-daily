from brief.processing import dedupe
from conftest import mk


def test_same_url_different_tracking_merges_and_keeps_both_links():
    a = mk("Model X launched", "https://e.com/post?utm_source=hn", source="Hacker News", score=300)
    b = mk("Model X launched", "https://www.e.com/post/", source="OpenAI", trusted=True)
    out = dedupe([a, b])
    assert len(out) == 1
    assert out[0].source == "OpenAI" and out[0].trusted and out[0].score == 300
    assert {l.name for l in out[0].links} == {"Hacker News", "OpenAI"}


def test_fuzzy_title_merge_across_sources():
    a = mk("Anthropic releases Claude 5.5 with improved coding", "https://a.com/1", source="BlogA")
    b = mk("Anthropic releases Claude 5.5, with improved coding!", "https://b.com/2", source="HN", score=100)
    out = dedupe([a, b])
    assert len(out) == 1 and len(out[0].links) == 2 and out[0].score == 100


def test_different_stories_not_merged():
    a = mk("OpenAI launches new image model for developers", "https://a.com/1")
    b = mk("Google DeepMind publishes weather forecasting paper", "https://b.com/2")
    assert len(dedupe([a, b])) == 2


def test_short_titles_never_fuzzy_merged():
    assert len(dedupe([mk("GPT-6", "https://a.com/1"), mk("GPT-6!", "https://b.com/2")])) == 2


def test_cve_items_merge_by_cve_id_and_kev_wins():
    nvd = mk("CVE-2026-1: bug", "https://nvd.nist.gov/vuln/detail/CVE-2026-1", section="security", source="NVD",
             cve_id="CVE-2026-1", cvss=8.1, severity="high")
    kev = mk("CVE-2026-1: Vendor RCE", "https://www.cisa.gov/x", section="security", source="CISA KEV",
             cve_id="CVE-2026-1", kev=True, severity="critical")
    out = dedupe([nvd, kev])
    assert len(out) == 1 and out[0].kev and out[0].severity == "critical" and out[0].cvss == 8.1
    assert len(out[0].links) == 2


def test_similar_titles_with_different_cves_stay_separate():
    t = "In the Linux kernel, the following vulnerability has been resolved: net: fix use after free in foo"
    a = mk(f"CVE-2026-1: {t}", "https://n/1", section="security", cve_id="CVE-2026-1")
    b = mk(f"CVE-2026-2: {t}", "https://n/2", section="security", cve_id="CVE-2026-2")
    assert len(dedupe([a, b])) == 2


def test_sections_are_never_merged():
    a = mk("Same headline about a critical thing", "https://a.com/1", section="ai")
    b = mk("Same headline about a critical thing", "https://b.com/2", section="security")
    assert len(dedupe([a, b])) == 2


def test_versions_in_titles_prevent_fuzzy_merge():
    a = mk("Introducing GPT-5.1 Codex for developers worldwide", "https://a.com/1")
    b = mk("Introducing GPT-5.2 Codex for developers worldwide", "https://b.com/2")
    assert len(dedupe([a, b])) == 2
