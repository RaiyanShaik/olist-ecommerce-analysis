"""Four findings, each with a pass mark fixed BEFORE the run. Run with: make analyze

A  Buyers who leave a 1-2 star review come back less.
   Pass: lower in 2017 and 2018, lower for on-time and for late orders, and the 95% interval of the
   odds ratio is below 1 after allowing for month, order value, lateness, item count and state.
B  Some landing pages sign up more seller leads.
   Pass: pages ranked on January-February 2018 keep their lead on March-May 2018, both overall
   (allowing for channel) and inside organic search, with 95% intervals above 1.
   Corrected 2026-12-22: a page with no January-February leads cannot be ranked, so it is left out,
   and the rates now count every channel. Channels with no sign-ups are left out of the model only.
C  Most late orders were handed to the carrier on time.
   Pass: more than half in each year, each region, and without the three peak late months.
D  Sellers who ship late keep shipping late.
   Pass: at 20, 30 and 50 orders a year, the 2017 worst tenth misses ship-by dates at least twice
   as often as other sellers in 2018, and chance would rarely give such a gap (p < 0.01).
"""

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

from config import ROOT, get_engine

OUTPUT = ROOT / "docs/results/deeper.txt"
EXPORTS = ROOT / "tableau/exports"  # counts for the dashboard, no identifiers

ORDERS = """
WITH i AS (SELECT order_id, MAX(shipping_limit_at) AS ship_by, MIN(seller_id) AS seller_id,
                  COUNT(DISTINCT seller_id) AS sellers
           FROM staging.order_items GROUP BY order_id),
r AS (SELECT DISTINCT ON (order_id) order_id, answered_at FROM staging.order_reviews
      ORDER BY order_id, answered_at DESC, review_id)
SELECT o.order_id, o.customer_unique_id, m.region, o.purchased_at, o.is_purchase, o.is_delivered,
       o.order_value, o.item_count, o.days_late, o.review_score, r.answered_at,
       s.carrier_at, i.ship_by, i.seller_id, i.sellers
FROM analytics.fct_orders AS o
JOIN staging.orders AS s USING (order_id)
JOIN analytics.mart_state_performance AS m USING (customer_state)
LEFT JOIN i USING (order_id)
LEFT JOIN r USING (order_id)
"""


def first_review_sample(orders: pd.DataFrame) -> pd.DataFrame:
    """One row per buyer: the first order, and whether they bought again after answering."""
    bought = orders[orders["is_purchase"]].sort_values(["purchased_at", "order_id"])
    first = bought.drop_duplicates("customer_unique_id")
    end = orders.loc[orders["is_delivered"], "purchased_at"].max()
    first = first[first["review_score"].notna() & first["days_late"].notna()
                  & (first["answered_at"] <= end - pd.Timedelta(days=180))
                  & (first["purchased_at"] >= "2017-01-01")]
    later = bought.merge(first[["customer_unique_id", "order_id", "purchased_at", "answered_at"]],
                         on="customer_unique_id", suffixes=("", "_first"))
    later = later[(later["order_id"] != later["order_id_first"])
                  & (later["purchased_at"].dt.normalize()
                     > later["purchased_at_first"].dt.normalize())]
    too_early = later[later["purchased_at"] <= later["answered_at_first"]]["customer_unique_id"]
    after = later[(later["purchased_at"] > later["answered_at_first"]) & (
        later["purchased_at"] <= later["answered_at_first"] + pd.Timedelta(days=180))]
    first = first[~first["customer_unique_id"].isin(too_early)].copy()
    first["back"] = first["customer_unique_id"].isin(after["customer_unique_id"]).astype(int)
    first["low"] = (first["review_score"] <= 2).astype(int)
    first["late"] = (first["days_late"] > 0).astype(int)
    first["year"] = first["purchased_at"].dt.year
    first["month"] = first["purchased_at"].dt.strftime("%Y-%m")
    first["log_value"] = np.log1p(first["order_value"].astype(float))
    first["items"] = first["item_count"].clip(upper=3)
    return first


def interval(model, term: str) -> tuple[float, float, float]:
    low, high = np.exp(model.conf_int().loc[term])
    return float(np.exp(model.params[term])), float(low), float(high)


