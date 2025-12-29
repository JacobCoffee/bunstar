# BunStar Public API Specification

**Version**: 1.0.0
**Status**: Draft
**Date**: 2025-12-28

---

## Overview

This document specifies the complete public API surface for BunStar, ensuring type safety, ergonomic design, and Litestar integration.

---

## Module: `bunstar`

### Top-Level Exports

```python
# Version
__version__: str

# Configuration
BunStarConfig
MySQLConfig
PostgresConfig
S3Config

# Clients
MySQLClient
PostgresClient
S3Client

# Plugins (Litestar Integration)
BunStarPlugin
DatabasePlugin
S3Plugin

# DI Providers
provide_mysql
provide_postgres
provide_s3

# Exceptions
BunStarError
ConnectionError
QueryError
PoolExhaustedError
S3Error
ObjectNotFoundError

# Types
QueryResult
Row
S3Object
S3ObjectInfo
PresignedURL
```

---

## Configuration Classes

### `MySQLConfig`

```python
@dataclass(slots=True)
class MySQLConfig:
    """Configuration for MySQL connections.

    Attributes:
        host: MySQL server hostname. Default: "localhost"
        port: MySQL server port. Default: 3306
        user: Database username. Default: "root"
        password: Database password. Default: ""
        database: Database name. Default: ""
        pool_size: Maximum pool size. Default: 10
        pool_min_size: Minimum pool size. Default: 1
        pool_max_overflow: Additional connections under load. Default: 5
        pool_timeout: Seconds to wait for connection. Default: 30.0
        pool_recycle: Seconds before recycling. Default: 3600
        pool_pre_ping: Ping before returning connection. Default: True
        ssl_enabled: Enable SSL/TLS. Default: False
        ssl_mode: SSL mode. Default: "prefer"
        ssl_ca: Path to CA certificate. Default: None
        ssl_cert: Path to client certificate. Default: None
        ssl_key: Path to client key. Default: None
        charset: Character set. Default: "utf8mb4"
        timezone: Timezone. Default: "UTC"
        query_timeout: Query timeout in seconds. Default: 30.0

    Example:
        >>> config = MySQLConfig(
        ...     host="db.example.com",
        ...     user="app",
        ...     password="secret",
        ...     database="myapp",
        ...     pool_size=20,
        ... )
    """

    # Connection
    host: str = "localhost"
    port: int = 3306
    user: str = "root"
    password: str = ""
    database: str = ""

    # Pool
    pool_size: int = 10
    pool_min_size: int = 1
    pool_max_overflow: int = 5
    pool_timeout: float = 30.0
    pool_recycle: int = 3600
    pool_pre_ping: bool = True

    # SSL
    ssl_enabled: bool = False
    ssl_mode: Literal["disable", "prefer", "require", "verify-ca", "verify-full"] = "prefer"
    ssl_ca: Path | str | None = None
    ssl_cert: Path | str | None = None
    ssl_key: Path | str | None = None

    # MySQL Options
    charset: str = "utf8mb4"
    timezone: str = "UTC"
    query_timeout: float = 30.0

    def connection_string(self) -> str:
        """Generate MySQL connection URL."""
        ...
```

### `PostgresConfig`

