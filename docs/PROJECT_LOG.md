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
