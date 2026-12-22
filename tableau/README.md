# Tableau (Study 1, Olist)

`olist.twbx` holds five pages that read as one story, built by `make workbook` from the files in `exports/`. The files hold counts only and carry the data's CC BY-NC-SA 4.0 license. **[Published on Tableau Public](https://public.tableau.com/app/profile/raiyan.hussain.shaik/viz/olist_17979130271090/Revenue).**

Each page has a headline that states the finding, three headline numbers, up to three charts and the action.

| Page | Question | Files | Control |
|---|---|---|---|
| 1. Revenue | Where does growth come from? | `growth`, `monthly_revenue`, `top_categories` | Buyer's state (monthly chart) |
| 2. Customers | Do buyers come back? | `repeat_summary`, `cohorts`, `repeat_after_review`, `customer_segments` | None |
| 3. Unhappy buyers | What goes wrong on an order? | `complaints_by_group` | None |
| 4. Delivery | Where does lateness come from? | `late_handoff`, `state_performance`, `seller_watch` | None |
| 5. Sellers | Which leads sign up? | `channel_funnel`, `landing_pages` | None |

## To update the published copy

Run `make export workbook`, open `olist.twbx`, choose File > Save to Tableau Public and sign in.
