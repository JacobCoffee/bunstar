# BunStar Testing Architecture

## Executive Summary

This document defines the comprehensive testing strategy for BunStar - a production-grade Litestar wrapper around Bun's native database (MySQL, PostgreSQL, SQLite) and S3 clients. The strategy addresses the unique challenge of testing a Python wrapper around JavaScript runtime capabilities.

## Table of Contents

1. [Testing Philosophy](#testing-philosophy)
2. [Test Pyramid Strategy](#test-pyramid-strategy)
3. [Test Categories](#test-categories)
4. [Directory Structure](#directory-structure)
5. [Tooling & Dependencies](#tooling--dependencies)
6. [Coverage Requirements](#coverage-requirements)

---

## Testing Philosophy

### Core Principles

1. **Bun-Native Performance Validation**: Tests must verify that the wrapper doesn't degrade Bun's native performance advantages
2. **Type Safety Verification**: Ensure Python type hints align with Bun runtime behavior
3. **Connection Resilience**: Verify connection pooling, retry logic, and error recovery
4. **Cross-Platform Compatibility**: Test across different OS environments where Bun is supported

### Testing Challenges Unique to BunStar

| Challenge | Mitigation Strategy |
|-----------|---------------------|
| Bun runtime dependency | Use subprocess isolation for integration tests |
| JavaScript/Python interop | Mock at FFI boundary for unit tests |
| S3 external dependency | Use moto/localstack for integration |
| Database connections | Use pytest-databases + testcontainers |
| Performance regression | Automated benchmark suite with baselines |

---

## Test Pyramid Strategy

```
                    /\
                   /  \
                  / E2E \          <- 5% (Critical paths only)
                 /--------\
                /          \
               / Integration \     <- 25% (DB, S3, Bun runtime)
              /--------------\
             /                \
            /    Unit Tests    \   <- 70% (Fast, isolated)
           /--------------------\
```

### Distribution Targets

| Test Type | Target Coverage | Execution Time | Frequency |
|-----------|----------------|----------------|-----------|
| Unit | 80%+ lines | < 30 seconds | Every commit |
| Integration | 60%+ features | < 5 minutes | Every PR |
| E2E | Critical paths | < 10 minutes | Pre-release |
| Performance | Key operations | < 15 minutes | Nightly |

---

## Test Categories

### 1. Unit Tests (70%)

**Scope**: Individual functions, classes, and modules in isolation

**What to test**:
- Query builders and SQL generation
- Configuration parsing and validation
- Connection string parsing
- Result set transformations
- Error message formatting
- Type coercion utilities
- Retry logic (mocked timers)
- Pool size calculations

**What NOT to test at unit level**:
- Actual database connections
- Bun runtime execution
- S3 API calls
- Network I/O

### 2. Integration Tests (25%)

**Scope**: Component interactions with real external systems

**Categories**:
- **Database Integration**: Real connections via testcontainers
- **Bun Runtime Integration**: Actual subprocess execution
- **S3 Integration**: LocalStack or Moto for S3-compatible testing
- **Litestar Integration**: Full request/response cycle

### 3. End-to-End Tests (5%)

**Scope**: Complete application workflows

**Critical paths**:
- User authentication flow with database
- File upload/download via S3
- Complex transaction scenarios
- Connection pool exhaustion recovery

### 4. Performance Tests (Separate)

**Scope**: Benchmark key operations against baselines

**Metrics**:
- Query execution time vs raw Bun.SQL
- Connection acquisition latency
- Pool throughput under load
- S3 upload/download speeds
- Memory usage under sustained load

---

## Directory Structure

```
bunstar/
├── src/
│   └── bunstar/
│       ├── __init__.py
│       ├── database/
│       ├── s3/
│       └── ...
├── tests/
│   ├── __init__.py
│   ├── conftest.py              # Global fixtures
│   ├── pytest.ini               # Pytest configuration
│   │
│   ├── unit/                    # Fast, isolated tests
│   │   ├── __init__.py
│   │   ├── conftest.py          # Unit test fixtures
│   │   ├── database/
│   │   │   ├── __init__.py
│   │   │   ├── test_connection.py
│   │   │   ├── test_query_builder.py
│   │   │   ├── test_pool.py
│   │   │   └── test_transactions.py
│   │   ├── s3/
│   │   │   ├── __init__.py
│   │   │   ├── test_client.py
│   │   │   ├── test_operations.py
│   │   │   └── test_streaming.py
│   │   └── core/
│   │       ├── __init__.py
│   │       ├── test_config.py
│   │       └── test_exceptions.py
│   │
│   ├── integration/             # External system tests
│   │   ├── __init__.py
│   │   ├── conftest.py          # Integration fixtures
│   │   ├── database/
│   │   │   ├── __init__.py
│   │   │   ├── test_postgres.py
│   │   │   ├── test_mysql.py
│   │   │   └── test_sqlite.py
│   │   ├── s3/
│   │   │   ├── __init__.py
│   │   │   └── test_s3_operations.py
│   │   ├── bun/
│   │   │   ├── __init__.py
│   │   │   └── test_bun_runtime.py
│   │   └── litestar/
│   │       ├── __init__.py
│   │       └── test_endpoints.py
│   │
│   ├── e2e/                     # Full workflow tests
│   │   ├── __init__.py
│   │   ├── conftest.py
│   │   └── test_workflows.py
│   │
│   ├── performance/             # Benchmark tests
│   │   ├── __init__.py
│   │   ├── conftest.py
│   │   ├── benchmarks/
│   │   │   ├── __init__.py
│   │   │   ├── bench_database.py
│   │   │   ├── bench_s3.py
│   │   │   └── bench_pool.py
│   │   └── baselines/
│   │       └── baselines.json
│   │
│   ├── fixtures/                # Shared test data
│   │   ├── __init__.py
│   │   ├── factories.py
│   │   ├── sample_data.py
│   │   └── sql/
│   │       ├── schema.sql
│   │       └── seed_data.sql
│   │
│   └── mocks/                   # Mock implementations
│       ├── __init__.py
│       ├── bun_runtime.py
│       ├── database.py
│       └── s3.py
│
├── pyproject.toml
└── Makefile
```

---

## Tooling & Dependencies

### Core Testing Stack

```toml
[project.optional-dependencies]
test = [
    # Core testing
    "pytest>=8.0.0",
    "pytest-asyncio>=0.23.0",
    "pytest-cov>=4.1.0",
    "pytest-xdist>=3.5.0",        # Parallel execution
    "pytest-timeout>=2.2.0",
    "pytest-randomly>=3.15.0",    # Randomize test order

    # Litestar testing
    "httpx>=0.26.0",              # Test client backend
    "polyfactory>=2.0.0",         # Data factories

    # Database testing
    "pytest-databases>=0.5.0",    # Litestar org fixture lib
    "testcontainers>=4.0.0",      # Docker containers

    # S3 mocking
    "moto[s3]>=5.0.0",

    # Async testing
    "anyio>=4.0.0",
    "trio>=0.24.0",               # Alternative async backend

    # Performance testing
    "pytest-benchmark>=4.0.0",
    "memory-profiler>=0.61.0",

    # Quality & coverage
    "coverage[toml]>=7.4.0",
    "mutmut>=2.4.0",              # Mutation testing

    # Type checking
    "mypy>=1.8.0",
    "pyright>=1.1.350",

    # Hypothesis for property testing
    "hypothesis>=6.98.0",
]
```

### pytest Configuration

```toml
# pyproject.toml
[tool.pytest.ini_options]
minversion = "8.0"
testpaths = ["tests"]
python_files = ["test_*.py"]
python_classes = ["Test*"]
python_functions = ["test_*"]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"

# Strict mode
addopts = [
    "--strict-markers",
    "--strict-config",
    "-ra",                        # Show extra summary
    "-q",                         # Quiet mode
    "--tb=short",                 # Short tracebacks
]

# Markers
markers = [
    "unit: Fast isolated unit tests",
    "integration: Tests requiring external services",
    "e2e: End-to-end workflow tests",
    "performance: Performance benchmark tests",
    "slow: Tests taking more than 1 second",
    "database: Tests requiring database",
    "s3: Tests requiring S3",
    "bun: Tests requiring Bun runtime",
    "postgres: PostgreSQL-specific tests",
    "mysql: MySQL-specific tests",
    "sqlite: SQLite-specific tests",
]

# Timeouts
timeout = 30
timeout_method = "thread"

# Logging
log_cli = true
log_cli_level = "WARNING"
log_cli_format = "%(asctime)s [%(levelname)8s] %(name)s: %(message)s"

# Warnings
filterwarnings = [
    "error",
    "ignore::DeprecationWarning",
    "ignore::PendingDeprecationWarning",
]
```

---

## Coverage Requirements

### Minimum Thresholds

| Component | Line Coverage | Branch Coverage |
|-----------|--------------|-----------------|
| Core/Config | 90% | 85% |
| Database Client | 85% | 80% |
| S3 Client | 85% | 80% |
| Connection Pool | 90% | 85% |
| Error Handling | 95% | 90% |
| Type Definitions | 80% | N/A |
| Overall | 85% | 75% |

### Coverage Configuration

```toml
# pyproject.toml
[tool.coverage.run]
source = ["src/bunstar"]
branch = true
parallel = true
omit = [
    "*/__pycache__/*",
    "*/tests/*",
    "*/.venv/*",
]

[tool.coverage.report]
exclude_lines = [
    "pragma: no cover",
    "def __repr__",
    "if TYPE_CHECKING:",
    "raise NotImplementedError",
    "if __name__ == .__main__.:",
    "@abstractmethod",
    "@overload",
]
fail_under = 85
show_missing = true
precision = 2

[tool.coverage.html]
directory = "htmlcov"

[tool.coverage.xml]
output = "coverage.xml"
```

---

## Next Steps

1. [Unit Test Patterns](./UNIT_TESTS.md) - Detailed unit testing guide
2. [Integration Testing](./INTEGRATION_TESTS.md) - Integration test strategy
3. [Performance Testing](./PERFORMANCE_TESTS.md) - Benchmark design
4. [Mocking Strategies](./MOCKING.md) - Mock and fixture patterns
5. [CI/CD Pipeline](./CI_CD.md) - Pipeline recommendations
