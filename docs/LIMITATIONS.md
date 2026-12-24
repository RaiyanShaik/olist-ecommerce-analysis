# Limitations register

The running list of what this project can't show. **Check it before writing any finding or recommendation.** Add to it as limits appear. When the case study is finished, every limit still **Open** goes into the case study, and the main ones into the README.

Status: **Open** (still applies), **Handled** (the analysis works around it), **Closed** (no longer applies; say why).

## Customers and orders

| # | Limitation | What it means | Status |
|---|---|---|---|
| 1 | No marketing contact, ad spend, cost or profit data | No return on ad spend, acquisition cost or profit claims | Open |
| 2 | No record of visits or product views | No on-site conversion rate | Open |
| 3 | Observed data only, no experiment | Findings are associations, not causes | Open |
| 4 | Data is from 2016 to August 2018, one Brazilian company | May not hold today or elsewhere | Open |
| 5 | 2016 is sparse; September and October 2018 hold 20 orders | Trends start in 2017 and end in August 2018. Growth compares January to August of both years, never eight months with a full year | Handled |
| 6 | Recent customers had little time to return | Compare equal follow-up windows | Handled |
| 7 | Only one Black Friday (2017) | No yearly pattern for sales events | Open |
| 8 | One review per order; 547 extra review rows | Latest answer is kept | Handled |
| 9 | 5,127 review surveys sent before the parcel arrived, and 2,865 for orders with no recorded delivery | Late-order scores partly rate the wait | Open |
| 10 | One review and one delivery date per order, even with several sellers or items | Can't tell which seller or parcel caused a low review | Open |
| 11 | Only some reviews have written comments, in Portuguese | Complaint themes won't represent every unhappy buyer | Open |
| 12 | Payments differ from price plus freight on 303 orders | Revenue uses price plus freight; not Olist's own income | Handled |
| 13 | 610 products have no category; two categories have no English name | Shown as `unknown` or in Portuguese | Handled |
| 14 | A few people ordered from more than one state (39 IDs) | Latest state is used | Handled |
| 15 | Geolocation file not loaded | No distance analysis; location is compared by state and region only | Open |
| 29 | Late deliveries bunch in November 2017 and February-March 2018 (48% of late orders) | State and delay comparisons partly reflect those months; check with and without them | Open |
| 31 | Complaint themes come from word rules: right 80-100% of the time, but they catch only 60-84% of mentions | Shares are undercounts | Open |
| 32 | The 100 comments used to check the rules were labelled by the AI assistant, and no person has checked them | Accuracy figures are not independently verified | Open |
| 33 | An order marked delivered has one date, though parcels may arrive separately | "Missing item" may mean still in transit | Open |
| 34 | No population figures | Places can't be compared on purchases per person | Open |
| 36 | Few customers come back: 258 in the return model's training data, 229 in its test | A weak pattern could be missed | Open |
| 35 | Late first orders and repeat buying: the result is borderline (1.60% against 2.03%, p = 0.066) | A link is neither shown nor ruled out | Open |

## Seller leads

| # | Limitation | What it means | Status |
|---|---|---|---|
| 16 | About sellers joining Olist, not shoppers | Never combine with customer acquisition | Open |
| 17 | A random sample of leads (June 2017 to May 2018) | Compare rates, not totals | Open |
| 18 | No ad spend | No cost per lead or per seller | Open |
| 19 | First signed deal December 2017, though leads start June 2017 | 2017 sign-up rates are not comparable | Open |
| 20 | 1,159 leads have an unknown or blank channel | Channel shares are incomplete | Open |
| 21 | Sellers signed late had little time to sell | Compare equal selling windows | Open |
| 22 | Some channels have very few signed sellers | Don't rank small groups | Open |
| 26 | A tenth of signed sellers bring 78.5% of their revenue | Don't compare channels by revenue | Open |
| 27 | Sellers from these leads bring 4.9% of delivered revenue in the orders data | Says little about Olist's sellers as a whole | Open |
| 28 | Channel is how the lead was recorded, not proof of what persuaded them | No credit assigned across several touchpoints | Open |
| 30 | `declared_monthly_revenue` is filled for 45 of 842 deals, and one entry is 80.9% of the total | It is not sales; never use it as revenue | Open |
