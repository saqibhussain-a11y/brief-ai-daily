from brief.urlnorm import make_id, normalize_url


def test_strips_tracking_params_and_fragment():
    assert normalize_url("http://www.Example.com/a/?utm_source=x&id=3&fbclid=abc#top") == "https://example.com/a?id=3"


def test_query_order_is_irrelevant():
    assert normalize_url("https://e.com/p?b=2&a=1") == normalize_url("https://e.com/p?a=1&b=2")


def test_trailing_slash_and_root():
    assert normalize_url("https://e.com/x/") == "https://e.com/x"
    assert normalize_url("https://e.com") == "https://e.com/"


def test_arxiv_variants_collapse():
    want = "https://arxiv.org/abs/2612.01234"
    for u in ("http://arxiv.org/abs/2612.01234v2", "https://arxiv.org/pdf/2612.01234v1", "https://www.arxiv.org/pdf/2612.01234.pdf"):
        assert normalize_url(u) == want


def test_id_is_stable_across_equivalent_urls():
    assert make_id("https://e.com/a?utm_medium=x") == make_id("http://www.e.com/a/")
