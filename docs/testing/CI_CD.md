# BunStar CI/CD Pipeline Recommendations

## Overview

This document outlines the recommended CI/CD pipeline configuration for BunStar, ensuring code quality, test coverage, and reliable deployments.

---

## Table of Contents

1. [Pipeline Overview](#pipeline-overview)
2. [GitHub Actions Workflows](#github-actions-workflows)
3. [Test Matrix Strategy](#test-matrix-strategy)
4. [Quality Gates](#quality-gates)
5. [Release Process](#release-process)
6. [Performance Monitoring](#performance-monitoring)

---

## Pipeline Overview

### Pipeline Stages

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           BunStar CI/CD Pipeline                            │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌─────────┐   ┌─────────┐   ┌───────────┐   ┌─────────┐   ┌────────────┐  │
│  │  Lint   │ → │  Unit   │ → │Integration│ → │ Quality │ → │  Release   │  │
│  │  Check  │   │  Tests  │   │   Tests   │   │  Gates  │   │            │  │
│  └─────────┘   └─────────┘   └───────────┘   └─────────┘   └────────────┘  │
│      ↓             ↓              ↓              ↓              ↓          │
│   - ruff       - pytest      - postgres     - coverage     - changelog     │
│   - mypy       - parallel    - mysql        - mutation     - pypi          │
│   - pyright    - coverage    - localstack   - security     - docs          │
│                              - bun runtime  - benchmarks                   │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Trigger Matrix

| Event | Lint | Unit | Integration | Performance | Release |
|-------|------|------|-------------|-------------|---------|
| Push to main | Yes | Yes | Yes | No | No |
| Pull Request | Yes | Yes | Yes | No | No |
| Tag (v*) | Yes | Yes | Yes | Yes | Yes |
| Nightly | Yes | Yes | Yes | Yes | No |
| Manual | Yes | Yes | Yes | Yes | Optional |

---

## GitHub Actions Workflows

### Main CI Workflow

```yaml
# .github/workflows/ci.yml
name: CI

on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main]

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true

env:
  PYTHON_VERSION: "3.12"
  BUN_VERSION: "1.2"
  FORCE_COLOR: "1"

jobs:
  # ===========================================================================
  # Stage 1: Lint & Type Check (Fast Feedback)
  # ===========================================================================
  lint:
    name: Lint & Type Check
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}

      - name: Install uv
        uses: astral-sh/setup-uv@v4

      - name: Install dependencies
        run: uv pip install --system -e ".[dev]"

      - name: Run ruff linter
        run: ruff check src tests

      - name: Run ruff formatter check
        run: ruff format --check src tests

      - name: Run mypy
        run: mypy src

      - name: Run pyright
        run: pyright src

  # ===========================================================================
  # Stage 2: Unit Tests (Fast, Parallel)
  # ===========================================================================
  unit-tests:
    name: Unit Tests
    runs-on: ubuntu-latest
    needs: lint
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.10", "3.11", "3.12"]
    steps:
      - uses: actions/checkout@v4

      - name: Setup Python ${{ matrix.python-version }}
        uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}

      - name: Install uv
        uses: astral-sh/setup-uv@v4

      - name: Install dependencies
        run: uv pip install --system -e ".[test]"

      - name: Run unit tests
        run: |
          pytest tests/unit \
            -n auto \
            --cov=bunstar \
            --cov-report=xml:coverage-unit-${{ matrix.python-version }}.xml \
            --junitxml=junit-unit-${{ matrix.python-version }}.xml \
            -v --tb=short

      - name: Upload coverage
        uses: codecov/codecov-action@v4
        with:
          file: coverage-unit-${{ matrix.python-version }}.xml
          flags: unit,python-${{ matrix.python-version }}
          token: ${{ secrets.CODECOV_TOKEN }}

      - name: Upload test results
        uses: actions/upload-artifact@v4
        if: always()
        with:
          name: test-results-unit-${{ matrix.python-version }}
          path: junit-unit-${{ matrix.python-version }}.xml

  # ===========================================================================
  # Stage 3: Integration Tests (Requires Services)
  # ===========================================================================
  integration-tests:
    name: Integration Tests
    runs-on: ubuntu-latest
    needs: unit-tests
    strategy:
      fail-fast: false
      matrix:
        database: [postgres, mysql, sqlite]

    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_USER: bunstar_test
          POSTGRES_PASSWORD: test_password
          POSTGRES_DB: bunstar_test
        ports:
          - 5432:5432
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5

      mysql:
        image: mysql:8.0
        env:
          MYSQL_ROOT_PASSWORD: root_password
          MYSQL_USER: bunstar_test
          MYSQL_PASSWORD: test_password
          MYSQL_DATABASE: bunstar_test
        ports:
          - 3306:3306
        options: >-
          --health-cmd "mysqladmin ping"
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5

      localstack:
        image: localstack/localstack:3.0
        env:
          SERVICES: s3
          DEFAULT_REGION: us-east-1
        ports:
          - 4566:4566
        options: >-
          --health-cmd "curl -f http://localhost:4566/_localstack/health"
          --health-interval 10s
          --health-timeout 5s
          --health-retries 10

    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}

      - name: Setup Bun
        uses: oven-sh/setup-bun@v1
        with:
          bun-version: ${{ env.BUN_VERSION }}

      - name: Install uv
        uses: astral-sh/setup-uv@v4

      - name: Install dependencies
        run: uv pip install --system -e ".[test]"

      - name: Wait for services
        run: |
          ./scripts/wait-for-services.sh

      - name: Run integration tests
        run: |
          pytest tests/integration \
            -m "${{ matrix.database }}" \
            --cov=bunstar \
            --cov-report=xml:coverage-integration-${{ matrix.database }}.xml \
            --junitxml=junit-integration-${{ matrix.database }}.xml \
            -v --tb=short
        env:
          POSTGRES_URL: postgresql://bunstar_test:test_password@localhost:5432/bunstar_test
          MYSQL_URL: mysql://bunstar_test:test_password@localhost:3306/bunstar_test
          S3_ENDPOINT: http://localhost:4566
          AWS_ACCESS_KEY_ID: test
          AWS_SECRET_ACCESS_KEY: test

      - name: Upload coverage
        uses: codecov/codecov-action@v4
        with:
          file: coverage-integration-${{ matrix.database }}.xml
          flags: integration,${{ matrix.database }}
          token: ${{ secrets.CODECOV_TOKEN }}

      - name: Upload test results
        uses: actions/upload-artifact@v4
        if: always()
        with:
          name: test-results-integration-${{ matrix.database }}
          path: junit-integration-${{ matrix.database }}.xml

  # ===========================================================================
  # Stage 4: Bun Runtime Tests
  # ===========================================================================
  bun-tests:
    name: Bun Runtime Tests
    runs-on: ubuntu-latest
    needs: unit-tests
    strategy:
      matrix:
        bun-version: ["1.2", "1.3", "latest"]

    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_USER: bunstar_test
          POSTGRES_PASSWORD: test_password
          POSTGRES_DB: bunstar_test
        ports:
          - 5432:5432
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5

    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}

      - name: Setup Bun ${{ matrix.bun-version }}
        uses: oven-sh/setup-bun@v1
        with:
          bun-version: ${{ matrix.bun-version }}

      - name: Verify Bun version
        run: |
          bun --version
          echo "Bun SQL support: $(bun --version | grep -q '1.[2-9]' && echo 'yes' || echo 'no')"

      - name: Install uv
        uses: astral-sh/setup-uv@v4

      - name: Install dependencies
        run: uv pip install --system -e ".[test]"

      - name: Run Bun integration tests
        run: |
          pytest tests/integration/bun \
            --junitxml=junit-bun-${{ matrix.bun-version }}.xml \
            -v --tb=short
        env:
          DATABASE_URL: postgresql://bunstar_test:test_password@localhost:5432/bunstar_test

      - name: Upload test results
        uses: actions/upload-artifact@v4
        if: always()
        with:
          name: test-results-bun-${{ matrix.bun-version }}
          path: junit-bun-${{ matrix.bun-version }}.xml

  # ===========================================================================
  # Stage 5: Quality Gates
  # ===========================================================================
  quality-gates:
    name: Quality Gates
    runs-on: ubuntu-latest
    needs: [integration-tests, bun-tests]
    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}

      - name: Install uv
        uses: astral-sh/setup-uv@v4

      - name: Install dependencies
        run: uv pip install --system -e ".[test]"

      - name: Check coverage threshold
        run: |
          pytest tests/unit \
            --cov=bunstar \
            --cov-fail-under=85 \
            --cov-report=term-missing \
            -q

      - name: Security scan with bandit
        run: |
          pip install bandit[toml]
          bandit -r src -c pyproject.toml

      - name: Dependency audit
        run: |
          pip install pip-audit
          pip-audit --strict

  # ===========================================================================
  # Summary
  # ===========================================================================
  ci-success:
    name: CI Success
    runs-on: ubuntu-latest
    needs: [lint, unit-tests, integration-tests, bun-tests, quality-gates]
    if: always()
    steps:
      - name: Check all jobs
        uses: re-actors/alls-green@release/v1
        with:
          jobs: ${{ toJSON(needs) }}
```

### Nightly Performance Tests

```yaml
# .github/workflows/performance.yml
name: Performance Tests

on:
  schedule:
    - cron: "0 2 * * *"  # 2 AM UTC daily
  workflow_dispatch:
    inputs:
      update_baselines:
        description: "Update performance baselines"
        type: boolean
        default: false

jobs:
  benchmark:
    name: Performance Benchmarks
    runs-on: ubuntu-latest

    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_USER: bunstar_test
          POSTGRES_PASSWORD: test_password
          POSTGRES_DB: bunstar_test
        ports:
          - 5432:5432
        options: >-
          --health-cmd pg_isready
          --health-interval 10s

      localstack:
        image: localstack/localstack:3.0
        env:
          SERVICES: s3
        ports:
          - 4566:4566

    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Setup Bun
        uses: oven-sh/setup-bun@v1
        with:
          bun-version: latest

      - name: Install uv
        uses: astral-sh/setup-uv@v4

      - name: Install dependencies
        run: uv pip install --system -e ".[test]"

      - name: Run performance benchmarks
        run: |
          pytest tests/performance/benchmarks \
            --benchmark-json=benchmark-results.json \
            --benchmark-min-rounds=10 \
            -v
        env:
          POSTGRES_URL: postgresql://bunstar_test:test_password@localhost:5432/bunstar_test
          S3_ENDPOINT: http://localhost:4566

      - name: Check for regressions
        run: |
          python scripts/check_performance_regression.py \
            --results benchmark-results.json \
            --baseline tests/performance/baselines/baselines.json \
            --threshold 15

      - name: Upload benchmark results
        uses: actions/upload-artifact@v4
        with:
          name: benchmark-results
          path: benchmark-results.json

      - name: Update baselines (if requested)
        if: github.event.inputs.update_baselines == 'true'
        run: |
          python scripts/update_baselines.py \
            --results benchmark-results.json \
            --output tests/performance/baselines/baselines.json

      - name: Create baseline PR (if updated)
        if: github.event.inputs.update_baselines == 'true'
        uses: peter-evans/create-pull-request@v6
        with:
          commit-message: "chore: update performance baselines"
          title: "chore: update performance baselines"
          body: |
            Automated update of performance baselines.

            Triggered by: ${{ github.actor }}
          branch: update-perf-baselines
          delete-branch: true

  stress-test:
    name: Stress Tests
    runs-on: ubuntu-latest

    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_USER: bunstar_test
          POSTGRES_PASSWORD: test_password
          POSTGRES_DB: bunstar_test
        ports:
          - 5432:5432

    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Setup Bun
        uses: oven-sh/setup-bun@v1

      - name: Install uv
        uses: astral-sh/setup-uv@v4

      - name: Install dependencies
        run: uv pip install --system -e ".[test]"

      - name: Run stress tests
        run: |
          pytest tests/performance/stress \
            --timeout=300 \
            -v
        env:
          POSTGRES_URL: postgresql://bunstar_test:test_password@localhost:5432/bunstar_test

  memory-test:
    name: Memory Profiling
    runs-on: ubuntu-latest

    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_USER: bunstar_test
          POSTGRES_PASSWORD: test_password
          POSTGRES_DB: bunstar_test
        ports:
          - 5432:5432

    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install uv
        uses: astral-sh/setup-uv@v4

      - name: Install dependencies
        run: uv pip install --system -e ".[test]" memory-profiler

      - name: Run memory tests
        run: |
          pytest tests/performance/memory \
            -v
        env:
          POSTGRES_URL: postgresql://bunstar_test:test_password@localhost:5432/bunstar_test

      - name: Upload memory profiles
        uses: actions/upload-artifact@v4
        with:
          name: memory-profiles
          path: "*.mprof"
```

### Release Workflow

```yaml
# .github/workflows/release.yml
name: Release

on:
  push:
    tags:
      - "v*"

permissions:
  contents: write
  id-token: write

jobs:
  # ===========================================================================
  # Verify Release
  # ===========================================================================
  verify:
    name: Verify Release
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4

      - name: Verify version matches tag
        run: |
          TAG_VERSION=${GITHUB_REF#refs/tags/v}
          PACKAGE_VERSION=$(grep 'version' pyproject.toml | head -1 | cut -d'"' -f2)
          if [ "$TAG_VERSION" != "$PACKAGE_VERSION" ]; then
            echo "Tag version ($TAG_VERSION) doesn't match package version ($PACKAGE_VERSION)"
            exit 1
          fi

      - name: Check CHANGELOG has entry
        run: |
          TAG_VERSION=${GITHUB_REF#refs/tags/v}
          if ! grep -q "## \[$TAG_VERSION\]" CHANGELOG.md; then
            echo "No CHANGELOG entry for version $TAG_VERSION"
            exit 1
          fi

  # ===========================================================================
  # Run Full Test Suite
  # ===========================================================================
  test:
    name: Full Test Suite
    needs: verify
    uses: ./.github/workflows/ci.yml
    secrets: inherit

  # ===========================================================================
  # Build & Publish
  # ===========================================================================
  build:
    name: Build Package
    runs-on: ubuntu-latest
    needs: test
    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install build tools
        run: pip install build

      - name: Build package
        run: python -m build

      - name: Upload build artifacts
        uses: actions/upload-artifact@v4
        with:
          name: dist
          path: dist/

  publish-pypi:
    name: Publish to PyPI
    runs-on: ubuntu-latest
    needs: build
    environment:
      name: pypi
      url: https://pypi.org/project/bunstar/
    steps:
      - name: Download build artifacts
        uses: actions/download-artifact@v4
        with:
          name: dist
          path: dist/

      - name: Publish to PyPI
        uses: pypa/gh-action-pypi-publish@release/v1
        with:
          print-hash: true

  # ===========================================================================
  # Create GitHub Release
  # ===========================================================================
  github-release:
    name: Create GitHub Release
    runs-on: ubuntu-latest
    needs: publish-pypi
    steps:
      - uses: actions/checkout@v4

      - name: Download build artifacts
        uses: actions/download-artifact@v4
        with:
          name: dist
          path: dist/

      - name: Extract changelog
        run: |
          VERSION=${GITHUB_REF#refs/tags/v}
          sed -n "/## \[$VERSION\]/,/## \[/p" CHANGELOG.md | head -n -1 > release_notes.md

      - name: Create GitHub Release
        uses: softprops/action-gh-release@v1
        with:
          files: dist/*
          body_path: release_notes.md
          generate_release_notes: false

  # ===========================================================================
  # Publish Documentation
  # ===========================================================================
  docs:
    name: Publish Documentation
    runs-on: ubuntu-latest
    needs: github-release
    steps:
      - uses: actions/checkout@v4

      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install dependencies
        run: pip install -e ".[docs]"

      - name: Build documentation
        run: mkdocs build

      - name: Deploy to GitHub Pages
        uses: peaceiris/actions-gh-pages@v4
        with:
          github_token: ${{ secrets.GITHUB_TOKEN }}
          publish_dir: ./site
```

---

## Test Matrix Strategy

### Python Version Matrix

| Python | Status | Notes |
|--------|--------|-------|
| 3.10 | Supported | Minimum version |
| 3.11 | Supported | Performance improvements |
| 3.12 | Primary | Latest stable |
| 3.13 | Experimental | Pre-release testing |

### Bun Version Matrix

| Bun | Status | Notes |
|-----|--------|-------|
| 1.2 | Minimum | First version with SQL + S3 |
| 1.3 | Supported | MySQL + Redis support |
| Latest | Primary | Always test latest |

### Database Matrix

| Database | Versions | Priority |
|----------|----------|----------|
| PostgreSQL | 15, 16 | Primary |
| MySQL | 8.0 | Secondary |
| SQLite | N/A | Tertiary |

### OS Matrix

| OS | Priority | Notes |
|----|----------|-------|
| ubuntu-latest | Primary | All tests |
| macos-latest | Secondary | Build verification |
| windows-latest | Tertiary | Limited testing |

---

## Quality Gates

### Coverage Requirements

```yaml
# .github/workflows/quality-gates.yml (excerpt)
- name: Check coverage thresholds
  run: |
    # Overall coverage must be >= 85%
    pytest --cov=bunstar --cov-fail-under=85

    # Critical paths must be >= 90%
    pytest tests/unit/database --cov=bunstar.database --cov-fail-under=90
    pytest tests/unit/s3 --cov=bunstar.s3 --cov-fail-under=90
    pytest tests/unit/core --cov=bunstar.core --cov-fail-under=90
```

### Security Scanning

```yaml
- name: Security scan with bandit
  run: bandit -r src -c pyproject.toml -ll

- name: Dependency vulnerability check
  run: pip-audit --strict

- name: SAST with CodeQL
  uses: github/codeql-action/analyze@v3
  with:
    languages: python
```

### Code Quality

```yaml
- name: Check code complexity
  run: |
    pip install radon
    radon cc src -a -nb --total-average -s

- name: Check documentation coverage
  run: |
    pip install interrogate
    interrogate src -v --fail-under=80
```

---

## Performance Monitoring

### Continuous Benchmarking

```yaml
# Excerpt from performance workflow
- name: Compare with baseline
  uses: benchmark-action/github-action-benchmark@v1
  with:
    tool: "pytest"
    output-file-path: benchmark-results.json
    github-token: ${{ secrets.GITHUB_TOKEN }}
    auto-push: true
    comment-on-alert: true
    alert-threshold: "150%"  # Alert if 50% regression
    fail-on-alert: true
```

### Metrics Dashboard

```yaml
- name: Post metrics to Grafana
  if: github.ref == 'refs/heads/main'
  run: |
    curl -X POST "${{ secrets.GRAFANA_URL }}/api/v1/import/csv" \
      -H "Authorization: Bearer ${{ secrets.GRAFANA_TOKEN }}" \
      -H "Content-Type: application/json" \
      -d @benchmark-results.json
```

---

## Helper Scripts

### wait-for-services.sh

```bash
#!/bin/bash
# scripts/wait-for-services.sh

set -e

echo "Waiting for PostgreSQL..."
for i in {1..30}; do
    if pg_isready -h localhost -p 5432 -U bunstar_test > /dev/null 2>&1; then
        echo "PostgreSQL is ready!"
        break
    fi
    sleep 1
done

echo "Waiting for MySQL..."
for i in {1..30}; do
    if mysqladmin ping -h localhost -P 3306 --silent > /dev/null 2>&1; then
        echo "MySQL is ready!"
        break
    fi
    sleep 1
done

echo "Waiting for LocalStack S3..."
for i in {1..30}; do
    if curl -s http://localhost:4566/_localstack/health | grep -q '"s3": "running"'; then
        echo "LocalStack S3 is ready!"
        break
    fi
    sleep 1
done

echo "All services are ready!"
```

### check_performance_regression.py

```python
#!/usr/bin/env python
# scripts/check_performance_regression.py

import argparse
import json
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="Check for performance regressions")
    parser.add_argument("--results", required=True, help="Benchmark results JSON")
    parser.add_argument("--baseline", required=True, help="Baseline JSON")
    parser.add_argument("--threshold", type=float, default=15.0, help="Threshold %")
    args = parser.parse_args()

    results = json.loads(Path(args.results).read_text())
    baseline_path = Path(args.baseline)

    if not baseline_path.exists():
        print("No baseline file found, skipping regression check")
        sys.exit(0)

    baselines = json.loads(baseline_path.read_text())

    regressions = []
    for bench in results.get("benchmarks", []):
        name = bench["name"]
        measured = bench["stats"]["median"] * 1000  # Convert to ms

        if name in baselines:
            baseline_value = baselines[name]["value"]
            threshold = baseline_value * (1 + args.threshold / 100)

            if measured > threshold:
                diff = (measured - baseline_value) / baseline_value * 100
                regressions.append({
                    "name": name,
                    "baseline": baseline_value,
                    "measured": measured,
                    "diff": diff,
                })

    if regressions:
        print("Performance regressions detected:")
        for r in regressions:
            print(f"  {r['name']}: {r['baseline']:.2f}ms -> {r['measured']:.2f}ms (+{r['diff']:.1f}%)")
        sys.exit(1)

    print("No performance regressions detected")


if __name__ == "__main__":
    main()
```

### update_baselines.py

```python
#!/usr/bin/env python
# scripts/update_baselines.py

import argparse
import json
from pathlib import Path
from datetime import datetime


def main():
    parser = argparse.ArgumentParser(description="Update performance baselines")
    parser.add_argument("--results", required=True, help="Benchmark results JSON")
    parser.add_argument("--output", required=True, help="Output baseline file")
    args = parser.parse_args()

    results = json.loads(Path(args.results).read_text())

    baselines = {}
    for bench in results.get("benchmarks", []):
        name = bench["name"]
        baselines[name] = {
            "value": bench["stats"]["median"] * 1000,  # ms
            "unit": "ms",
            "updated_at": datetime.utcnow().isoformat(),
            "commit": results.get("commit_info", {}).get("id", "unknown"),
        }

    Path(args.output).write_text(json.dumps(baselines, indent=2))
    print(f"Updated baselines in {args.output}")


if __name__ == "__main__":
    main()
```

---

## Makefile Integration

```makefile
# Makefile

.PHONY: ci lint test test-unit test-integration test-all coverage quality release

# CI simulation
ci: lint test-unit test-integration quality
	@echo "CI pipeline complete"

# Linting
lint:
	ruff check src tests
	ruff format --check src tests
	mypy src
	pyright src

lint-fix:
	ruff check --fix src tests
	ruff format src tests

# Testing
test: test-unit

test-unit:
	pytest tests/unit -n auto -v

test-integration:
	docker-compose -f docker-compose.test.yml up -d
	./scripts/wait-for-services.sh
	pytest tests/integration -v
	docker-compose -f docker-compose.test.yml down -v

test-all: test-unit test-integration

test-performance:
	pytest tests/performance/benchmarks -v --benchmark-json=benchmark-results.json

test-stress:
	pytest tests/performance/stress -v --timeout=300

# Coverage
coverage:
	pytest tests/unit --cov=bunstar --cov-report=html --cov-report=xml
	@echo "Coverage report: htmlcov/index.html"

coverage-check:
	pytest tests/unit --cov=bunstar --cov-fail-under=85

# Quality gates
quality: lint coverage-check security

security:
	bandit -r src -c pyproject.toml
	pip-audit --strict

# Release
release-check:
	@echo "Checking release readiness..."
	$(MAKE) ci
	$(MAKE) test-performance
	@echo "Release checks passed"

release-build:
	python -m build

release-publish: release-check release-build
	twine upload dist/*
```

---

## Summary

This CI/CD pipeline provides:

1. **Fast feedback** - Lint checks complete in ~1 minute
2. **Comprehensive testing** - Unit, integration, and performance tests
3. **Multi-version support** - Python 3.10-3.12, multiple Bun versions
4. **Quality gates** - Coverage, security, and performance thresholds
5. **Automated releases** - Tag-triggered publishing to PyPI
6. **Performance monitoring** - Nightly benchmarks with regression detection

The pipeline ensures that BunStar maintains high quality while enabling rapid iteration.
