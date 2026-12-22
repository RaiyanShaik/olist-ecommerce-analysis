.PHONY: setup db-up load validate transform analyze model export test all

setup:
	python3.12 -m venv .venv
	.venv/bin/pip install -r requirements.txt

.env:
	@echo "Missing .env: copy .env.example to .env and set a local password" && exit 1

db-up: .env
	docker compose up -d --wait

# Runs SQL files inside the database container, so psql is not needed on the host.
PSQL = docker compose exec -T db sh -c 'psql -X -q -v ON_ERROR_STOP=1 -P pager=off -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'
PYTHON = PYTHONPATH=python .venv/bin/python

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

test:
	.venv/bin/pytest -q

# Not built yet: these fail on purpose until each step exists.
model export:
	@echo "make $@: not implemented yet" && exit 1

all: setup db-up load transform validate analyze test