```python
@dataclass(slots=True)
class PostgresConfig:
    """Configuration for PostgreSQL connections.

    Attributes:
        host: PostgreSQL server hostname. Default: "localhost"
        port: PostgreSQL server port. Default: 5432
        user: Database username. Default: "postgres"
        password: Database password. Default: ""
        database: Database name. Default: ""
        schema: Default schema. Default: "public"
        pool_size: Maximum pool size. Default: 10
        pool_min_size: Minimum pool size. Default: 1
        pool_max_overflow: Additional connections under load. Default: 5
        pool_timeout: Seconds to wait for connection. Default: 30.0
        pool_recycle: Seconds before recycling. Default: 3600
        pool_pre_ping: Ping before returning connection. Default: True
        ssl_enabled: Enable SSL/TLS. Default: False
        ssl_mode: SSL mode. Default: "prefer"
        application_name: Application name for pg_stat. Default: "bunstar"
        statement_timeout: Statement timeout in ms. Default: 30000
        query_timeout: Query timeout in seconds. Default: 30.0

    Example:
        >>> config = PostgresConfig(
        ...     host="db.example.com",
        ...     user="app",
        ...     password="secret",
        ...     database="myapp",
        ...     ssl_mode="require",
        ... )
    """

    # Connection
    host: str = "localhost"
    port: int = 5432
    user: str = "postgres"
    password: str = ""
    database: str = ""
    schema: str = "public"

    # Pool
    pool_size: int = 10
    pool_min_size: int = 1
    pool_max_overflow: int = 5
    pool_timeout: float = 30.0
    pool_recycle: int = 3600
    pool_pre_ping: bool = True

    # SSL
    ssl_enabled: bool = False
    ssl_mode: Literal["disable", "prefer", "require", "verify-ca", "verify-full"] = "prefer"
    ssl_ca: Path | str | None = None
    ssl_cert: Path | str | None = None
    ssl_key: Path | str | None = None

    # PostgreSQL Options
    application_name: str = "bunstar"
    statement_timeout: int = 30000
    query_timeout: float = 30.0

    def connection_string(self) -> str:
        """Generate PostgreSQL connection URL."""
        ...
```

### `S3Config`

```python
@dataclass(slots=True)
class S3Config:
    """Configuration for S3 client.

    Attributes:
        endpoint: S3 endpoint URL. Default: "https://s3.amazonaws.com"
        region: AWS region. Default: "us-east-1"
        bucket: Default bucket name. Default: ""
        access_key_id: AWS access key ID. Default: ""
        secret_access_key: AWS secret access key. Default: ""
        session_token: AWS session token (for temporary creds). Default: None
        path_style: Use path-style URLs. Default: False
        connect_timeout: Connection timeout in seconds. Default: 10.0
        request_timeout: Request timeout in seconds. Default: 60.0
        max_retries: Maximum retry attempts. Default: 3

    Example:
        >>> config = S3Config(
        ...     endpoint="https://s3.us-west-2.amazonaws.com",
        ...     region="us-west-2",
        ...     bucket="my-app-bucket",
        ...     access_key_id="AKIA...",
        ...     secret_access_key="...",
        ... )
    """

    endpoint: str = "https://s3.amazonaws.com"
    region: str = "us-east-1"
    bucket: str = ""
    access_key_id: str = ""
    secret_access_key: str = ""
    session_token: str | None = None
    path_style: bool = False
    connect_timeout: float = 10.0
    request_timeout: float = 60.0
    max_retries: int = 3
```

---

## Database Clients

### `MySQLClient`

