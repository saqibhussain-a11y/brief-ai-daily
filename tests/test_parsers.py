import json
from datetime import timedelta

from brief.collectors.anthropic import parse_news_page
from brief.collectors.cisa_kev import parse_kev
from brief.collectors.hf_papers import parse_daily_papers
from brief.collectors.meta_ai import parse_blog_page
from brief.collectors.nvd import cve_to_item
from brief.collectors.rss import parse_feed
from brief.collectors.hackernews import story_to_item
from conftest import NOW, fixture_text


def test_rss_parse_cleans_html_and_skips_undated():
    items = parse_feed(fixture_text("feed.xml").encode(), source="T", section="ai", trusted=True)
    assert len(items) == 1
    assert items[0].snippet == "Hello world" and items[0].published_at.year == 2026


def test_anthropic_scrape_fixture():
    items = parse_news_page(fixture_text("anthropic_news.html"))
    assert len(items) == 2 and all(i.url.startswith("https://www.anthropic.com/news/") for i in items)
    assert all(i.date_only and i.title and i.snippet for i in items)


def test_meta_scrape_fixture():
    items = parse_blog_page(fixture_text("meta_blog.html"))
    assert len(items) >= 2
    assert all(i.url.startswith("https://ai.meta.com/blog/") and i.published_at.year == 2026 for i in items)
    assert not any(i.title.startswith("Read ") for i in items)


def test_kev_only_recent_and_always_critical():
    data = json.loads(fixture_text("kev.json"))
    newest = data["vulnerabilities"][0]["dateAdded"]
    since = NOW.replace(year=int(newest[:4]), month=int(newest[5:7]), day=int(newest[8:]))
    items = parse_kev(data, "CISA KEV", since)
    assert 1 <= len(items) < len(data["vulnerabilities"])
    assert all(i.kev and i.severity == "critical" and i.cve_id for i in items)


def test_nvd_new_vs_updated_and_cvss():
    data = json.loads(fixture_text("nvd.json"))
    start = NOW - timedelta(hours=24)
    new, old = (cve_to_item(v["cve"], "NVD", start) for v in data["vulnerabilities"])
    assert new.cvss == 9.8 and new.severity == "critical" and not new.is_update
    assert old.is_update and old.cvss == 5.0 and old.published_at.year == 2026


def test_hf_papers_min_upvotes():
    data = json.loads(fixture_text("hf_daily_papers.json"))
    all_items = parse_daily_papers(data, "HF", 0)
    assert len(all_items) == 3 and all(i.url.startswith("https://arxiv.org/abs/") for i in all_items)
    assert parse_daily_papers(data, "HF", 10**6) == []


def test_hn_story_filters():
    story = {"id": 1, "type": "story", "title": "A", "url": "https://x.com/a", "score": 120, "time": 1766200000}
    item = story_to_item(story, "HN", 50)
    assert item and [l.name for l in item.links] == ["HN", "HN discussion"]
    assert story_to_item({**story, "score": 10}, "HN", 50) is None
    assert story_to_item({**story, "type": "job"}, "HN", 50) is None
