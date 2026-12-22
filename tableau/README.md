# Tableau (Study 1, Olist)

`olist.twbx` holds five pages that read as one story, built by `make workbook` from the files in `exports/`. The files hold counts only and carry the data's CC BY-NC-SA 4.0 license. **[Published on Tableau Public](https://public.tableau.com/app/profile/raiyan.hussain.shaik/viz/olist_17979130271090/1_Revenue).**

Each page has a headline that states the finding, its charts, and what to do about it.

| Page | Question | Files | Control |
|---|---|---|---|
| 1. Revenue | Where does growth come from? | `monthly_revenue`, `growth`, `top_categories` | Buyer's state (moves every chart) |
| 2. Customers | Do buyers come back? | `repeat_summary`, `cohorts`, `repeat_after_review`, `customer_segments` | None |
| 3. Buyer satisfaction | What goes wrong on an order? | `complaints_by_group`, `delay_reviews` | Year (all but the delay chart) |
| 4. Shipping | Where does lateness come from? | `late_handoff`, `state_performance`, `seller_watch` | None (hover the map for each state) |
| 5. Seller channels | Which leads sign up? | `channel_funnel`, `landing_pages` | None |

## Design rules

- White page, Arial, and one layout: page links, headline, key numbers, charts, then what to do.
- Orange marks the finding a page is about, black a second highlight, grey the comparison. No other colours.
- Key numbers on page 1 show January to August of both years, because 2018 data ends in August.
- The orange note on page 1 follows the state filter and disappears where new-customer orders did not grow.
- "Black Friday" is attached to its dot. Each state uses the nearest side that keeps the name clear of the line, and a test checks all 27. A mix of several states follows the direction of the line instead, which is not tested for every mix.
- Text sizes: headline 23, key numbers 26 (40 for the single number on page 3), body 12, number labels 11, footnotes 9.

## To update the published copy

Run `make export workbook`, open `olist.twbx`, choose File > Save to Tableau Public and sign in.
