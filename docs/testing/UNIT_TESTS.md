# BunStar Unit Testing Patterns

## Overview

Unit tests form the foundation of BunStar's test pyramid (70% of tests). These tests are fast, isolated, and provide immediate feedback during development.

---

## Table of Contents

1. [Unit Test Principles](#unit-test-principles)
2. [Test Fixtures](#test-fixtures)
3. [Database Client Unit Tests](#database-client-unit-tests)
4. [S3 Client Unit Tests](#s3-client-unit-tests)
5. [Connection Pool Unit Tests](#connection-pool-unit-tests)
6. [Configuration Unit Tests](#configuration-unit-tests)
7. [Error Handling Unit Tests](#error-handling-unit-tests)
8. [Property-Based Testing](#property-based-testing)

---

## Unit Test Principles

### What Makes a Good Unit Test

1. **Fast**: Execute in milliseconds, not seconds
2. **Isolated**: No external dependencies (DB, network, filesystem)
3. **Deterministic**: Same result every time
4. **Self-contained**: No shared state between tests
5. **Descriptive**: Clear naming that explains the behavior

### Naming Convention

```python
def test_<unit>_<scenario>_<expected_outcome>():
    """
    Test that <unit> <behavior> when <condition>.
    """
    pass

# Examples:
def test_connection_string_parses_postgres_url_correctly():
    ...

def test_pool_rejects_connection_when_exhausted():
    ...

def test_query_builder_escapes_special_characters():
    ...
```

---

## Test Fixtures

### Global Unit Test Fixtures

```python
# tests/unit/conftest.py
"""Unit test fixtures - no external dependencies allowed."""

from __future__ import annotations

import pytest
from typing import TYPE_CHECKING, Any, Generator
from unittest.mock import Mock, MagicMock, AsyncMock, patch
from datetime import datetime, timezone

if TYPE_CHECKING:
    from bunstar.database import DatabaseConfig
    from bunstar.s3 import S3Config


# ============================================================================
# Configuration Fixtures
# ============================================================================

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


# ============================================================================
# Mock Fixtures
# ============================================================================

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
        mock_process.communicate.return_value = (
            b'{"success": true, "data": []}',
            b""
        )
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


# ============================================================================
# Sample Data Fixtures
# ============================================================================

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


# ============================================================================
# Error Simulation Fixtures
# ============================================================================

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
```

---

## Database Client Unit Tests

### Connection String Parsing Tests

```python
# tests/unit/database/test_connection.py
"""Unit tests for database connection handling."""

from __future__ import annotations

import pytest
from unittest.mock import patch, MagicMock, AsyncMock

from bunstar.database.connection import (
    ConnectionString,
    parse_connection_string,
    build_connection_string,
    ConnectionConfig,
)
from bunstar.exceptions import (
    InvalidConnectionStringError,
    UnsupportedDialectError,
)


class TestConnectionStringParsing:
    """Tests for connection string parsing logic."""

    @pytest.mark.parametrize(
        "url,expected",
        [
            (
                "postgresql://user:pass@localhost:5432/mydb",
                {
                    "dialect": "postgresql",
                    "username": "user",
                    "password": "pass",
                    "host": "localhost",
                    "port": 5432,
                    "database": "mydb",
                },
            ),
            (
                "postgres://user:pass@localhost/mydb",
                {
                    "dialect": "postgresql",
                    "username": "user",
                    "password": "pass",
                    "host": "localhost",
                    "port": 5432,  # Default port
                    "database": "mydb",
                },
            ),
            (
                "mysql://root:secret@db.example.com:3307/app_db",
                {
                    "dialect": "mysql",
                    "username": "root",
                    "password": "secret",
                    "host": "db.example.com",
                    "port": 3307,
                    "database": "app_db",
                },
            ),
            (
                "sqlite:///path/to/database.db",
                {
                    "dialect": "sqlite",
                    "database": "/path/to/database.db",
                },
            ),
        ],
    )
    def test_parses_valid_connection_strings(
        self, url: str, expected: dict
    ) -> None:
        """Verify correct parsing of valid connection strings."""
        result = parse_connection_string(url)

        for key, value in expected.items():
            assert getattr(result, key) == value

    @pytest.mark.parametrize(
        "invalid_url,error_match",
        [
            ("", "Empty connection string"),
            ("not-a-url", "Invalid connection string format"),
            ("http://localhost/db", "Unsupported protocol"),
            ("postgresql://", "Missing database name"),
            ("postgresql://user@host", "Missing password"),
        ],
    )
    def test_rejects_invalid_connection_strings(
        self, invalid_url: str, error_match: str
    ) -> None:
        """Verify proper error handling for invalid connection strings."""
        with pytest.raises(InvalidConnectionStringError, match=error_match):
            parse_connection_string(invalid_url)

    def test_handles_special_characters_in_password(self) -> None:
        """Verify URL-encoded special characters are properly decoded."""
        # Password with special chars: p@ss:word/test
        url = "postgresql://user:p%40ss%3Aword%2Ftest@localhost/db"
        result = parse_connection_string(url)

        assert result.password == "p@ss:word/test"

    def test_extracts_query_parameters(self) -> None:
        """Verify query parameters are extracted as options."""
        url = "postgresql://user:pass@localhost/db?sslmode=require&connect_timeout=10"
        result = parse_connection_string(url)

        assert result.options["sslmode"] == "require"
        assert result.options["connect_timeout"] == "10"


class TestConnectionStringBuilding:
    """Tests for building connection strings from config."""

    def test_builds_postgres_connection_string(
        self, postgres_config: dict
    ) -> None:
        """Verify PostgreSQL connection string construction."""
        config = ConnectionConfig(**postgres_config)
        result = build_connection_string(config)

        assert result.startswith("postgresql://")
        assert "test_user" in result
        assert "localhost:5432" in result
        assert "test_db" in result

    def test_builds_mysql_connection_string(
        self, mysql_config: dict
    ) -> None:
        """Verify MySQL connection string construction."""
        config = ConnectionConfig(**mysql_config)
        result = build_connection_string(config)

        assert result.startswith("mysql://")
        assert "test_user" in result
        assert "localhost:3306" in result

    def test_masks_password_in_repr(self, postgres_config: dict) -> None:
        """Verify password is masked in string representation."""
        config = ConnectionConfig(**postgres_config)
        repr_str = repr(config)

        assert "test_password" not in repr_str
        assert "****" in repr_str or "REDACTED" in repr_str


class TestConnectionLifecycle:
    """Tests for connection lifecycle management."""

    @pytest.mark.asyncio
    async def test_connection_opens_successfully(
        self, mock_async_bun_runtime: AsyncMock, postgres_config: dict
    ) -> None:
        """Verify successful connection establishment."""
        from bunstar.database.connection import AsyncConnection

        mock_async_bun_runtime.return_value.communicate.return_value = (
            b'{"connected": true, "server_version": "15.0"}',
            b"",
        )

        conn = AsyncConnection(postgres_config)
        await conn.connect()

        assert conn.is_connected
        mock_async_bun_runtime.assert_called_once()

    @pytest.mark.asyncio
    async def test_connection_closes_properly(
        self, mock_async_bun_runtime: AsyncMock, postgres_config: dict
    ) -> None:
        """Verify connection is properly closed and resources released."""
        from bunstar.database.connection import AsyncConnection

        mock_async_bun_runtime.return_value.communicate.return_value = (
            b'{"connected": true}',
            b"",
        )

        conn = AsyncConnection(postgres_config)
        await conn.connect()
        await conn.close()

        assert not conn.is_connected

    @pytest.mark.asyncio
    async def test_connection_context_manager(
        self, mock_async_bun_runtime: AsyncMock, postgres_config: dict
    ) -> None:
        """Verify connection works as async context manager."""
        from bunstar.database.connection import AsyncConnection

        mock_async_bun_runtime.return_value.communicate.return_value = (
            b'{"connected": true}',
            b"",
        )

        async with AsyncConnection(postgres_config) as conn:
            assert conn.is_connected

        # Connection should be closed after exiting context
        assert not conn.is_connected
```

### Query Builder Unit Tests

```python
# tests/unit/database/test_query_builder.py
"""Unit tests for SQL query building utilities."""

from __future__ import annotations

import pytest
from typing import Any

from bunstar.database.query import (
    QueryBuilder,
    SelectQuery,
    InsertQuery,
    UpdateQuery,
    DeleteQuery,
    RawQuery,
)
from bunstar.exceptions import QueryBuildError


class TestSelectQueryBuilder:
    """Tests for SELECT query construction."""

    def test_builds_simple_select(self) -> None:
        """Verify simple SELECT * query."""
        query = SelectQuery().from_table("users")
        sql, params = query.build()

        assert sql == "SELECT * FROM users"
        assert params == []

    def test_builds_select_with_columns(self) -> None:
        """Verify SELECT with specific columns."""
        query = (
            SelectQuery()
            .select("id", "name", "email")
            .from_table("users")
        )
        sql, params = query.build()

        assert sql == "SELECT id, name, email FROM users"

    def test_builds_select_with_where(self) -> None:
        """Verify SELECT with WHERE clause."""
        query = (
            SelectQuery()
            .from_table("users")
            .where("id", "=", 1)
        )
        sql, params = query.build()

        assert sql == "SELECT * FROM users WHERE id = $1"
        assert params == [1]

    def test_builds_select_with_multiple_conditions(self) -> None:
        """Verify SELECT with multiple WHERE conditions."""
        query = (
            SelectQuery()
            .from_table("users")
            .where("active", "=", True)
            .where("age", ">=", 18)
            .where("country", "IN", ["US", "CA", "UK"])
        )
        sql, params = query.build()

        assert "WHERE" in sql
        assert "AND" in sql
        assert params == [True, 18, ["US", "CA", "UK"]]

    def test_builds_select_with_or_conditions(self) -> None:
        """Verify SELECT with OR conditions."""
        query = (
            SelectQuery()
            .from_table("users")
            .where("role", "=", "admin")
            .or_where("role", "=", "superuser")
        )
        sql, params = query.build()

        assert "OR" in sql
        assert params == ["admin", "superuser"]

    def test_builds_select_with_order(self) -> None:
        """Verify SELECT with ORDER BY."""
        query = (
            SelectQuery()
            .from_table("users")
            .order_by("created_at", "DESC")
            .order_by("name", "ASC")
        )
        sql, params = query.build()

        assert "ORDER BY created_at DESC, name ASC" in sql

    def test_builds_select_with_limit_offset(self) -> None:
        """Verify SELECT with LIMIT and OFFSET."""
        query = (
            SelectQuery()
            .from_table("users")
            .limit(10)
            .offset(20)
        )
        sql, params = query.build()

        assert "LIMIT 10" in sql
        assert "OFFSET 20" in sql

    def test_builds_select_with_join(self) -> None:
        """Verify SELECT with JOIN."""
        query = (
            SelectQuery()
            .select("users.name", "orders.total")
            .from_table("users")
            .join("orders", "users.id", "=", "orders.user_id")
        )
        sql, params = query.build()

        assert "JOIN orders ON users.id = orders.user_id" in sql

    @pytest.mark.parametrize(
        "invalid_input,error_match",
        [
            ({"table": ""}, "Table name cannot be empty"),
            ({"column": "id; DROP TABLE users"}, "Invalid column name"),
            ({"operator": "INVALID"}, "Unsupported operator"),
        ],
    )
    def test_rejects_sql_injection_attempts(
        self, invalid_input: dict, error_match: str
    ) -> None:
        """Verify SQL injection attempts are rejected."""
        with pytest.raises(QueryBuildError, match=error_match):
            if "table" in invalid_input:
                SelectQuery().from_table(invalid_input["table"])
            elif "column" in invalid_input:
                SelectQuery().select(invalid_input["column"])
            elif "operator" in invalid_input:
                SelectQuery().from_table("t").where("c", invalid_input["operator"], 1)


class TestInsertQueryBuilder:
    """Tests for INSERT query construction."""

    def test_builds_simple_insert(self) -> None:
        """Verify simple INSERT query."""
        query = InsertQuery("users").values({
            "name": "Alice",
            "email": "alice@example.com",
        })
        sql, params = query.build()

        assert sql.startswith("INSERT INTO users")
        assert "name" in sql
        assert "email" in sql
        assert params == ["Alice", "alice@example.com"]

    def test_builds_insert_returning(self) -> None:
        """Verify INSERT with RETURNING clause."""
        query = (
            InsertQuery("users")
            .values({"name": "Bob"})
            .returning("id", "created_at")
        )
        sql, params = query.build()

        assert "RETURNING id, created_at" in sql

    def test_builds_bulk_insert(self) -> None:
        """Verify bulk INSERT with multiple rows."""
        query = InsertQuery("users").values_many([
            {"name": "Alice", "email": "alice@example.com"},
            {"name": "Bob", "email": "bob@example.com"},
            {"name": "Charlie", "email": "charlie@example.com"},
        ])
        sql, params = query.build()

        assert sql.count("$") == 6  # 3 rows * 2 columns
        assert len(params) == 6


class TestUpdateQueryBuilder:
    """Tests for UPDATE query construction."""

    def test_builds_simple_update(self) -> None:
        """Verify simple UPDATE query."""
        query = (
            UpdateQuery("users")
            .set({"name": "Updated Name"})
            .where("id", "=", 1)
        )
        sql, params = query.build()

        assert sql.startswith("UPDATE users SET")
        assert "WHERE id = " in sql
        assert params == ["Updated Name", 1]

    def test_update_requires_where_clause(self) -> None:
        """Verify UPDATE without WHERE is rejected (safety check)."""
        query = UpdateQuery("users").set({"name": "Dangerous"})

        with pytest.raises(QueryBuildError, match="WHERE clause required"):
            query.build()

    def test_update_allows_unsafe_mode(self) -> None:
        """Verify unsafe UPDATE without WHERE when explicitly allowed."""
        query = (
            UpdateQuery("users")
            .set({"active": False})
            .unsafe()  # Explicitly allow no WHERE
        )
        sql, params = query.build()

        assert "WHERE" not in sql


class TestDeleteQueryBuilder:
    """Tests for DELETE query construction."""

    def test_builds_simple_delete(self) -> None:
        """Verify simple DELETE query."""
        query = DeleteQuery("users").where("id", "=", 1)
        sql, params = query.build()

        assert sql == "DELETE FROM users WHERE id = $1"
        assert params == [1]

    def test_delete_requires_where_clause(self) -> None:
        """Verify DELETE without WHERE is rejected (safety check)."""
        query = DeleteQuery("users")

        with pytest.raises(QueryBuildError, match="WHERE clause required"):
            query.build()


class TestRawQuery:
    """Tests for raw SQL query handling."""

    def test_executes_raw_query_with_params(self) -> None:
        """Verify raw query with positional parameters."""
        query = RawQuery(
            "SELECT * FROM users WHERE age > $1 AND country = $2",
            [18, "US"]
        )
        sql, params = query.build()

        assert sql == "SELECT * FROM users WHERE age > $1 AND country = $2"
        assert params == [18, "US"]

    def test_validates_param_count(self) -> None:
        """Verify parameter count matches placeholders."""
        with pytest.raises(QueryBuildError, match="Parameter count mismatch"):
            RawQuery(
                "SELECT * FROM users WHERE id = $1 AND name = $2",
                [1]  # Missing second parameter
            ).build()
```

---

## S3 Client Unit Tests

```python
# tests/unit/s3/test_client.py
"""Unit tests for S3 client functionality."""

from __future__ import annotations

import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from io import BytesIO

from bunstar.s3.client import S3Client, S3Config
from bunstar.s3.operations import (
    upload_file,
    download_file,
    delete_file,
    list_objects,
)
from bunstar.exceptions import (
    S3Error,
    S3BucketNotFoundError,
    S3ObjectNotFoundError,
    S3AccessDeniedError,
)


class TestS3ClientConfiguration:
    """Tests for S3 client configuration."""

    def test_creates_client_with_valid_config(
        self, s3_config: dict
    ) -> None:
        """Verify S3 client creation with valid configuration."""
        client = S3Client(**s3_config)

        assert client.bucket == "test-bucket"
        assert client.region == "us-east-1"

    def test_uses_default_region_when_not_specified(self) -> None:
        """Verify default region is used when not specified."""
        client = S3Client(
            bucket="my-bucket",
            access_key_id="key",
            secret_access_key="secret",
        )

        assert client.region == "us-east-1"  # Default

    def test_configures_custom_endpoint(self) -> None:
        """Verify custom endpoint configuration (e.g., for MinIO, LocalStack)."""
        client = S3Client(
            bucket="my-bucket",
            access_key_id="key",
            secret_access_key="secret",
            endpoint_url="http://localhost:9000",
        )

        assert client.endpoint_url == "http://localhost:9000"

    def test_validates_bucket_name_format(self) -> None:
        """Verify bucket name validation."""
        with pytest.raises(ValueError, match="Invalid bucket name"):
            S3Client(
                bucket="Invalid_Bucket_Name",  # Underscores not allowed
                access_key_id="key",
                secret_access_key="secret",
            )

    def test_masks_credentials_in_repr(self, s3_config: dict) -> None:
        """Verify credentials are masked in string representation."""
        client = S3Client(**s3_config)
        repr_str = repr(client)

        assert s3_config["secret_access_key"] not in repr_str
        assert "****" in repr_str or "REDACTED" in repr_str


class TestS3Operations:
    """Tests for S3 operations."""

    @pytest.fixture
    def mock_s3_client(self) -> MagicMock:
        """Mock S3 client with Bun runtime."""
        with patch("bunstar.s3.client.BunRuntime") as mock_runtime:
            mock_runtime.return_value.execute.return_value = {
                "success": True,
                "data": None,
            }
            client = S3Client(
                bucket="test-bucket",
                access_key_id="key",
                secret_access_key="secret",
            )
            yield client

    @pytest.mark.asyncio
    async def test_upload_file_from_bytes(
        self, mock_s3_client: S3Client
    ) -> None:
        """Verify file upload from bytes."""
        content = b"Hello, World!"

        result = await mock_s3_client.upload(
            key="test/hello.txt",
            body=content,
            content_type="text/plain",
        )

        assert result.key == "test/hello.txt"
        assert result.size == len(content)

    @pytest.mark.asyncio
    async def test_upload_file_from_stream(
        self, mock_s3_client: S3Client
    ) -> None:
        """Verify file upload from file-like object."""
        content = BytesIO(b"Stream content")

        result = await mock_s3_client.upload(
            key="test/stream.txt",
            body=content,
        )

        assert result.key == "test/stream.txt"

    @pytest.mark.asyncio
    async def test_download_file_to_bytes(
        self, mock_s3_client: S3Client
    ) -> None:
        """Verify file download to bytes."""
        expected_content = b"Downloaded content"

        with patch.object(
            mock_s3_client,
            "_execute",
            return_value={"data": expected_content.decode()},
        ):
            result = await mock_s3_client.download("test/file.txt")

        assert result == expected_content

    @pytest.mark.asyncio
    async def test_download_nonexistent_file_raises_error(
        self, mock_s3_client: S3Client
    ) -> None:
        """Verify proper error for missing object."""
        with patch.object(
            mock_s3_client,
            "_execute",
            side_effect=S3ObjectNotFoundError("Object not found"),
        ):
            with pytest.raises(S3ObjectNotFoundError):
                await mock_s3_client.download("nonexistent/file.txt")

    @pytest.mark.asyncio
    async def test_delete_file(self, mock_s3_client: S3Client) -> None:
        """Verify file deletion."""
        await mock_s3_client.delete("test/file.txt")

        # Should not raise

    @pytest.mark.asyncio
    async def test_list_objects_with_prefix(
        self, mock_s3_client: S3Client, sample_s3_object_list: list
    ) -> None:
        """Verify object listing with prefix filter."""
        with patch.object(
            mock_s3_client,
            "_execute",
            return_value={"data": sample_s3_object_list},
        ):
            objects = await mock_s3_client.list("folder/")

        assert len(objects) == 3
        assert all(obj["Key"].startswith("folder/") for obj in objects)

    @pytest.mark.asyncio
    async def test_generates_presigned_url(
        self, mock_s3_client: S3Client
    ) -> None:
        """Verify presigned URL generation."""
        url = await mock_s3_client.presigned_url(
            key="test/file.txt",
            expires_in=3600,
        )

        assert "test-bucket" in url
        assert "test/file.txt" in url
        assert "Expires=" in url


class TestS3ErrorHandling:
    """Tests for S3 error handling."""

    @pytest.fixture
    def error_client(self) -> S3Client:
        """S3 client configured to simulate errors."""
        return S3Client(
            bucket="test-bucket",
            access_key_id="key",
            secret_access_key="secret",
        )

    @pytest.mark.asyncio
    async def test_handles_bucket_not_found(
        self, error_client: S3Client
    ) -> None:
        """Verify bucket not found error handling."""
        with patch.object(
            error_client,
            "_execute",
            side_effect=S3BucketNotFoundError("Bucket not found"),
        ):
            with pytest.raises(S3BucketNotFoundError):
                await error_client.upload("key", b"data")

    @pytest.mark.asyncio
    async def test_handles_access_denied(
        self, error_client: S3Client
    ) -> None:
        """Verify access denied error handling."""
        with patch.object(
            error_client,
            "_execute",
            side_effect=S3AccessDeniedError("Access denied"),
        ):
            with pytest.raises(S3AccessDeniedError):
                await error_client.download("protected/file.txt")

    @pytest.mark.asyncio
    async def test_retries_on_transient_error(
        self, error_client: S3Client
    ) -> None:
        """Verify retry behavior on transient errors."""
        call_count = 0

        async def flaky_execute(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise S3Error("Temporary failure")
            return {"data": b"success"}

        with patch.object(error_client, "_execute", side_effect=flaky_execute):
            result = await error_client.download("test/file.txt")

        assert result == b"success"
        assert call_count == 3  # Failed twice, succeeded on third
```

---

## Connection Pool Unit Tests

```python
# tests/unit/database/test_pool.py
"""Unit tests for database connection pooling."""

from __future__ import annotations

import pytest
import asyncio
from unittest.mock import MagicMock, AsyncMock, patch
from typing import Any

from bunstar.database.pool import (
    ConnectionPool,
    PoolConfig,
    PoolExhaustedError,
    PoolClosedError,
)


class TestPoolConfiguration:
    """Tests for connection pool configuration."""

    def test_creates_pool_with_default_config(self) -> None:
        """Verify pool creation with default settings."""
        pool = ConnectionPool(
            connection_string="postgresql://user:pass@localhost/db"
        )

        assert pool.min_size == 1
        assert pool.max_size == 10
        assert pool.acquire_timeout == 30.0

    def test_creates_pool_with_custom_config(self) -> None:
        """Verify pool creation with custom settings."""
        config = PoolConfig(
            min_size=5,
            max_size=20,
            acquire_timeout=60.0,
            idle_timeout=300.0,
            max_lifetime=3600.0,
        )
        pool = ConnectionPool(
            connection_string="postgresql://user:pass@localhost/db",
            config=config,
        )

        assert pool.min_size == 5
        assert pool.max_size == 20
        assert pool.acquire_timeout == 60.0

    @pytest.mark.parametrize(
        "invalid_config,error_match",
        [
            ({"min_size": -1}, "min_size must be non-negative"),
            ({"max_size": 0}, "max_size must be positive"),
            ({"min_size": 20, "max_size": 10}, "min_size cannot exceed max_size"),
            ({"acquire_timeout": -1}, "timeout must be positive"),
        ],
    )
    def test_rejects_invalid_configuration(
        self, invalid_config: dict, error_match: str
    ) -> None:
        """Verify invalid pool configurations are rejected."""
        with pytest.raises(ValueError, match=error_match):
            PoolConfig(**invalid_config)


class TestPoolOperations:
    """Tests for connection pool operations."""

    @pytest.fixture
    def mock_pool(self) -> ConnectionPool:
        """Connection pool with mocked connections."""
        with patch("bunstar.database.pool.create_connection") as mock_create:
            mock_conn = AsyncMock()
            mock_conn.is_valid = True
            mock_create.return_value = mock_conn

            pool = ConnectionPool(
                connection_string="postgresql://user:pass@localhost/db",
                config=PoolConfig(min_size=2, max_size=5),
            )
            yield pool

    @pytest.mark.asyncio
    async def test_initializes_minimum_connections(
        self, mock_pool: ConnectionPool
    ) -> None:
        """Verify pool initializes with minimum connections."""
        await mock_pool.initialize()

        assert mock_pool.size >= mock_pool.min_size

    @pytest.mark.asyncio
    async def test_acquires_connection_from_pool(
        self, mock_pool: ConnectionPool
    ) -> None:
        """Verify connection acquisition from pool."""
        await mock_pool.initialize()

        conn = await mock_pool.acquire()

        assert conn is not None
        assert mock_pool.in_use == 1

    @pytest.mark.asyncio
    async def test_releases_connection_to_pool(
        self, mock_pool: ConnectionPool
    ) -> None:
        """Verify connection release back to pool."""
        await mock_pool.initialize()
        conn = await mock_pool.acquire()
        initial_available = mock_pool.available

        await mock_pool.release(conn)

        assert mock_pool.available == initial_available + 1
        assert mock_pool.in_use == 0

    @pytest.mark.asyncio
    async def test_context_manager_releases_connection(
        self, mock_pool: ConnectionPool
    ) -> None:
        """Verify async context manager releases connection."""
        await mock_pool.initialize()

        async with mock_pool.connection() as conn:
            assert mock_pool.in_use == 1

        assert mock_pool.in_use == 0

    @pytest.mark.asyncio
    async def test_grows_pool_when_needed(
        self, mock_pool: ConnectionPool
    ) -> None:
        """Verify pool grows when all connections in use."""
        await mock_pool.initialize()
        initial_size = mock_pool.size

        # Acquire all available connections
        conns = []
        for _ in range(mock_pool.available):
            conns.append(await mock_pool.acquire())

        # Acquire one more (should grow pool)
        extra_conn = await mock_pool.acquire()

        assert mock_pool.size > initial_size
        assert extra_conn is not None

        # Cleanup
        for conn in conns + [extra_conn]:
            await mock_pool.release(conn)

    @pytest.mark.asyncio
    async def test_raises_error_when_exhausted(
        self, mock_pool: ConnectionPool
    ) -> None:
        """Verify error when pool is exhausted and cannot grow."""
        await mock_pool.initialize()

        # Acquire all possible connections
        conns = []
        for _ in range(mock_pool.max_size):
            conns.append(await mock_pool.acquire())

        # Try to acquire one more
        with pytest.raises(PoolExhaustedError):
            await asyncio.wait_for(
                mock_pool.acquire(),
                timeout=0.1  # Short timeout for test
            )

        # Cleanup
        for conn in conns:
            await mock_pool.release(conn)

    @pytest.mark.asyncio
    async def test_closes_all_connections(
        self, mock_pool: ConnectionPool
    ) -> None:
        """Verify all connections are closed on pool close."""
        await mock_pool.initialize()

        await mock_pool.close()

        assert mock_pool.size == 0
        assert mock_pool.is_closed

    @pytest.mark.asyncio
    async def test_rejects_operations_when_closed(
        self, mock_pool: ConnectionPool
    ) -> None:
        """Verify operations are rejected after pool closure."""
        await mock_pool.initialize()
        await mock_pool.close()

        with pytest.raises(PoolClosedError):
            await mock_pool.acquire()


class TestPoolHealthChecks:
    """Tests for connection pool health monitoring."""

    @pytest.fixture
    def health_pool(self) -> ConnectionPool:
        """Pool configured for health check testing."""
        with patch("bunstar.database.pool.create_connection") as mock_create:
            mock_conn = AsyncMock()
            mock_conn.is_valid = True
            mock_conn.ping = AsyncMock(return_value=True)
            mock_create.return_value = mock_conn

            pool = ConnectionPool(
                connection_string="postgresql://user:pass@localhost/db",
                config=PoolConfig(
                    min_size=2,
                    max_size=5,
                    health_check_interval=1.0,
                ),
            )
            yield pool

    @pytest.mark.asyncio
    async def test_validates_connection_on_acquire(
        self, health_pool: ConnectionPool
    ) -> None:
        """Verify connection is validated before being returned."""
        await health_pool.initialize()

        async with health_pool.connection() as conn:
            conn.ping.assert_called()

    @pytest.mark.asyncio
    async def test_replaces_invalid_connection(
        self, health_pool: ConnectionPool
    ) -> None:
        """Verify invalid connections are replaced."""
        await health_pool.initialize()

        # Make first connection invalid
        with patch.object(
            health_pool,
            "_create_connection",
        ) as mock_create:
            mock_invalid = AsyncMock()
            mock_invalid.is_valid = False

            mock_valid = AsyncMock()
            mock_valid.is_valid = True
            mock_valid.ping = AsyncMock(return_value=True)

            mock_create.side_effect = [mock_invalid, mock_valid]

            async with health_pool.connection() as conn:
                assert conn.is_valid

    @pytest.mark.asyncio
    async def test_reports_pool_statistics(
        self, health_pool: ConnectionPool
    ) -> None:
        """Verify pool statistics are accurate."""
        await health_pool.initialize()

        stats = health_pool.stats()

        assert "size" in stats
        assert "available" in stats
        assert "in_use" in stats
        assert "min_size" in stats
        assert "max_size" in stats
        assert stats["size"] >= stats["available"]
```

---

## Configuration Unit Tests

```python
# tests/unit/core/test_config.py
"""Unit tests for configuration management."""

from __future__ import annotations

import pytest
import os
from pathlib import Path
from typing import Any
from unittest.mock import patch

from bunstar.config import (
    BunStarConfig,
    DatabaseConfig,
    S3Config,
    PoolConfig,
    load_config,
    ConfigurationError,
)


class TestConfigurationLoading:
    """Tests for configuration loading from various sources."""

    def test_loads_config_from_dict(self) -> None:
        """Verify configuration loading from dictionary."""
        config_dict = {
            "database": {
                "url": "postgresql://user:pass@localhost/db",
                "pool_size": 10,
            },
            "s3": {
                "bucket": "my-bucket",
                "region": "us-west-2",
            },
        }

        config = BunStarConfig.from_dict(config_dict)

        assert config.database.url == "postgresql://user:pass@localhost/db"
        assert config.database.pool_size == 10
        assert config.s3.bucket == "my-bucket"

    def test_loads_config_from_environment(self) -> None:
        """Verify configuration loading from environment variables."""
        env_vars = {
            "BUNSTAR_DATABASE_URL": "postgresql://env_user:pass@localhost/db",
            "BUNSTAR_DATABASE_POOL_SIZE": "20",
            "BUNSTAR_S3_BUCKET": "env-bucket",
            "BUNSTAR_S3_REGION": "eu-west-1",
        }

        with patch.dict(os.environ, env_vars):
            config = BunStarConfig.from_env()

        assert config.database.url == "postgresql://env_user:pass@localhost/db"
        assert config.database.pool_size == 20
        assert config.s3.bucket == "env-bucket"

    def test_loads_config_from_toml_file(self, tmp_path: Path) -> None:
        """Verify configuration loading from TOML file."""
        config_file = tmp_path / "bunstar.toml"
        config_file.write_text("""
[database]
url = "postgresql://file_user:pass@localhost/db"
pool_size = 15

[s3]
bucket = "file-bucket"
region = "ap-southeast-1"
""")

        config = BunStarConfig.from_file(config_file)

        assert config.database.url == "postgresql://file_user:pass@localhost/db"
        assert config.database.pool_size == 15
        assert config.s3.bucket == "file-bucket"

    def test_environment_overrides_file(self, tmp_path: Path) -> None:
        """Verify environment variables override file configuration."""
        config_file = tmp_path / "bunstar.toml"
        config_file.write_text("""
[database]
url = "postgresql://file_user:pass@localhost/db"
pool_size = 15
""")

        env_vars = {
            "BUNSTAR_DATABASE_POOL_SIZE": "30",  # Override file value
        }

        with patch.dict(os.environ, env_vars):
            config = BunStarConfig.from_file(config_file, allow_env_override=True)

        assert config.database.pool_size == 30  # From env
        assert config.database.url == "postgresql://file_user:pass@localhost/db"  # From file


class TestConfigurationValidation:
    """Tests for configuration validation."""

    def test_validates_required_fields(self) -> None:
        """Verify required fields are validated."""
        with pytest.raises(ConfigurationError, match="database.url is required"):
            BunStarConfig.from_dict({
                "database": {},  # Missing required url
            })

    @pytest.mark.parametrize(
        "field,value,error_match",
        [
            ("pool_size", -1, "pool_size must be positive"),
            ("pool_size", 0, "pool_size must be positive"),
            ("pool_timeout", -5.0, "pool_timeout must be positive"),
            ("max_overflow", -1, "max_overflow must be non-negative"),
        ],
    )
    def test_validates_numeric_bounds(
        self, field: str, value: Any, error_match: str
    ) -> None:
        """Verify numeric field validation."""
        config_dict = {
            "database": {
                "url": "postgresql://user:pass@localhost/db",
                field: value,
            },
        }

        with pytest.raises(ConfigurationError, match=error_match):
            BunStarConfig.from_dict(config_dict)

    def test_validates_ssl_mode(self) -> None:
        """Verify SSL mode validation."""
        config_dict = {
            "database": {
                "url": "postgresql://user:pass@localhost/db",
                "ssl_mode": "invalid_mode",
            },
        }

        with pytest.raises(ConfigurationError, match="Invalid ssl_mode"):
            BunStarConfig.from_dict(config_dict)


class TestConfigurationDefaults:
    """Tests for configuration default values."""

    def test_applies_default_pool_settings(self) -> None:
        """Verify default pool settings are applied."""
        config = BunStarConfig.from_dict({
            "database": {
                "url": "postgresql://user:pass@localhost/db",
            },
        })

        assert config.database.pool_size == 10  # Default
        assert config.database.pool_timeout == 30.0  # Default
        assert config.database.max_overflow == 5  # Default

    def test_applies_default_s3_settings(self) -> None:
        """Verify default S3 settings are applied."""
        config = BunStarConfig.from_dict({
            "database": {
                "url": "postgresql://user:pass@localhost/db",
            },
            "s3": {
                "bucket": "my-bucket",
            },
        })

        assert config.s3.region == "us-east-1"  # Default
        assert config.s3.use_ssl is True  # Default
```

---

## Error Handling Unit Tests

```python
# tests/unit/core/test_exceptions.py
"""Unit tests for exception handling and error formatting."""

from __future__ import annotations

import pytest

from bunstar.exceptions import (
    BunStarError,
    DatabaseError,
    ConnectionError,
    QueryError,
    TransactionError,
    S3Error,
    S3BucketNotFoundError,
    S3ObjectNotFoundError,
    ConfigurationError,
    format_error_message,
    is_retryable_error,
)


class TestExceptionHierarchy:
    """Tests for exception class hierarchy."""

    def test_all_exceptions_inherit_from_base(self) -> None:
        """Verify all exceptions inherit from BunStarError."""
        exceptions = [
            DatabaseError,
            ConnectionError,
            QueryError,
            TransactionError,
            S3Error,
            S3BucketNotFoundError,
            S3ObjectNotFoundError,
            ConfigurationError,
        ]

        for exc_class in exceptions:
            assert issubclass(exc_class, BunStarError)

    def test_database_exceptions_are_database_errors(self) -> None:
        """Verify database exceptions inherit from DatabaseError."""
        database_exceptions = [
            ConnectionError,
            QueryError,
            TransactionError,
        ]

        for exc_class in database_exceptions:
            assert issubclass(exc_class, DatabaseError)

    def test_s3_exceptions_are_s3_errors(self) -> None:
        """Verify S3 exceptions inherit from S3Error."""
        s3_exceptions = [
            S3BucketNotFoundError,
            S3ObjectNotFoundError,
        ]

        for exc_class in s3_exceptions:
            assert issubclass(exc_class, S3Error)


class TestErrorFormatting:
    """Tests for error message formatting."""

    def test_formats_error_with_context(self) -> None:
        """Verify error formatting includes context."""
        error = QueryError(
            "Syntax error",
            query="SELECT * FORM users",
            position=9,
        )

        formatted = format_error_message(error)

        assert "Syntax error" in formatted
        assert "SELECT * FORM users" in formatted
        assert "position" in formatted.lower()

    def test_formats_connection_error(self) -> None:
        """Verify connection error formatting."""
        error = ConnectionError(
            "Connection refused",
            host="localhost",
            port=5432,
            attempts=3,
        )

        formatted = format_error_message(error)

        assert "Connection refused" in formatted
        assert "localhost:5432" in formatted
        assert "3 attempts" in formatted or "attempts: 3" in formatted.lower()

    def test_masks_sensitive_data(self) -> None:
        """Verify sensitive data is masked in error messages."""
        error = ConnectionError(
            "Authentication failed",
            connection_string="postgresql://user:secret_pass@localhost/db",
        )

        formatted = format_error_message(error)

        assert "secret_pass" not in formatted
        assert "****" in formatted or "REDACTED" in formatted


class TestRetryableErrors:
    """Tests for retryable error identification."""

    @pytest.mark.parametrize(
        "error,expected_retryable",
        [
            (ConnectionError("Connection reset"), True),
            (ConnectionError("Connection refused"), True),
            (ConnectionError("Timeout"), True),
            (QueryError("Syntax error"), False),
            (S3Error("Temporary failure"), True),
            (S3BucketNotFoundError("Not found"), False),
            (ConfigurationError("Invalid config"), False),
        ],
    )
    def test_identifies_retryable_errors(
        self, error: BunStarError, expected_retryable: bool
    ) -> None:
        """Verify correct identification of retryable errors."""
        assert is_retryable_error(error) == expected_retryable

    def test_custom_retryable_predicate(self) -> None:
        """Verify custom retryable predicate can be provided."""
        error = QueryError("Deadlock detected")

        # Default: not retryable
        assert not is_retryable_error(error)

        # Custom predicate: deadlocks are retryable
        def deadlock_retryable(e: BunStarError) -> bool:
            return "deadlock" in str(e).lower()

        assert is_retryable_error(error, predicate=deadlock_retryable)
```

---

## Property-Based Testing

```python
# tests/unit/test_property_based.py
"""Property-based tests using Hypothesis."""

from __future__ import annotations

import pytest
from hypothesis import given, strategies as st, settings, assume
from string import ascii_letters, digits

from bunstar.database.query import (
    QueryBuilder,
    SelectQuery,
    escape_identifier,
    escape_value,
)
from bunstar.config import PoolConfig


class TestQueryBuilderProperties:
    """Property-based tests for query builder."""

    @given(
        table=st.text(
            alphabet=ascii_letters + digits + "_",
            min_size=1,
            max_size=64,
        ).filter(lambda x: x[0].isalpha())
    )
    def test_table_names_are_properly_escaped(self, table: str) -> None:
        """All valid table names should be properly escaped."""
        query = SelectQuery().from_table(table)
        sql, _ = query.build()

        # Table name should appear in query
        assert table in sql or escape_identifier(table) in sql

    @given(
        value=st.one_of(
            st.text(),
            st.integers(),
            st.floats(allow_nan=False),
            st.booleans(),
            st.none(),
        )
    )
    def test_values_are_parameterized_not_interpolated(self, value: Any) -> None:
        """All values should use parameterized queries, never interpolation."""
        query = (
            SelectQuery()
            .from_table("test")
            .where("col", "=", value)
        )
        sql, params = query.build()

        # Value should be in params, not in SQL string
        if value is not None:
            assert value in params
            # Value should not appear literally in SQL (except as placeholder)
            if isinstance(value, str) and len(value) > 0:
                assert value not in sql

    @given(
        columns=st.lists(
            st.text(
                alphabet=ascii_letters + digits + "_",
                min_size=1,
                max_size=32,
            ).filter(lambda x: x[0].isalpha()),
            min_size=1,
            max_size=10,
        )
    )
    def test_column_order_preserved(self, columns: list[str]) -> None:
        """Column order in SELECT should be preserved."""
        query = SelectQuery().select(*columns).from_table("test")
        sql, _ = query.build()

        # Find column positions in SQL
        positions = [sql.find(col) for col in columns]

        # Columns should appear in order
        assert positions == sorted(positions)


class TestPoolConfigProperties:
    """Property-based tests for pool configuration."""

    @given(
        min_size=st.integers(min_value=0, max_value=100),
        max_size=st.integers(min_value=1, max_value=100),
    )
    def test_min_max_relationship(self, min_size: int, max_size: int) -> None:
        """min_size should never exceed max_size."""
        assume(min_size <= max_size)

        config = PoolConfig(min_size=min_size, max_size=max_size)

        assert config.min_size <= config.max_size

    @given(
        min_size=st.integers(min_value=0, max_value=100),
        max_size=st.integers(min_value=1, max_value=100),
    )
    def test_invalid_min_max_rejected(self, min_size: int, max_size: int) -> None:
        """Invalid min/max combinations should be rejected."""
        assume(min_size > max_size)

        with pytest.raises(ValueError):
            PoolConfig(min_size=min_size, max_size=max_size)

    @given(
        timeout=st.floats(min_value=0.001, max_value=3600.0),
    )
    @settings(max_examples=50)
    def test_timeout_always_positive(self, timeout: float) -> None:
        """Timeout values should always be positive."""
        config = PoolConfig(acquire_timeout=timeout)

        assert config.acquire_timeout > 0


class TestEscapingProperties:
    """Property-based tests for SQL escaping."""

    @given(st.text())
    def test_escape_value_never_allows_injection(self, value: str) -> None:
        """Escaped values should never allow SQL injection."""
        escaped = escape_value(value)

        # Common injection patterns should be neutralized
        dangerous_patterns = [
            "'; DROP TABLE",
            "' OR '1'='1",
            "'; DELETE FROM",
            "' UNION SELECT",
        ]

        for pattern in dangerous_patterns:
            if pattern.lower() in value.lower():
                # Pattern should be escaped/parameterized
                assert pattern not in escaped or "$" in escaped

    @given(
        st.text(
            alphabet=ascii_letters + digits + "_",
            min_size=1,
            max_size=64,
        ).filter(lambda x: x[0].isalpha())
    )
    def test_identifier_escaping_is_idempotent(self, identifier: str) -> None:
        """Escaping an identifier twice should give same result."""
        once = escape_identifier(identifier)
        twice = escape_identifier(once)

        # Should be idempotent or consistently quoted
        assert once == twice or once in twice
```

---

## Running Unit Tests

### Quick Commands

```bash
# Run all unit tests
pytest tests/unit -v

# Run with coverage
pytest tests/unit --cov=bunstar --cov-report=term-missing

# Run specific test file
pytest tests/unit/database/test_connection.py -v

# Run tests matching pattern
pytest tests/unit -k "test_connection" -v

# Run in parallel
pytest tests/unit -n auto

# Run with profiling
pytest tests/unit --profile

# Run property-based tests with more examples
pytest tests/unit/test_property_based.py --hypothesis-show-statistics
```

### Make Targets

```makefile
# Makefile
.PHONY: test-unit test-unit-cov test-unit-fast

test-unit:
	pytest tests/unit -v --tb=short

test-unit-cov:
	pytest tests/unit \
		--cov=bunstar \
		--cov-report=term-missing \
		--cov-report=html:htmlcov \
		--cov-fail-under=80

test-unit-fast:
	pytest tests/unit -n auto --tb=line -q
```
