"""Can a first order tell us which customers will come back? Run with: make model

Olist customers have no contract, so "churned" here means "did not buy again within the window".

Rules, written before the first run:
- Prediction day: 30 days after the first purchase. Only facts recorded by that day are used.
- Outcome: bought on another day in the next 90 days. Customers who came back sooner than day 30 are left out.
- Train on earlier first purchases, test on later ones. Every training outcome is known before the first test prediction.
- Second check with a 180-day window, on its own dates.
- "Better than guessing" needs the whole 95% interval of the test AUC above 0.50. "Useful" needs it above 0.60.
  (AUC: how often a returning customer is scored above one who did not return. 0.50 is a coin toss.)
"""

import matplotlib
import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.compose import make_column_transformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from config import ROOT, get_engine

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RESULTS = ROOT / "docs/results/return_model.txt"
TENTHS = ROOT / "docs/results/return_model_tenths.csv"
FIGURE = ROOT / "docs/results/figures/return_model.png"
SEED, WAIT = 42, 30
# window in days: (first training purchase, last, first test purchase, last)
SPLITS = {90: ("2017-01-01", "2017-09-30", "2018-01-01", "2018-04-30"),
          180: ("2017-01-01", "2017-04-30", "2017-11-01", "2018-01-31")}
NUMBERS = ["log_value", "freight_share", "items", "sellers", "installments", "delivery_days"]
GROUPS = ["state", "category", "payment", "arrival", "review"]

QUERY = """
WITH first_order AS (
    SELECT DISTINCT ON (customer_unique_id) *, purchased_at::DATE AS day_0
    FROM analytics.fct_orders WHERE is_purchase ORDER BY customer_unique_id, purchased_at, order_id
), later AS (
    SELECT f.customer_unique_id, MIN(o.purchased_at::DATE) - f.day_0 AS days_to_next
    FROM first_order AS f JOIN analytics.fct_orders AS o USING (customer_unique_id)
    WHERE o.is_purchase AND o.purchased_at::DATE > f.day_0 GROUP BY 1, f.day_0
), basket AS (
    SELECT order_id, COUNT(DISTINCT seller_id) AS sellers,
           (ARRAY_AGG(category ORDER BY price DESC, order_item_id))[1] AS category
    FROM analytics.fct_order_items GROUP BY 1
), paid AS (
    SELECT order_id, MAX(installments) AS installments,
           (ARRAY_AGG(payment_type ORDER BY payment_value DESC, payment_type))[1] AS payment
    FROM staging.order_payments GROUP BY 1
), reviewed AS (
    SELECT DISTINCT ON (r.order_id) r.order_id, r.review_score
    FROM staging.order_reviews AS r JOIN first_order AS f USING (order_id)
    WHERE r.answered_at::DATE <= f.day_0 + 30 ORDER BY r.order_id, r.answered_at DESC, r.review_id
)
SELECT f.day_0, f.customer_state AS state, f.order_value, f.freight_value, f.item_count AS items, b.sellers, b.category,
       p.installments, p.payment, f.delivery_days, f.days_late, r.review_score, l.days_to_next
FROM first_order AS f LEFT JOIN later AS l USING (customer_unique_id) LEFT JOIN basket AS b USING (order_id)
LEFT JOIN paid AS p USING (order_id) LEFT JOIN reviewed AS r USING (order_id)
ORDER BY f.day_0, f.order_id
"""


def features(frame: pd.DataFrame) -> pd.DataFrame:
    """What was known 30 days after the first purchase."""
    frame = frame[~(frame["days_to_next"] <= WAIT)].copy()
    frame["day_0"] = pd.to_datetime(frame["day_0"])
    arrived = frame["delivery_days"] <= WAIT
    frame["arrival"] = np.select([~arrived, frame["days_late"] > 0], ["not yet", "late"], "on time")
    frame["delivery_days"] = frame["delivery_days"].where(arrived, WAIT + 1)
    frame["review"] = np.select([frame["review_score"].isna(), frame["review_score"] <= 2], ["none", "1-2 stars"], "3-5 stars")
    frame["log_value"] = np.log1p(frame["order_value"])
    frame["freight_share"] = (frame["freight_value"] / frame["order_value"].where(frame["order_value"] > 0)).fillna(0)
    frame[["sellers", "installments"]] = frame[["sellers", "installments"]].fillna(0)
    frame[["category", "payment"]] = frame[["category", "payment"]].fillna("unknown")
    return frame


