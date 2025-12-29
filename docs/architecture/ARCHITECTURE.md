# BunStar Architecture Design Document

**Version**: 1.0.0
**Status**: Proposed
**Author**: Architect Agent
**Date**: 2025-12-28

---

## Executive Summary

BunStar is a production-grade Litestar plugin that wraps Bun's native high-performance database (MySQL, PostgreSQL) and S3 clients, providing a Pythonic developer experience while preserving Bun's exceptional performance characteristics.

### Design Goals

1. **Performance First**: Zero-copy where possible, minimal abstraction overhead
2. **Type Safety**: Full typing support with Protocol-based interfaces
3. **Litestar Native**: Seamless integration with Litestar's DI, lifecycle, and plugin systems
4. **Production Ready**: Connection pooling, health checks, observability, graceful shutdown
5. **Developer Experience**: Intuitive API that feels natural to Litestar/Python developers

---

## Package Structure

```
bunstar/
|-- __init__.py                    # Public API exports
|-- _version.py                    # Version info (single source of truth)
|-- py.typed                       # PEP 561 marker
|
|-- core/
|   |-- __init__.py
|   |-- config.py                  # Base configuration classes
|   |-- connection.py              # Connection management protocols
|   |-- pool.py                    # Connection pooling implementation
|   |-- exceptions.py              # Exception hierarchy
|   |-- types.py                   # Shared type definitions
|   |-- _bridge.py                 # Python<->Bun FFI bridge
|
|-- database/
|   |-- __init__.py
|   |-- base.py                    # Abstract database client
|   |-- mysql/
|   |   |-- __init__.py
|   |   |-- client.py              # MySQL client implementation
|   |   |-- config.py              # MySQL-specific config
|   |   |-- types.py               # MySQL type mappings
|   |-- postgres/
|   |   |-- __init__.py
|   |   |-- client.py              # PostgreSQL client implementation
|   |   |-- config.py              # PostgreSQL-specific config
|   |   |-- types.py               # PostgreSQL type mappings
|   |-- result.py                  # Query result wrappers
|   |-- query.py                   # Query builder utilities
|
|-- s3/
|   |-- __init__.py
|   |-- client.py                  # S3 client implementation
|   |-- config.py                  # S3-specific configuration
|   |-- types.py                   # S3 type definitions
|   |-- operations.py              # High-level S3 operations
|
|-- plugins/
|   |-- __init__.py
|   |-- base.py                    # Plugin base classes
|   |-- database.py                # DatabasePlugin (MySQL/PostgreSQL)
|   |-- s3.py                      # S3Plugin
|   |-- combined.py                # BunStarPlugin (all-in-one)
|
|-- contrib/
|   |-- __init__.py
|   |-- health/                    # Health check endpoints
|   |   |-- __init__.py
|   |   |-- checks.py
|   |   |-- router.py
|   |-- openapi/                   # OpenAPI schema extensions
|   |   |-- __init__.py
|   |   |-- schemas.py
|   |-- cli/                       # CLI commands
|       |-- __init__.py
|       |-- commands.py
|
|-- testing/
|   |-- __init__.py
|   |-- fixtures.py                # Pytest fixtures
|   |-- mocks.py                   # Mock clients for testing
|   |-- factories.py               # Test data factories
|
|-- _internal/
    |-- __init__.py
    |-- bun_runtime.py             # Bun process management
    |-- ipc.py                     # Inter-process communication
    |-- serialization.py           # Data serialization
```

---

## Public API Design

### Top-Level Exports (`bunstar/__init__.py`)

```python
"""BunStar - High-performance database and S3 for Litestar via Bun."""

from bunstar._version import __version__

# Core Configuration
from bunstar.core.config import BunStarConfig
from bunstar.core.exceptions import (
    BunStarError,
    ConnectionError,
    QueryError,
    S3Error,
    PoolExhaustedError,
)

# Database Clients
from bunstar.database import (
    DatabaseClient,
    MySQLClient,
    MySQLConfig,
    PostgresClient,
    PostgresConfig,
    QueryResult,
    Row,
)

# S3 Client
from bunstar.s3 import (
    S3Client,
    S3Config,
    S3Object,
    S3Bucket,
    PresignedURL,
)

# Litestar Plugins
from bunstar.plugins import (
    BunStarPlugin,
    DatabasePlugin,
    S3Plugin,
)

# Dependency Injection Providers
from bunstar.plugins import (
    provide_mysql,
    provide_postgres,
    provide_s3,
)

__all__ = [
    # Version
    "__version__",
    # Config
    "BunStarConfig",
    # Exceptions
    "BunStarError",
    "ConnectionError",
    "QueryError",
    "S3Error",
    "PoolExhaustedError",
    # Database
    "DatabaseClient",
    "MySQLClient",
    "MySQLConfig",
    "PostgresClient",
    "PostgresConfig",
    "QueryResult",
    "Row",
    # S3
    "S3Client",
    "S3Config",
    "S3Object",
    "S3Bucket",
    "PresignedURL",
    # Plugins
    "BunStarPlugin",
    "DatabasePlugin",
    "S3Plugin",
    # DI Providers
    "provide_mysql",
    "provide_postgres",
    "provide_s3",
]
```

### Usage Examples

#### Basic Database Usage

