"""Unit tests for PostgreSQL backend."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bunstar.backends.postgres import PostgresBackend
from bunstar.config import PostgresConfig


@pytest.fixture
def postgres_config() -> PostgresConfig:
    """Create a PostgreSQL config for testing."""
    return PostgresConfig(
        url="postgresql://user:pass@localhost:5432/testdb",
        pool_size=5,
        pool_timeout=10.0,
        echo=False,
    )


@pytest.fixture
def mock_runtime() -> MagicMock:
    """Create a mock Bun runtime."""
    runtime = MagicMock()
    runtime.sql_health_check = AsyncMock(return_value=True)
    runtime.execute_sql = AsyncMock(return_value=[])
    runtime.fetch_one = AsyncMock(return_value=None)
    runtime.fetch_all = AsyncMock(return_value=[])
    return runtime


class TestPostgresBackendInit:
    """Tests for PostgresBackend initialization."""

    def test_init(self, postgres_config: PostgresConfig) -> None:
        """Test backend initialization."""
        backend = PostgresBackend(postgres_config)
        assert backend._config == postgres_config
        assert backend._runtime is None
        assert backend._url == postgres_config.url
        assert backend.is_connected is False

    def test_config_property(self, postgres_config: PostgresConfig) -> None:
        """Test config property."""
        backend = PostgresBackend(postgres_config)
        assert backend.config == postgres_config


class TestPostgresBackendConnection:
    """Tests for PostgresBackend connection lifecycle."""

    @pytest.mark.asyncio
    async def test_connect_success(
        self,
        postgres_config: PostgresConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test successful connection."""
        backend = PostgresBackend(postgres_config)

        with patch(
            "bunstar.backends.postgres.get_runtime",
            new=AsyncMock(return_value=mock_runtime),
        ):
            await backend.connect()

        assert backend.is_connected is True
        assert backend._runtime is mock_runtime

    @pytest.mark.asyncio
    async def test_connect_failure(
        self,
        postgres_config: PostgresConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test connection failure."""
        mock_runtime.sql_health_check = AsyncMock(return_value=False)
        backend = PostgresBackend(postgres_config)

        with (
            patch(
                "bunstar.backends.postgres.get_runtime",
                new=AsyncMock(return_value=mock_runtime),
            ),
            pytest.raises(ConnectionError, match="Failed to connect"),
        ):
            await backend.connect()

    @pytest.mark.asyncio
    async def test_disconnect(
        self,
        postgres_config: PostgresConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test disconnection."""
        backend = PostgresBackend(postgres_config)
        backend._runtime = mock_runtime
        backend._connected = True

        await backend.disconnect()

        assert backend.is_connected is False
        assert backend._runtime is None

    @pytest.mark.asyncio
    async def test_health_check_connected(
        self,
        postgres_config: PostgresConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test health check when connected."""
        backend = PostgresBackend(postgres_config)
        backend._runtime = mock_runtime

        result = await backend.health_check()

        assert result is True
        mock_runtime.sql_health_check.assert_called_once_with(postgres_config.url)

    @pytest.mark.asyncio
    async def test_health_check_disconnected(
        self,
        postgres_config: PostgresConfig,
    ) -> None:
        """Test health check when disconnected."""
        backend = PostgresBackend(postgres_config)

        result = await backend.health_check()

        assert result is False


class TestPostgresBackendOperations:
    """Tests for PostgresBackend query operations."""

    @pytest.fixture
    def connected_backend(
        self,
        postgres_config: PostgresConfig,
        mock_runtime: MagicMock,
    ) -> PostgresBackend:
        """Create a connected backend."""
        backend = PostgresBackend(postgres_config)
        backend._runtime = mock_runtime
        backend._connected = True
        return backend

    @pytest.mark.asyncio
    async def test_execute_success(
        self,
        connected_backend: PostgresBackend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test executing a query."""
        mock_runtime.execute_sql = AsyncMock(return_value=[{"count": 5}])

        result = await connected_backend.execute("SELECT COUNT(*) FROM users")

        assert result == [{"count": 5}]
        mock_runtime.execute_sql.assert_called_once()

    @pytest.mark.asyncio
    async def test_execute_with_params(
        self,
        connected_backend: PostgresBackend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test executing a query with parameters."""
        mock_runtime.execute_sql = AsyncMock(return_value=[{"id": 1, "name": "Alice"}])

        result = await connected_backend.execute(
            "SELECT * FROM users WHERE id = $1",
            (1,),
        )

        assert result == [{"id": 1, "name": "Alice"}]
        mock_runtime.execute_sql.assert_called_once()
        call_args = mock_runtime.execute_sql.call_args
        assert call_args[0][2] == [1]  # params converted to list

    @pytest.mark.asyncio
    async def test_execute_not_connected(
        self,
        postgres_config: PostgresConfig,
    ) -> None:
        """Test execute raises error when not connected."""
        backend = PostgresBackend(postgres_config)

        with pytest.raises(RuntimeError, match="Not connected"):
            await backend.execute("SELECT 1")

    @pytest.mark.asyncio
    async def test_fetch_one_success(
        self,
        connected_backend: PostgresBackend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test fetching a single row."""
        mock_runtime.fetch_one = AsyncMock(return_value={"id": 1, "name": "Alice"})

        result = await connected_backend.fetch_one("SELECT * FROM users WHERE id = $1", (1,))

        assert result == {"id": 1, "name": "Alice"}

    @pytest.mark.asyncio
    async def test_fetch_one_no_results(
        self,
        connected_backend: PostgresBackend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test fetching when no rows exist."""
        mock_runtime.fetch_one = AsyncMock(return_value=None)

        result = await connected_backend.fetch_one("SELECT * FROM users WHERE id = $1", (999,))

        assert result is None

    @pytest.mark.asyncio
    async def test_fetch_all_success(
        self,
        connected_backend: PostgresBackend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test fetching all rows."""
        expected = [
            {"id": 1, "name": "Alice"},
            {"id": 2, "name": "Bob"},
        ]
        mock_runtime.fetch_all = AsyncMock(return_value=expected)

        result = await connected_backend.fetch_all("SELECT * FROM users")

        assert result == expected

    @pytest.mark.asyncio
    async def test_iterate(
        self,
        connected_backend: PostgresBackend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test iterating over query results."""
        expected = [
            {"id": 1, "name": "Alice"},
            {"id": 2, "name": "Bob"},
        ]
        mock_runtime.fetch_all = AsyncMock(return_value=expected)

        results = []
        async for row in connected_backend.iterate("SELECT * FROM users"):
            results.append(row)

        assert results == expected

    @pytest.mark.asyncio
    async def test_execute_many(
        self,
        connected_backend: PostgresBackend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test executing a query with multiple parameter sets."""
        params_seq = [
            ("Alice", "alice@example.com"),
            ("Bob", "bob@example.com"),
        ]

        count = await connected_backend.execute_many(
            "INSERT INTO users (name, email) VALUES ($1, $2)",
            params_seq,
        )

        assert count == 2
        assert mock_runtime.execute_sql.call_count == 2


class TestPostgresBackendTransaction:
    """Tests for PostgresBackend transaction management."""

    @pytest.mark.asyncio
    async def test_transaction_success(
        self,
        postgres_config: PostgresConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test successful transaction."""
        backend = PostgresBackend(postgres_config)
        backend._runtime = mock_runtime
        backend._connected = True

        async with backend.transaction():
            await backend.execute("INSERT INTO users (name) VALUES ($1)", ("Alice",))

        # Verify BEGIN and COMMIT were called
        calls = [str(call) for call in mock_runtime.execute_sql.call_args_list]
        assert any("BEGIN" in call for call in calls)
        assert any("COMMIT" in call for call in calls)

    @pytest.mark.asyncio
    async def test_transaction_rollback(
        self,
        postgres_config: PostgresConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test transaction rollback on error."""
        backend = PostgresBackend(postgres_config)
        backend._runtime = mock_runtime
        backend._connected = True

        with pytest.raises(ValueError, match="test error"):
            async with backend.transaction():
                await backend.execute("INSERT INTO users (name) VALUES ($1)", ("Alice",))
                raise ValueError("test error")

        # Verify ROLLBACK was called
        calls = [str(call) for call in mock_runtime.execute_sql.call_args_list]
        assert any("ROLLBACK" in call for call in calls)


class TestPostgresBackendContextManager:
    """Tests for PostgresBackend context manager support."""

    @pytest.mark.asyncio
    async def test_context_manager(
        self,
        postgres_config: PostgresConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test async context manager."""
        with patch(
            "bunstar.backends.postgres.get_runtime",
            new=AsyncMock(return_value=mock_runtime),
        ):
            async with PostgresBackend(postgres_config) as backend:
                assert backend.is_connected is True

            assert backend.is_connected is False
