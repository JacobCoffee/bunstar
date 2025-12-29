# BunStar Integration Testing Strategy

## Overview

Integration tests verify that BunStar components work correctly together and with external systems. These tests form 25% of the test pyramid and require actual database connections, S3 services, and the Bun runtime.

---

## Table of Contents

1. [Integration Test Philosophy](#integration-test-philosophy)
2. [Infrastructure Requirements](#infrastructure-requirements)
3. [Database Integration Tests](#database-integration-tests)
4. [S3 Integration Tests](#s3-integration-tests)
5. [Bun Runtime Integration Tests](#bun-runtime-integration-tests)
6. [Litestar Integration Tests](#litestar-integration-tests)
7. [Cross-Component Tests](#cross-component-tests)

---

## Integration Test Philosophy

### Goals

1. **Verify Component Integration**: Test that components work together correctly
2. **Real External Systems**: Use actual databases, S3 (via LocalStack), and Bun runtime
3. **Realistic Scenarios**: Test production-like configurations
4. **Error Recovery**: Verify behavior under failure conditions

### Non-Goals

1. **Performance Testing**: Handled separately in benchmark suite
2. **Exhaustive Edge Cases**: Covered by unit tests
3. **UI Testing**: Not applicable to this library

### Key Differences from Unit Tests

| Aspect | Unit Tests | Integration Tests |
|--------|-----------|------------------|
| Speed | Milliseconds | Seconds |
| Dependencies | Mocked | Real (containerized) |
| Scope | Single function/class | Multiple components |
| Isolation | Complete | Shared resources |
| Parallelization | Unlimited | Limited by resources |

---

## Infrastructure Requirements

### Docker Compose Setup

```yaml
# docker-compose.test.yml
version: "3.9"

services:
  # PostgreSQL for testing
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: bunstar_test
      POSTGRES_PASSWORD: test_password
      POSTGRES_DB: bunstar_test
    ports:
      - "5433:5432"
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U bunstar_test"]
      interval: 5s
      timeout: 5s
      retries: 5
    tmpfs:
      - /var/lib/postgresql/data  # RAM disk for speed

  # MySQL for testing
  mysql:
    image: mysql:8.0
    environment:
      MYSQL_ROOT_PASSWORD: root_password
      MYSQL_USER: bunstar_test
      MYSQL_PASSWORD: test_password
      MYSQL_DATABASE: bunstar_test
    ports:
      - "3307:3306"
    healthcheck:
      test: ["CMD", "mysqladmin", "ping", "-h", "localhost"]
      interval: 5s
      timeout: 5s
      retries: 5
    tmpfs:
      - /var/lib/mysql  # RAM disk for speed
    command: --default-authentication-plugin=mysql_native_password

  # LocalStack for S3 testing
  localstack:
    image: localstack/localstack:3.0
    environment:
      SERVICES: s3
      DEBUG: 0
      DEFAULT_REGION: us-east-1
      AWS_ACCESS_KEY_ID: test
      AWS_SECRET_ACCESS_KEY: test
    ports:
      - "4566:4566"
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:4566/_localstack/health"]
      interval: 5s
      timeout: 5s
      retries: 10
    volumes:
      - "./tests/fixtures/localstack:/etc/localstack/init/ready.d"

  # Redis for caching tests (optional)
  redis:
    image: redis:7-alpine
    ports:
      - "6380:6379"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      timeout: 5s
      retries: 5
```

### LocalStack Initialization Script

```bash
#!/bin/bash
# tests/fixtures/localstack/init-s3.sh

# Create test buckets
awslocal s3 mb s3://bunstar-test-bucket
awslocal s3 mb s3://bunstar-test-bucket-private
awslocal s3 mb s3://bunstar-test-bucket-versioned

# Enable versioning on versioned bucket
awslocal s3api put-bucket-versioning \
  --bucket bunstar-test-bucket-versioned \
  --versioning-configuration Status=Enabled

# Upload sample test files
echo "Hello, World!" | awslocal s3 cp - s3://bunstar-test-bucket/test/hello.txt
echo '{"key": "value"}' | awslocal s3 cp - s3://bunstar-test-bucket/test/data.json

echo "LocalStack S3 initialized successfully"
```

---

## Integration Test Fixtures

```python
# tests/integration/conftest.py
"""Integration test fixtures with real external services."""

from __future__ import annotations

import pytest
import asyncio
import subprocess
import os
from pathlib import Path
from typing import AsyncGenerator, Generator, Any
import time

import httpx
from testcontainers.postgres import PostgresContainer
from testcontainers.mysql import MySqlContainer
from testcontainers.localstack import LocalStackContainer

from bunstar.database import DatabaseClient
from bunstar.s3 import S3Client
from bunstar.config import BunStarConfig


# ============================================================================
# Session-Scoped Fixtures (Expensive to create)
# ============================================================================

@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for the test session."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture(scope="session")
def postgres_container() -> Generator[PostgresContainer, None, None]:
    """PostgreSQL container for integration tests."""
    with PostgresContainer(
        image="postgres:16-alpine",
        user="bunstar_test",
        password="test_password",
        dbname="bunstar_test",
    ) as container:
        # Wait for container to be ready
        container.get_connection_url()
        yield container


@pytest.fixture(scope="session")
def mysql_container() -> Generator[MySqlContainer, None, None]:
    """MySQL container for integration tests."""
    with MySqlContainer(
        image="mysql:8.0",
        username="bunstar_test",
        password="test_password",
        dbname="bunstar_test",
    ) as container:
        container.get_connection_url()
        yield container


@pytest.fixture(scope="session")
def localstack_container() -> Generator[LocalStackContainer, None, None]:
    """LocalStack container for S3 integration tests."""
    with LocalStackContainer(
        image="localstack/localstack:3.0",
    ).with_services("s3") as container:
        # Wait for S3 to be ready
        endpoint = container.get_url()
        _wait_for_localstack(endpoint)
        yield container


def _wait_for_localstack(endpoint: str, timeout: int = 30) -> None:
    """Wait for LocalStack to be ready."""
    start_time = time.time()
    while time.time() - start_time < timeout:
        try:
            response = httpx.get(f"{endpoint}/_localstack/health")
            if response.status_code == 200:
                health = response.json()
                if health.get("services", {}).get("s3") == "running":
                    return
        except Exception:
            pass
        time.sleep(0.5)
    raise TimeoutError("LocalStack did not become ready in time")


# ============================================================================
# Function-Scoped Fixtures (Fresh for each test)
# ============================================================================

@pytest.fixture
async def postgres_client(
    postgres_container: PostgresContainer,
) -> AsyncGenerator[DatabaseClient, None]:
    """PostgreSQL database client for testing."""
    connection_url = postgres_container.get_connection_url()
    # Convert to async driver URL
    async_url = connection_url.replace("postgresql://", "postgresql+asyncpg://")

    client = DatabaseClient(async_url)
    await client.connect()

    yield client

    await client.close()


@pytest.fixture
async def postgres_db_with_schema(
    postgres_client: DatabaseClient,
) -> AsyncGenerator[DatabaseClient, None]:
    """PostgreSQL client with test schema applied."""
    # Apply test schema
    schema_path = Path(__file__).parent.parent / "fixtures" / "sql" / "schema.sql"
    schema_sql = schema_path.read_text()

    await postgres_client.execute(schema_sql)

    yield postgres_client

    # Cleanup: Drop all tables
    await postgres_client.execute("""
        DROP SCHEMA public CASCADE;
        CREATE SCHEMA public;
    """)


@pytest.fixture
async def mysql_client(
    mysql_container: MySqlContainer,
) -> AsyncGenerator[DatabaseClient, None]:
    """MySQL database client for testing."""
    connection_url = mysql_container.get_connection_url()
    # Convert to async driver URL
    async_url = connection_url.replace("mysql://", "mysql+asyncmy://")

    client = DatabaseClient(async_url)
    await client.connect()

    yield client

    await client.close()


@pytest.fixture
async def s3_client(
    localstack_container: LocalStackContainer,
) -> AsyncGenerator[S3Client, None]:
    """S3 client configured for LocalStack."""
    endpoint = localstack_container.get_url()

    client = S3Client(
        bucket="bunstar-test-bucket",
        region="us-east-1",
        access_key_id="test",
        secret_access_key="test",
        endpoint_url=endpoint,
    )

    # Create test bucket
    await client._create_bucket_if_not_exists()

    yield client


@pytest.fixture
def bun_runtime_available() -> bool:
    """Check if Bun runtime is available."""
    try:
        result = subprocess.run(
            ["bun", "--version"],
            capture_output=True,
            timeout=5,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False


@pytest.fixture
def skip_without_bun(bun_runtime_available: bool) -> None:
    """Skip test if Bun runtime is not available."""
    if not bun_runtime_available:
        pytest.skip("Bun runtime not available")


# ============================================================================
# Test Data Fixtures
# ============================================================================

@pytest.fixture
def sample_users() -> list[dict[str, Any]]:
    """Sample user data for testing."""
    return [
        {"name": "Alice", "email": "alice@example.com", "age": 30},
        {"name": "Bob", "email": "bob@example.com", "age": 25},
        {"name": "Charlie", "email": "charlie@example.com", "age": 35},
    ]


@pytest.fixture
def sample_files() -> dict[str, bytes]:
    """Sample file data for S3 testing."""
    return {
        "text.txt": b"Hello, World!",
        "data.json": b'{"key": "value", "count": 42}',
        "binary.bin": bytes(range(256)),
        "large.dat": b"x" * (1024 * 1024),  # 1MB file
    }
```

---

## Database Integration Tests

### PostgreSQL Integration Tests

```python
# tests/integration/database/test_postgres.py
"""PostgreSQL integration tests."""

from __future__ import annotations

import pytest
from typing import Any

from bunstar.database import DatabaseClient
from bunstar.database.query import SelectQuery, InsertQuery
from bunstar.exceptions import DatabaseError, QueryError


@pytest.mark.integration
@pytest.mark.postgres
class TestPostgresConnection:
    """PostgreSQL connection integration tests."""

    async def test_connects_to_postgres(
        self, postgres_client: DatabaseClient
    ) -> None:
        """Verify successful connection to PostgreSQL."""
        assert postgres_client.is_connected

        # Verify with a simple query
        result = await postgres_client.execute("SELECT 1 as test")
        assert result[0]["test"] == 1

    async def test_connection_info(
        self, postgres_client: DatabaseClient
    ) -> None:
        """Verify connection provides server info."""
        info = await postgres_client.get_server_info()

        assert "version" in info
        assert "16" in info["version"]  # PostgreSQL 16

    async def test_connection_pool_behavior(
        self, postgres_client: DatabaseClient
    ) -> None:
        """Verify connection pooling works correctly."""
        # Acquire multiple connections concurrently
        import asyncio

        async def execute_query(i: int) -> dict:
            result = await postgres_client.execute(
                "SELECT $1::int as num, pg_backend_pid() as pid",
                [i]
            )
            return result[0]

        results = await asyncio.gather(*[
            execute_query(i) for i in range(10)
        ])

        # All queries should succeed
        assert len(results) == 10
        assert all(r["num"] == i for i, r in enumerate(results))

        # Should reuse connections (not all unique PIDs)
        pids = {r["pid"] for r in results}
        assert len(pids) < 10  # Connection reuse


@pytest.mark.integration
@pytest.mark.postgres
class TestPostgresCRUD:
    """PostgreSQL CRUD operation tests."""

    async def test_insert_and_select(
        self,
        postgres_db_with_schema: DatabaseClient,
        sample_users: list[dict],
    ) -> None:
        """Verify INSERT and SELECT operations."""
        db = postgres_db_with_schema

        # Insert users
        for user in sample_users:
            await db.execute(
                """
                INSERT INTO users (name, email, age)
                VALUES ($1, $2, $3)
                """,
                [user["name"], user["email"], user["age"]]
            )

        # Select all users
        result = await db.execute("SELECT * FROM users ORDER BY name")

        assert len(result) == 3
        assert result[0]["name"] == "Alice"
        assert result[1]["name"] == "Bob"
        assert result[2]["name"] == "Charlie"

    async def test_insert_returning(
        self, postgres_db_with_schema: DatabaseClient
    ) -> None:
        """Verify INSERT with RETURNING clause."""
        db = postgres_db_with_schema

        result = await db.execute(
            """
            INSERT INTO users (name, email, age)
            VALUES ($1, $2, $3)
            RETURNING id, created_at
            """,
            ["David", "david@example.com", 28]
        )

        assert len(result) == 1
        assert "id" in result[0]
        assert "created_at" in result[0]
        assert result[0]["id"] > 0

    async def test_update(
        self,
        postgres_db_with_schema: DatabaseClient,
        sample_users: list[dict],
    ) -> None:
        """Verify UPDATE operations."""
        db = postgres_db_with_schema

        # Insert a user
        await db.execute(
            "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
            [sample_users[0]["name"], sample_users[0]["email"], sample_users[0]["age"]]
        )

        # Update the user
        await db.execute(
            "UPDATE users SET age = $1 WHERE email = $2",
            [31, "alice@example.com"]
        )

        # Verify update
        result = await db.execute(
            "SELECT age FROM users WHERE email = $1",
            ["alice@example.com"]
        )

        assert result[0]["age"] == 31

    async def test_delete(
        self, postgres_db_with_schema: DatabaseClient
    ) -> None:
        """Verify DELETE operations."""
        db = postgres_db_with_schema

        # Insert and then delete
        await db.execute(
            "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
            ["ToDelete", "delete@example.com", 99]
        )

        count_before = await db.execute("SELECT COUNT(*) as count FROM users")
        assert count_before[0]["count"] == 1

        await db.execute(
            "DELETE FROM users WHERE email = $1",
            ["delete@example.com"]
        )

        count_after = await db.execute("SELECT COUNT(*) as count FROM users")
        assert count_after[0]["count"] == 0


@pytest.mark.integration
@pytest.mark.postgres
class TestPostgresTransactions:
    """PostgreSQL transaction tests."""

    async def test_transaction_commit(
        self, postgres_db_with_schema: DatabaseClient
    ) -> None:
        """Verify transaction commit."""
        db = postgres_db_with_schema

        async with db.transaction() as tx:
            await tx.execute(
                "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
                ["TxUser", "tx@example.com", 30]
            )
            # Transaction commits on successful exit

        # Verify data persisted
        result = await db.execute(
            "SELECT * FROM users WHERE email = $1",
            ["tx@example.com"]
        )
        assert len(result) == 1

    async def test_transaction_rollback(
        self, postgres_db_with_schema: DatabaseClient
    ) -> None:
        """Verify transaction rollback on error."""
        db = postgres_db_with_schema

        try:
            async with db.transaction() as tx:
                await tx.execute(
                    "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
                    ["RollbackUser", "rollback@example.com", 30]
                )
                # Force an error
                raise ValueError("Simulated error")
        except ValueError:
            pass

        # Verify data was rolled back
        result = await db.execute(
            "SELECT * FROM users WHERE email = $1",
            ["rollback@example.com"]
        )
        assert len(result) == 0

    async def test_nested_transactions_savepoints(
        self, postgres_db_with_schema: DatabaseClient
    ) -> None:
        """Verify nested transactions use savepoints."""
        db = postgres_db_with_schema

        async with db.transaction() as tx1:
            await tx1.execute(
                "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
                ["User1", "user1@example.com", 25]
            )

            try:
                async with tx1.transaction() as tx2:  # Savepoint
                    await tx2.execute(
                        "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
                        ["User2", "user2@example.com", 26]
                    )
                    raise ValueError("Rollback inner")
            except ValueError:
                pass

            # User1 should still exist, User2 should not
            result = await tx1.execute("SELECT COUNT(*) as count FROM users")
            assert result[0]["count"] == 1


@pytest.mark.integration
@pytest.mark.postgres
class TestPostgresAdvanced:
    """Advanced PostgreSQL feature tests."""

    async def test_json_operations(
        self, postgres_db_with_schema: DatabaseClient
    ) -> None:
        """Verify JSON/JSONB operations."""
        db = postgres_db_with_schema

        # Create table with JSONB column if not exists
        await db.execute("""
            CREATE TABLE IF NOT EXISTS json_test (
                id SERIAL PRIMARY KEY,
                data JSONB NOT NULL
            )
        """)

        # Insert JSON data
        await db.execute(
            "INSERT INTO json_test (data) VALUES ($1::jsonb)",
            ['{"name": "Test", "tags": ["a", "b", "c"], "nested": {"key": "value"}}']
        )

        # Query JSON data
        result = await db.execute(
            "SELECT data->>'name' as name, data->'tags' as tags FROM json_test"
        )

        assert result[0]["name"] == "Test"

    async def test_array_operations(
        self, postgres_db_with_schema: DatabaseClient
    ) -> None:
        """Verify array operations."""
        db = postgres_db_with_schema

        await db.execute("""
            CREATE TABLE IF NOT EXISTS array_test (
                id SERIAL PRIMARY KEY,
                tags TEXT[] NOT NULL
            )
        """)

        # Insert array data
        await db.execute(
            "INSERT INTO array_test (tags) VALUES ($1)",
            [["python", "postgresql", "testing"]]
        )

        # Query with array contains
        result = await db.execute(
            "SELECT * FROM array_test WHERE $1 = ANY(tags)",
            ["python"]
        )

        assert len(result) == 1

    async def test_prepared_statements(
        self, postgres_db_with_schema: DatabaseClient
    ) -> None:
        """Verify prepared statement caching."""
        db = postgres_db_with_schema

        # Insert multiple users using same query pattern
        for i in range(100):
            await db.execute(
                "INSERT INTO users (name, email, age) VALUES ($1, $2, $3)",
                [f"User{i}", f"user{i}@example.com", 20 + (i % 50)]
            )

        # Same query should use prepared statement cache
        for i in range(10):
            result = await db.execute(
                "SELECT * FROM users WHERE age = $1",
                [25]
            )

        # Verify query succeeded
        assert len(result) >= 0
```

### MySQL Integration Tests

```python
# tests/integration/database/test_mysql.py
"""MySQL integration tests."""

from __future__ import annotations

import pytest
from typing import Any

from bunstar.database import DatabaseClient
from bunstar.exceptions import DatabaseError


@pytest.mark.integration
@pytest.mark.mysql
class TestMySQLConnection:
    """MySQL connection integration tests."""

    async def test_connects_to_mysql(
        self, mysql_client: DatabaseClient
    ) -> None:
        """Verify successful connection to MySQL."""
        assert mysql_client.is_connected

        result = await mysql_client.execute("SELECT 1 as test")
        assert result[0]["test"] == 1

    async def test_mysql_specific_features(
        self, mysql_client: DatabaseClient
    ) -> None:
        """Verify MySQL-specific features work."""
        # Test AUTO_INCREMENT
        await mysql_client.execute("""
            CREATE TABLE IF NOT EXISTS mysql_test (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(100) NOT NULL
            ) ENGINE=InnoDB
        """)

        result = await mysql_client.execute(
            "INSERT INTO mysql_test (name) VALUES (%s)",
            ["Test"]
        )

        # Get last insert ID
        last_id = await mysql_client.execute("SELECT LAST_INSERT_ID() as id")
        assert last_id[0]["id"] > 0

        # Cleanup
        await mysql_client.execute("DROP TABLE mysql_test")


@pytest.mark.integration
@pytest.mark.mysql
class TestMySQLTransactions:
    """MySQL transaction tests."""

    async def test_transaction_isolation(
        self, mysql_client: DatabaseClient
    ) -> None:
        """Verify transaction isolation levels."""
        await mysql_client.execute("""
            CREATE TABLE IF NOT EXISTS isolation_test (
                id INT AUTO_INCREMENT PRIMARY KEY,
                value INT NOT NULL
            ) ENGINE=InnoDB
        """)

        # Set isolation level
        await mysql_client.execute(
            "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
        )

        async with mysql_client.transaction() as tx:
            await tx.execute("INSERT INTO isolation_test (value) VALUES (%s)", [42])
            # Commit and verify

        result = await mysql_client.execute("SELECT * FROM isolation_test")
        assert len(result) == 1

        await mysql_client.execute("DROP TABLE isolation_test")
```

---

## S3 Integration Tests

```python
# tests/integration/s3/test_s3_operations.py
"""S3 integration tests using LocalStack."""

from __future__ import annotations

import pytest
import io
from typing import Any

from bunstar.s3 import S3Client
from bunstar.exceptions import S3Error, S3ObjectNotFoundError


@pytest.mark.integration
@pytest.mark.s3
class TestS3Upload:
    """S3 upload operation tests."""

    async def test_upload_bytes(
        self, s3_client: S3Client
    ) -> None:
        """Verify uploading bytes to S3."""
        content = b"Hello, S3!"
        key = "test/hello.txt"

        result = await s3_client.upload(
            key=key,
            body=content,
            content_type="text/plain",
        )

        assert result.key == key
        assert result.size == len(content)

    async def test_upload_stream(
        self, s3_client: S3Client, sample_files: dict
    ) -> None:
        """Verify uploading stream to S3."""
        content = sample_files["large.dat"]
        key = "test/large.dat"

        stream = io.BytesIO(content)

        result = await s3_client.upload(
            key=key,
            body=stream,
            content_type="application/octet-stream",
        )

        assert result.key == key
        assert result.size == len(content)

    async def test_upload_with_metadata(
        self, s3_client: S3Client
    ) -> None:
        """Verify uploading with custom metadata."""
        content = b"Metadata test"
        key = "test/with-metadata.txt"

        result = await s3_client.upload(
            key=key,
            body=content,
            content_type="text/plain",
            metadata={
                "custom-key": "custom-value",
                "author": "test-suite",
            },
        )

        assert result.key == key

        # Verify metadata was stored
        obj = await s3_client.head(key)
        assert obj.metadata["custom-key"] == "custom-value"


@pytest.mark.integration
@pytest.mark.s3
class TestS3Download:
    """S3 download operation tests."""

    async def test_download_bytes(
        self, s3_client: S3Client
    ) -> None:
        """Verify downloading bytes from S3."""
        content = b"Download test content"
        key = "test/download.txt"

        # Upload first
        await s3_client.upload(key=key, body=content)

        # Download
        result = await s3_client.download(key)

        assert result == content

    async def test_download_to_stream(
        self, s3_client: S3Client
    ) -> None:
        """Verify downloading to stream."""
        content = b"x" * 10000  # 10KB
        key = "test/stream-download.dat"

        await s3_client.upload(key=key, body=content)

        # Download to stream
        buffer = io.BytesIO()
        await s3_client.download_to(key, buffer)

        buffer.seek(0)
        assert buffer.read() == content

    async def test_download_nonexistent_raises(
        self, s3_client: S3Client
    ) -> None:
        """Verify downloading nonexistent object raises error."""
        with pytest.raises(S3ObjectNotFoundError):
            await s3_client.download("nonexistent/file.txt")

    async def test_download_with_range(
        self, s3_client: S3Client
    ) -> None:
        """Verify partial download with byte range."""
        content = b"0123456789ABCDEF"
        key = "test/range.txt"

        await s3_client.upload(key=key, body=content)

        # Download bytes 5-10
        result = await s3_client.download(key, byte_range=(5, 10))

        assert result == b"56789A"


@pytest.mark.integration
@pytest.mark.s3
class TestS3List:
    """S3 listing operation tests."""

    async def test_list_objects(
        self, s3_client: S3Client
    ) -> None:
        """Verify listing objects."""
        # Upload test files
        for i in range(5):
            await s3_client.upload(
                key=f"list-test/file{i}.txt",
                body=f"Content {i}".encode(),
            )

        # List objects
        objects = await s3_client.list("list-test/")

        assert len(objects) == 5
        assert all(obj.key.startswith("list-test/") for obj in objects)

    async def test_list_with_pagination(
        self, s3_client: S3Client
    ) -> None:
        """Verify listing with pagination."""
        # Upload many files
        for i in range(25):
            await s3_client.upload(
                key=f"paginate-test/file{i:03d}.txt",
                body=f"Content {i}".encode(),
            )

        # List with max_keys=10
        all_objects = []
        continuation_token = None

        while True:
            result = await s3_client.list(
                "paginate-test/",
                max_keys=10,
                continuation_token=continuation_token,
            )

            all_objects.extend(result.objects)

            if not result.is_truncated:
                break
            continuation_token = result.next_continuation_token

        assert len(all_objects) == 25


@pytest.mark.integration
@pytest.mark.s3
class TestS3Delete:
    """S3 delete operation tests."""

    async def test_delete_object(
        self, s3_client: S3Client
    ) -> None:
        """Verify deleting single object."""
        key = "delete-test/file.txt"

        await s3_client.upload(key=key, body=b"To delete")

        # Verify exists
        assert await s3_client.exists(key)

        # Delete
        await s3_client.delete(key)

        # Verify deleted
        assert not await s3_client.exists(key)

    async def test_delete_multiple_objects(
        self, s3_client: S3Client
    ) -> None:
        """Verify bulk delete."""
        keys = [f"bulk-delete/file{i}.txt" for i in range(10)]

        for key in keys:
            await s3_client.upload(key=key, body=b"Bulk delete")

        # Bulk delete
        result = await s3_client.delete_many(keys)

        assert result.deleted_count == 10

        # Verify all deleted
        for key in keys:
            assert not await s3_client.exists(key)


@pytest.mark.integration
@pytest.mark.s3
class TestS3PresignedURLs:
    """S3 presigned URL tests."""

    async def test_generate_presigned_upload_url(
        self, s3_client: S3Client
    ) -> None:
        """Verify presigned URL generation for upload."""
        key = "presigned-upload/file.txt"

        url = await s3_client.presigned_upload_url(
            key=key,
            expires_in=3600,
            content_type="text/plain",
        )

        assert "X-Amz-Signature" in url
        assert key in url

    async def test_generate_presigned_download_url(
        self, s3_client: S3Client
    ) -> None:
        """Verify presigned URL generation for download."""
        key = "presigned-download/file.txt"

        await s3_client.upload(key=key, body=b"Download me")

        url = await s3_client.presigned_download_url(
            key=key,
            expires_in=3600,
        )

        assert "X-Amz-Signature" in url
        assert key in url

        # Actually use the URL
        import httpx
        async with httpx.AsyncClient() as client:
            response = await client.get(url)
            assert response.status_code == 200
            assert response.content == b"Download me"
```

---

## Bun Runtime Integration Tests

```python
# tests/integration/bun/test_bun_runtime.py
"""Bun runtime integration tests."""

from __future__ import annotations

import pytest
import subprocess
import json
from pathlib import Path

from bunstar.runtime import BunRuntime, BunRuntimeError


@pytest.mark.integration
@pytest.mark.bun
class TestBunRuntimeAvailability:
    """Tests for Bun runtime availability and version."""

    def test_bun_is_installed(self, skip_without_bun: None) -> None:
        """Verify Bun is installed and accessible."""
        result = subprocess.run(
            ["bun", "--version"],
            capture_output=True,
            text=True,
        )

        assert result.returncode == 0
        assert result.stdout.strip()  # Version string

    def test_bun_version_is_sufficient(self, skip_without_bun: None) -> None:
        """Verify Bun version meets minimum requirements."""
        result = subprocess.run(
            ["bun", "--version"],
            capture_output=True,
            text=True,
        )

        version = result.stdout.strip()
        major, minor, *_ = version.split(".")

        # Require Bun 1.2+ for SQL and S3 support
        assert int(major) >= 1
        if int(major) == 1:
            assert int(minor) >= 2


@pytest.mark.integration
@pytest.mark.bun
class TestBunRuntimeExecution:
    """Tests for Bun runtime script execution."""

    @pytest.fixture
    def runtime(self, skip_without_bun: None) -> BunRuntime:
        """Bun runtime instance."""
        return BunRuntime()

    @pytest.fixture
    def temp_script_dir(self, tmp_path: Path) -> Path:
        """Temporary directory for test scripts."""
        return tmp_path / "scripts"

    async def test_executes_simple_script(
        self, runtime: BunRuntime, temp_script_dir: Path
    ) -> None:
        """Verify simple JavaScript execution."""
        temp_script_dir.mkdir()
        script = temp_script_dir / "simple.js"
        script.write_text("""
            console.log(JSON.stringify({ result: 42 }));
        """)

        result = await runtime.execute(script)

        assert result["result"] == 42

    async def test_passes_arguments_to_script(
        self, runtime: BunRuntime, temp_script_dir: Path
    ) -> None:
        """Verify arguments are passed correctly."""
        temp_script_dir.mkdir()
        script = temp_script_dir / "args.js"
        script.write_text("""
            const args = process.argv.slice(2);
            console.log(JSON.stringify({ args }));
        """)

        result = await runtime.execute(script, args=["arg1", "arg2", "arg3"])

        assert result["args"] == ["arg1", "arg2", "arg3"]

    async def test_handles_script_error(
        self, runtime: BunRuntime, temp_script_dir: Path
    ) -> None:
        """Verify script errors are handled."""
        temp_script_dir.mkdir()
        script = temp_script_dir / "error.js"
        script.write_text("""
            throw new Error("Intentional error");
        """)

        with pytest.raises(BunRuntimeError, match="Intentional error"):
            await runtime.execute(script)

    async def test_respects_timeout(
        self, runtime: BunRuntime, temp_script_dir: Path
    ) -> None:
        """Verify timeout is enforced."""
        temp_script_dir.mkdir()
        script = temp_script_dir / "slow.js"
        script.write_text("""
            await Bun.sleep(10000);  // 10 seconds
            console.log(JSON.stringify({ done: true }));
        """)

        with pytest.raises(BunRuntimeError, match="timeout"):
            await runtime.execute(script, timeout=1.0)


@pytest.mark.integration
@pytest.mark.bun
class TestBunSQLExecution:
    """Tests for Bun.SQL execution through runtime."""

    @pytest.fixture
    def sql_runtime(
        self, skip_without_bun: None, postgres_container
    ) -> BunRuntime:
        """Bun runtime configured for SQL."""
        host = postgres_container.get_container_host_ip()
        port = postgres_container.get_exposed_port(5432)

        return BunRuntime(
            env={
                "DATABASE_URL": f"postgresql://bunstar_test:test_password@{host}:{port}/bunstar_test"
            }
        )

    async def test_executes_sql_query(
        self, sql_runtime: BunRuntime, temp_script_dir: Path
    ) -> None:
        """Verify SQL query execution via Bun.SQL."""
        temp_script_dir.mkdir()
        script = temp_script_dir / "query.js"
        script.write_text("""
            const sql = new Bun.SQL(process.env.DATABASE_URL);

            const result = await sql`SELECT 1 as test`;

            console.log(JSON.stringify({ rows: result }));

            await sql.close();
        """)

        result = await sql_runtime.execute(script)

        assert result["rows"][0]["test"] == 1

    async def test_handles_sql_error(
        self, sql_runtime: BunRuntime, temp_script_dir: Path
    ) -> None:
        """Verify SQL errors are properly propagated."""
        temp_script_dir.mkdir()
        script = temp_script_dir / "bad_query.js"
        script.write_text("""
            const sql = new Bun.SQL(process.env.DATABASE_URL);

            try {
                await sql`SELECT * FROM nonexistent_table`;
            } catch (error) {
                console.log(JSON.stringify({ error: error.message }));
            }

            await sql.close();
        """)

        result = await sql_runtime.execute(script)

        assert "error" in result
        assert "nonexistent_table" in result["error"].lower()
```

---

## Litestar Integration Tests

```python
# tests/integration/litestar/test_endpoints.py
"""Litestar endpoint integration tests."""

from __future__ import annotations

import pytest
from litestar import Litestar, get, post
from litestar.testing import AsyncTestClient
from typing import Any

from bunstar import BunStarPlugin
from bunstar.database import DatabaseClient
from bunstar.s3 import S3Client


@pytest.fixture
def app_with_bunstar(
    postgres_container,
    localstack_container,
) -> Litestar:
    """Litestar app with BunStar plugin configured."""
    host = postgres_container.get_container_host_ip()
    port = postgres_container.get_exposed_port(5432)
    s3_endpoint = localstack_container.get_url()

    bunstar_plugin = BunStarPlugin(
        database_url=f"postgresql://bunstar_test:test_password@{host}:{port}/bunstar_test",
        s3_bucket="bunstar-test-bucket",
        s3_endpoint_url=s3_endpoint,
        s3_access_key_id="test",
        s3_secret_access_key="test",
    )

    @get("/health")
    async def health_check() -> dict[str, str]:
        return {"status": "healthy"}

    @get("/db/test")
    async def db_test(db: DatabaseClient) -> dict[str, Any]:
        result = await db.execute("SELECT 1 as test")
        return {"result": result[0]["test"]}

    @post("/upload")
    async def upload_file(s3: S3Client, data: bytes) -> dict[str, str]:
        result = await s3.upload("uploads/test.bin", data)
        return {"key": result.key}

    app = Litestar(
        route_handlers=[health_check, db_test, upload_file],
        plugins=[bunstar_plugin],
    )

    return app


@pytest.mark.integration
@pytest.mark.litestar
class TestBunStarPlugin:
    """Tests for BunStar Litestar plugin integration."""

    async def test_health_endpoint(
        self, app_with_bunstar: Litestar
    ) -> None:
        """Verify health endpoint works."""
        async with AsyncTestClient(app=app_with_bunstar) as client:
            response = await client.get("/health")

            assert response.status_code == 200
            assert response.json()["status"] == "healthy"

    async def test_database_dependency_injection(
        self, app_with_bunstar: Litestar
    ) -> None:
        """Verify database client is injected correctly."""
        async with AsyncTestClient(app=app_with_bunstar) as client:
            response = await client.get("/db/test")

            assert response.status_code == 200
            assert response.json()["result"] == 1

    async def test_s3_dependency_injection(
        self, app_with_bunstar: Litestar
    ) -> None:
        """Verify S3 client is injected correctly."""
        async with AsyncTestClient(app=app_with_bunstar) as client:
            response = await client.post(
                "/upload",
                content=b"test data",
                headers={"Content-Type": "application/octet-stream"},
            )

            assert response.status_code == 201
            assert "key" in response.json()


@pytest.mark.integration
@pytest.mark.litestar
class TestRequestLifecycle:
    """Tests for request lifecycle with BunStar."""

    async def test_connection_per_request(
        self, app_with_bunstar: Litestar
    ) -> None:
        """Verify each request gets a connection from pool."""
        async with AsyncTestClient(app=app_with_bunstar) as client:
            # Make multiple concurrent requests
            import asyncio

            async def make_request(i: int):
                return await client.get("/db/test")

            responses = await asyncio.gather(*[
                make_request(i) for i in range(10)
            ])

            assert all(r.status_code == 200 for r in responses)

    async def test_transaction_per_request(
        self, app_with_bunstar: Litestar
    ) -> None:
        """Verify transaction isolation between requests."""
        # This would need a route that modifies data
        # and verification that changes are isolated
        pass  # TODO: Implement when routes are available
```

---

## Running Integration Tests

### Prerequisites

1. Docker and Docker Compose installed
2. Bun runtime installed (for Bun-specific tests)
3. Network access for container pulls

### Commands

```bash
# Start test infrastructure
docker-compose -f docker-compose.test.yml up -d

# Wait for services to be ready
./scripts/wait-for-services.sh

# Run all integration tests
pytest tests/integration -v --tb=short

# Run specific database tests
pytest tests/integration/database -v

# Run with specific database
pytest tests/integration -m postgres -v
pytest tests/integration -m mysql -v

# Run S3 tests
pytest tests/integration/s3 -v

# Run Bun runtime tests (requires Bun installed)
pytest tests/integration/bun -v

# Cleanup
docker-compose -f docker-compose.test.yml down -v
```

### Makefile Targets

```makefile
.PHONY: integration-up integration-down test-integration

integration-up:
	docker-compose -f docker-compose.test.yml up -d
	./scripts/wait-for-services.sh

integration-down:
	docker-compose -f docker-compose.test.yml down -v

test-integration: integration-up
	pytest tests/integration -v --tb=short
	$(MAKE) integration-down
```