def test_a(orders, say) -> bool:
    s = first_review_sample(orders)
    say("A. Bought again within 180 days after leaving the review")
    lower = []
    for name, group in [("2017", s[s.year == 2017]), ("2018", s[s.year == 2018]),
                        ("on time", s[s.late == 0]), ("late", s[s.late == 1]), ("all", s)]:
        rate = group.groupby("low")["back"].agg(["size", "mean"])
        say(f"  {name}: 1-2 star {100 * rate.loc[1, 'mean']:.2f}% of {rate.loc[1, 'size']}, "
            f"3-5 star {100 * rate.loc[0, 'mean']:.2f}% of {rate.loc[0, 'size']}")
        lower.append(rate.loc[1, "mean"] < rate.loc[0, "mean"])
    out = s.assign(review=np.where(s.low == 1, "1-2 stars", "3-5 stars"))
    out = out.groupby(["year", "review"])["back"].agg(buyers="size", returned="sum").reset_index()
    out.to_csv(EXPORTS / "repeat_after_review.csv", index=False)
    model = smf.logit("back ~ low + late + log_value + C(items) + C(region) + C(month)",
                      s).fit(disp=False, maxiter=200)
    ratio, low, high = interval(model, "low")
    say(f"  adjusted odds ratio {ratio:.2f} (95% interval {low:.2f} to {high:.2f})")
    return all(lower) and high < 1


