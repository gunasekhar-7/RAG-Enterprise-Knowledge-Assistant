.PHONY: setup infra-up infra-down run-backend run-frontend test lint format check demo help

help:
	@echo "RAG Enterprise Knowledge Assistant - Development Commands"
	@echo ""
	@echo "Setup:"
	@echo "  make setup       - Create venv, install deps, copy .env.example"
	@echo ""
	@echo "Infrastructure:"
	@echo "  make infra-up    - Start docker compose services (postgres, redis, minio)"
	@echo "  make infra-down  - Stop docker compose services"
	@echo "  make infra-status- Show docker compose service status"
	@echo ""
	@echo "Database:"
	@echo "  make migrate     - Run alembic migrations"
	@echo "  make seed        - Seed demo users (admin, manager, employee)"
	@echo ""
	@echo "Development:"
	@echo "  make run-backend - Start backend with hot reload"
	@echo "  make run-frontend- Start frontend with hot reload"
	@echo ""
	@echo "Demo:"
	@echo "  make demo        - Full demo: infra-up, migrate, seed, upload doc, test query"
	@echo ""
	@echo "Testing & Quality:"
	@echo "  make test        - Run all tests"
	@echo "  make test-demo   - Run demo happy-path test"
	@echo "  make lint        - Run ruff and mypy"
	@echo "  make format      - Auto-format with ruff"
	@echo "  make check       - Check environment versions"

setup:
	@echo "Setting up development environment..."
	@python -m venv .venv
	@.venv/bin/pip install --upgrade pip
	@.venv/bin/pip install -r backend/requirements-dev.txt
	@cd frontend && npm install
	@cp -n .env.example .env || true
	@echo "Setup complete!"

infra-up:
	docker compose up -d

infra-down:
	docker compose down

infra-status:
	docker compose ps

migrate:
	@echo "Running database migrations..."
	docker compose exec backend uv run alembic upgrade head

seed:
	@echo "Seeding demo users..."
	docker compose exec backend uv run python backend/scripts/seed_db.py

run-backend:
	PYTHONPATH=backend .venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000 --app-dir backend

run-frontend:
	cd frontend && npm run dev

test:
	PYTHONPATH=backend .venv/bin/pytest backend/tests -v

test-demo:
	PYTHONPATH=backend .venv/bin/pytest backend/tests/integration/test_demo_happy_path.py -v -s

lint:
	.venv/bin/ruff check backend
	.venv/bin/mypy --config-file backend/pyproject.toml backend/app

format:
	.venv/bin/ruff format backend
	.venv/bin/ruff check --fix backend

check:
	@echo "Checking environment..."
	@python --version
	@node --version
	@docker --version

demo: infra-up
	@echo "=== RAG Enterprise Knowledge Assistant Demo ==="
	@echo ""
	@echo "Waiting for services to be healthy..."
	@sleep 10
	@echo ""
	@echo "Running database migrations..."
	@docker compose exec backend uv run alembic upgrade head
	@echo ""
	@echo "Seeding demo users..."
	@docker compose exec backend uv run python backend/scripts/seed_db.py
	@echo ""
	@echo "Uploading demo document..."
	@docker compose exec backend uv run python backend/scripts/demo_upload.py
	@echo ""
	@echo "=== Demo Complete! ==="
	@echo ""
	@echo "Access points:"
	@echo "  Frontend:       http://localhost"
	@echo "  Backend API:    http://localhost:8000"
	@echo "  API Docs:       http://localhost:8000/docs"
	@echo "  MinIO Console:  http://localhost:9001 (minioadmin/minioadmin)"
	@echo ""
	@echo "Demo credentials:"
	@echo "  Admin:    admin@example.com    / password123"
	@echo "  Manager:  manager@example.com  / password123"
	@echo "  Employee: employee@example.com / password123"
