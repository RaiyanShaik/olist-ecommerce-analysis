.PHONY: setup db-up load validate transform analyze model export test all

setup:
	python3.12 -m venv .venv
	.venv/bin/pip install -r requirements.txt

.env:
	@echo "Missing .env: copy .env.example to .env and set a local password" && exit 1

db-up: .env
	docker compose up -d --wait

# Not built yet: these fail on purpose until each step exists.
load validate transform analyze model export test:
	@echo "make $@: not implemented yet" && exit 1

all: setup db-up load transform validate analyze model export test
