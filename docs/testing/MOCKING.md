# BunStar Mocking & Fixture Strategies

## Overview

This document defines mock and fixture strategies for testing BunStar components in isolation. Proper mocking enables fast, reliable unit tests while integration tests use real services.

---

## Table of Contents

1. [Mocking Philosophy](#mocking-philosophy)
2. [Bun Runtime Mocking](#bun-runtime-mocking)
3. [Database Connection Mocking](#database-connection-mocking)
4. [S3 Client Mocking](#s3-client-mocking)
5. [Test Factories](#test-factories)
6. [Fixture Organization](#fixture-organization)
7. [Advanced Patterns](#advanced-patterns)

---

## Mocking Philosophy

### When to Mock

| Scenario | Mock | Real |
|----------|------|------|
| Unit tests | Always | Never |
| Integration tests | External services only | Internal components |
| E2E tests | Nothing | Everything |
| Performance tests | Nothing | Everything |

### Mock Hierarchy

```
BunStar Test Mocking Hierarchy
==============================

Level 1: Bun Runtime Mock (fastest)
├── Mocks subprocess calls to Bun
├── Returns predefined JSON responses
└── No actual JavaScript execution

Level 2: Database Connection Mock
├── Mocks connection pool
├── Returns predefined query results
└── No actual database calls

Level 3: S3 Client Mock
├── Mocks Bun.s3 operations
├── Uses in-memory storage
└── No actual S3 API calls

Level 4: Moto/LocalStack (integration)
├── Real S3 API simulation
├── Local service containers
└── Actual network calls
```

### Core Principles

1. **Mock at the boundary**: Mock external dependencies, not internal logic
2. **Use realistic data**: Mock responses should match real API shapes
3. **Fail predictably**: Mock errors should behave like real errors
4. **Stay maintainable**: Update mocks when APIs change

---

## Bun Runtime Mocking

### BunRuntime Mock Implementation

```python
# tests/mocks/bun_runtime.py
"""Mock implementations for Bun runtime."""

from __future__ import annotations

import json
import asyncio
from typing import Any, Callable, Awaitable
from dataclasses import dataclass, field
from unittest.mock import MagicMock, AsyncMock


@dataclass
class MockBunProcess:
    """Mock Bun subprocess result."""

    returncode: int = 0
    stdout: bytes = b"{}"
    stderr: bytes = b""

    @classmethod
    def success(cls, data: Any) -> "MockBunProcess":
        """Create successful process result."""
        return cls(
            returncode=0,
            stdout=json.dumps(data).encode(),
            stderr=b"",
        )

    @classmethod
    def error(cls, message: str, code: int = 1) -> "MockBunProcess":
        """Create error process result."""
        return cls(
            returncode=code,
            stdout=b"",
            stderr=message.encode(),
        )


@dataclass
class MockBunRuntime:
    """Mock Bun runtime for unit testing."""

    responses: dict[str, Any] = field(default_factory=dict)
    call_history: list[dict] = field(default_factory=list)
    default_response: Any = field(default_factory=lambda: {"success": True})

    def set_response(self, script_pattern: str, response: Any) -> None:
        """Set response for a script pattern."""
        self.responses[script_pattern] = response

    def set_error(self, script_pattern: str, error_message: str) -> None:
        """Set error response for a script pattern."""
        self.responses[script_pattern] = MockBunProcess.error(error_message)

    async def execute(
        self,
        script: str,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> Any:
        """Mock script execution."""
        self.call_history.append({
            "script": script,
            "args": args,
            "env": env,
            "timeout": timeout,
        })

        # Find matching response
        for pattern, response in self.responses.items():
            if pattern in str(script):
                if isinstance(response, MockBunProcess):
                    if response.returncode != 0:
                        raise RuntimeError(response.stderr.decode())
                    return json.loads(response.stdout)
                return response

        return self.default_response

    def reset(self) -> None:
        """Reset mock state."""
        self.responses.clear()
        self.call_history.clear()


class MockBunSQL:
    """Mock for Bun.SQL operations."""

    def __init__(self):
        self.queries: list[dict] = []
        self.results: dict[str, list[dict]] = {}
        self.error_patterns: dict[str, Exception] = {}
        self.connected: bool = True

    def set_result(self, query_pattern: str, result: list[dict]) -> None:
        """Set result for a query pattern."""
        self.results[query_pattern] = result

    def set_error(self, query_pattern: str, error: Exception) -> None:
        """Set error for a query pattern."""
        self.error_patterns[query_pattern] = error

    async def execute(
        self,
        query: str,
        params: list[Any] | None = None,
    ) -> list[dict]:
        """Mock query execution."""
        self.queries.append({"query": query, "params": params})

        # Check for error patterns
        for pattern, error in self.error_patterns.items():
            if pattern.lower() in query.lower():
                raise error

        # Find matching result
        for pattern, result in self.results.items():
            if pattern.lower() in query.lower():
                return result

        # Default: empty result for SELECT, affected count for others
        if query.strip().upper().startswith("SELECT"):
            return []
        return [{"affected_rows": 1}]

    async def execute_many(
        self,
        query: str,
        params_list: list[list[Any]],
    ) -> int:
        """Mock bulk execution."""
        for params in params_list:
            await self.execute(query, params)
        return len(params_list)

    async def close(self) -> None:
        """Mock connection close."""
        self.connected = False


class MockBunS3:
    """Mock for Bun.s3 operations."""

    def __init__(self, bucket: str = "test-bucket"):
        self.bucket = bucket
        self.storage: dict[str, bytes] = {}
        self.metadata: dict[str, dict] = {}

    async def upload(
        self,
        key: str,
        body: bytes,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
    ) -> dict:
        """Mock S3 upload."""
        self.storage[key] = body
        self.metadata[key] = {
            "content_type": content_type,
            "size": len(body),
            "metadata": metadata or {},
        }
        return {"key": key, "size": len(body)}

    async def download(self, key: str) -> bytes:
        """Mock S3 download."""
        if key not in self.storage:
            raise KeyError(f"Object not found: {key}")
        return self.storage[key]

    async def delete(self, key: str) -> None:
        """Mock S3 delete."""
        self.storage.pop(key, None)
        self.metadata.pop(key, None)

    async def list(self, prefix: str = "") -> list[dict]:
        """Mock S3 list."""
        return [
            {
                "Key": key,
                "Size": meta["size"],
                "ContentType": meta["content_type"],
            }
            for key, meta in self.metadata.items()
            if key.startswith(prefix)
        ]

    async def exists(self, key: str) -> bool:
        """Mock S3 exists check."""
        return key in self.storage

    def reset(self) -> None:
        """Reset mock storage."""
        self.storage.clear()
        self.metadata.clear()
```

### Bun Runtime Fixtures

```python
# tests/unit/conftest.py (additional fixtures)
"""Bun runtime mock fixtures."""

import pytest
from unittest.mock import patch, AsyncMock
from tests.mocks.bun_runtime import MockBunRuntime, MockBunSQL, MockBunS3


@pytest.fixture
def mock_bun_runtime() -> MockBunRuntime:
    """Mock Bun runtime for unit tests."""
    return MockBunRuntime()


@pytest.fixture
def mock_bun_sql() -> MockBunSQL:
    """Mock Bun.SQL for unit tests."""
    return MockBunSQL()


@pytest.fixture
def mock_bun_s3() -> MockBunS3:
    """Mock Bun.s3 for unit tests."""
    return MockBunS3()


@pytest.fixture
def patched_bun_runtime(mock_bun_runtime: MockBunRuntime):
    """Patch BunRuntime class with mock."""
    with patch("bunstar.runtime.BunRuntime", return_value=mock_bun_runtime):
        yield mock_bun_runtime


@pytest.fixture
def patched_bun_sql(mock_bun_sql: MockBunSQL):
    """Patch Bun.SQL operations."""
    with patch("bunstar.database.connection.BunSQL", return_value=mock_bun_sql):
        yield mock_bun_sql


@pytest.fixture
def patched_bun_s3(mock_bun_s3: MockBunS3):
    """Patch Bun.s3 operations."""
    with patch("bunstar.s3.client.BunS3", return_value=mock_bun_s3):
        yield mock_bun_s3
```

---

## Database Connection Mocking

### Connection Pool Mock

```python
# tests/mocks/database.py
"""Mock implementations for database connections."""

from __future__ import annotations

import asyncio
from typing import Any, Optional, Callable, Awaitable
from dataclasses import dataclass, field
from contextlib import asynccontextmanager


@dataclass
class MockConnection:
    """Mock database connection."""

    id: int
    is_valid: bool = True
    is_closed: bool = False
    in_transaction: bool = False
    executed_queries: list[dict] = field(default_factory=list)
    query_results: dict[str, list[dict]] = field(default_factory=dict)

    async def execute(
        self,
        query: str,
        params: list[Any] | None = None,
    ) -> list[dict]:
        """Mock query execution."""
        self.executed_queries.append({"query": query, "params": params})

        # Find matching result
        for pattern, result in self.query_results.items():
            if pattern.lower() in query.lower():
                return result.copy()

        # Default behavior based on query type
        query_upper = query.strip().upper()
        if query_upper.startswith("SELECT"):
            return []
        elif query_upper.startswith("INSERT"):
            return [{"id": 1}]  # Simulated insert ID
        elif query_upper.startswith(("UPDATE", "DELETE")):
            return [{"affected_rows": 1}]
        return []

    async def execute_many(
        self,
        query: str,
        params_list: list[list[Any]],
    ) -> int:
        """Mock bulk execution."""
        for params in params_list:
            await self.execute(query, params)
        return len(params_list)

    async def ping(self) -> bool:
        """Mock connection health check."""
        return self.is_valid and not self.is_closed

    async def close(self) -> None:
        """Mock connection close."""
        self.is_closed = True

    @asynccontextmanager
    async def transaction(self):
        """Mock transaction context manager."""
        self.in_transaction = True
        try:
            yield self
        except Exception:
            # Rollback simulation
            raise
        finally:
            self.in_transaction = False


@dataclass
class MockConnectionPool:
    """Mock connection pool."""

    min_size: int = 1
    max_size: int = 10
    _connections: list[MockConnection] = field(default_factory=list)
    _available: list[MockConnection] = field(default_factory=list)
    _in_use: set[int] = field(default_factory=set)
    _closed: bool = False
    _next_id: int = 0

    def __post_init__(self):
        """Initialize pool with minimum connections."""
        for _ in range(self.min_size):
            conn = self._create_connection()
            self._available.append(conn)

    def _create_connection(self) -> MockConnection:
        """Create a new mock connection."""
        self._next_id += 1
        conn = MockConnection(id=self._next_id)
        self._connections.append(conn)
        return conn

    @property
    def size(self) -> int:
        return len(self._connections)

    @property
    def available(self) -> int:
        return len(self._available)

    @property
    def in_use(self) -> int:
        return len(self._in_use)

    @property
    def is_closed(self) -> bool:
        return self._closed

    async def acquire(self, timeout: float = 30.0) -> MockConnection:
        """Acquire a connection from the pool."""
        if self._closed:
            raise RuntimeError("Pool is closed")

        if self._available:
            conn = self._available.pop()
        elif len(self._connections) < self.max_size:
            conn = self._create_connection()
        else:
            # Wait for available connection
            await asyncio.sleep(0.01)  # Simulate wait
            if not self._available:
                raise TimeoutError("Pool exhausted")
            conn = self._available.pop()

        self._in_use.add(conn.id)
        return conn

    async def release(self, conn: MockConnection) -> None:
        """Release a connection back to the pool."""
        if conn.id in self._in_use:
            self._in_use.remove(conn.id)
            if conn.is_valid and not conn.is_closed:
                self._available.append(conn)

    @asynccontextmanager
    async def connection(self):
        """Context manager for connection acquisition."""
        conn = await self.acquire()
        try:
            yield conn
        finally:
            await self.release(conn)

    async def close(self) -> None:
        """Close all connections in the pool."""
        self._closed = True
        for conn in self._connections:
            await conn.close()
        self._connections.clear()
        self._available.clear()
        self._in_use.clear()

    def stats(self) -> dict[str, Any]:
        """Return pool statistics."""
        return {
            "size": self.size,
            "available": self.available,
            "in_use": self.in_use,
            "min_size": self.min_size,
            "max_size": self.max_size,
        }


class MockDatabaseClient:
    """Mock database client with connection pool."""

    def __init__(
        self,
        connection_url: str = "postgresql://test:test@localhost/test",
        pool_size: int = 10,
    ):
        self.connection_url = connection_url
        self.pool = MockConnectionPool(min_size=1, max_size=pool_size)
        self._connected = False
        self.query_results: dict[str, list[dict]] = {}

    @property
    def is_connected(self) -> bool:
        return self._connected

    async def connect(self) -> None:
        """Connect to database (mock)."""
        self._connected = True

    async def close(self) -> None:
        """Close database connection."""
        await self.pool.close()
        self._connected = False

    def set_query_result(self, pattern: str, result: list[dict]) -> None:
        """Set mock result for query pattern."""
        self.query_results[pattern] = result
        # Also set on all existing connections
        for conn in self.pool._connections:
            conn.query_results[pattern] = result

    async def execute(
        self,
        query: str,
        params: list[Any] | None = None,
    ) -> list[dict]:
        """Execute query."""
        async with self.pool.connection() as conn:
            # Apply client-level query results to connection
            conn.query_results.update(self.query_results)
            return await conn.execute(query, params)

    async def execute_many(
        self,
        query: str,
        params_list: list[list[Any]],
    ) -> int:
        """Execute bulk query."""
        async with self.pool.connection() as conn:
            return await conn.execute_many(query, params_list)

    @asynccontextmanager
    async def transaction(self):
        """Start a transaction."""
        async with self.pool.connection() as conn:
            async with conn.transaction():
                yield conn

    def connection(self):
        """Get connection context manager."""
        return self.pool.connection()
```

### Database Mock Fixtures

```python
# tests/unit/database/conftest.py
"""Database-specific mock fixtures."""

import pytest
from tests.mocks.database import MockDatabaseClient, MockConnectionPool, MockConnection


@pytest.fixture
def mock_db_client() -> MockDatabaseClient:
    """Mock database client for unit tests."""
    client = MockDatabaseClient()
    return client


@pytest.fixture
async def connected_mock_db(mock_db_client: MockDatabaseClient):
    """Connected mock database client."""
    await mock_db_client.connect()
    yield mock_db_client
    await mock_db_client.close()


@pytest.fixture
def mock_pool() -> MockConnectionPool:
    """Mock connection pool."""
    return MockConnectionPool(min_size=2, max_size=10)


@pytest.fixture
def mock_connection() -> MockConnection:
    """Single mock connection."""
    return MockConnection(id=1)


@pytest.fixture
def db_with_users(mock_db_client: MockDatabaseClient) -> MockDatabaseClient:
    """Mock database pre-populated with user query results."""
    mock_db_client.set_query_result(
        "SELECT * FROM users",
        [
            {"id": 1, "name": "Alice", "email": "alice@example.com"},
            {"id": 2, "name": "Bob", "email": "bob@example.com"},
        ]
    )
    mock_db_client.set_query_result(
        "SELECT * FROM users WHERE id",
        [{"id": 1, "name": "Alice", "email": "alice@example.com"}]
    )
    return mock_db_client
```

---

## S3 Client Mocking

### S3 Mock Implementation

```python
# tests/mocks/s3.py
"""Mock implementations for S3 operations."""

from __future__ import annotations

import io
import hashlib
from typing import Any, Optional, BinaryIO
from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class MockS3Object:
    """Mock S3 object."""

    key: str
    body: bytes
    content_type: str = "application/octet-stream"
    metadata: dict[str, str] = field(default_factory=dict)
    last_modified: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    etag: str = ""

    def __post_init__(self):
        if not self.etag:
            self.etag = hashlib.md5(self.body).hexdigest()

    @property
    def size(self) -> int:
        return len(self.body)


@dataclass
class MockS3ListResult:
    """Mock S3 list operation result."""

    objects: list[MockS3Object]
    is_truncated: bool = False
    next_continuation_token: str | None = None


class MockS3Client:
    """Mock S3 client for unit testing."""

    def __init__(
        self,
        bucket: str = "test-bucket",
        region: str = "us-east-1",
    ):
        self.bucket = bucket
        self.region = region
        self._storage: dict[str, MockS3Object] = {}
        self._upload_callbacks: list[callable] = []
        self._download_callbacks: list[callable] = []

    # ========================================================================
    # Test Setup Methods
    # ========================================================================

    def put_object(
        self,
        key: str,
        body: bytes,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
    ) -> MockS3Object:
        """Pre-populate storage with an object."""
        obj = MockS3Object(
            key=key,
            body=body,
            content_type=content_type,
            metadata=metadata or {},
        )
        self._storage[key] = obj
        return obj

    def reset(self) -> None:
        """Clear all stored objects."""
        self._storage.clear()

    def on_upload(self, callback: callable) -> None:
        """Register callback for upload operations."""
        self._upload_callbacks.append(callback)

    def on_download(self, callback: callable) -> None:
        """Register callback for download operations."""
        self._download_callbacks.append(callback)

    # ========================================================================
    # S3 Operations
    # ========================================================================

    async def upload(
        self,
        key: str,
        body: bytes | BinaryIO,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
    ) -> MockS3Object:
        """Mock file upload."""
        if hasattr(body, "read"):
            body = body.read()

        obj = MockS3Object(
            key=key,
            body=body,
            content_type=content_type,
            metadata=metadata or {},
        )
        self._storage[key] = obj

        for callback in self._upload_callbacks:
            callback(key, body)

        return obj

    async def download(self, key: str) -> bytes:
        """Mock file download."""
        if key not in self._storage:
            raise KeyError(f"NoSuchKey: {key}")

        body = self._storage[key].body

        for callback in self._download_callbacks:
            callback(key, body)

        return body

    async def download_to(self, key: str, destination: BinaryIO) -> int:
        """Mock streaming download."""
        body = await self.download(key)
        destination.write(body)
        return len(body)

    async def delete(self, key: str) -> None:
        """Mock file deletion."""
        self._storage.pop(key, None)

    async def delete_many(self, keys: list[str]) -> dict:
        """Mock bulk deletion."""
        deleted = []
        for key in keys:
            if key in self._storage:
                del self._storage[key]
                deleted.append(key)
        return {"deleted_count": len(deleted), "deleted": deleted}

    async def exists(self, key: str) -> bool:
        """Check if object exists."""
        return key in self._storage

    async def head(self, key: str) -> MockS3Object:
        """Get object metadata."""
        if key not in self._storage:
            raise KeyError(f"NoSuchKey: {key}")
        return self._storage[key]

    async def list(
        self,
        prefix: str = "",
        max_keys: int = 1000,
        continuation_token: str | None = None,
    ) -> MockS3ListResult:
        """Mock list objects."""
        matching = [
            obj for key, obj in self._storage.items()
            if key.startswith(prefix)
        ]

        # Sort by key for consistent ordering
        matching.sort(key=lambda x: x.key)

        # Handle pagination
        start_idx = 0
        if continuation_token:
            start_idx = int(continuation_token)

        end_idx = start_idx + max_keys
        page = matching[start_idx:end_idx]

        is_truncated = end_idx < len(matching)
        next_token = str(end_idx) if is_truncated else None

        return MockS3ListResult(
            objects=page,
            is_truncated=is_truncated,
            next_continuation_token=next_token,
        )

    async def presigned_download_url(
        self,
        key: str,
        expires_in: int = 3600,
    ) -> str:
        """Generate mock presigned download URL."""
        return f"https://{self.bucket}.s3.{self.region}.amazonaws.com/{key}?X-Amz-Expires={expires_in}&X-Amz-Signature=mock"

    async def presigned_upload_url(
        self,
        key: str,
        expires_in: int = 3600,
        content_type: str | None = None,
    ) -> str:
        """Generate mock presigned upload URL."""
        url = f"https://{self.bucket}.s3.{self.region}.amazonaws.com/{key}?X-Amz-Expires={expires_in}&X-Amz-Signature=mock"
        if content_type:
            url += f"&Content-Type={content_type}"
        return url

    async def copy(self, source_key: str, dest_key: str) -> MockS3Object:
        """Copy object within bucket."""
        if source_key not in self._storage:
            raise KeyError(f"NoSuchKey: {source_key}")

        source = self._storage[source_key]
        dest = MockS3Object(
            key=dest_key,
            body=source.body,
            content_type=source.content_type,
            metadata=source.metadata.copy(),
        )
        self._storage[dest_key] = dest
        return dest


class MockS3ClientWithErrors(MockS3Client):
    """Mock S3 client that can simulate errors."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._error_patterns: dict[str, Exception] = {}
        self._transient_errors: dict[str, int] = {}  # key -> remaining failures

    def simulate_error(self, key_pattern: str, error: Exception) -> None:
        """Configure error for matching keys."""
        self._error_patterns[key_pattern] = error

    def simulate_transient_error(
        self,
        key_pattern: str,
        error: Exception,
        failure_count: int = 2,
    ) -> None:
        """Configure transient error that succeeds after N failures."""
        self._error_patterns[key_pattern] = error
        self._transient_errors[key_pattern] = failure_count

    def _check_error(self, key: str) -> None:
        """Check if operation should fail."""
        for pattern, error in self._error_patterns.items():
            if pattern in key:
                if pattern in self._transient_errors:
                    if self._transient_errors[pattern] > 0:
                        self._transient_errors[pattern] -= 1
                        raise error
                else:
                    raise error

    async def upload(self, key: str, body: bytes, **kwargs) -> MockS3Object:
        self._check_error(key)
        return await super().upload(key, body, **kwargs)

    async def download(self, key: str) -> bytes:
        self._check_error(key)
        return await super().download(key)
```

### S3 Mock Fixtures

```python
# tests/unit/s3/conftest.py
"""S3-specific mock fixtures."""

import pytest
from tests.mocks.s3 import MockS3Client, MockS3ClientWithErrors


@pytest.fixture
def mock_s3_client() -> MockS3Client:
    """Mock S3 client for unit tests."""
    return MockS3Client(bucket="test-bucket", region="us-east-1")


@pytest.fixture
def mock_s3_with_errors() -> MockS3ClientWithErrors:
    """Mock S3 client that can simulate errors."""
    return MockS3ClientWithErrors(bucket="test-bucket", region="us-east-1")


@pytest.fixture
def s3_with_files(mock_s3_client: MockS3Client) -> MockS3Client:
    """S3 client pre-populated with test files."""
    mock_s3_client.put_object("test/file1.txt", b"Content 1")
    mock_s3_client.put_object("test/file2.txt", b"Content 2")
    mock_s3_client.put_object("test/data.json", b'{"key": "value"}')
    mock_s3_client.put_object("other/file.txt", b"Other content")
    return mock_s3_client


@pytest.fixture
def s3_with_large_listing(mock_s3_client: MockS3Client) -> MockS3Client:
    """S3 client with many objects for pagination testing."""
    for i in range(100):
        mock_s3_client.put_object(
            f"listing/file_{i:04d}.txt",
            f"Content {i}".encode(),
        )
    return mock_s3_client
```

---

## Test Factories

### Model Factories with Polyfactory

```python
# tests/fixtures/factories.py
"""Test data factories using polyfactory."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import random
import string

from polyfactory.factories.pydantic_factory import ModelFactory
from polyfactory import Use

# Import your models
from bunstar.models import (
    User,
    Product,
    Order,
    OrderItem,
    S3Object,
    QueryResult,
)


def random_email() -> str:
    """Generate random email address."""
    username = "".join(random.choices(string.ascii_lowercase, k=8))
    domain = random.choice(["example.com", "test.org", "demo.net"])
    return f"{username}@{domain}"


def random_sku() -> str:
    """Generate random SKU."""
    return f"SKU-{random.randint(100000, 999999)}"


class UserFactory(ModelFactory):
    """Factory for User model."""

    __model__ = User

    id = Use(lambda: random.randint(1, 10000))
    name = Use(lambda: f"User_{random.randint(1, 1000)}")
    email = Use(random_email)
    age = Use(lambda: random.randint(18, 80))
    is_active = True
    created_at = Use(lambda: datetime.now(timezone.utc))


class AdminUserFactory(UserFactory):
    """Factory for admin users."""

    is_admin = True
    name = Use(lambda: f"Admin_{random.randint(1, 100)}")


class ProductFactory(ModelFactory):
    """Factory for Product model."""

    __model__ = Product

    id = Use(lambda: random.randint(1, 10000))
    name = Use(lambda: f"Product_{random.randint(1, 1000)}")
    sku = Use(random_sku)
    price = Use(lambda: round(random.uniform(9.99, 999.99), 2))
    stock = Use(lambda: random.randint(0, 100))
    is_active = True


class OrderFactory(ModelFactory):
    """Factory for Order model."""

    __model__ = Order

    id = Use(lambda: random.randint(1, 10000))
    user_id = Use(lambda: random.randint(1, 1000))
    status = Use(lambda: random.choice(["pending", "paid", "shipped", "delivered"]))
    total = Use(lambda: round(random.uniform(10.0, 1000.0), 2))
    created_at = Use(lambda: datetime.now(timezone.utc))


class OrderItemFactory(ModelFactory):
    """Factory for OrderItem model."""

    __model__ = OrderItem

    id = Use(lambda: random.randint(1, 10000))
    order_id = Use(lambda: random.randint(1, 1000))
    product_id = Use(lambda: random.randint(1, 1000))
    quantity = Use(lambda: random.randint(1, 10))
    price = Use(lambda: round(random.uniform(9.99, 199.99), 2))


class S3ObjectFactory(ModelFactory):
    """Factory for S3Object model."""

    __model__ = S3Object

    key = Use(lambda: f"uploads/{random.randint(1, 10000)}/file.txt")
    size = Use(lambda: random.randint(100, 1000000))
    content_type = "application/octet-stream"
    etag = Use(lambda: "".join(random.choices("0123456789abcdef", k=32)))
    last_modified = Use(lambda: datetime.now(timezone.utc))


# ============================================================================
# Factory Helpers
# ============================================================================

class TestDataBuilder:
    """Builder for complex test data scenarios."""

    @staticmethod
    def user_with_orders(order_count: int = 3) -> tuple[User, list[Order]]:
        """Create user with associated orders."""
        user = UserFactory.build()
        orders = [
            OrderFactory.build(user_id=user.id)
            for _ in range(order_count)
        ]
        return user, orders

    @staticmethod
    def order_with_items(item_count: int = 5) -> tuple[Order, list[OrderItem]]:
        """Create order with associated items."""
        order = OrderFactory.build()
        items = [
            OrderItemFactory.build(order_id=order.id)
            for _ in range(item_count)
        ]
        # Update order total based on items
        order.total = sum(item.price * item.quantity for item in items)
        return order, items

    @staticmethod
    def complete_order_scenario() -> dict[str, Any]:
        """Create complete order scenario with all related data."""
        user = UserFactory.build()
        products = ProductFactory.batch(5)
        order = OrderFactory.build(user_id=user.id)

        items = []
        total = 0
        for product in products[:3]:
            quantity = random.randint(1, 3)
            item = OrderItemFactory.build(
                order_id=order.id,
                product_id=product.id,
                quantity=quantity,
                price=product.price,
            )
            items.append(item)
            total += item.price * item.quantity

        order.total = round(total, 2)

        return {
            "user": user,
            "products": products,
            "order": order,
            "items": items,
        }
```

### Factory Fixtures

```python
# tests/fixtures/conftest.py
"""Factory-based fixtures."""

import pytest
from tests.fixtures.factories import (
    UserFactory,
    AdminUserFactory,
    ProductFactory,
    OrderFactory,
    TestDataBuilder,
)


@pytest.fixture
def user():
    """Single user."""
    return UserFactory.build()


@pytest.fixture
def admin_user():
    """Admin user."""
    return AdminUserFactory.build()


@pytest.fixture
def users():
    """Batch of users."""
    return UserFactory.batch(10)


@pytest.fixture
def product():
    """Single product."""
    return ProductFactory.build()


@pytest.fixture
def products():
    """Batch of products."""
    return ProductFactory.batch(20)


@pytest.fixture
def order():
    """Single order."""
    return OrderFactory.build()


@pytest.fixture
def user_with_orders():
    """User with associated orders."""
    return TestDataBuilder.user_with_orders(order_count=5)


@pytest.fixture
def complete_order_scenario():
    """Complete order with user, products, and items."""
    return TestDataBuilder.complete_order_scenario()
```

---

## Fixture Organization

### Root conftest.py

```python
# tests/conftest.py
"""Root test configuration and shared fixtures."""

from __future__ import annotations

import pytest
import asyncio
import os
from pathlib import Path
from typing import Generator

# Import test configuration
pytest_plugins = [
    "tests.fixtures.conftest",
    "tests.mocks.conftest",
]


def pytest_configure(config):
    """Configure pytest with custom markers."""
    config.addinivalue_line("markers", "unit: Unit tests (fast, isolated)")
    config.addinivalue_line("markers", "integration: Integration tests")
    config.addinivalue_line("markers", "e2e: End-to-end tests")
    config.addinivalue_line("markers", "performance: Performance tests")
    config.addinivalue_line("markers", "stress: Stress tests")
    config.addinivalue_line("markers", "memory: Memory profiling tests")
    config.addinivalue_line("markers", "postgres: PostgreSQL-specific tests")
    config.addinivalue_line("markers", "mysql: MySQL-specific tests")
    config.addinivalue_line("markers", "s3: S3-specific tests")
    config.addinivalue_line("markers", "bun: Bun runtime tests")


def pytest_collection_modifyitems(config, items):
    """Modify test collection based on location."""
    for item in items:
        path = str(item.fspath)
        if "/unit/" in path:
            item.add_marker(pytest.mark.unit)
        elif "/integration/" in path:
            item.add_marker(pytest.mark.integration)
        elif "/e2e/" in path:
            item.add_marker(pytest.mark.e2e)
        elif "/performance/" in path:
            item.add_marker(pytest.mark.performance)


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def project_root() -> Path:
    """Project root directory."""
    return Path(__file__).parent.parent


@pytest.fixture
def test_data_dir(project_root: Path) -> Path:
    """Test data directory."""
    return project_root / "tests" / "fixtures" / "data"


@pytest.fixture
def temp_dir(tmp_path: Path) -> Path:
    """Temporary directory for test files."""
    return tmp_path
```

### Mocks conftest.py

```python
# tests/mocks/conftest.py
"""Mock configuration and registration."""

import pytest
from tests.mocks.bun_runtime import MockBunRuntime, MockBunSQL, MockBunS3
from tests.mocks.database import MockDatabaseClient, MockConnectionPool
from tests.mocks.s3 import MockS3Client, MockS3ClientWithErrors


# Register mock fixtures
@pytest.fixture
def mock_bun_runtime() -> MockBunRuntime:
    """Mock Bun runtime."""
    return MockBunRuntime()


@pytest.fixture
def mock_bun_sql() -> MockBunSQL:
    """Mock Bun.SQL."""
    return MockBunSQL()


@pytest.fixture
def mock_bun_s3() -> MockBunS3:
    """Mock Bun.s3."""
    return MockBunS3()


@pytest.fixture
def mock_db_client() -> MockDatabaseClient:
    """Mock database client."""
    return MockDatabaseClient()


@pytest.fixture
def mock_pool() -> MockConnectionPool:
    """Mock connection pool."""
    return MockConnectionPool()


@pytest.fixture
def mock_s3_client() -> MockS3Client:
    """Mock S3 client."""
    return MockS3Client()


@pytest.fixture
def mock_s3_with_errors() -> MockS3ClientWithErrors:
    """Mock S3 client with error simulation."""
    return MockS3ClientWithErrors()
```

---

## Advanced Patterns

### Response Recording for Integration Test Mocks

```python
# tests/mocks/recorder.py
"""Record real responses for use in mocks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from dataclasses import dataclass, asdict
from datetime import datetime


@dataclass
class RecordedResponse:
    """A recorded API response."""

    operation: str
    request: dict[str, Any]
    response: dict[str, Any]
    timestamp: str
    duration_ms: float


class ResponseRecorder:
    """Records API responses for mock generation."""

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.recordings: list[RecordedResponse] = []

    def record(
        self,
        operation: str,
        request: dict[str, Any],
        response: dict[str, Any],
        duration_ms: float,
    ) -> None:
        """Record a response."""
        recording = RecordedResponse(
            operation=operation,
            request=request,
            response=response,
            timestamp=datetime.utcnow().isoformat(),
            duration_ms=duration_ms,
        )
        self.recordings.append(recording)

    def save(self, filename: str = "recordings.json") -> Path:
        """Save recordings to file."""
        output_path = self.output_dir / filename
        data = [asdict(r) for r in self.recordings]
        output_path.write_text(json.dumps(data, indent=2, default=str))
        return output_path

    def load(self, filename: str = "recordings.json") -> list[RecordedResponse]:
        """Load recordings from file."""
        input_path = self.output_dir / filename
        if not input_path.exists():
            return []

        data = json.loads(input_path.read_text())
        return [RecordedResponse(**item) for item in data]


class ReplayingMock:
    """Mock that replays recorded responses."""

    def __init__(self, recordings: list[RecordedResponse]):
        self.recordings = {
            (r.operation, json.dumps(r.request, sort_keys=True)): r.response
            for r in recordings
        }
        self.calls: list[tuple[str, dict]] = []

    def get_response(self, operation: str, request: dict[str, Any]) -> dict[str, Any]:
        """Get recorded response for operation."""
        key = (operation, json.dumps(request, sort_keys=True))
        self.calls.append((operation, request))

        if key in self.recordings:
            return self.recordings[key]

        raise KeyError(f"No recorded response for {operation} with {request}")
```

### Parameterized Mock Scenarios

```python
# tests/mocks/scenarios.py
"""Predefined mock scenarios for common test cases."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tests.mocks.database import MockDatabaseClient
from tests.mocks.s3 import MockS3Client


@dataclass
class MockScenario:
    """A predefined mock scenario."""

    name: str
    description: str

    def apply(self, *mocks) -> None:
        """Apply scenario to mocks."""
        raise NotImplementedError


class EmptyDatabaseScenario(MockScenario):
    """Empty database scenario."""

    name = "empty_database"
    description = "Database with no data"

    def apply(self, db: MockDatabaseClient) -> None:
        """Configure empty database."""
        db.set_query_result("SELECT", [])
        db.set_query_result("COUNT", [{"count": 0}])


class PopulatedDatabaseScenario(MockScenario):
    """Database with sample data."""

    name = "populated_database"
    description = "Database with sample users and products"

    def apply(self, db: MockDatabaseClient) -> None:
        """Configure populated database."""
        db.set_query_result("SELECT * FROM users", [
            {"id": 1, "name": "Alice", "email": "alice@example.com"},
            {"id": 2, "name": "Bob", "email": "bob@example.com"},
            {"id": 3, "name": "Charlie", "email": "charlie@example.com"},
        ])
        db.set_query_result("SELECT COUNT", [{"count": 3}])
        db.set_query_result("SELECT * FROM products", [
            {"id": 1, "name": "Widget", "price": 9.99},
            {"id": 2, "name": "Gadget", "price": 19.99},
        ])


class S3WithFilesScenario(MockScenario):
    """S3 bucket with sample files."""

    name = "s3_with_files"
    description = "S3 bucket with sample files"

    def apply(self, s3: MockS3Client) -> None:
        """Configure S3 with files."""
        s3.put_object("uploads/file1.txt", b"Content 1")
        s3.put_object("uploads/file2.txt", b"Content 2")
        s3.put_object("uploads/image.png", b"\x89PNG...")
        s3.put_object("data/config.json", b'{"key": "value"}')


class HighLoadScenario(MockScenario):
    """High load scenario with many records."""

    name = "high_load"
    description = "Database with many records"

    def apply(self, db: MockDatabaseClient) -> None:
        """Configure high load scenario."""
        users = [
            {"id": i, "name": f"User{i}", "email": f"user{i}@example.com"}
            for i in range(1, 10001)
        ]
        db.set_query_result("SELECT * FROM users", users)
        db.set_query_result("SELECT COUNT", [{"count": 10000}])
```

### Usage in Tests

```python
# tests/unit/test_with_scenarios.py
"""Example tests using mock scenarios."""

import pytest
from tests.mocks.scenarios import (
    EmptyDatabaseScenario,
    PopulatedDatabaseScenario,
    S3WithFilesScenario,
)


class TestWithScenarios:
    """Tests demonstrating scenario usage."""

    def test_empty_database_behavior(self, mock_db_client):
        """Test behavior with empty database."""
        EmptyDatabaseScenario().apply(mock_db_client)

        # Your test code here
        pass

    def test_populated_database_behavior(self, mock_db_client):
        """Test behavior with populated database."""
        PopulatedDatabaseScenario().apply(mock_db_client)

        # Your test code here
        pass

    def test_s3_file_operations(self, mock_s3_client):
        """Test S3 operations with pre-populated files."""
        S3WithFilesScenario().apply(mock_s3_client)

        # Your test code here
        pass
```

---

## Summary

This mocking strategy provides:

1. **Layered mocking** - From Bun runtime to individual components
2. **Realistic mocks** - Match actual API behavior and shapes
3. **Error simulation** - Test error handling with controlled failures
4. **Factory patterns** - Generate test data consistently
5. **Scenario-based testing** - Predefined configurations for common cases
6. **Recording/replay** - Capture real responses for mock generation

Use these patterns to achieve fast, reliable unit tests while reserving integration tests for verifying real system behavior.
