"""PostgreSQL backend implementation for BunStar.

This module provides a high-performance PostgreSQL backend that leverages
Bun's native PostgreSQL driver for optimal performance.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

from bunstar._internal.runtime import BunRuntime, BunRuntimeConfig, get_runtime
from bunstar.backends import DatabaseBackend

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from bunstar.config import PostgresConfig

__all__ = ["PostgresBackend"]


class PostgresBackend(DatabaseBackend[BunRuntime, list[dict[str, Any]]]):
    """PostgreSQL database backend using Bun's native driver.

    This backend provides async PostgreSQL connectivity with high performance
    by leveraging Bun's native PostgreSQL implementation which is 50% faster
    than traditional Node.js/Python drivers.

    Attributes:
        config: The PostgreSQL configuration.

    Example:
        >>> from bunstar.backends.postgres import PostgresBackend
        >>> from bunstar.config import PostgresConfig
        >>>
        >>> config = PostgresConfig(url="postgresql://localhost/db")
        >>> backend = PostgresBackend(config)
        >>> await backend.connect()
        >>> result = await backend.fetch_one("SELECT 1 as value")
        >>> print(result)  # {'value': 1}
    """

    __slots__ = ("_config", "_runtime", "_url")

    def __init__(self, config: PostgresConfig) -> None:
        """Initialize the PostgreSQL backend.

        Args:
            config: The PostgreSQL configuration.
        """
        super().__init__()
        self._config = config
        self._runtime: BunRuntime | None = None
        self._url = config.url

    @property
    def config(self) -> PostgresConfig:
        """Get the backend configuration.

        Returns:
            The PostgreSQL configuration.
        """
        return self._config

    async def connect(self) -> None:
        """Establish connection to PostgreSQL via Bun runtime.

        Note:
            Initializes runtime without verifying connection.
            Use health_check() to verify database connectivity.
        """
        runtime_config = BunRuntimeConfig(
            timeout=self._config.pool_timeout,
        )
        self._runtime = await get_runtime(runtime_config)
        self._connected = True

    async def disconnect(self) -> None:
        """Close the connection to PostgreSQL."""
        self._runtime = None
        self._connected = False

    async def health_check(self) -> bool:
        """Check PostgreSQL connection health.

        Returns:
            True if healthy, False otherwise.
        """
        if self._runtime is None:
            return False
        return await self._runtime.sql_health_check(self._url)

    async def execute(
        self,
        query: str,
        params: tuple[Any, ...] | None = None,
    ) -> list[dict[str, Any]]:
        """Execute a query and return results.

        Args:
            query: The SQL query to execute.
            params: Optional query parameters.

        Returns:
            The query result as a list of dictionaries.

        Raises:
            RuntimeError: If not connected.
            DatabaseError: If query execution fails.
        """
        if self._runtime is None:
            msg = "Not connected. Call connect() first."
            raise RuntimeError(msg)

        params_list = list(params) if params else None

        if self._config.echo:
            import logging

            logging.getLogger("bunstar.postgres").debug("Executing: %s with params: %s", query, params_list)

        return await self._runtime.execute_sql(
            self._url,
            query,
            params_list,
        )

    async def fetch_one(
        self,
        query: str,
        params: tuple[Any, ...] | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a single row from a query.

        Args:
            query: The SQL query to execute.
            params: Optional query parameters.

        Returns:
            A dictionary representing the row, or None if no rows.
        """
        if self._runtime is None:
            msg = "Not connected. Call connect() first."
            raise RuntimeError(msg)

        params_list = list(params) if params else None
        return await self._runtime.fetch_one(
            self._url,
            query,
            params_list,
        )

    async def fetch_all(
        self,
        query: str,
        params: tuple[Any, ...] | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch all rows from a query.

        Args:
            query: The SQL query to execute.
            params: Optional query parameters.

        Returns:
            A list of dictionaries representing the rows.
        """
        if self._runtime is None:
            msg = "Not connected. Call connect() first."
            raise RuntimeError(msg)

        params_list = list(params) if params else None
        return await self._runtime.fetch_all(
            self._url,
            query,
            params_list,
        )

    async def iterate(
        self,
        query: str,
        params: tuple[Any, ...] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Iterate over query results.

        Note: This implementation fetches all results first, then iterates.
        For true streaming, consider using the batch iteration methods.

        Args:
            query: The SQL query to execute.
            params: Optional query parameters.

        Yields:
            Dictionaries representing each row.
        """
        results = await self.fetch_all(query, params)
        for row in results:
            yield row

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[PostgresBackend]:
        """Create a transaction context.

        Note: Bun's SQL driver doesn't support explicit transaction management
        via subprocess. For transactions, use raw SQL BEGIN/COMMIT/ROLLBACK.

        Yields:
            This backend instance for chaining.
        """
        await self.execute("BEGIN")
        try:
            yield self
            await self.execute("COMMIT")
        except Exception:
            await self.execute("ROLLBACK")
            raise

    async def execute_many(
        self,
        query: str,
        params_seq: list[tuple[Any, ...]],
    ) -> int:
        """Execute a query with multiple parameter sets.

        Args:
            query: The SQL query to execute.
            params_seq: Sequence of parameter tuples.

        Returns:
            Number of rows affected.
        """
        count = 0
        for params in params_seq:
            await self.execute(query, params)
            count += 1
        return count

    async def __aenter__(self) -> PostgresBackend:
        """Async context manager entry."""
        await self.connect()
        return self

    async def __aexit__(self, *args: Any) -> None:
        """Async context manager exit."""
        await self.disconnect()
