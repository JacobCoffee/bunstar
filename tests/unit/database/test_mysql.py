"""Unit tests for MySQL backend."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bunstar.backends.mysql import MySQLBackend
from bunstar.config import MySQLConfig


@pytest.fixture
def mysql_config() -> MySQLConfig:
    """Create a MySQL config for testing."""
    return MySQLConfig(
        url="mysql://user:pass@localhost:3306/testdb",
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


class TestMySQLBackendInit:
    """Tests for MySQLBackend initialization."""

    def test_init(self, mysql_config: MySQLConfig) -> None:
        """Test backend initialization."""
        backend = MySQLBackend(mysql_config)
        assert backend._config == mysql_config
        assert backend._runtime is None
        assert backend._url == mysql_config.url
        assert backend.is_connected is False

    def test_config_property(self, mysql_config: MySQLConfig) -> None:
        """Test config property."""
        backend = MySQLBackend(mysql_config)
        assert backend.config == mysql_config


class TestMySQLBackendConnection:
    """Tests for MySQLBackend connection lifecycle."""

    @pytest.mark.asyncio
    async def test_connect_success(
        self,
        mysql_config: MySQLConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test successful connection."""
        backend = MySQLBackend(mysql_config)

        with patch(
            "bunstar.backends.mysql.get_runtime",
            new=AsyncMock(return_value=mock_runtime),
        ):
            await backend.connect()

        assert backend.is_connected is True
        assert backend._runtime is mock_runtime

    @pytest.mark.asyncio
    async def test_connect_failure(
        self,
        mysql_config: MySQLConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test connection failure."""
        mock_runtime.sql_health_check = AsyncMock(return_value=False)
        backend = MySQLBackend(mysql_config)

        with (
            patch(
                "bunstar.backends.mysql.get_runtime",
                new=AsyncMock(return_value=mock_runtime),
            ),
            pytest.raises(ConnectionError, match="Failed to connect"),
        ):
            await backend.connect()

    @pytest.mark.asyncio
    async def test_disconnect(
        self,
        mysql_config: MySQLConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test disconnection."""
        backend = MySQLBackend(mysql_config)
        backend._runtime = mock_runtime
        backend._connected = True

        await backend.disconnect()

        assert backend.is_connected is False
        assert backend._runtime is None


class TestMySQLBackendOperations:
    """Tests for MySQLBackend query operations."""

    @pytest.fixture
    def connected_backend(
        self,
        mysql_config: MySQLConfig,
        mock_runtime: MagicMock,
    ) -> MySQLBackend:
        """Create a connected backend."""
        backend = MySQLBackend(mysql_config)
        backend._runtime = mock_runtime
        backend._connected = True
        return backend

    @pytest.mark.asyncio
    async def test_execute_success(
        self,
        connected_backend: MySQLBackend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test executing a query."""
        mock_runtime.execute_sql = AsyncMock(return_value=[{"count": 5}])

        result = await connected_backend.execute("SELECT COUNT(*) FROM users")

        assert result == [{"count": 5}]

    @pytest.mark.asyncio
    async def test_execute_with_params(
        self,
        connected_backend: MySQLBackend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test executing a query with parameters."""
        mock_runtime.execute_sql = AsyncMock(return_value=[{"id": 1, "name": "Alice"}])

        result = await connected_backend.execute(
            "SELECT * FROM users WHERE id = ?",
            (1,),
        )

        assert result == [{"id": 1, "name": "Alice"}]

    @pytest.mark.asyncio
    async def test_execute_not_connected(
        self,
        mysql_config: MySQLConfig,
    ) -> None:
        """Test execute raises error when not connected."""
        backend = MySQLBackend(mysql_config)

        with pytest.raises(RuntimeError, match="Not connected"):
            await backend.execute("SELECT 1")

    @pytest.mark.asyncio
    async def test_fetch_one_success(
        self,
        connected_backend: MySQLBackend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test fetching a single row."""
        mock_runtime.fetch_one = AsyncMock(return_value={"id": 1, "name": "Alice"})

        result = await connected_backend.fetch_one("SELECT * FROM users WHERE id = ?", (1,))

        assert result == {"id": 1, "name": "Alice"}

    @pytest.mark.asyncio
    async def test_fetch_all_success(
        self,
        connected_backend: MySQLBackend,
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


class TestMySQLBackendTransaction:
    """Tests for MySQLBackend transaction management."""

    @pytest.mark.asyncio
    async def test_transaction_uses_start_transaction(
        self,
        mysql_config: MySQLConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test that MySQL uses START TRANSACTION instead of BEGIN."""
        backend = MySQLBackend(mysql_config)
        backend._runtime = mock_runtime
        backend._connected = True

        async with backend.transaction():
            await backend.execute("INSERT INTO users (name) VALUES (?)", ("Alice",))

        # Verify START TRANSACTION (MySQL-specific) was called
        calls = [str(call) for call in mock_runtime.execute_sql.call_args_list]
        assert any("START TRANSACTION" in call for call in calls)
        assert any("COMMIT" in call for call in calls)

    @pytest.mark.asyncio
    async def test_transaction_rollback(
        self,
        mysql_config: MySQLConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test transaction rollback on error."""
        backend = MySQLBackend(mysql_config)
        backend._runtime = mock_runtime
        backend._connected = True

        with pytest.raises(ValueError, match="test error"):
            async with backend.transaction():
                raise ValueError("test error")

        calls = [str(call) for call in mock_runtime.execute_sql.call_args_list]
        assert any("ROLLBACK" in call for call in calls)


class TestMySQLBackendContextManager:
    """Tests for MySQLBackend context manager support."""

    @pytest.mark.asyncio
    async def test_context_manager(
        self,
        mysql_config: MySQLConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test async context manager."""
        with patch(
            "bunstar.backends.mysql.get_runtime",
            new=AsyncMock(return_value=mock_runtime),
        ):
            async with MySQLBackend(mysql_config) as backend:
                assert backend.is_connected is True

            assert backend.is_connected is False
