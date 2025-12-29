# BunStar Testing Strategy

## Executive Summary

This document provides a comprehensive testing strategy for BunStar, a production-grade Litestar wrapper around Bun's native database (MySQL, PostgreSQL, SQLite) and S3 clients.

### Key Challenges Addressed

1. **Bun Runtime Dependency**: Testing Python code that wraps JavaScript runtime capabilities
2. **Cross-Language IPC**: Validating subprocess communication between Python and Bun
3. **Performance Preservation**: Ensuring the wrapper doesn't degrade Bun's native performance
4. **External Service Dependencies**: Managing database and S3 connections in tests

---

## Quick Reference

### Running Tests

```bash
# Unit tests (fast, mocked)
pytest tests/unit -n auto

# Integration tests (requires Docker)
docker-compose -f docker-compose.test.yml up -d
pytest tests/integration

# Performance benchmarks
pytest tests/performance/benchmarks --benchmark-json=results.json

# All tests with coverage
pytest --cov=bunstar --cov-report=html
```

### Test Markers

```bash
# Run by test type
pytest -m unit          # Fast, isolated tests
pytest -m integration   # Tests with external services
pytest -m performance   # Benchmark tests

# Run by service
pytest -m postgres      # PostgreSQL-specific
pytest -m mysql         # MySQL-specific
pytest -m s3            # S3-specific
pytest -m bun           # Bun runtime tests
```

---

## Documentation Index

| Document | Purpose |
|----------|---------|
| [TEST_ARCHITECTURE.md](./TEST_ARCHITECTURE.md) | Overall test architecture and philosophy |
| [UNIT_TESTS.md](./UNIT_TESTS.md) | Unit testing patterns and examples |
| [INTEGRATION_TESTS.md](./INTEGRATION_TESTS.md) | Integration testing strategy |
| [PERFORMANCE_TESTS.md](./PERFORMANCE_TESTS.md) | Benchmark and performance testing |
| [MOCKING.md](./MOCKING.md) | Mock and fixture strategies |
| [CI_CD.md](./CI_CD.md) | CI/CD pipeline recommendations |

---

## Test Pyramid Overview

```
                    /\
                   /  \
                  / E2E \           5% - Critical paths only
                 /--------\
                /          \
               / Integration \      25% - Real services
              /--------------\
             /                \
            /    Unit Tests    \    70% - Fast, mocked
           /--------------------\
```

### Coverage Targets

| Component | Line Coverage | Branch Coverage |
|-----------|--------------|-----------------|
| Core/Config | 90% | 85% |
| Database Client | 85% | 80% |
| S3 Client | 85% | 80% |
| Connection Pool | 90% | 85% |
| Overall | 85% | 75% |

---

## Testing Stack

### Core Dependencies

```toml
[project.optional-dependencies]
test = [
    "pytest>=8.0.0",
    "pytest-asyncio>=0.23.0",
    "pytest-cov>=4.1.0",
    "pytest-xdist>=3.5.0",
    "pytest-timeout>=2.2.0",
    "pytest-benchmark>=4.0.0",
    "httpx>=0.26.0",
    "polyfactory>=2.0.0",
    "testcontainers>=4.0.0",
    "moto[s3]>=5.0.0",
    "hypothesis>=6.98.0",
    "coverage[toml]>=7.4.0",
]
```

---

## Directory Structure

```
tests/
├── conftest.py                 # Root configuration
├── pytest.ini                  # Pytest settings
│
├── unit/                       # Fast, isolated tests
│   ├── conftest.py            # Unit test fixtures
│   ├── database/              # Database unit tests
│   ├── s3/                    # S3 unit tests
│   └── core/                  # Core utility tests
│
├── integration/               # External service tests
│   ├── conftest.py           # Integration fixtures
│   ├── database/             # Database integration
│   ├── s3/                   # S3 integration
│   ├── bun/                  # Bun runtime tests
│   └── litestar/             # Litestar integration
│
├── e2e/                      # End-to-end workflows
├── performance/              # Benchmarks and stress tests
│   ├── benchmarks/           # Performance benchmarks
│   ├── stress/               # Load testing
│   ├── memory/               # Memory profiling
│   └── baselines/            # Performance baselines
│
├── fixtures/                 # Shared test data
│   ├── factories.py          # Test data factories
│   └── sql/                  # SQL fixtures
│
└── mocks/                    # Mock implementations
    ├── bun_runtime.py        # Bun runtime mocks
    ├── database.py           # Database mocks
    └── s3.py                 # S3 mocks
```