```python
class MySQLClient:
    """Async MySQL client powered by Bun.

    Example:
        >>> async with MySQLClient(config) as client:
        ...     result = await client.query("SELECT * FROM users")
        ...     for row in result:
        ...         print(row.name)
    """

    def __init__(self, config: MySQLConfig) -> None:
        """Initialize client with configuration."""
        ...

    async def connect(self) -> None:
        """Establish connection to MySQL server.

        Raises:
            ConnectionError: If connection fails.
        """
        ...

    async def close(self) -> None:
        """Close connection and release resources."""
        ...

    async def ping(self) -> bool:
        """Check if connection is alive.

        Returns:
            True if connected, False otherwise.
        """
        ...

    @property
    def is_connected(self) -> bool:
        """Return True if client is connected."""
        ...

    async def query(
        self,
        sql: str,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> QueryResult:
        """Execute a query and return results.

        Args:
            sql: SQL query string. Use ? for positional params.
            params: Query parameters (list or dict).
            timeout: Override default query timeout.

        Returns:
            QueryResult containing rows and metadata.

        Raises:
            QueryError: If query execution fails.

        Example:
            >>> result = await client.query(
            ...     "SELECT * FROM users WHERE age > ?",
            ...     [18],
            ... )
            >>> print(f"Found {len(result)} users")
        """
        ...

    async def query_one(
        self,
        sql: str,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> Row | None:
        """Execute a query and return first row.

        Args:
            sql: SQL query string.
            params: Query parameters.
            timeout: Override default query timeout.

        Returns:
            First row or None if no results.

        Example:
            >>> user = await client.query_one(
            ...     "SELECT * FROM users WHERE id = ?",
            ...     [user_id],
            ... )
            >>> if user:
            ...     print(user.name)
        """
        ...

    async def execute(
        self,
        sql: str,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
    ) -> int:
        """Execute a statement and return affected row count.

        Args:
            sql: SQL statement (INSERT, UPDATE, DELETE).
            params: Statement parameters.
            timeout: Override default query timeout.

        Returns:
            Number of affected rows.

        Example:
            >>> affected = await client.execute(
            ...     "UPDATE users SET active = ? WHERE last_login < ?",
            ...     [False, cutoff_date],
            ... )
            >>> print(f"Deactivated {affected} users")
        """
        ...

    async def execute_many(
        self,
        sql: str,
        params_list: Sequence[Sequence[Any] | Mapping[str, Any]],
        *,
        timeout: float | None = None,
    ) -> int:
        """Execute a statement with multiple parameter sets.

        Args:
            sql: SQL statement.
            params_list: List of parameter sets.
            timeout: Override default query timeout.

        Returns:
            Total number of affected rows.

        Example:
            >>> await client.execute_many(
            ...     "INSERT INTO users (name, email) VALUES (?, ?)",
            ...     [
            ...         ["Alice", "alice@example.com"],
            ...         ["Bob", "bob@example.com"],
            ...     ],
            ... )
        """
        ...

    def transaction(self) -> Transaction:
        """Start a new transaction.

        Returns:
            Transaction context manager.

        Example:
            >>> async with client.transaction() as tx:
            ...     await tx.execute("INSERT INTO orders ...")
            ...     await tx.execute("UPDATE inventory ...")
            ...     # Auto-commit on success, rollback on exception
        """
        ...

    async def __aenter__(self) -> MySQLClient:
        """Async context manager entry."""
        await self.connect()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        await self.close()
```

### `PostgresClient`

```python
class PostgresClient:
    """Async PostgreSQL client powered by Bun.

    The API mirrors MySQLClient with PostgreSQL-specific features.

    Example:
        >>> async with PostgresClient(config) as client:
        ...     result = await client.query(
        ...         "SELECT * FROM users WHERE id = $1",
        ...         [user_id],
        ...     )
    """

    # Same methods as MySQLClient, with:
    # - $1, $2 style parameter placeholders
    # - PostgreSQL-specific features

    async def copy_from(
        self,
        table: str,
        columns: Sequence[str],
        data: AsyncIterator[tuple] | Sequence[tuple],
    ) -> int:
        """Bulk insert using COPY FROM.

        Args:
            table: Target table name.
            columns: Column names.
            data: Row data as tuples.

        Returns:
            Number of rows copied.
        """
        ...

    async def listen(self, channel: str) -> AsyncIterator[str]:
        """Listen for PostgreSQL notifications.

        Args:
            channel: Channel name to listen on.

        Yields:
            Notification payloads.
        """
        ...

    async def notify(self, channel: str, payload: str = "") -> None:
        """Send a PostgreSQL notification.

        Args:
            channel: Channel name.
            payload: Notification payload.
        """
        ...
```

---

## Query Result Types

### `Row`

```python
@dataclass(frozen=True, slots=True)
class Row:
    """Immutable row from query result.

    Supports both attribute and index access.

    Example:
        >>> row = result[0]
        >>> print(row.name)       # Attribute access
        >>> print(row["name"])    # Key access
        >>> print(row[0])         # Index access
        >>> print(row.to_dict())  # Convert to dict
    """

    def __getitem__(self, key: str | int) -> Any:
        """Get value by column name or index."""
        ...

    def __getattr__(self, name: str) -> Any:
        """Get value by column name as attribute."""
        ...

    def to_dict(self) -> dict[str, Any]:
        """Convert row to dictionary."""
        ...

    def keys(self) -> tuple[str, ...]:
        """Return column names."""
        ...

    def values(self) -> tuple[Any, ...]:
        """Return column values."""
        ...

    def items(self) -> tuple[tuple[str, Any], ...]:
        """Return (column, value) pairs."""
        ...
```

### `QueryResult`

