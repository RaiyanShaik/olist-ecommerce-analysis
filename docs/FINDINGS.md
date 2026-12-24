# Study 1 findings so far (2026-12-21)

All are observed associations, not proof of cause. Numbers: [results/sql_results.txt](results/sql_results.txt), [results/intervals.txt](results/intervals.txt).

## Holds

1. **Few customers buy again:** 2,065 of 94,990 (2.17%). Among customers followed a full year, 3.33%.
2. **Spend is concentrated in large orders, not loyalty:** the top tenth by value brings 38.25% of revenue, and 8,660 of those 9,336 bought on one day only.
3. **Late orders get far more low reviews** (2017: 61.5% vs 9.2%; 2018: 62.9% vs 9.3%). Part of this is timing: most late surveys went out before arrival. Surveys sent after a 1-7 day late arrival still show about 25-28%.
4. **Most low reviews are on orders that arrived on time** (64-72% in 2017 and 2018).
5. **On-time orders with several sellers get low reviews about twice as often** as one-seller orders with two or more items: 46.92% vs 21.01% (difference 25.9 points, 95% interval 23.0 to 28.8). Holds for 2, 3 and 4+ items. Found by looking, so it is a lead to investigate. The data has one delivery date per order, so a missing second parcel cannot be seen. Finding 10 shows what buyers write about these orders.
6. **Late deliveries bunch in three months.** November 2017 and February and March 2018 hold 48.3% of late orders and 21.6% of all orders.
7. **Rio de Janeiro is late more often than São Paulo** (12.1% vs 4.5%), but much of that gap comes from those three months: without them it is 6.6% vs 3.6%.
8. **Growth came from new buyers** (January to August, delivered orders). Revenue rose from R$3.47M in 2017 to R$8.45M in 2018 (2.4 times) with the average order almost flat (R$157.87 to R$160.12). 97.2% of 2018 orders were placed on the buyer's first day of buying. 2017 was a ramp-up year.

## What unhappy buyers write (2026-12-22)

Numbers: [results/complaints.txt](results/complaints.txt), [results/eda.txt](results/eda.txt). Theme shares are of written 1-2 star reviews and are undercounts.

9. **Orders with two or more items: the main complaint is that something is missing.** 61% of written low reviews on on-time orders, against 7% for one-item orders.
10. **This explains most of the several-seller gap.** Comparing on-time orders with 2+ items, several sellers get 25.9 more low reviews per 100 than one seller; 21.2 of those mention missing or unreceived items, and only 0.3 is about anything else (the rest have no comment). Holds in 2017 and 2018.
   - *Do:* check that every unit is packed (one-seller orders have this complaint too: 61%), tell buyers when items ship separately, and mark an order delivered only when every parcel has arrived. Test first: the data does not show which of these is the cause.
   - *At stake:* at least 1,411 low reviews, 11.5% of all low reviews on delivered orders, are on-time multi-item orders that say something is missing (1,175) or not received (236). A fix would not necessarily remove all of them.
11. **One-item orders complain about different things:** wrong or not as shown (22%), damaged or poor quality (20%).
12. **Black Friday 2017 first-time buyers may return less:** within 270 days 1.56% vs 2.65% (interval of the gap -1.63 to -0.40). Not clear at 90 or 180 days. **One event, and the window was chosen after seeing three: an idea to test.**
13. **Ask for reviews after delivery.** Among surveys sent after arrival, delay explains far less of the score (epsilon-squared 0.009 vs 0.108). This measures satisfaction more fairly; it does not improve delivery.
14. **k-means adds nothing to simple customer groups:** its best answer just separates repeat from one-time buyers. Use the rule-based groups.

## Regions (2026-12-21)

Numbers: query S12 in [results/sql_results.txt](results/sql_results.txt).

15. **Buyers far from São Paulo pay more and wait longer.** Northeast against São Paulo: 19.9 vs 8.7 days, freight 21.7% vs 13.9% of item price, late 12.7% vs 4.5%, low reviews 16.7% vs 10.7%. On on-time orders the review gap nearly closes (9.9% vs 8.7%).
16. **Northeast buyers buy again less often:** within 180 days 1.49% vs 2.21%, in both 2017 and 2018. An association only.

## Further tests (2026-12-21)

Numbers and pass marks: [results/deeper.txt](results/deeper.txt). Pass marks were set after a first exploration, so these are not blind tests.

17. **1-2 star first orders are followed by less return buying:** 1.38% vs 1.79% within 180 days of the review; adjusted odds ratio 0.76 (0.60 to 0.97).
18. **Some seller landing pages keep signing up more:** ranked on Jan-Feb 2018, then 21.1% vs 7.9% in Mar-May (nine pages with leads in both periods; corrected 2026-12-22).
19. **Sellers had shipped 72.3% of late orders on time.** Most orders leave on time, so read it with the risk: 21.1% of orders arrived late when the seller missed the ship-by date, 5.4% when it was met.
20. **Slow sellers stay slow:** 2017 worst tenth 21.3% vs 6.4% missed ship-by dates in 2018 (30+ orders a year).

## Not supported

| Idea | Result |
|---|---|
| Late first delivery reduces return purchases | 1.60% vs 2.03% within 180 days; interval -0.80 to +0.03 points. Borderline (p = 0.066), so neither shown nor ruled out, and small even if real (about 16 of 3,819 late customers) |
| Predict who comes back from the first order | Test AUC 0.530 (0.490 to 0.567) at 90 days and 0.536 (0.499 to 0.573) at 180 for logistic regression; 0.497 and 0.545 for gradient boosting. Below the 0.60 mark set before the first run ([output](results/return_model.txt)) |
| Target repeat buyers by first category | All large categories return at 1-3%, and the order changes between years |
| One best moment to win customers back | Returns are spread out: of those back within a year, 151 of 730 within 30 days, 296 within 90 |
| Installments raise order size | Larger orders plausibly lead people to choose installments; cannot be separated |

## Seller channels: which bring sellers who sell?

| Finding | Evidence | How far to trust it |
|---|---|---|
| Paid and organic search leads sign up far more than social or email leads | 2018: paid 13.6-15.8%, organic 14.6-14.8%, social 4.5-8.5%, email 3.5-4.4%; paid minus social +8.5 points (6.0 to 11.0) | Holds in both quarters |
| Paid search sellers are more often selling within 90 days than organic ones | 54% of 145 vs 39% of 206; +15 points (4.6 to 25.3); gap in both signing quarters (21 and 9 points). No gap at 30 days (18% vs 17%); 10 points at 60, 12 at 120 | Weak lead to test: found by looking, small groups, depends on the window, and no gap for `industry` sellers |
| Many signed sellers never sell | 376 of 842 have a delivered order | Partly timing: late signers had little time |

**Not supported:** ranking channels by revenue (a tenth of sellers bring 78.5% of it) or by cost (no spend data).

**What a marketer might do:** keep search as the main source of seller leads, and test moving some social budget to paid search after checking what each costs.

## What the data cannot answer

Why customers do not return, marketing contact or cost, profit, and whether fixing delivery would change behaviour.

## Left for later (not tested)

Late orders by seller; whether the several-seller gap holds within categories; delivery and reviews by distance.

Every limit on these findings: [LIMITATIONS.md](LIMITATIONS.md).