---

## Key Testing Patterns

### 1. Unit Testing (70% of tests)

**Purpose**: Fast feedback, isolated component testing

**Approach**:
- Mock Bun runtime subprocess calls
- Mock database connections and queries
- Mock S3 operations
- Use property-based testing for edge cases

**Example**:
```python
@pytest.mark.unit
class TestConnectionStringParsing:
    def test_parses_postgres_url(self, postgres_config):
        result = parse_connection_string(
            "postgresql://user:pass@localhost:5432/db"
        )
        assert result.dialect == "postgresql"
        assert result.host == "localhost"
```

### 2. Integration Testing (25% of tests)

**Purpose**: Verify component interactions with real services

**Approach**:
- Use testcontainers for databases
- Use LocalStack for S3
- Test actual Bun runtime execution
- Verify connection pool behavior

**Example**:
```python
@pytest.mark.integration
@pytest.mark.postgres
async def test_database_crud(postgres_client):
    await postgres_client.execute(
        "INSERT INTO users (name) VALUES ($1)",
        ["Alice"]
    )
    result = await postgres_client.execute("SELECT * FROM users")
    assert len(result) == 1
```

### 3. Performance Testing

**Purpose**: Prevent performance regressions

**Approach**:
- Benchmark critical operations
- Compare against established baselines
- Run nightly in CI
- Alert on significant regressions

**Example**:
```python
@pytest.mark.performance
async def test_query_performance(benchmarker, db_client):
    result = await benchmarker.run_async(
        "simple_select",
        lambda: db_client.execute("SELECT 1"),
        iterations=1000
    )
    assert result.p50 < 5.0  # Less than 5ms
```

---

## Mocking Strategy

### Bun Runtime Mock

Mock subprocess calls to Bun for unit tests:

```python
@pytest.fixture
def mock_bun_runtime():
    with patch("bunstar.runtime.subprocess") as mock:
        mock.run.return_value.stdout = b'{"success": true}'
        yield mock
```

### Database Mock

In-memory mock for connection pool testing:

```python
@pytest.fixture
def mock_db_client():
    client = MockDatabaseClient()
    client.set_query_result(
        "SELECT * FROM users",
        [{"id": 1, "name": "Alice"}]
    )
    return client
```

### S3 Mock

In-memory storage for S3 operations:

```python
@pytest.fixture
def mock_s3_client():
    client = MockS3Client(bucket="test-bucket")
    client.put_object("test.txt", b"Hello, World!")
    return client
```

---

## CI/CD Integration

### Pipeline Stages

1. **Lint & Type Check** (~1 min)
   - ruff, mypy, pyright

2. **Unit Tests** (~2 min)
   - Parallel execution across Python versions

3. **Integration Tests** (~5 min)
   - Database and S3 tests with Docker services

4. **Quality Gates**
   - Coverage threshold (85%)
   - Security scanning (bandit, pip-audit)

5. **Performance Tests** (nightly)
   - Benchmark regression detection

### GitHub Actions

```yaml
# Triggered on push/PR
- lint
- unit-tests (matrix: Python 3.10-3.12)
- integration-tests (matrix: postgres, mysql, sqlite)
- bun-tests (matrix: Bun 1.2, 1.3, latest)
- quality-gates
```

---

## Best Practices

### Do

- Write unit tests first (TDD when appropriate)
- Mock at boundaries, not internal logic
- Use descriptive test names
- Keep tests independent and repeatable
- Maintain realistic mock responses

### Don't

- Skip writing tests for "simple" code
- Mock everything in integration tests
- Ignore flaky tests
- Commit broken tests
- Forget to update mocks when APIs change

---

## Quick Commands

```bash
# Development cycle
make lint           # Check code quality
make test-unit      # Run unit tests
make coverage       # Generate coverage report

# Full validation
make ci             # Run full CI pipeline locally

# Performance
make bench          # Run benchmarks
make bench-compare  # Compare with baselines
```

---

## Getting Help

- **Test failures**: Check the test output and stack trace
- **Mock issues**: Verify mock setup matches actual API
- **CI failures**: Check GitHub Actions logs
- **Performance regressions**: Review baseline comparisons

For questions or contributions, see the [contributing guide](../CONTRIBUTING.md).
