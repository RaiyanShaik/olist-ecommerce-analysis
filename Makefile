.PHONY: setup db-up load validate transform analyze model export workbook test all

setup:
	python3.12 -m venv .venv
	.venv/bin/pip install -r requirements.txt

.env:
	@echo "Missing .env: copy .env.example to .env and set a local password" && exit 1

db-up: .env
	docker compose up -d --wait

# Runs SQL files inside the database container, so psql is not needed on the host.
PSQL = docker compose exec -T db sh -c 'psql -X -q -v ON_ERROR_STOP=1 -P pager=off -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'
PYTHON = PYTHONPATH=python:python/features .venv/bin/python

load:
	$(PYTHON) python/ingestion/load_raw.py

transform:
	cat sql/transformations/*.sql | $(PSQL)

validate:
	cat sql/validation/*.sql | $(PSQL)

analyze:
	cat sql/analysis/*.sql | $(PSQL) > docs/results/sql_results.txt
	@echo "Saved docs/results/sql_results.txt"
	$(PYTHON) python/analysis/intervals.py > docs/results/intervals.txt
	$(PYTHON) python/analysis/complaints.py > /dev/null
	$(PYTHON) python/analysis/olist_eda.py > /dev/null

test:
	.venv/bin/pytest -q

# Counts for the Tableau dashboards.
export:
	$(PYTHON) python/analysis/export_tableau.py
	$(PYTHON) python/analysis/deeper_tests.py
	$(PYTHON) python/analysis/story_figures.py

# The Tableau workbook, built from those files.
workbook:
	$(PYTHON) python/analysis/build_workbook.py

# Can a first order tell which customers will come back?
model:
	$(PYTHON) python/modeling/return_model.py

all: setup db-up load transform validate analyze model export workbook test
