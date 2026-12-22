# Tableau (Study 1, Olist)

`olist.twbx` holds six pages, built by `make workbook` from the files in `exports/`. The files hold counts only and carry the data's CC BY-NC-SA 4.0 license. **[Published on Tableau Public](https://public.tableau.com/app/profile/raiyan.hussain.shaik/viz/olist_17979130271090/Revenue).**

| Page | Question | Files | Control |
|---|---|---|---|
| Revenue | How much is sold, and of what? | `monthly_revenue`, `top_categories` | Buyer's state (not the category chart) |
| Customers and Retention | Do buyers come back? | `repeat_summary`, `customer_segments`, `cohorts`, `repeat_after_review` | None |
| Delivery and Satisfaction | What goes wrong for buyers? | `complaints_by_group`, `delay_reviews` | Year (not the delay chart) |
| Regions | How do delivery, freight and reviews differ by place? | `state_performance` | None |
| Seller Channels | Which channels bring sellers who sell? | `channel_funnel`, `landing_pages` | None |
| Shipping | Where does lateness come from? | `late_handoff`, `seller_watch` | None |

## To update the published copy

Run `make export workbook`, open `olist.twbx`, choose File > Save to Tableau Public and sign in.