```python
from litestar import Litestar, get
from bunstar import (
    BunStarPlugin,
    MySQLConfig,
    PostgresConfig,
    MySQLClient,
    PostgresClient,
)

# Configuration
mysql_config = MySQLConfig(
    host="localhost",
    port=3306,
    user="root",
    password="secret",
    database="myapp",
    pool_size=10,
    pool_timeout=30.0,
)

postgres_config = PostgresConfig(
    host="localhost",
    port=5432,
    user="postgres",
    password="secret",
    database="myapp",
    pool_size=10,
    ssl_mode="require",
)

# Route handlers with DI
@get("/users/{user_id:int}")
async def get_user(user_id: int, db: MySQLClient) -> dict:
    result = await db.query_one(
        "SELECT * FROM users WHERE id = ?",
        [user_id],
    )
    return result.to_dict()

@get("/products")
async def list_products(db: PostgresClient) -> list[dict]:
    result = await db.query(
        "SELECT * FROM products WHERE active = $1 LIMIT $2",
        [True, 100],
    )
    return result.to_list()

# Application setup
app = Litestar(
    route_handlers=[get_user, list_products],
    plugins=[
        BunStarPlugin(
            mysql=mysql_config,
            postgres=postgres_config,
        ),
    ],
)
```

#### S3 Usage

```python
from litestar import Litestar, post, get
from litestar.datastructures import UploadFile
from bunstar import S3Plugin, S3Config, S3Client

s3_config = S3Config(
    endpoint="https://s3.amazonaws.com",
    region="us-east-1",
    access_key_id="AKIA...",
    secret_access_key="...",
    bucket="my-bucket",
)

@post("/upload")
async def upload_file(
    file: UploadFile,
    s3: S3Client,
) -> dict:
    key = f"uploads/{file.filename}"
    await s3.put_object(
        key=key,
        body=await file.read(),
        content_type=file.content_type,
    )
    return {"key": key, "url": await s3.presign_get(key, expires_in=3600)}

@get("/files/{key:path}")
async def get_file(key: str, s3: S3Client) -> bytes:
    obj = await s3.get_object(key)
    return obj.body

app = Litestar(
    route_handlers=[upload_file, get_file],
    plugins=[S3Plugin(config=s3_config)],
)
```

#### Transactions

```python
from bunstar import MySQLClient

@post("/transfer")
async def transfer_funds(
    from_account: int,
    to_account: int,
    amount: float,
    db: MySQLClient,
) -> dict:
    async with db.transaction() as tx:
        await tx.execute(
            "UPDATE accounts SET balance = balance - ? WHERE id = ?",
            [amount, from_account],
        )
        await tx.execute(
            "UPDATE accounts SET balance = balance + ? WHERE id = ?",
            [amount, to_account],
        )
        # Auto-commit on successful exit, rollback on exception
    return {"status": "completed"}
```

---

## Type Hierarchy and Protocols

### Core Protocols (`bunstar/core/types.py`)

```python
from __future__ import annotations

from typing import (
    Any,
    AsyncContextManager,
    AsyncIterator,
    Generic,
    Protocol,
    TypeVar,
    runtime_checkable,
)
from dataclasses import dataclass, field
from collections.abc import Mapping, Sequence

T = TypeVar("T")
RowT = TypeVar("RowT", bound="Row")
ConfigT = TypeVar("ConfigT", bound="BaseConfig")


@runtime_checkable
class ConnectionProtocol(Protocol):
    """Protocol for database connections."""

    @property
    def is_connected(self) -> bool:
        """Return True if connection is active."""
        ...

    async def close(self) -> None:
        """Close the connection."""
        ...

    async def ping(self) -> bool:
        """Check if connection is alive."""
        ...


@runtime_checkable
class ExecutableProtocol(Protocol):
    """Protocol for objects that can execute queries."""

    async def execute(
        self,
        query: str,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
    ) -> int:
        """Execute a query and return affected row count."""
        ...

    async def query(
        self,
        query: str,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
    ) -> QueryResult:
        """Execute a query and return results."""
        ...

    async def query_one(
        self,
        query: str,
        params: Sequence[Any] | Mapping[str, Any] | None = None,
    ) -> Row | None:
        """Execute a query and return a single row."""
        ...


@runtime_checkable
class TransactionProtocol(Protocol):
    """Protocol for database transactions."""

    async def commit(self) -> None:
        """Commit the transaction."""
        ...

    async def rollback(self) -> None:
        """Rollback the transaction."""
        ...

    def __aenter__(self) -> AsyncContextManager[ExecutableProtocol]:
        ...

    def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        ...


@runtime_checkable
class PoolProtocol(Protocol[ConfigT]):
    """Protocol for connection pools."""

    @property
    def size(self) -> int:
        """Current pool size."""
        ...

    @property
    def available(self) -> int:
        """Available connections."""
        ...

    @property
    def in_use(self) -> int:
        """Connections currently in use."""
        ...

    async def acquire(self) -> ConnectionProtocol:
        """Acquire a connection from the pool."""
        ...

    async def release(self, connection: ConnectionProtocol) -> None:
        """Release a connection back to the pool."""
        ...

    async def close(self) -> None:
        """Close all connections in the pool."""
        ...


@dataclass(frozen=True, slots=True)
class Row:
    """Immutable row from query result."""

    _data: Mapping[str, Any] = field(repr=False)
    _columns: tuple[str, ...] = field(repr=False)

    def __getitem__(self, key: str | int) -> Any:
        if isinstance(key, int):
            return self._data[self._columns[key]]
        return self._data[key]

    def __getattr__(self, name: str) -> Any:
        try:
            return self._data[name]
        except KeyError:
            raise AttributeError(f"Row has no column '{name}'")

    def to_dict(self) -> dict[str, Any]:
        """Convert row to dictionary."""
        return dict(self._data)

    def keys(self) -> tuple[str, ...]:
        """Return column names."""
        return self._columns


@dataclass(slots=True)
class QueryResult(Generic[RowT]):
    """Container for query results with iteration support."""

    rows: Sequence[RowT]
    columns: tuple[str, ...]
    row_count: int
    affected_rows: int = 0

    def __iter__(self) -> Iterator[RowT]:
        return iter(self.rows)

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int) -> RowT:
        return self.rows[index]

    def first(self) -> RowT | None:
        """Return first row or None."""
        return self.rows[0] if self.rows else None

    def to_list(self) -> list[dict[str, Any]]:
        """Convert all rows to list of dicts."""
        return [row.to_dict() for row in self.rows]

    async def stream(self) -> AsyncIterator[RowT]:
        """Stream results for large datasets."""
        for row in self.rows:
            yield row
```

