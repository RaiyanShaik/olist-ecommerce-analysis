"""Rows rearranged for charts must still agree with the exported counts."""

import pandas as pd
import pytest

from build_workbook import BY_NAME, DERIVED, EXPORTS, KINDS, PAGES


def test_new_and_repeat_orders_add_up():
    assert DERIVED["new_repeat"]["orders"].sum() == pd.read_csv(EXPORTS / "growth.csv")["orders"].sum()


def test_split_bars_reach_100_percent():
    assert DERIVED["bad_reviews"]["bad_share"].sum() == pytest.approx(1)
    assert set(DERIVED["bad_reviews"]["order_kind"]) == set(KINDS)
    assert DERIVED["who_was_late"].groupby("region")["late_share"].sum().tolist() == pytest.approx([1] * 6)


def test_100_dots_show_the_repeat_share():
    segments = pd.read_csv(EXPORTS / "customer_segments.csv").set_index("segment")["revenue"]
    dots = (DERIVED["hundred"]["who"] == "Bought again").sum()
    assert len(DERIVED["hundred"]) == 100
    assert dots == pytest.approx(100 * segments["repeat buyer"] / segments.sum(), abs=0.5)


def test_every_page_has_three_charts_at_most():
    for page in PAGES:
        charts = [name for name, *_ in page.charts if not BY_NAME[name].big]
        assert 1 <= len(charts) <= 3, page.name


def test_search_brings_most_new_sellers():
    signed = pd.read_csv(EXPORTS / "channel_funnel.csv").groupby("channel")["signed"].sum()
    assert signed["organic search"] + signed["paid search"] > signed.sum() / 2
