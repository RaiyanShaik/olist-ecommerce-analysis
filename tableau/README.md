# Tableau (Study 1, Olist)

`olist.twbx` is **version 1.1**, the current dashboard, **[live on Tableau Public](https://public.tableau.com/app/profile/raiyan.hussain.shaik/viz/Olist-E-commerceCustomerAnalysisv1_1/1_Revenue)** ([pictures](screenshots)). It holds five pages that read as one story, built by `make workbook` from the files in `exports/`. The files hold counts only and carry the data's CC BY-NC-SA 4.0 license. Version 1.0, the first design, is kept in [`v1.0/`](v1.0) and stays [live on Tableau Public](https://public.tableau.com/app/profile/raiyan.hussain.shaik/viz/olist_17979130271090/1_Revenue).

Each page asks a question, answers it in the headline, shows the evidence and says what to do.

| Page | Question | Files | Control |
|---|---|---|---|
| 1. Revenue | Where did growth come from? | `monthly_revenue`, `growth`, `top_categories` | Buyer's state (moves every number and chart) |
| 2. Customers | How many customers buy again? | `repeat_summary`, `customer_segments`, `cohorts`, `repeat_after_review` | None |
| 3. Buyer satisfaction | What goes wrong for buyers? | `complaints_by_group` | Year (moves every number and chart) |
| 4. Shipping | Does the delay start with the seller or on the way? | `state_performance`, `late_handoff`, `handoff_risk`, `seller_watch` | None (hover the map for each state) |
| 5. Seller channels | Which channels bring in sellers? | `channel_funnel`, `landing_pages` | None |

The headings describe all the data, so they do not change with a control.

## Design rules

- White page, Arial, and one layout: page links, question, headline, numbers, charts, then what to do.
- Orange marks what the headline is about, black a second highlight, grey the comparison. No other colours.
- Key numbers on page 1 show January to August of both years, because 2018 data ends in August.
- "Black Friday" is named only where the line leaves room for it, so some states do not show it.
- Text sizes: headline 23, key numbers 26, table numbers 16, page links 13, body 12, notes 9 to 11.

## What changed in version 1.1

Both versions use the same data. [Version 1.0 workbook](v1.0/olist_v1.0.twbx) · [picture](v1.0/buyer_satisfaction.jpg)

| Page | Version 1.0 | Version 1.1 |
|---|---|---|
| Every page | Headline first, small page links | A question leads into the headline, the key words are orange, the links are bigger and "What to do" has its own box |
| Revenue | Totals for all months, best-selling categories | January to August 2018 against 2017. Says what Olist is. The top 5 categories compare 2017 with 2018 instead of only ranking them |
| Customers | Table of return rates for every starting month | 100 dots with 2 in orange, and one line for all months |
| Buyer satisfaction | "Most negative reviews come from on-time orders", 24 complaint bars, reviews by delay | "6 in 10 complaints about multi-item orders say something is missing", counts for each kind of order, 6 rows of paired dots. Delay chart removed |
| Shipping | "Customers in northern Brazil wait twice as long" | "7 in 10 late orders left the seller on time", one table by region, the map, and the risk when a seller ships late |
| Seller channels | Four charts of the same channels | One table. No 90-day rate for channels with under 30 signed sellers |

## To update the published copy

Run `make export workbook`, open `olist.twbx`, choose File > Save to Tableau Public As and sign in. Version 1.0 has its own page there, so never save over it.
