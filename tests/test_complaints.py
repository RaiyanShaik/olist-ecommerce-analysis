"""Theme rules (artificial example sentences, used only here), their accuracy on the
real comments labelled by the AI assistant, and the exported counts."""

import pandas as pd
import pytest

from complaint_themes import THEMES, themes
from complaints import ORDERS_SQL, add_themes
from config import ROOT, get_engine

EXAMPLES = pd.read_csv(ROOT / "tests/fixtures/complaint_examples.csv").fillna("")


@pytest.mark.parametrize("comment,expected", list(EXAMPLES.itertuples(index=False)))
def test_rules_on_examples(comment, expected):
    assert themes(comment) == set(filter(None, expected.split(";")))


@pytest.fixture(scope="module")
def engine():
    connection = get_engine()
    yield connection
    connection.dispose()


def test_rules_keep_their_checked_accuracy(engine):
    labels = pd.read_csv(ROOT / "docs/results/complaint_check_labels.csv").fillna("")
    comments = pd.read_sql("SELECT review_id, order_id, review_comment_message AS comment "
                           "FROM raw.order_reviews", engine)
    checked = labels.merge(comments, on=["review_id", "order_id"], validate="one_to_one")
    assert len(checked) == 100
    found = checked["comment"].map(themes)
    truth = checked["themes"].map(lambda t: set(filter(None, t.split(";"))))
    for theme in THEMES:
        said = found.map(lambda s: theme in s)
        real = truth.map(lambda s: theme in s)
        assert (said & real).sum() / said.sum() >= 0.80, theme
        assert (said & real).sum() / real.sum() >= 0.60, theme


def test_exported_counts_match_the_database(engine):
    exported = pd.read_csv(ROOT / "tableau/exports/complaints_by_group.csv")
    one_theme = exported[exported["theme"] == "Missing part"]  # counts repeat on each theme row
    expected = pd.read_sql(
        "SELECT COUNT(review_score) AS reviewed, "
        "COUNT(*) FILTER (WHERE review_score <= 2) AS low FROM analytics.fct_orders "
        "WHERE is_delivered AND days_late IS NOT NULL AND purchased_at >= DATE '2017-01-01'",
        engine).iloc[0]
    assert one_theme["reviewed_orders"].sum() == expected["reviewed"]
    assert one_theme["low_reviews"].sum() == expected["low"]


def test_documented_example_phrases_match_their_theme():
    names = {"Not received": "not_received", "Missing part": "missing_part",
             "Wrong or not as shown": "wrong_or_not_as_shown",
             "Damaged or poor quality": "damaged_or_poor_quality",
             "No help or refund": "no_help_or_refund", "Slow or late": "slow_or_late"}
    rows = [line.split("|") for line in (ROOT / "docs/complaint_themes.md").read_text().splitlines()]
    documented = {r[1].strip(): r[2].strip() for r in rows if len(r) > 2 and r[1].strip() in names}
    assert set(documented) == set(names)
    for theme, phrase in documented.items():
        assert themes(phrase) == {names[theme]}, phrase


def test_documented_shares_match_the_data(engine):
    orders = add_themes(pd.read_sql(ORDERS_SQL, engine))
    written = orders[orders["written"]]
    found = sum(written[theme].astype(int) for theme in THEMES)
    expected = [100 * written[theme].mean() for theme in THEMES]
    expected += [100 * (found == 1).mean(), 100 * (found >= 2).mean(), 100 * (found == 0).mean()]
    text = (ROOT / "docs/complaint_themes.md").read_text()
    assert f"{len(written):,} written" in text
    for share in expected:
        assert f"| {share:.1f}% |" in text
