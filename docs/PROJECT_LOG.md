# PROJECT_LOG.md

## Day 1: 2026-12-14
- Repo scaffold created. `requirements.txt` still to come, pinned from a real Python 3.12 install.
- `db-up` tested: PostgreSQL 16.16 starts and answers. `setup` not run yet; other Makefile targets are placeholders that fail on purpose.

## Day 5: 2026-12-21, Olist pipeline
- **Built:** 8 raw tables, staging, order/item facts, customer dimension, 4 marts, 8 SQL analysis files, intervals script. Branch `feat/olist-pipeline`.
- **Checks run:** `make load transform validate analyze test`: 14 SQL checks and 14 tests passed.
- **Project C check:** pass mark 10%, agreed with the owner before the run (a rough 3.12% was already known from Day 1). Result 2.17% (2,065 of 94,990): below. PRD section 10 then adds the channel spend study and reduces churn to a smaller retention study.
- **Findings and insight review:** [FINDINGS.md](FINDINGS.md).
- **Next, Day 6:** Python analyses (revenue distribution, RFM segments vs k-means, cohort heatmap, delay vs score tests) and start Tableau.

### Day 5 follow-up: marketing funnel dataset (owner approved the check and download)
- License CC BY-NC-SA 4.0. 8,000 leads, 842 signed, 376 of those with a delivered order. Downloaded; **not loaded or analyzed in the pipeline**, adding it to the study is not yet approved.
- First look (pandas, not yet saved as code; rerun properly before quoting): in both 2018 quarters paid and organic search leads signed at about 14-16%, social 4.5-8.5%, email about 4%.
- Cautions: first won deal December 2017 although leads start June 2017; origin unknown or blank for 1,159 leads; no spend.
- **Limitations register:** [LIMITATIONS.md](LIMITATIONS.md), added at the owner's request. Check it before writing findings; open items go into the README and case study.

### Day 5 follow-up: seller funnel added (owner approved, 2026-12-21)
- PRD amended: seller funnel in section 9, a fourth Olist Tableau page, 10 pages in total.
- Built: 2 raw and 2 staging tables, `fct_seller_leads`, `mart_channel_funnel`, analysis 09, two more intervals. `make load transform validate analyze test`: 18 SQL checks and 17 tests passed. This replaces the earlier "not loaded" note.
- Insight review: see FINDINGS.md. No sales are dated before the deal was signed.

### Day 5 recheck before merge (owner request)
- Fresh clone into an empty database: 18 SQL checks and 17 tests passed; result files identical.
- Stress tests (analysis 10): late-order review gap holds without the three worst months and with the first review instead of the latest.
- Corrected: the several-sellers comparison was unfair (now against one-seller orders with 2+ items: 46.9% vs 21.0%, not 8.7%); the Rio gap shrinks without the peak months; the paid-vs-organic seller gap depends on the window.

### Comparison with other projects, 2026-12-21
- Read (README pages only, via a summary tool; code not checked): github.com/ak-rahul/olist-retention-analysis, github.com/KunalMaheshwarigithub/olist-ecommerce-analytics, github.com/Catherinedataa/Olist-Sales-Funnel-Analysis.
- Agrees with ours: about 2% repeat; 62% vs 9% low reviews for late orders; most late reviews precede arrival; late first order shows no clear effect on return.
- Owner decision: build on the topic with our own tests and analysis; nothing of theirs is copied and no project credit is added. To test: missing-item complaints and the several-sellers gap; whether Black Friday buyers return less; review requests after delivery; size of each action; seller activation.
- Not copied: forecasting, lifetime value and repeat-purchase models.

## Day 6: 2026-12-22, Olist Python analyses
- **Built** (branch `feat/olist-python`): complaint theme rules with a hand-labelled check, missing-item and Black Friday tests, revenue, customer groups vs k-means, cohort heatmap, delay vs score, dashboard export files and the Delivery and Satisfaction page spec (`tableau/README.md`).
- **Theme accuracy** on 100 unseen comments: precision 80-100%, recall 60-84%. Rules were widened once after a first check of 120 comments, so that set is not used for the figures.
- **Findings:** 8-13 in FINDINGS.md. Rejected: k-means groups as more useful than rules.
- **Left for later:** why one-item orders arrive wrong or damaged, by category and seller.
- **Next, Day 7:** Olist workbook (4 pages), case study, README; owner publishes.
- Added [complaint_themes.md](complaint_themes.md), a Portuguese-to-English table of the rules (owner request). Include it in the Day 7 case study.

