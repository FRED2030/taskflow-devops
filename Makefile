.PHONY: install lint test run up down helm-lint tf-check kind-up

install:
	pip install -r requirements-dev.txt

lint:
	ruff check . && ruff format --check .

test:
	pytest

run:
	uvicorn app.main:app --reload

up:
	docker compose up --build -d

down:
	docker compose down

helm-lint:
	helm lint helm/taskflow

tf-check:
	cd terraform && terraform fmt -check && terraform init -backend=false && terraform validate

kind-up:
	./scripts/kind-up.sh