### S3 Types (`bunstar/s3/types.py`)

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol, runtime_checkable, BinaryIO, AsyncIterator


@dataclass(frozen=True, slots=True)
class S3Object:
    """Represents an S3 object."""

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
class S3Bucket:
    """Represents an S3 bucket."""

    name: str
    creation_date: datetime | None


@dataclass(frozen=True, slots=True)
class PresignedURL:
    """Presigned URL for S3 operations."""

    url: str
    expires_at: datetime
    method: str  # GET, PUT, DELETE


@runtime_checkable
class S3ClientProtocol(Protocol):
    """Protocol for S3 client operations."""

    async def get_object(self, key: str) -> S3Object:
        """Get an object from S3."""
        ...

    async def put_object(
        self,
        key: str,
        body: bytes | BinaryIO,
        content_type: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> str:  # Returns ETag
        """Put an object to S3."""
        ...

    async def delete_object(self, key: str) -> None:
        """Delete an object from S3."""
        ...

    async def list_objects(
        self,
        prefix: str = "",
        max_keys: int = 1000,
        continuation_token: str | None = None,
    ) -> tuple[list[S3ObjectInfo], str | None]:
        """List objects with pagination."""
        ...

    async def head_object(self, key: str) -> S3ObjectInfo | None:
        """Get object metadata without body."""
        ...

    async def presign_get(
        self,
        key: str,
        expires_in: int = 3600,
    ) -> PresignedURL:
        """Generate presigned GET URL."""
        ...

    async def presign_put(
        self,
        key: str,
        content_type: str | None = None,
        expires_in: int = 3600,
    ) -> PresignedURL:
        """Generate presigned PUT URL."""
        ...
```

---

## Configuration Schema

### Base Configuration (`bunstar/core/config.py`)

```python
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar
from pathlib import Path

ConfigT = TypeVar("ConfigT", bound="BaseConfig")


@dataclass(slots=True)
class BaseConfig:
    """Base configuration for all BunStar components."""

    # Bun runtime configuration
    bun_executable: str = "bun"
    bun_timeout: float = 30.0

    def to_dict(self) -> dict[str, Any]:
        """Convert config to dictionary."""
        return {k: getattr(self, k) for k in self.__slots__}


@dataclass(slots=True)
class PoolConfig:
    """Connection pool configuration."""

    pool_size: int = 10
    pool_min_size: int = 1
    pool_max_overflow: int = 5
    pool_timeout: float = 30.0
    pool_recycle: int = 3600  # seconds
    pool_pre_ping: bool = True


@dataclass(slots=True)
class SSLConfig:
    """SSL/TLS configuration."""

    ssl_enabled: bool = False
    ssl_mode: Literal["disable", "prefer", "require", "verify-ca", "verify-full"] = "prefer"
    ssl_ca: Path | str | None = None
    ssl_cert: Path | str | None = None
    ssl_key: Path | str | None = None
    ssl_verify: bool = True


@dataclass(slots=True)
class MySQLConfig(BaseConfig, PoolConfig, SSLConfig):
    """MySQL connection configuration."""

    host: str = "localhost"
    port: int = 3306
    user: str = "root"
    password: str = ""
    database: str = ""

    # MySQL-specific options
    charset: str = "utf8mb4"
    collation: str = "utf8mb4_unicode_ci"
    timezone: str = "UTC"
    autocommit: bool = True

    # Query options
    max_allowed_packet: int = 64 * 1024 * 1024  # 64MB
    query_timeout: float = 30.0

    def connection_string(self) -> str:
        """Generate connection URL."""
        auth = f"{self.user}:{self.password}@" if self.password else f"{self.user}@"
        return f"mysql://{auth}{self.host}:{self.port}/{self.database}"


@dataclass(slots=True)
class PostgresConfig(BaseConfig, PoolConfig, SSLConfig):
    """PostgreSQL connection configuration."""

    host: str = "localhost"
    port: int = 5432
    user: str = "postgres"
    password: str = ""
    database: str = ""

    # PostgreSQL-specific options
    schema: str = "public"
    application_name: str = "bunstar"
    statement_timeout: int = 30000  # ms
    lock_timeout: int = 10000  # ms

    # Query options
    query_timeout: float = 30.0
    prepared_statement_cache_size: int = 100

    def connection_string(self) -> str:
        """Generate connection URL."""
        auth = f"{self.user}:{self.password}@" if self.password else f"{self.user}@"
        return f"postgresql://{auth}{self.host}:{self.port}/{self.database}"


@dataclass(slots=True)
class S3Config(BaseConfig):
    """S3 client configuration."""

    endpoint: str = "https://s3.amazonaws.com"
    region: str = "us-east-1"
    bucket: str = ""

    # Credentials
    access_key_id: str = ""
    secret_access_key: str = ""
    session_token: str | None = None

    # Options
    path_style: bool = False  # Use path-style URLs
    signature_version: Literal["v2", "v4"] = "v4"

    # Timeouts
    connect_timeout: float = 10.0
    request_timeout: float = 60.0

    # Retry
    max_retries: int = 3
    retry_delay: float = 0.5


@dataclass(slots=True)
class BunStarConfig:
    """Combined configuration for all BunStar components."""

    mysql: MySQLConfig | list[MySQLConfig] | None = None
    postgres: PostgresConfig | list[PostgresConfig] | None = None
    s3: S3Config | list[S3Config] | None = None

    # Global settings
    debug: bool = False
    logging_level: str = "INFO"

    # Health check settings
    health_check_enabled: bool = True
    health_check_interval: float = 30.0
    health_check_path: str = "/health/bunstar"
```

---

## Plugin Architecture

### Plugin Base (`bunstar/plugins/base.py`)

```python
from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, AsyncGenerator, TypeVar

from litestar.plugins import InitPlugin, CLIPlugin
from litestar.di import Provide
from litestar.datastructures import State

if TYPE_CHECKING:
    from click import Group
    from litestar import Litestar
    from litestar.config.app import AppConfig

ConfigT = TypeVar("ConfigT")


class BunStarPluginBase(InitPlugin, CLIPlugin, ABC):
    """Base class for BunStar plugins."""

    __slots__ = ("_config", "_clients", "_initialized")

    def __init__(self, config: ConfigT) -> None:
        self._config = config
        self._clients: dict[str, Any] = {}
        self._initialized = False

    @property
    def config(self) -> ConfigT:
        return self._config

    @abstractmethod
    async def startup(self, app: Litestar) -> None:
        """Initialize connections on application startup."""
        ...

    @abstractmethod
    async def shutdown(self, app: Litestar) -> None:
        """Close connections on application shutdown."""
        ...

    @abstractmethod
    def get_dependencies(self) -> dict[str, Provide]:
        """Return dependency providers for DI."""
        ...

    def on_app_init(self, app_config: AppConfig) -> AppConfig:
        """Configure the Litestar application."""
        # Register lifecycle hooks
        app_config.on_startup.append(self.startup)
        app_config.on_shutdown.append(self.shutdown)

        # Register dependencies
        app_config.dependencies.update(self.get_dependencies())

        return app_config

    def on_cli_init(self, cli: Group) -> None:
        """Register CLI commands."""
        from bunstar.contrib.cli.commands import register_commands
        register_commands(cli, self)

    @asynccontextmanager
    async def server_lifespan(self, app: Litestar) -> AsyncGenerator[None, None]:
        """Manage server lifespan."""
        await self.startup(app)
        try:
            yield
        finally:
            await self.shutdown(app)
```

### Database Plugin (`bunstar/plugins/database.py`)

```python
from __future__ import annotations

from typing import TYPE_CHECKING, Union, Sequence
from litestar.di import Provide
from litestar.datastructures import State

from bunstar.core.config import MySQLConfig, PostgresConfig
from bunstar.database.mysql.client import MySQLClient
from bunstar.database.postgres.client import PostgresClient
from bunstar.plugins.base import BunStarPluginBase

if TYPE_CHECKING:
    from litestar import Litestar

DatabaseConfig = Union[MySQLConfig, PostgresConfig]


class DatabasePlugin(BunStarPluginBase):
    """Plugin for MySQL and PostgreSQL database connections."""

    __slots__ = ("_mysql_configs", "_postgres_configs", "_mysql_clients", "_postgres_clients")

    def __init__(
        self,
        mysql: MySQLConfig | Sequence[MySQLConfig] | None = None,
        postgres: PostgresConfig | Sequence[PostgresConfig] | None = None,
    ) -> None:
        self._mysql_configs = [mysql] if isinstance(mysql, MySQLConfig) else list(mysql or [])
        self._postgres_configs = [postgres] if isinstance(postgres, PostgresConfig) else list(postgres or [])
        self._mysql_clients: dict[str, MySQLClient] = {}
        self._postgres_clients: dict[str, PostgresClient] = {}
        super().__init__(config=(mysql, postgres))

    async def startup(self, app: Litestar) -> None:
        """Initialize database connections."""
        # Initialize MySQL clients
        for i, config in enumerate(self._mysql_configs):
            key = config.database or f"mysql_{i}"
            client = MySQLClient(config)
            await client.connect()
            self._mysql_clients[key] = client

        # Initialize PostgreSQL clients
        for i, config in enumerate(self._postgres_configs):
            key = config.database or f"postgres_{i}"
            client = PostgresClient(config)
            await client.connect()
            self._postgres_clients[key] = client

        # Store in app state for access
        app.state.bunstar_mysql = self._mysql_clients
        app.state.bunstar_postgres = self._postgres_clients
        self._initialized = True

    async def shutdown(self, app: Litestar) -> None:
        """Close all database connections."""
        for client in self._mysql_clients.values():
            await client.close()
        for client in self._postgres_clients.values():
            await client.close()
        self._mysql_clients.clear()
        self._postgres_clients.clear()
        self._initialized = False

    def get_dependencies(self) -> dict[str, Provide]:
        """Provide database clients for dependency injection."""
        deps: dict[str, Provide] = {}

        # Provide MySQL clients
        if len(self._mysql_configs) == 1:
            # Single MySQL: inject as MySQLClient
            deps["mysql"] = Provide(self._provide_mysql, sync_to_thread=False)
        for config in self._mysql_configs:
            # Named injection: mysql_{database}
            key = f"mysql_{config.database}" if config.database else "mysql"
            deps[key] = Provide(
                lambda state, db=config.database: self._provide_mysql_by_name(state, db),
                sync_to_thread=False,
            )

        # Provide PostgreSQL clients
        if len(self._postgres_configs) == 1:
            # Single Postgres: inject as PostgresClient
            deps["postgres"] = Provide(self._provide_postgres, sync_to_thread=False)
        for config in self._postgres_configs:
            key = f"postgres_{config.database}" if config.database else "postgres"
            deps[key] = Provide(
                lambda state, db=config.database: self._provide_postgres_by_name(state, db),
                sync_to_thread=False,
            )

        return deps

    async def _provide_mysql(self, state: State) -> MySQLClient:
        """Provide the default MySQL client."""
        clients: dict[str, MySQLClient] = state.bunstar_mysql
        return next(iter(clients.values()))

    async def _provide_mysql_by_name(self, state: State, database: str) -> MySQLClient:
        """Provide a named MySQL client."""
        return state.bunstar_mysql[database]

    async def _provide_postgres(self, state: State) -> PostgresClient:
        """Provide the default PostgreSQL client."""
        clients: dict[str, PostgresClient] = state.bunstar_postgres
        return next(iter(clients.values()))

    async def _provide_postgres_by_name(self, state: State, database: str) -> PostgresClient:
        """Provide a named PostgreSQL client."""
        return state.bunstar_postgres[database]

    async def health_check(self) -> dict[str, Any]:
        """Check health of all database connections."""
        results = {"mysql": {}, "postgres": {}}
        for name, client in self._mysql_clients.items():
            try:
                await client.ping()
                results["mysql"][name] = {"status": "healthy"}
            except Exception as e:
                results["mysql"][name] = {"status": "unhealthy", "error": str(e)}
        for name, client in self._postgres_clients.items():
            try:
                await client.ping()
                results["postgres"][name] = {"status": "healthy"}
            except Exception as e:
                results["postgres"][name] = {"status": "unhealthy", "error": str(e)}
        return results
```

### Combined Plugin (`bunstar/plugins/combined.py`)

```python
from __future__ import annotations

from typing import TYPE_CHECKING
from litestar.di import Provide
from litestar.config.app import AppConfig

from bunstar.core.config import BunStarConfig, MySQLConfig, PostgresConfig, S3Config
from bunstar.plugins.database import DatabasePlugin
from bunstar.plugins.s3 import S3Plugin
from bunstar.plugins.base import BunStarPluginBase

if TYPE_CHECKING:
    from litestar import Litestar


class BunStarPlugin(BunStarPluginBase):
    """All-in-one plugin for database and S3 support."""

    __slots__ = ("_database_plugin", "_s3_plugin")

    def __init__(
        self,
        config: BunStarConfig | None = None,
        *,
        mysql: MySQLConfig | list[MySQLConfig] | None = None,
        postgres: PostgresConfig | list[PostgresConfig] | None = None,
        s3: S3Config | list[S3Config] | None = None,
    ) -> None:
        # Allow either combined config or individual configs
        if config:
            mysql = mysql or config.mysql
            postgres = postgres or config.postgres
            s3 = s3 or config.s3

        self._database_plugin = DatabasePlugin(mysql=mysql, postgres=postgres) if mysql or postgres else None
        self._s3_plugin = S3Plugin(config=s3) if s3 else None
        super().__init__(config=config or BunStarConfig(mysql=mysql, postgres=postgres, s3=s3))

    def on_app_init(self, app_config: AppConfig) -> AppConfig:
        """Configure all sub-plugins."""
        if self._database_plugin:
            app_config = self._database_plugin.on_app_init(app_config)
        if self._s3_plugin:
            app_config = self._s3_plugin.on_app_init(app_config)
        return app_config

    async def startup(self, app: Litestar) -> None:
        """Initialize all clients."""
        if self._database_plugin:
            await self._database_plugin.startup(app)
        if self._s3_plugin:
            await self._s3_plugin.startup(app)

    async def shutdown(self, app: Litestar) -> None:
        """Shutdown all clients."""
        if self._database_plugin:
            await self._database_plugin.shutdown(app)
        if self._s3_plugin:
            await self._s3_plugin.shutdown(app)

    def get_dependencies(self) -> dict[str, Provide]:
        """Combine dependencies from all sub-plugins."""
        deps: dict[str, Provide] = {}
        if self._database_plugin:
            deps.update(self._database_plugin.get_dependencies())
        if self._s3_plugin:
            deps.update(self._s3_plugin.get_dependencies())
        return deps
```

---

## Connection Pooling Design

### Pool Implementation (`bunstar/core/pool.py`)

```python
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from time import monotonic
from typing import Generic, TypeVar, Callable, Awaitable, Any

from bunstar.core.types import ConnectionProtocol, PoolProtocol
from bunstar.core.config import PoolConfig
from bunstar.core.exceptions import PoolExhaustedError, ConnectionError

ConnT = TypeVar("ConnT", bound=ConnectionProtocol)


@dataclass
class PooledConnection(Generic[ConnT]):
    """Wrapper for pooled connections with metadata."""

    connection: ConnT
    created_at: float = field(default_factory=monotonic)
    last_used: float = field(default_factory=monotonic)
    use_count: int = 0

    def touch(self) -> None:
        """Update last used time and increment use count."""
        self.last_used = monotonic()
        self.use_count += 1

    def is_expired(self, recycle_seconds: int) -> bool:
        """Check if connection should be recycled."""
        return (monotonic() - self.created_at) > recycle_seconds


class ConnectionPool(Generic[ConnT]):
    """Async connection pool with health checks and recycling."""

    __slots__ = (
        "_config",
        "_factory",
        "_pool",
        "_in_use",
        "_size",
        "_lock",
        "_closed",
        "_waiters",
    )

    def __init__(
        self,
        config: PoolConfig,
        factory: Callable[[], Awaitable[ConnT]],
    ) -> None:
        self._config = config
        self._factory = factory
        self._pool: deque[PooledConnection[ConnT]] = deque()
        self._in_use: set[PooledConnection[ConnT]] = set()
        self._size = 0
        self._lock = asyncio.Lock()
        self._closed = False
        self._waiters: deque[asyncio.Future[PooledConnection[ConnT]]] = deque()

    @property
    def size(self) -> int:
        return self._size

    @property
    def available(self) -> int:
        return len(self._pool)

    @property
    def in_use(self) -> int:
        return len(self._in_use)

    async def initialize(self) -> None:
        """Pre-warm the pool with minimum connections."""
        async with self._lock:
            for _ in range(self._config.pool_min_size):
                conn = await self._create_connection()
                self._pool.append(conn)

    async def _create_connection(self) -> PooledConnection[ConnT]:
        """Create a new pooled connection."""
        connection = await self._factory()
        self._size += 1
        return PooledConnection(connection=connection)

    async def acquire(self) -> ConnT:
        """Acquire a connection from the pool."""
        if self._closed:
            raise ConnectionError("Pool is closed")

        async with self._lock:
            # Try to get from pool
            while self._pool:
                pooled = self._pool.popleft()

                # Check if expired
                if pooled.is_expired(self._config.pool_recycle):
                    await self._close_connection(pooled)
                    continue

                # Pre-ping if enabled
                if self._config.pool_pre_ping:
                    try:
                        if not await pooled.connection.ping():
                            await self._close_connection(pooled)
                            continue
                    except Exception:
                        await self._close_connection(pooled)
                        continue

                pooled.touch()
                self._in_use.add(pooled)
                return pooled.connection

            # Create new if under limit
            max_size = self._config.pool_size + self._config.pool_max_overflow
            if self._size < max_size:
                pooled = await self._create_connection()
                pooled.touch()
                self._in_use.add(pooled)
                return pooled.connection

        # Wait for available connection
        waiter: asyncio.Future[PooledConnection[ConnT]] = asyncio.get_event_loop().create_future()
        self._waiters.append(waiter)

        try:
            pooled = await asyncio.wait_for(waiter, timeout=self._config.pool_timeout)
            pooled.touch()
            self._in_use.add(pooled)
            return pooled.connection
        except asyncio.TimeoutError:
            self._waiters.remove(waiter)
            raise PoolExhaustedError(
                f"Timeout waiting for connection. Pool size: {self._size}, in use: {len(self._in_use)}"
            )

    async def release(self, connection: ConnT) -> None:
        """Release a connection back to the pool."""
        async with self._lock:
            # Find the pooled connection wrapper
            pooled = None
            for p in self._in_use:
                if p.connection is connection:
                    pooled = p
                    break

            if pooled is None:
                return  # Connection not from this pool

            self._in_use.discard(pooled)

            # Check if connection is still usable
            if pooled.is_expired(self._config.pool_recycle):
                await self._close_connection(pooled)
                return

            # Notify waiters or return to pool
            if self._waiters:
                waiter = self._waiters.popleft()
                waiter.set_result(pooled)
            else:
                self._pool.append(pooled)

    async def _close_connection(self, pooled: PooledConnection[ConnT]) -> None:
        """Close and remove a connection."""
        try:
            await pooled.connection.close()
        except Exception:
            pass
        self._size -= 1

    async def close(self) -> None:
        """Close all connections in the pool."""
        self._closed = True
        async with self._lock:
            # Cancel waiters
            for waiter in self._waiters:
                waiter.cancel()
            self._waiters.clear()

            # Close in-use connections
            for pooled in list(self._in_use):
                await self._close_connection(pooled)
            self._in_use.clear()

            # Close pooled connections
            while self._pool:
                pooled = self._pool.popleft()
                await self._close_connection(pooled)

    def stats(self) -> dict[str, Any]:
        """Return pool statistics."""
        return {
            "size": self._size,
            "available": len(self._pool),
            "in_use": len(self._in_use),
            "waiting": len(self._waiters),
            "max_size": self._config.pool_size + self._config.pool_max_overflow,
        }
```

---

## Exception Hierarchy

### Exceptions (`bunstar/core/exceptions.py`)

```python
from __future__ import annotations

from typing import Any


class BunStarError(Exception):
    """Base exception for all BunStar errors."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ConnectionError(BunStarError):
    """Error establishing or maintaining connection."""

    pass


class PoolExhaustedError(ConnectionError):
    """Connection pool exhausted."""

    pass


class QueryError(BunStarError):
    """Error executing a query."""

    def __init__(
        self,
        message: str,
        query: str | None = None,
        params: Any = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details)
        self.query = query
        self.params = params


class TransactionError(BunStarError):
    """Error in transaction management."""

    pass


class S3Error(BunStarError):
    """Error in S3 operations."""

    def __init__(
        self,
        message: str,
        key: str | None = None,
        bucket: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details)
        self.key = key
        self.bucket = bucket


class ObjectNotFoundError(S3Error):
    """S3 object not found."""

    pass


class BunRuntimeError(BunStarError):
    """Error in Bun runtime communication."""

    pass


class SerializationError(BunStarError):
    """Error serializing/deserializing data."""

    pass
```

---

## Performance Considerations

### 1. Python-Bun Bridge Architecture

The critical performance path is the communication between Python and Bun. Two approaches:

**Option A: Subprocess with IPC (Recommended for MVP)**
```
Python Process <---> Unix Socket/Named Pipe <---> Bun Process
```

- Pros: Simple, no native dependencies, cross-platform
- Cons: Serialization overhead, process management complexity

**Option B: Native Extension via PyO3/Bun FFI (Future)**
```
Python Process <---> Rust Bridge <---> Bun FFI
```

- Pros: Zero-copy potential, minimal overhead
- Cons: Complex build, platform-specific

### 2. Serialization Strategy

Use MessagePack for IPC:
- 2-3x faster than JSON
- Binary format, smaller payloads
- Native support in both Python and Bun

### 3. Connection Pool Tuning

```python
# Recommended defaults based on workload
POOL_SIZES = {
    "web_small": {"pool_size": 5, "pool_max_overflow": 5},
    "web_medium": {"pool_size": 10, "pool_max_overflow": 10},
    "web_large": {"pool_size": 20, "pool_max_overflow": 20},
    "worker": {"pool_size": 3, "pool_max_overflow": 2},
}
```

### 4. Query Result Streaming

For large result sets, implement cursor-based streaming:

```python
async def stream_query(self, query: str, params: list) -> AsyncIterator[Row]:
    """Stream results without loading all into memory."""
    async for batch in self._stream_batches(query, params, batch_size=1000):
        for row in batch:
            yield row
```

### 5. Prepared Statement Caching

Cache prepared statements to avoid repeated parsing:

```python
@dataclass
class StatementCache:
    max_size: int = 100
    _cache: OrderedDict[str, PreparedStatement] = field(default_factory=OrderedDict)

    def get_or_prepare(self, query: str) -> PreparedStatement:
        if query in self._cache:
            self._cache.move_to_end(query)
            return self._cache[query]
        # LRU eviction
        if len(self._cache) >= self.max_size:
            self._cache.popitem(last=False)
        stmt = self._prepare(query)
        self._cache[query] = stmt
        return stmt
```

### 6. Benchmarking Targets

| Operation | Target Latency | Target Throughput |
|-----------|---------------|-------------------|
| Simple SELECT | < 1ms overhead | 10,000 qps |
| Parameterized Query | < 2ms overhead | 8,000 qps |
| Transaction | < 5ms overhead | 2,000 tps |
| S3 GET (small) | < 50ms | 1,000 ops/s |
| S3 PUT (small) | < 100ms | 500 ops/s |

---

## Observability Design

### Metrics

```python
from dataclasses import dataclass
from typing import Protocol

@dataclass(slots=True)
class PoolMetrics:
    """Connection pool metrics."""
    connections_acquired: int = 0
    connections_released: int = 0
    connections_created: int = 0
    connections_closed: int = 0
    wait_time_seconds: float = 0.0
    connection_errors: int = 0

@dataclass(slots=True)
class QueryMetrics:
    """Query execution metrics."""
    queries_executed: int = 0
    queries_failed: int = 0
    total_execution_time: float = 0.0
    rows_fetched: int = 0
    rows_affected: int = 0

class MetricsCollector(Protocol):
    """Protocol for metrics collection backends."""

    def record_pool_metric(self, name: str, value: float, tags: dict[str, str]) -> None: ...
    def record_query_metric(self, name: str, value: float, tags: dict[str, str]) -> None: ...
    def record_s3_metric(self, name: str, value: float, tags: dict[str, str]) -> None: ...
```

### Logging

```python
import logging
from functools import wraps

logger = logging.getLogger("bunstar")

def log_query(func):
    """Decorator to log query execution."""
    @wraps(func)
    async def wrapper(self, query: str, params=None, *args, **kwargs):
        logger.debug(f"Executing query: {query[:100]}...")
        try:
            result = await func(self, query, params, *args, **kwargs)
            logger.debug(f"Query completed: {result.row_count} rows")
            return result
        except Exception as e:
            logger.error(f"Query failed: {e}", exc_info=True)
            raise
    return wrapper
```

### Tracing

Integration with OpenTelemetry:

```python
from opentelemetry import trace

tracer = trace.get_tracer("bunstar")

async def query(self, sql: str, params=None):
    with tracer.start_as_current_span("bunstar.query") as span:
        span.set_attribute("db.system", "mysql")
        span.set_attribute("db.statement", sql[:500])
        return await self._execute(sql, params)
```

---

## Testing Strategy

### Test Fixtures (`bunstar/testing/fixtures.py`)

```python
import pytest
from typing import AsyncGenerator
from bunstar import MySQLClient, PostgresClient, S3Client
from bunstar.testing.mocks import MockMySQLClient, MockPostgresClient, MockS3Client


@pytest.fixture
async def mysql_client() -> AsyncGenerator[MySQLClient, None]:
    """Provide a mock MySQL client for testing."""
    client = MockMySQLClient()
    yield client
    await client.close()


@pytest.fixture
async def postgres_client() -> AsyncGenerator[PostgresClient, None]:
    """Provide a mock PostgreSQL client for testing."""
    client = MockPostgresClient()
    yield client
    await client.close()


@pytest.fixture
async def s3_client() -> AsyncGenerator[S3Client, None]:
    """Provide a mock S3 client for testing."""
    client = MockS3Client()
    yield client


@pytest.fixture
def bunstar_plugin() -> BunStarTestPlugin:
    """Provide a test plugin with mocked backends."""
    return BunStarTestPlugin()
```

---

## Migration Path

### Phase 1: Core Foundation (Week 1-2)
- Package structure and configuration
- Bun subprocess management
- IPC protocol (MessagePack over Unix socket)
- Basic MySQL/PostgreSQL client

### Phase 2: Connection Management (Week 3)
- Connection pooling
- Health checks
- Error handling

### Phase 3: Plugin Integration (Week 4)
- Litestar plugin implementation
- Dependency injection
- Lifecycle management

### Phase 4: S3 Support (Week 5)
- S3 client implementation
- Presigned URLs
- Multipart uploads

### Phase 5: Production Hardening (Week 6)
- Observability (metrics, logging, tracing)
- CLI tools
- Documentation
- Performance tuning

---

## ADR: Architecture Decision Record

### ADR-001: Python-Bun Communication via Subprocess IPC

**Status**: Proposed

**Context**: We need to communicate between Python and Bun runtime. Options include subprocess IPC, native FFI, or HTTP.

**Decision**: Use subprocess with Unix socket IPC using MessagePack serialization.

**Rationale**:
1. No native build requirements
2. Cross-platform compatibility
3. Sufficient performance for database operations (IO-bound)
4. Simpler development and debugging

**Consequences**:
- (+) Simple deployment, pure Python package
- (+) Easy to test and debug
- (-) Serialization overhead (~1ms per operation)
- (-) Process management complexity

---

### ADR-002: Connection Pool Implementation

**Status**: Proposed

**Context**: Need efficient connection pooling for database clients.

**Decision**: Implement custom async connection pool with health checks, recycling, and backpressure.

**Rationale**:
1. Bun's connections are managed in the Bun process
2. Python pool manages logical connection acquisition
3. Enables proper resource management and health monitoring

**Consequences**:
- (+) Full control over pool behavior
- (+) Integrated health checks
- (-) More code to maintain

---

## File Manifest

| File | Purpose | Priority |
|------|---------|----------|
| `bunstar/__init__.py` | Public API exports | P0 |
| `bunstar/core/config.py` | Configuration classes | P0 |
| `bunstar/core/types.py` | Protocols and types | P0 |
| `bunstar/core/exceptions.py` | Exception hierarchy | P0 |
| `bunstar/core/pool.py` | Connection pooling | P1 |
| `bunstar/database/mysql/client.py` | MySQL client | P0 |
| `bunstar/database/postgres/client.py` | PostgreSQL client | P0 |
| `bunstar/s3/client.py` | S3 client | P1 |
| `bunstar/plugins/database.py` | Database plugin | P0 |
| `bunstar/plugins/s3.py` | S3 plugin | P1 |
| `bunstar/plugins/combined.py` | All-in-one plugin | P0 |
| `bunstar/_internal/bun_runtime.py` | Bun process management | P0 |
| `bunstar/_internal/ipc.py` | IPC implementation | P0 |

---

*Document generated by Architect Agent for BunStar Hive Mind Swarm*
