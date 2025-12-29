"""
Unit Test Fixtures
==================

Mock fixtures for fast, isolated unit tests.
No external dependencies allowed.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# =============================================================================
# Configuration Fixtures
# =============================================================================


@pytest.fixture
def postgres_config() -> dict[str, Any]:
    """Valid PostgreSQL configuration for testing."""
    return {
        "dialect": "postgresql",
        "host": "localhost",
        "port": 5432,
        "database": "test_db",
        "username": "test_user",
        "password": "test_password",
        "pool_size": 10,
        "max_overflow": 5,
        "pool_timeout": 30.0,
        "ssl_mode": "prefer",
    }


@pytest.fixture
def mysql_config() -> dict[str, Any]:
    """Valid MySQL configuration for testing."""
    return {
        "dialect": "mysql",
        "host": "localhost",
        "port": 3306,
        "database": "test_db",
        "username": "test_user",
        "password": "test_password",
        "pool_size": 10,
        "charset": "utf8mb4",
    }


@pytest.fixture
def s3_config() -> dict[str, Any]:
    """Valid S3 configuration for testing."""
    return {
        "bucket": "test-bucket",
        "region": "us-east-1",
        "access_key_id": "AKIAIOSFODNN7EXAMPLE",
        "secret_access_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        "endpoint_url": None,
        "use_ssl": True,
    }


# =============================================================================
# Mock Fixtures
# =============================================================================


@pytest.fixture
def mock_bun_runtime() -> Generator[MagicMock, None, None]:
    """Mock Bun runtime subprocess calls."""
    with patch("bunstar.runtime.subprocess") as mock_subprocess:
        mock_process = MagicMock()
        mock_process.returncode = 0
        mock_process.stdout = b'{"success": true, "data": []}'
        mock_process.stderr = b""
        mock_subprocess.run.return_value = mock_process
        yield mock_subprocess


@pytest.fixture
def mock_async_bun_runtime() -> Generator[AsyncMock, None, None]:
    """Mock async Bun runtime subprocess calls."""
    with patch("bunstar.runtime.asyncio.create_subprocess_exec") as mock_create:
        mock_process = AsyncMock()
        mock_process.returncode = 0
        mock_process.communicate.return_value = (b'{"success": true, "data": []}', b"")
        mock_create.return_value = mock_process
        yield mock_create


@pytest.fixture
def mock_connection() -> MagicMock:
    """Mock database connection object."""
    conn = MagicMock()
    conn.is_connected = True
    conn.execute = MagicMock(return_value=[])
    conn.execute_many = MagicMock(return_value=5)
    conn.begin = MagicMock()
    conn.commit = MagicMock()
    conn.rollback = MagicMock()
    conn.close = MagicMock()
    return conn


@pytest.fixture
def mock_pool() -> MagicMock:
    """Mock connection pool."""
    pool = MagicMock()
    pool.size = 10
    pool.available = 10
    pool.in_use = 0
    pool.acquire = MagicMock()
    pool.release = MagicMock()
    pool.close_all = MagicMock()
    return pool


# =============================================================================
# Sample Data Fixtures
# =============================================================================


@pytest.fixture
def sample_query_result() -> list[dict[str, Any]]:
    """Sample database query result."""
    return [
        {"id": 1, "name": "Alice", "email": "alice@example.com", "created_at": "2024-01-01T00:00:00Z"},
        {"id": 2, "name": "Bob", "email": "bob@example.com", "created_at": "2024-01-02T00:00:00Z"},
        {"id": 3, "name": "Charlie", "email": "charlie@example.com", "created_at": "2024-01-03T00:00:00Z"},
    ]


@pytest.fixture
def sample_s3_object_list() -> list[dict[str, Any]]:
    """Sample S3 object listing."""
    return [
        {"Key": "folder/file1.txt", "Size": 1024, "LastModified": "2024-01-01T00:00:00Z"},
        {"Key": "folder/file2.txt", "Size": 2048, "LastModified": "2024-01-02T00:00:00Z"},
        {"Key": "folder/subfolder/file3.txt", "Size": 512, "LastModified": "2024-01-03T00:00:00Z"},
    ]


# =============================================================================
# Error Simulation Fixtures
# =============================================================================


@pytest.fixture
def connection_error_mock() -> MagicMock:
    """Mock that raises connection error."""
    mock = MagicMock()
    mock.side_effect = ConnectionError("Connection refused")
    return mock


@pytest.fixture
def timeout_error_mock() -> MagicMock:
    """Mock that raises timeout error."""
    mock = MagicMock()
    mock.side_effect = TimeoutError("Connection timed out")
    return mock