## 2026-12-21, Day 7: Olist dashboards, README, case study (branch `feat/olist-story`)
- Story plan approved by the owner before writing.
- Exports rebuilt for four pages; `make workbook` builds `tableau/olist.twbx` (17 charts). `tableauhyperapi` installed with owner approval.
- All four pages opened and checked in Tableau Public. Fixed: a load error from the row-order markup, row order, a cut-off legend, a hidden "(All)" option, and a seller filter that would have blanked the 2018 charts.
- README and `docs/CASE_STUDY.md` written with every open limitation. 36 tests pass.
- Open: owner review, merge approval, publishing to Tableau Public (owner signs in).
- 2026-12-21: owner published the dashboards to Tableau Public; all four pages checked on the live site. Merge and push approved.
- 2026-12-21: owner asked for a check against the original files. Headline figures recomputed from the CSVs matched (theme counts reuse the same word rules). Added the missing growth finding (`sql/analysis/11_growth.sql`) to the README, case study and findings. The dashboard is unchanged.
- 2026-12-21: owner asked about location and approved adding it. New `mart_state_performance`, query S12, a Regions dashboard page (map plus four bars), README and case study sections. Checked in Tableau Public. To do: owner republishes, then merge and push.
- 2026-12-21: owner approved further findings only if rigorously tested and shown on the dashboard. Four passed their pass marks (`deeper_tests.py`); added a Shipping page and charts on two others. Checked in Tableau Public. To do: owner republishes, then merge and push.
- 2026-12-21: owner asked for a clearer dashboard that leads with Revenue and reads as a story, and said it need not follow the PRD's page list. Rebuilt as five pages; checked each in Tableau Public. Colours deliberately left for a later pass. To do: owner reviews and republishes, then merge and push.
- 2026-12-21: dashboard reworded for a first-time reader (whole revenue on page 1, counts such as "2 in 100", short footnotes). Cohort grid restored; line, dot, pie and map charts vary the bars. Checked in Tableau Public; waiting for the owner's review before publishing.
- 2026-12-22: owner asked for a fresh-eyes review of every chart and approved the changes. Each page's charts now support its headline: new and repeat orders (page 1), review estimate with its 95% range and 100 dots (page 2), split of all bad reviews and paired complaint dots (page 3), map of delivery days and who sent late orders on time (page 4), sign-up lines with counts and the seller funnel (page 5). The page 1 state filter was removed. New `tests/test_workbook.py`; 44 tests pass. Checked in Tableau Public; colour is next, then publishing.
- 2026-12-22: owner compared versions A to D and picked charts, titles and wording per tab. Rebuilt all five tabs to those notes; page 1's state filter now moves every chart, with categories re-ranked per state. Checked: 71% of delivered items ship from São Paulo state; distance and delivery days rise together (rank correlation 0.54 across 94,724 single-seller orders, one-off check, not saved in the repo). Filters and map hover tested in Tableau Public. Open: owner picks the new/repeat chart style and confirms two charts on tab 2, then colour, then publishing.
- 2026-12-22: visual redesign. Owner rejected a simple colour change, reviewed three mockups based on patterns in recent Tableau Viz of the Day dashboards, and chose a plain white and orange version that keeps the existing chart order. Added 2017 and 2018 comparisons under the page 1 numbers, a takeaway note that follows the state filter, and complaints sorted by size. Owner reviewed it in Tableau and approved it. 50 tests pass. To do: replace the README picture, owner publishes, then merge and push.
- 2026-12-22: owner flagged uneven fonts and spacing, and a Black Friday label that crossed the line or floated. One set of text sizes on all tabs, even gaps, and the label now hangs from its dot on a side tested for each state. Seen in Tableau: all five tabs, and the label for all states, Acre, Roraima and Mato Grosso do Sul.
- 2026-12-22: owner asked whether the 67% is right and whether it misleads. Recomputed from the original files: 8,289 of 12,272 (67.5%) on delivered orders; 8,289 of 14,494 (57.2%) with the 2,222 bad reviews on orders with no recorded delivery. Late orders are 7% of reviewed deliveries but 62.4% of them get a bad review, against 9.3% on time. Tab 3 reworded so the share and the chance are not confused, with "Delivered orders only" in the footnote.
- 2026-12-22: the revenue line has its own hover text (month, revenue, delivered orders), because the default box repeated the label's line break. 55 tests pass; the owner checks the box in Tableau.
- 2026-12-22: owner published the redesigned five-tab dashboard over the old one. Checked on the live site: all five tabs, the state filter (Bahia, Acre) and the year filter (2017). The first tab's address changed, so the links in the README, case study and dashboard notes were updated, along with the README picture.
- 2026-12-22: owner decided this repository covers Olist only, with a customer side and a seller side (paid search, organic search, others). The planned GA4 website study moves to its own repository, so its limits were removed from the register. README shortened to four findings and three actions; the rest stays in the case study. New figure: other known channels together signed up 7.7% of 2018 leads (170 of 2,219). A test checks the README's seller table against the export. 56 tests pass.
