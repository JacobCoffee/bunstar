.PHONY: help install dev lint format test test-unit test-integration test-cov clean build docs serve

# Default target
help:
	@echo "BunStar Development Commands"
	@echo ""
	@echo "  make install         Install production dependencies"
	@echo "  make dev             Install development dependencies"
	@echo "  make serve           Run dev server (--reload --debug)"
	@echo "  make lint            Run linters (ruff)"
	@echo "  make format          Format code (ruff)"
	@echo "  make test            Run all tests"
	@echo "  make test-unit       Run unit tests only"
	@echo "  make test-integration Run integration tests"
	@echo "  make test-cov        Run tests with coverage"
	@echo "  make clean           Remove build artifacts"
	@echo "  make build           Build package"
	@echo "  make typecheck       Run type checker (mypy)"
	@echo ""

# Install production dependencies
install:
	uv sync --no-dev

# Install development dependencies
dev:
	uv sync

# Run linters
lint:
	uv run ruff check src tests
	uv run ruff format --check src tests

# Format code
format:
	uv run ruff check --fix src tests
	uv run ruff format src tests

# Run type checker
typecheck:
	uv run mypy src

# Run all tests
test:
	uv run pytest tests/ -v

# Run unit tests only
test-unit:
	uv run pytest tests/unit/ -v

# Run integration tests
test-integration:
	uv run pytest tests/integration/ -v -m integration

# Run tests with coverage
test-cov:
	uv run pytest tests/ --cov=src/bunstar --cov-report=term-missing --cov-report=html

# Clean build artifacts
clean:
	rm -rf build/
	rm -rf dist/
	rm -rf *.egg-info/
	rm -rf src/*.egg-info/
	rm -rf .pytest_cache/
	rm -rf .mypy_cache/
	rm -rf .ruff_cache/
	rm -rf htmlcov/
	rm -rf .coverage
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true

# Build package
build: clean
	uv build

# Run development server
serve:
	uv run litestar --app app:app run --reload --debug --port 8100

# Start infrastructure (PostgreSQL, MinIO)
infra:
	docker compose up -d

# Stop infrastructure
infra-down:
	docker compose down

# Run all checks (lint, typecheck, test)
check: lint typecheck test-unit
