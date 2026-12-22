# Study 1 findings so far (2026-12-21)

All are observed associations, not proof of cause. Numbers: [results/sql_results.txt](results/sql_results.txt), [results/intervals.txt](results/intervals.txt).

## Holds

1. **Few customers buy again:** 2,065 of 94,990 (2.17%). Among customers followed a full year, 3.33%.
2. **Spend is concentrated in large orders, not loyalty:** the top tenth by value brings 38.25% of revenue, and 8,660 of those 9,336 bought on one day only.
3. **Late orders get far more low reviews** (2017: 61.5% vs 9.2%; 2018: 62.9% vs 9.3%). Part of this is timing: most late surveys went out before arrival. Surveys sent after a 1-7 day late arrival still show about 25-28%.
4. **Most low reviews are on orders that arrived on time** (64-72% in 2017 and 2018).
5. **On-time orders with several sellers get low reviews about twice as often** as one-seller orders with two or more items: 46.92% vs 21.01% (difference 25.9 points, 95% interval 23.0 to 28.8). Holds for 2, 3 and 4+ items. Found by looking, so it is a lead to investigate. The data has one delivery date per order, so a missing second parcel cannot be seen.
6. **Late deliveries bunch in three months.** November 2017 and February and March 2018 hold 48.3% of late orders and 21.6% of all orders.
7. **Rio de Janeiro is late more often than São Paulo** (12.1% vs 4.5%), but much of that gap comes from those three months: without them it is 6.6% vs 3.6%.

## Not supported

| Idea | Result |
|---|---|
| Late first delivery reduces return purchases | 1.60% vs 2.03% within 180 days; interval -0.80 to +0.03 points. Inconclusive, and small even if real (about 16 of 3,819 late customers) |
| Target repeat buyers by first category | All large categories return at 1-3%, and the order changes between years |
| One best moment to win customers back | Returns are spread out: of those back within a year, 151 of 730 within 30 days, 296 within 90 |
| Installments raise order size | Larger orders plausibly lead people to choose installments; cannot be separated |

## Seller funnel: which channels bring sellers who sell?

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
