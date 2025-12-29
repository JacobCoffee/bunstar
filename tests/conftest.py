"""
BunStar Test Configuration
===========================

Root pytest configuration with shared fixtures and test markers.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Generator
from pathlib import Path

import pytest

# =============================================================================
# Pytest Configuration
# =============================================================================


def pytest_configure(config: pytest.Config) -> None:
    """Configure pytest with custom markers."""
    # Test type markers
    config.addinivalue_line("markers", "unit: Unit tests (fast, isolated)")
    config.addinivalue_line("markers", "integration: Integration tests requiring external services")
    config.addinivalue_line("markers", "e2e: End-to-end workflow tests")
    config.addinivalue_line("markers", "performance: Performance benchmark tests")
    config.addinivalue_line("markers", "stress: Stress and load tests")
    config.addinivalue_line("markers", "memory: Memory profiling tests")

    # Database markers
    config.addinivalue_line("markers", "postgres: PostgreSQL-specific tests")
    config.addinivalue_line("markers", "mysql: MySQL-specific tests")
    config.addinivalue_line("markers", "sqlite: SQLite-specific tests")
    config.addinivalue_line("markers", "database: Any database tests")

    # Other service markers
    config.addinivalue_line("markers", "s3: S3-specific tests")
    config.addinivalue_line("markers", "bun: Bun runtime tests")
    config.addinivalue_line("markers", "litestar: Litestar integration tests")

    # Condition markers
    config.addinivalue_line("markers", "slow: Tests that take more than 1 second")
    config.addinivalue_line("markers", "skip_ci: Skip in CI environment")
    config.addinivalue_line("markers", "requires_network: Tests requiring network access")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Automatically add markers based on test location."""
    for item in items:
        path = str(item.fspath)

        # Add markers based on directory
        if "/unit/" in path:
            item.add_marker(pytest.mark.unit)
        elif "/integration/" in path:
            item.add_marker(pytest.mark.integration)
        elif "/e2e/" in path:
            item.add_marker(pytest.mark.e2e)
        elif "/performance/" in path:
            item.add_marker(pytest.mark.performance)

        # Add database-specific markers
        if "postgres" in path.lower():
            item.add_marker(pytest.mark.postgres)
            item.add_marker(pytest.mark.database)
        elif "mysql" in path.lower():
            item.add_marker(pytest.mark.mysql)
            item.add_marker(pytest.mark.database)
        elif "sqlite" in path.lower():
            item.add_marker(pytest.mark.sqlite)
            item.add_marker(pytest.mark.database)

        # Add other service markers
        if "/s3/" in path:
            item.add_marker(pytest.mark.s3)
        if "/bun/" in path:
            item.add_marker(pytest.mark.bun)


# =============================================================================
# Session-Scoped Fixtures
# =============================================================================


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
def project_root() -> Path:
    """Project root directory."""
    return Path(__file__).parent.parent


@pytest.fixture(scope="session")
def test_root() -> Path:
    """Test root directory."""
    return Path(__file__).parent


# =============================================================================
# Common Fixtures
# =============================================================================


@pytest.fixture
def test_data_dir(test_root: Path) -> Path:
    """Test data directory."""
    return test_root / "fixtures" / "data"


@pytest.fixture
def temp_dir(tmp_path: Path) -> Path:
    """Temporary directory for test files."""
    return tmp_path


@pytest.fixture
def is_ci() -> bool:
    """Check if running in CI environment."""
    return os.getenv("CI", "").lower() in ("true", "1", "yes")


# =============================================================================
# Skip Conditions
# =============================================================================


@pytest.fixture
def skip_in_ci(is_ci: bool) -> None:
    """Skip test if running in CI."""
    if is_ci:
        pytest.skip("Skipped in CI environment")


@pytest.fixture
def require_network() -> None:
    """Skip test if network is unavailable."""
    import socket

    try:
        socket.create_connection(("8.8.8.8", 53), timeout=3)
    except OSError:
        pytest.skip("Network unavailable")