```python
@dataclass(slots=True)
class QueryResult(Generic[RowT]):
    """Container for query results.

    Supports iteration, indexing, and conversion.

    Attributes:
        rows: Sequence of Row objects.
        columns: Tuple of column names.
        row_count: Number of rows returned.
        affected_rows: Number of rows affected (for INSERT/UPDATE/DELETE).

    Example:
        >>> result = await client.query("SELECT * FROM users")
        >>> print(f"Got {len(result)} rows")
        >>> for row in result:
        ...     print(row.name)
        >>> first = result.first()
        >>> all_dicts = result.to_list()
    """

    rows: Sequence[RowT]
    columns: tuple[str, ...]
    row_count: int
    affected_rows: int = 0

    def __iter__(self) -> Iterator[RowT]:
        """Iterate over rows."""
        ...

    def __len__(self) -> int:
        """Return number of rows."""
        ...

    def __getitem__(self, index: int) -> RowT:
        """Get row by index."""
        ...

    def first(self) -> RowT | None:
        """Return first row or None."""
        ...

    def one(self) -> RowT:
        """Return exactly one row.

        Raises:
            ValueError: If not exactly one row.
        """
        ...

    def to_list(self) -> list[dict[str, Any]]:
        """Convert all rows to list of dicts."""
        ...

    def scalars(self, column: str | int = 0) -> list[Any]:
        """Extract single column as list.

        Args:
            column: Column name or index.

        Returns:
            List of values from that column.
        """
        ...

    async def stream(self, batch_size: int = 1000) -> AsyncIterator[RowT]:
        """Stream results for large datasets.

        Args:
            batch_size: Number of rows per batch.

        Yields:
            Individual rows.
        """
        ...
```

### `Transaction`

```python
class Transaction:
    """Database transaction context manager.

    Example:
        >>> async with client.transaction() as tx:
        ...     user_id = await tx.execute(
        ...         "INSERT INTO users (name) VALUES (?) RETURNING id",
        ...         ["Alice"],
        ...     )
        ...     await tx.execute(
        ...         "INSERT INTO profiles (user_id) VALUES (?)",
        ...         [user_id],
        ...     )
        ...     # Commits automatically on successful exit
        ...
        ... # Rolls back on exception
    """

    async def execute(
        self,
        sql: str,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
    ) -> int:
        """Execute statement within transaction."""
        ...

    async def query(
        self,
        sql: str,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
    ) -> QueryResult:
        """Execute query within transaction."""
        ...

    async def commit(self) -> None:
        """Explicitly commit transaction."""
        ...

    async def rollback(self) -> None:
        """Explicitly rollback transaction."""
        ...

    async def savepoint(self, name: str) -> Savepoint:
        """Create a savepoint within transaction."""
        ...

    async def __aenter__(self) -> Transaction:
        """Enter transaction context."""
        ...

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Exit transaction context (commit or rollback)."""
        ...
```

---

## S3 Client

### `S3Client`