def test_b(leads, say) -> bool:
    say("B. Landing pages, 2018 seller leads")
    big = leads.groupby("landing_page_id").size()
    leads = leads[leads["landing_page_id"].isin(big[big >= 100].index)].copy()
    early = leads[leads.month <= 2]
    ranked = early.groupby("landing_page_id")["signed"].mean().sort_values(ascending=False)
    leads = leads[leads["landing_page_id"].isin(ranked.index)]
    leads["top"] = leads["landing_page_id"].isin(ranked.index[:len(ranked) // 2]).astype(int)
    later = leads[leads.month >= 3]
    say(f"  {len(big[big >= 100])} pages with 100+ leads; {len(ranked)} had leads in Jan-Feb and were ranked, "
        f"top {len(ranked) // 2} against the other {len(ranked) - len(ranked) // 2}")
    passed, rows = True, []
    for name, data, formula in [("all channels", later, "signed ~ top + C(channel)"),
                                ("organic search", later[later.channel == "organic_search"],
                                 "signed ~ top")]:
        rate = data.groupby("top")["signed"].agg(["size", "mean"])
        fitted = data[data.groupby("channel")["signed"].transform("sum") > 0]
        ratio, low, high = interval(smf.logit(formula, fitted).fit(disp=False), "top")
        say(f"  Mar-May, {name}: top pages {100 * rate.loc[1, 'mean']:.1f}% of {rate.loc[1, 'size']},"
            f" others {100 * rate.loc[0, 'mean']:.1f}% of {rate.loc[0, 'size']}; "
            f"odds ratio {ratio:.2f} ({low:.2f} to {high:.2f})")
        passed = passed and low > 1
        for top, group in data.groupby("top"):
            rows.append((name.capitalize(), "Pages that ranked top" if top else "Other large pages",
                         len(group), int(group["signed"].sum())))
    pd.DataFrame(rows, columns=["scope", "pages", "leads", "signed"]).to_csv(
        EXPORTS / "landing_pages.csv", index=False)
    return passed


def shipped(orders: pd.DataFrame) -> pd.DataFrame:
    d = orders[orders["is_delivered"] & orders["carrier_at"].notna() & orders["days_late"].notna()
               & (orders["purchased_at"] >= "2017-01-01")].copy()
    d["missed"] = (d["carrier_at"] > d["ship_by"]).astype(int)
    d["year"] = d["purchased_at"].dt.year
    return d


def test_c(orders, say) -> bool:
    say("C. Late orders that the seller handed to the carrier on time")
    late = shipped(orders).query("days_late > 0")
    peaks = late["purchased_at"].dt.strftime("%Y-%m").isin(["2017-11", "2018-02", "2018-03"])
    out = late.assign(on_time=1 - late["missed"]).groupby(["region", "year"])["on_time"].agg(
        late_orders="size", seller_on_time="sum").reset_index()
    out.to_csv(EXPORTS / "late_handoff.csv", index=False)
    groups = [("all", late), ("without peak months", late[~peaks])]
    groups += [(str(k), v) for k, v in late.groupby("year")]
    groups += [(k, v) for k, v in late.groupby("region")]
    passed = True
    for name, group in groups:
        share = 100 * (1 - group["missed"].mean())
        say(f"  {name}: {share:.1f}% of {len(group)}")
        passed = passed and share > 50
    everything = shipped(orders)
    risk = everything.assign(late=(everything["days_late"] > 0).astype(int),
                             ship_by=np.where(everything["missed"] == 1, "Missed", "Met"))
    risk.groupby("ship_by")["late"].agg(orders="size", late_orders="sum").reset_index().to_csv(
        EXPORTS / "handoff_risk.csv", index=False)
    for name, group in [("all", everything), ("2017", everything[everything.year == 2017]),
                        ("2018", everything[everything.year == 2018])]:
        risk = 100 * (group["days_late"] > 0).groupby(group["missed"]).mean()
        say(f"  arrived late, {name}: {risk[1]:.1f}% when the seller missed the ship-by date, "
            f"{risk[0]:.1f}% when it was met")
    return passed


def test_d(orders, say) -> bool:
    say("D. Sellers in the 2017 worst tenth for missed ship-by dates, seen again in 2018")
    d = shipped(orders).query("sellers == 1")
    rng, passed, rows = np.random.default_rng(1), True, []
    for minimum in (20, 30, 50):
        by = {y: d[d.year == y].groupby("seller_id")["missed"].agg(["size", "sum", "mean"])
              for y in (2017, 2018)}
        both = by[2017].join(by[2018], lsuffix="_17", rsuffix="_18", how="inner")
        both = both[(both.size_17 >= minimum) & (both.size_18 >= minimum)]
        count = max(1, round(len(both) / 10))
        ranked = both.sort_values(["mean_17", "size_17"], ascending=False)

        def gap(index):
            worst = ranked.index.isin(index)
            rate = lambda x: x["sum_18"].sum() / x["size_18"].sum()
            return rate(ranked[worst]), rate(ranked[~worst])

        bad, rest = gap(ranked.index[:count])
        worst = ranked.index.isin(ranked.index[:count])
        for label, part in [("Worst tenth in 2017", ranked[worst]), ("All other sellers", ranked[~worst])]:
            rows.append((f"{minimum}+ orders a year", label, int(part["size_18"].sum()),
                         int(part["sum_18"].sum())))
        chance = [np.subtract(*gap(rng.choice(ranked.index, count, replace=False)))
                  for _ in range(5000)]
        p = (1 + sum(c >= bad - rest for c in chance)) / 5001
        say(f"  {minimum}+ orders each year: {len(both)} sellers, worst {count} missed "
            f"{100 * bad:.1f}% in 2018, others {100 * rest:.1f}%, p = {p:.4f}")
        passed = passed and bad >= 2 * rest and p < 0.01
    pd.DataFrame(rows, columns=["sellers_with", "seller_group", "orders", "missed"]).to_csv(
        EXPORTS / "seller_watch.csv", index=False)
    return passed


def main() -> None:
    engine = get_engine()
    orders = pd.read_sql(ORDERS, engine)
    leads = pd.read_sql(
        "SELECT l.channel, s.landing_page_id, l.signed::INT AS signed, "
        "EXTRACT(MONTH FROM l.first_contact_date)::INT AS month "
        "FROM analytics.fct_seller_leads AS l JOIN staging.marketing_leads AS s USING (mql_id) "
        "WHERE EXTRACT(YEAR FROM l.first_contact_date) = 2018", engine)
    engine.dispose()
    lines: list[str] = []
    results = {"A": test_a(orders, lines.append), "B": test_b(leads, lines.append),
               "C": test_c(orders, lines.append), "D": test_d(orders, lines.append)}
    lines.append("Verdict: " + ", ".join(f"{k} {'PASS' if v else 'FAIL'}" for k, v in results.items()))
    OUTPUT.write_text("\n".join(lines) + "\n")
    print(lines[-1])


if __name__ == "__main__":
    main()
