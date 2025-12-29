"""Backend implementations for BunStar.

This module provides the abstract base classes and concrete implementations
for database and S3 backends that leverage Bun's native drivers.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Generic, TypeVar

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

__all__ = [
    "Backend",
    "ConnectionT",
    "DatabaseBackend",
    "ResultT",
    "StorageBackend",
]

ConnectionT = TypeVar("ConnectionT")
ResultT = TypeVar("ResultT")


class Backend(ABC, Generic[ConnectionT]):
    """Abstract base class for all backends.

    This class defines the common interface for all BunStar backends,
    including connection management and lifecycle hooks.

    Type Parameters:
        ConnectionT: The type of connection object used by this backend.
    """

    __slots__ = ("_connected",)

    def __init__(self) -> None:
        """Initialize the backend."""
        self._connected: bool = False

    @property
    def is_connected(self) -> bool:
        """Check if the backend is connected.

        Returns:
            True if connected, False otherwise.
        """
        return self._connected

    @abstractmethod
    async def connect(self) -> None:
        """Establish connection to the backend.

        Raises:
            ConnectionError: If connection cannot be established.
        """
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        """Close connection to the backend."""
        ...

    @abstractmethod
    async def health_check(self) -> bool:
        """Perform a health check on the backend.

        Returns:
            True if the backend is healthy, False otherwise.
        """
        ...


class DatabaseBackend(Backend[ConnectionT], Generic[ConnectionT, ResultT]):
    """Abstract base class for database backends.

    This class extends the base Backend with database-specific operations
    like query execution and transaction management.

    Type Parameters:
        ConnectionT: The type of connection object.
        ResultT: The type of query result.
    """

    __slots__ = ()

    @abstractmethod
    async def execute(
        self,
        query: str,
        params: tuple[Any, ...] | None = None,
    ) -> ResultT:
        """Execute a query and return the result.

        Args:
            query: The SQL query to execute.
            params: Optional query parameters.

        Returns:
            The query result.

        Raises:
            DatabaseError: If query execution fails.
        """
        ...

    @abstractmethod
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
        ...

    @abstractmethod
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
        ...

    @abstractmethod
    async def iterate(
        self,
        query: str,
        params: tuple[Any, ...] | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Iterate over query results.

        Args:
            query: The SQL query to execute.
            params: Optional query parameters.

        Yields:
            Dictionaries representing each row.
        """
        ...


class StorageBackend(Backend[ConnectionT]):
    """Abstract base class for storage backends.

    This class extends the base Backend with object storage operations
    like put, get, and delete.

    Type Parameters:
        ConnectionT: The type of client object.
    """

    __slots__ = ()

    @abstractmethod
    async def put(
        self,
        key: str,
        data: bytes,
        content_type: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> str:
        """Store an object.

        Args:
            key: The object key.
            data: The object data.
            content_type: Optional MIME type.
            metadata: Optional metadata.

        Returns:
            The object URL or key.
        """
        ...

    @abstractmethod
    async def get(self, key: str) -> bytes:
        """Retrieve an object.

        Args:
            key: The object key.

        Returns:
            The object data.

        Raises:
            ObjectNotFoundError: If the object does not exist.
        """
        ...

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Delete an object.

        Args:
            key: The object key.
        """
        ...

    @abstractmethod
    async def exists(self, key: str) -> bool:
        """Check if an object exists.

        Args:
            key: The object key.

        Returns:
            True if the object exists, False otherwise.
        """
        ...