```python
class S3Client:
    """Async S3 client powered by Bun.

    Example:
        >>> async with S3Client(config) as s3:
        ...     await s3.put_object("key.txt", b"Hello, World!")
        ...     obj = await s3.get_object("key.txt")
        ...     print(obj.body.decode())
    """

    def __init__(self, config: S3Config) -> None:
        """Initialize S3 client."""
        ...

    async def get_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
        range: tuple[int, int] | None = None,
    ) -> S3Object:
        """Get object from S3.

        Args:
            key: Object key.
            bucket: Override default bucket.
            range: Byte range (start, end) for partial fetch.

        Returns:
            S3Object with body and metadata.

        Raises:
            ObjectNotFoundError: If object doesn't exist.
            S3Error: For other S3 errors.
        """
        ...

    async def put_object(
        self,
        key: str,
        body: bytes | BinaryIO | AsyncIterator[bytes],
        *,
        bucket: str | None = None,
        content_type: str | None = None,
        metadata: dict[str, str] | None = None,
        cache_control: str | None = None,
    ) -> str:
        """Upload object to S3.

        Args:
            key: Object key.
            body: Object content.
            bucket: Override default bucket.
            content_type: MIME type.
            metadata: Custom metadata.
            cache_control: Cache-Control header.

        Returns:
            ETag of uploaded object.
        """
        ...

    async def delete_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
    ) -> None:
        """Delete object from S3.

        Args:
            key: Object key.
            bucket: Override default bucket.
        """
        ...

    async def delete_objects(
        self,
        keys: Sequence[str],
        *,
        bucket: str | None = None,
    ) -> list[str]:
        """Delete multiple objects.

        Args:
            keys: Object keys to delete.
            bucket: Override default bucket.

        Returns:
            List of deleted keys.
        """
        ...

    async def head_object(
        self,
        key: str,
        *,
        bucket: str | None = None,
    ) -> S3ObjectInfo | None:
        """Get object metadata without body.

        Args:
            key: Object key.
            bucket: Override default bucket.

        Returns:
            Object info or None if not found.
        """
        ...

    async def list_objects(
        self,
        prefix: str = "",
        *,
        bucket: str | None = None,
        max_keys: int = 1000,
        delimiter: str | None = None,
        continuation_token: str | None = None,
    ) -> tuple[list[S3ObjectInfo], str | None]:
        """List objects with pagination.

        Args:
            prefix: Key prefix filter.
            bucket: Override default bucket.
            max_keys: Maximum keys to return.
            delimiter: Key delimiter for hierarchy.
            continuation_token: Token for next page.

        Returns:
            Tuple of (objects, next_token).
        """
        ...

    async def list_all_objects(
        self,
        prefix: str = "",
        *,
        bucket: str | None = None,
    ) -> AsyncIterator[S3ObjectInfo]:
        """Iterate all objects with automatic pagination.

        Args:
            prefix: Key prefix filter.
            bucket: Override default bucket.

        Yields:
            S3ObjectInfo for each object.
        """
        ...

    async def copy_object(
        self,
        source_key: str,
        dest_key: str,
        *,
        source_bucket: str | None = None,
        dest_bucket: str | None = None,
    ) -> str:
        """Copy object within S3.

        Returns:
            ETag of copied object.
        """
        ...

    async def presign_get(
        self,
        key: str,
        *,
        bucket: str | None = None,
        expires_in: int = 3600,
    ) -> PresignedURL:
        """Generate presigned GET URL.

        Args:
            key: Object key.
            bucket: Override default bucket.
            expires_in: URL validity in seconds.

        Returns:
            PresignedURL with URL and expiry.
        """
        ...

    async def presign_put(
        self,
        key: str,
        *,
        bucket: str | None = None,
        content_type: str | None = None,
        expires_in: int = 3600,
    ) -> PresignedURL:
        """Generate presigned PUT URL.

        Args:
            key: Object key.
            bucket: Override default bucket.
            content_type: Required content type.
            expires_in: URL validity in seconds.

        Returns:
            PresignedURL with URL and expiry.
        """
        ...
```

### S3 Types

```python
@dataclass(frozen=True, slots=True)
class S3Object:
    """S3 object with body and metadata."""

    key: str
    body: bytes
    content_type: str | None
    content_length: int
    etag: str | None
    last_modified: datetime | None
    metadata: dict[str, str]


@dataclass(frozen=True, slots=True)
class S3ObjectInfo:
    """S3 object metadata without body."""

    key: str
    size: int
    etag: str | None
    last_modified: datetime | None
    storage_class: str | None


@dataclass(frozen=True, slots=True)
class PresignedURL:
    """Presigned URL for S3 operations."""

    url: str
    expires_at: datetime
    method: str
```

---

## Litestar Plugins

### `BunStarPlugin`

```python
class BunStarPlugin(InitPlugin, CLIPlugin):
    """All-in-one Litestar plugin for BunStar.

    Provides database and S3 client injection via Litestar's DI system.

    Example:
        >>> from litestar import Litestar, get
        >>> from bunstar import BunStarPlugin, MySQLConfig, MySQLClient
        >>>
        >>> @get("/users/{id:int}")
        >>> async def get_user(id: int, db: MySQLClient) -> dict:
        ...     user = await db.query_one("SELECT * FROM users WHERE id = ?", [id])
        ...     return user.to_dict() if user else {}
        >>>
        >>> app = Litestar(
        ...     route_handlers=[get_user],
        ...     plugins=[
        ...         BunStarPlugin(
        ...             mysql=MySQLConfig(database="myapp"),
        ...         ),
        ...     ],
        ... )
    """

    def __init__(
        self,
        *,
        mysql: MySQLConfig | Sequence[MySQLConfig] | None = None,
        postgres: PostgresConfig | Sequence[PostgresConfig] | None = None,
        s3: S3Config | Sequence[S3Config] | None = None,
        health_check_path: str | None = "/health/bunstar",
    ) -> None:
        """Initialize plugin with configurations.

        Args:
            mysql: MySQL configuration(s).
            postgres: PostgreSQL configuration(s).
            s3: S3 configuration(s).
            health_check_path: Path for health check endpoint. None to disable.
        """
        ...

    def on_app_init(self, app_config: AppConfig) -> AppConfig:
        """Configure Litestar application."""
        ...
```