def split(frame: pd.DataFrame, window: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    a, b, c, d = map(pd.Timestamp, SPLITS[window])
    end = pd.Timedelta(days=WAIT + window)
    assert b + end <= c + pd.Timedelta(days=WAIT), "a training outcome is not known before the first test prediction"
    frame = frame.assign(back=(frame["days_to_next"] <= WAIT + window).astype(int))
    return frame[frame["day_0"].between(a, b)], frame[frame["day_0"].between(c, d)]


def models() -> dict:
    def columns(sparse):
        return make_column_transformer((StandardScaler(), NUMBERS), (OneHotEncoder(
            min_frequency=200, handle_unknown="infrequent_if_exist", sparse_output=sparse), GROUPS))
    return {"Logistic regression": make_pipeline(columns(True), LogisticRegression(alpha=10, max_iter=5000)),
            "Gradient boosting": make_pipeline(columns(False), HistGradientBoostingClassifier(
                learning_rate=0.05, max_iter=100, max_leaf_nodes=8, min_samples_leaf=200, random_state=SEED))}


def auc(truth: np.ndarray, score: np.ndarray) -> float:
    yes = truth.sum()
    return (rankdata(score)[truth == 1].sum() - yes * (yes + 1) / 2) / (yes * (len(truth) - yes))


def interval(truth: np.ndarray, score: np.ndarray, repeats: int = 1000) -> np.ndarray:
    pick = np.random.default_rng(SEED)
    yes, no = np.flatnonzero(truth == 1), np.flatnonzero(truth == 0)
    draws = (np.concatenate([pick.choice(yes, len(yes)), pick.choice(no, len(no))]) for _ in range(repeats))
    return np.percentile([auc(truth[d], score[d]) for d in draws], [2.5, 97.5])


def tenths(truth: np.ndarray, score: np.ndarray) -> pd.DataFrame:
    order = np.argsort(-score, kind="stable")
    parts = [truth[part] for part in np.array_split(order, 10)]
    return pd.DataFrame({"tenth": range(1, 11), "customers": [len(p) for p in parts], "returned": [p.sum() for p in parts]})


def draw(table: pd.DataFrame) -> None:
    rate = 1000 * table["returned"] / table["customers"]
    average = 1000 * table["returned"].sum() / table["customers"].sum()
    figure, axis = plt.subplots(figsize=(8, 4.2))
    axis.bar(table["tenth"], rate, width=0.65, color="#bdbdbd")
    axis.axhline(average, color="#c2410c", linewidth=2)
    axis.annotate(f"Average: {average:.1f}", (10.45, average), xytext=(4, 0), textcoords="offset points", va="center",
                  color="#c2410c", fontweight="bold", annotation_clip=False)
    for tenth, value in zip(table["tenth"], rate):
        axis.annotate(f"{value:.1f}", (tenth, value), xytext=(0, -5), textcoords="offset points",
                      ha="center", va="top", fontsize=9)
    axis.set_xticks(range(1, 11), ["1\nmost likely", *map(str, range(2, 10)), "10\nleast likely"])
    axis.set_yticks([])
    axis.set_xlim(0.4, 10.6)
    axis.spines[["top", "right", "left"]].set_visible(False)
    axis.set_title("Customers who came back, per 1,000: a useful model would slope down", loc="left")
    axis.set_xlabel("Tenths of customers, ranked by the model")
    figure.tight_layout()
    figure.savefig(FIGURE, dpi=150)
    plt.close(figure)


def main() -> None:
    frame = features(pd.read_sql(QUERY, get_engine()))
    lines = []
    for window in SPLITS:
        train, test = split(frame, window)
        a, b, c, d = SPLITS[window]
        lines += [f"Bought again between day {WAIT + 1} and day {WAIT + window} after the first purchase",
                  f"  train: first purchases {a} to {b}, {train['back'].sum()} of {len(train):,} came back ({train['back'].mean():.2%})",
                  f"  test:  first purchases {c} to {d}, {test['back'].sum()} of {len(test):,} came back ({test['back'].mean():.2%})"]
        truth = test["back"].to_numpy()
        for name, model in models().items():
            score = model.fit(train[NUMBERS + GROUPS], train["back"]).predict_proba(test[NUMBERS + GROUPS])[:, 1]
            low, high = interval(truth, score)
            table = tenths(truth, score)
            verdict = "useful" if low > 0.60 else "better than guessing, not useful" if low > 0.50 else "no better than guessing"
            lines.append(f"  {name}: test AUC {auc(truth, score):.3f} (95% interval {low:.3f} to {high:.3f}); "
                         f"top tenth holds {table['returned'].iloc[0] / truth.sum():.1%} of those who came back: {verdict}")
            if window == 90 and name == "Logistic regression":
                table.to_csv(TENTHS, index=False)
                draw(table)
    RESULTS.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
