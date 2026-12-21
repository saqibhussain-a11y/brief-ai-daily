from datetime import timedelta

from brief.processing import filter_window, in_window
from conftest import NOW, mk


def test_inside_and_outside(window):
    assert in_window(mk("a", "https://e.com/1", hours_ago=1), window)
    assert in_window(mk("a", "https://e.com/2", hours_ago=23.9), window)
    assert not in_window(mk("a", "https://e.com/3", hours_ago=24.5), window)


def test_small_clock_skew_tolerated_but_far_future_dropped(window):
    assert in_window(mk("a", "https://e.com/4", hours_ago=-0.05), window)
    assert not in_window(mk("a", "https://e.com/5", hours_ago=-5), window)


def test_date_only_items_use_calendar_day(window):
    # window is Dec 20 02:00 -> Dec 21 02:00; a post dated Dec 20 (midnight) must still count
    day = NOW.replace(hour=0) - timedelta(days=1)
    kept = mk("kev", "https://e.com/6", date_only=True)
    kept.published_at = day
    stale = mk("old", "https://e.com/7", date_only=True)
    stale.published_at = day - timedelta(days=1)
    assert filter_window([kept, stale], window) == [kept]


def test_custom_window_length():
    from brief.collectors.base import Window
    w = Window(NOW - timedelta(hours=48), NOW)
    assert in_window(mk("a", "https://e.com/8", hours_ago=40), w)