### `DatabasePlugin`

```python
class DatabasePlugin(InitPlugin):
    """Litestar plugin for database connections only.

    Use this if you don't need S3 support.

    Example:
        >>> app = Litestar(
        ...     plugins=[
        ...         DatabasePlugin(
        ...             mysql=MySQLConfig(...),
        ...             postgres=PostgresConfig(...),
        ...         ),
        ...     ],
        ... )
    """

    def __init__(
        self,
        *,
        mysql: MySQLConfig | Sequence[MySQLConfig] | None = None,
        postgres: PostgresConfig | Sequence[PostgresConfig] | None = None,
    ) -> None:
        ...
```

### `S3Plugin`

```python
class S3Plugin(InitPlugin):
    """Litestar plugin for S3 only.

    Example:
        >>> app = Litestar(
        ...     plugins=[S3Plugin(config=S3Config(...))],
        ... )
    """

    def __init__(
        self,
        config: S3Config | Sequence[S3Config],
    ) -> None:
        ...
```

---

## Dependency Injection

### Injection Names

| Config | Injection Name | Type |
|--------|---------------|------|
| Single MySQLConfig | `db` or `mysql` | `MySQLClient` |
| Single PostgresConfig | `db` or `postgres` | `PostgresClient` |
| Single S3Config | `s3` | `S3Client` |
| Multiple MySQL | `mysql_{database}` | `MySQLClient` |
| Multiple Postgres | `postgres_{database}` | `PostgresClient` |
| Multiple S3 | `s3_{bucket}` | `S3Client` |

### Type Hints for Injection

```python
from bunstar import MySQLClient, PostgresClient, S3Client

# Single database - use type hint directly
@get("/")
async def handler(db: MySQLClient) -> dict:
    ...

# Named database - use Annotated with parameter name
from typing import Annotated
from litestar.params import Dependency

@get("/")
async def handler(
    users_db: Annotated[MySQLClient, Dependency(key="mysql_users")],
    orders_db: Annotated[MySQLClient, Dependency(key="mysql_orders")],
) -> dict:
    ...
```

---

## Exceptions

```python
class BunStarError(Exception):
    """Base exception for all BunStar errors.

    Attributes:
        message: Error message.
        details: Additional error details.
    """
    message: str
    details: dict[str, Any]


class ConnectionError(BunStarError):
    """Failed to establish or maintain connection."""
    pass


class PoolExhaustedError(ConnectionError):
    """Connection pool exhausted, no connections available."""
    pass


class QueryError(BunStarError):
    """Query execution failed.

    Attributes:
        query: The SQL query that failed.
        params: Query parameters.
    """
    query: str | None
    params: Any


class TransactionError(BunStarError):
    """Transaction operation failed."""
    pass


class S3Error(BunStarError):
    """S3 operation failed.

    Attributes:
        key: Object key (if applicable).
        bucket: Bucket name (if applicable).
    """
    key: str | None
    bucket: str | None


class ObjectNotFoundError(S3Error):
    """S3 object not found."""
    pass
```

---

## Testing Utilities

### `bunstar.testing`

```python
from bunstar.testing import (
    MockMySQLClient,
    MockPostgresClient,
    MockS3Client,
    bunstar_test_client,
)

# Mock clients for unit testing
@pytest.fixture
def mysql():
    client = MockMySQLClient()
    client.add_response(
        "SELECT * FROM users WHERE id = ?",
        [{"id": 1, "name": "Alice"}],
    )
    return client

# Test plugin for integration testing
def test_app():
    with bunstar_test_client(app) as client:
        response = client.get("/users/1")
        assert response.status_code == 200
```
