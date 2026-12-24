"""The return model's published numbers, and the rule that it only learns from what was known at the time."""

import re

import pandas as pd
import pytest

from config import ROOT
from modeling import return_model as model

RAW = ROOT / "data/raw/olist/csv"
OUTPUT = (ROOT / "docs/results/return_model.txt").read_text()


def test_every_training_outcome_is_known_before_the_first_test_prediction():
    for window, dates in model.SPLITS.items():
        _, last_training, first_test, _ = map(pd.Timestamp, dates)
        assert last_training + pd.Timedelta(days=model.WAIT + window) <= first_test + pd.Timedelta(days=model.WAIT)


def test_facts_after_day_30_are_hidden_from_the_model():
    row = {"day_0": "2018-01-01", "state": "SP", "order_value": 100.0, "freight_value": 10.0, "items": 1, "sellers": 1,
           "category": "toys", "installments": 1, "payment": "credit_card", "days_late": 5, "review_score": None}
    frame = model.features(pd.DataFrame([row | {"delivery_days": 45, "days_to_next": 60},
                                         row | {"delivery_days": 9, "days_to_next": 12}]))
    assert len(frame) == 1  # the second customer had already come back
    assert (frame["arrival"].iloc[0], frame["delivery_days"].iloc[0], frame["review"].iloc[0]) == ("not yet", 31, "none")


def test_auc_matches_scikit_learn():
    from sklearn.metrics import roc_auc_score
    truth, score = pd.Series([0, 1, 0, 1, 1, 0]).to_numpy(), pd.Series([.1, .4, .4, .8, .2, .3]).to_numpy()
    assert model.auc(truth, score) == pytest.approx(roc_auc_score(truth, score))


def test_the_write_ups_match_the_output():
    found = re.findall(r"test AUC (\S+) \(95% interval (\S+) to (\S+)\)", OUTPUT)
    (logistic, boosting, logistic_180, boosting_180) = [[f"{100 * float(n):.1f}%" for n in row] for row in found]
    case, readme = (ROOT / "docs/CASE_STUDY.md").read_text(), (ROOT / "README.md").read_text()
    for name, row in (("Logistic regression", logistic), ("Gradient boosting", boosting)):
        assert f"| {name} | {row[0]} | {row[1]} to {row[2]} |" in case
    assert f"scored {logistic_180[0]} and {boosting_180[0]}" in case
    assert f"({boosting_180[1]} to {boosting_180[2]})" in case
    whole = [f"{float(n[:-1]):.0f}%" for n in logistic]
    assert f"the right one {whole[0]} of the time" in readme and f"range of {whole[1]} to {whole[2]}" in readme
    assert OUTPUT.count("no better than guessing") == 3 and "): useful" not in OUTPUT
    tenths = pd.read_csv(ROOT / "docs/results/return_model_tenths.csv")
    assert f"{tenths['returned'].sum()} of {tenths['customers'].sum():,} customers came back" in case


@pytest.mark.skipif(not RAW.exists(), reason="raw files not downloaded")
def test_who_came_back_recounted_from_the_original_files():
    orders = pd.read_csv(RAW / "olist_orders_dataset.csv", parse_dates=["order_purchase_timestamp"])
    orders = orders[~orders["order_status"].isin(["canceled", "unavailable"])]
    orders = orders.merge(pd.read_csv(RAW / "olist_customers_dataset.csv"), on="customer_id")
    orders["day"] = orders["order_purchase_timestamp"].dt.normalize()
    first = orders.groupby("customer_unique_id")["day"].min().rename("first")
    orders = orders.join(first, on="customer_unique_id")
    gap = (orders["day"] - orders["first"]).dt.days
    following = gap[gap > 0].groupby(orders["customer_unique_id"]).min().reindex(first.index)
    for window, dates in model.SPLITS.items():
        for start, end in (dates[:2], dates[2:]):
            here = first.between(start, end) & ~(following <= 30)
            back = (following[here] <= 30 + window).sum()
            assert f"{start} to {end}, {back} of {here.sum():,} came back" in OUTPUT
