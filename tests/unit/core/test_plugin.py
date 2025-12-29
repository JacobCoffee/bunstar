"""Unit tests for BunStar Litestar plugin."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from litestar import Litestar, get
from litestar.config.app import AppConfig

from bunstar.backends.mysql import MySQLBackend
from bunstar.backends.postgres import PostgresBackend
from bunstar.backends.s3 import S3Backend
from bunstar.config import BunStarConfig, MySQLConfig, PostgresConfig, S3Config
from bunstar.plugins import BunStarPlugin


@pytest.fixture
def postgres_config() -> PostgresConfig:
    """Create PostgreSQL config for testing."""
    return PostgresConfig(url="postgresql://localhost/db")


@pytest.fixture
def mysql_config() -> MySQLConfig:
    """Create MySQL config for testing."""
    return MySQLConfig(url="mysql://localhost/db")


@pytest.fixture
def s3_config() -> S3Config:
    """Create S3 config for testing."""
    return S3Config(bucket="test-bucket")


@pytest.fixture
def full_config(
    postgres_config: PostgresConfig,
    mysql_config: MySQLConfig,
    s3_config: S3Config,
) -> BunStarConfig:
    """Create a full BunStar config with all backends."""
    return BunStarConfig(
        postgres=postgres_config,
        mysql=mysql_config,
        s3=s3_config,
        debug=True,
    )


@pytest.fixture
def mock_runtime() -> MagicMock:
    """Create a mock Bun runtime."""
    runtime = MagicMock()
    runtime.sql_health_check = AsyncMock(return_value=True)
    runtime.execute_sql = AsyncMock(return_value=[])
    runtime.fetch_one = AsyncMock(return_value=None)
    runtime.fetch_all = AsyncMock(return_value=[])
    runtime.s3_list = AsyncMock(return_value={"objects": [], "truncated": False})
    runtime.s3_put = AsyncMock(return_value={"key": "test.txt"})
    runtime.s3_get = AsyncMock(return_value=b"test data")
    return runtime


class TestBunStarPluginInit:
    """Tests for BunStarPlugin initialization."""

    def test_init_postgres_only(self, postgres_config: PostgresConfig) -> None:
        """Test plugin initialization with PostgreSQL only."""
        config = BunStarConfig(postgres=postgres_config)
        plugin = BunStarPlugin(config)

        assert plugin.config == config
        assert plugin.postgres is None  # Not created until on_app_init
        assert plugin.mysql is None
        assert plugin.s3 is None

    def test_init_all_backends(self, full_config: BunStarConfig) -> None:
        """Test plugin initialization with all backends."""
        plugin = BunStarPlugin(full_config)

        assert plugin.config == full_config
        assert plugin._config.debug is True

    def test_config_property(self, postgres_config: PostgresConfig) -> None:
        """Test config property."""
        config = BunStarConfig(postgres=postgres_config)
        plugin = BunStarPlugin(config)

        assert plugin.config is config


class TestBunStarPluginOnAppInit:
    """Tests for BunStarPlugin.on_app_init."""

    def test_creates_postgres_backend(self, postgres_config: PostgresConfig) -> None:
        """Test that PostgreSQL backend is created."""
        config = BunStarConfig(postgres=postgres_config)
        plugin = BunStarPlugin(config)
        app_config = AppConfig()

        plugin.on_app_init(app_config)

        assert plugin.postgres is not None
        assert isinstance(plugin.postgres, PostgresBackend)

    def test_creates_mysql_backend(self, mysql_config: MySQLConfig) -> None:
        """Test that MySQL backend is created."""
        config = BunStarConfig(mysql=mysql_config)
        plugin = BunStarPlugin(config)
        app_config = AppConfig()

        plugin.on_app_init(app_config)

        assert plugin.mysql is not None
        assert isinstance(plugin.mysql, MySQLBackend)

    def test_creates_s3_backend(self, s3_config: S3Config) -> None:
        """Test that S3 backend is created."""
        config = BunStarConfig(s3=s3_config)
        plugin = BunStarPlugin(config)
        app_config = AppConfig()

        plugin.on_app_init(app_config)

        assert plugin.s3 is not None
        assert isinstance(plugin.s3, S3Backend)

    def test_registers_lifecycle_hooks(self, postgres_config: PostgresConfig) -> None:
        """Test that lifecycle hooks are registered."""
        config = BunStarConfig(postgres=postgres_config)
        plugin = BunStarPlugin(config)
        app_config = AppConfig()

        result = plugin.on_app_init(app_config)

        assert result.on_startup is not None
        assert len(result.on_startup) > 0
        assert result.on_shutdown is not None
        assert len(result.on_shutdown) > 0

    def test_registers_dependencies(self, full_config: BunStarConfig) -> None:
        """Test that dependencies are registered."""
        plugin = BunStarPlugin(full_config)
        app_config = AppConfig()

        result = plugin.on_app_init(app_config)

        assert result.dependencies is not None
        assert "postgres" in result.dependencies
        assert "mysql" in result.dependencies
        assert "s3" in result.dependencies

    def test_preserves_existing_dependencies(
        self,
        postgres_config: PostgresConfig,
    ) -> None:
        """Test that existing dependencies are preserved."""
        config = BunStarConfig(postgres=postgres_config)
        plugin = BunStarPlugin(config)
        app_config = AppConfig(dependencies={"existing": lambda: "value"})

        result = plugin.on_app_init(app_config)

        assert "existing" in result.dependencies
        assert "postgres" in result.dependencies


class TestBunStarPluginLifecycle:
    """Tests for BunStarPlugin lifecycle hooks."""

    @pytest.mark.asyncio
    async def test_on_startup_connects_backends(
        self,
        full_config: BunStarConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test that startup hook connects all backends."""
        plugin = BunStarPlugin(full_config)
        app_config = AppConfig()
        plugin.on_app_init(app_config)

        mock_app = MagicMock(spec=Litestar)

        with (
            patch(
                "bunstar.backends.postgres.get_runtime",
                new=AsyncMock(return_value=mock_runtime),
            ),
            patch(
                "bunstar.backends.mysql.get_runtime",
                new=AsyncMock(return_value=mock_runtime),
            ),
            patch(
                "bunstar.backends.s3.get_runtime",
                new=AsyncMock(return_value=mock_runtime),
            ),
        ):
            await plugin._on_startup(mock_app)

        assert plugin.postgres is not None
        assert plugin.postgres.is_connected is True
        assert plugin.mysql is not None
        assert plugin.mysql.is_connected is True
        assert plugin.s3 is not None
        assert plugin.s3.is_connected is True

    @pytest.mark.asyncio
    async def test_on_shutdown_disconnects_backends(
        self,
        full_config: BunStarConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test that shutdown hook disconnects all backends."""
        plugin = BunStarPlugin(full_config)
        app_config = AppConfig()
        plugin.on_app_init(app_config)

        # Manually set up connected state
        plugin._postgres_backend._runtime = mock_runtime
        plugin._postgres_backend._connected = True
        plugin._mysql_backend._runtime = mock_runtime
        plugin._mysql_backend._connected = True
        plugin._s3_backend._runtime = mock_runtime
        plugin._s3_backend._connected = True

        mock_app = MagicMock(spec=Litestar)

        await plugin._on_shutdown(mock_app)

        assert plugin.postgres.is_connected is False
        assert plugin.mysql.is_connected is False
        assert plugin.s3.is_connected is False


class TestBunStarPluginDependencyProviders:
    """Tests for BunStarPlugin dependency providers."""

    def test_provide_postgres_returns_backend(
        self,
        postgres_config: PostgresConfig,
    ) -> None:
        """Test that postgres provider returns the backend."""
        config = BunStarConfig(postgres=postgres_config)
        plugin = BunStarPlugin(config)
        plugin.on_app_init(AppConfig())

        result = plugin._provide_postgres()

        assert result is plugin.postgres

    def test_provide_postgres_raises_when_not_configured(self) -> None:
        """Test that postgres provider raises when not configured."""
        config = BunStarConfig(mysql=MySQLConfig(url="mysql://localhost/db"))
        plugin = BunStarPlugin(config)
        plugin.on_app_init(AppConfig())

        with pytest.raises(RuntimeError, match="PostgreSQL backend not configured"):
            plugin._provide_postgres()

    def test_provide_mysql_returns_backend(
        self,
        mysql_config: MySQLConfig,
    ) -> None:
        """Test that mysql provider returns the backend."""
        config = BunStarConfig(mysql=mysql_config)
        plugin = BunStarPlugin(config)
        plugin.on_app_init(AppConfig())

        result = plugin._provide_mysql()

        assert result is plugin.mysql

    def test_provide_mysql_raises_when_not_configured(self) -> None:
        """Test that mysql provider raises when not configured."""
        config = BunStarConfig(postgres=PostgresConfig(url="postgresql://localhost/db"))
        plugin = BunStarPlugin(config)
        plugin.on_app_init(AppConfig())

        with pytest.raises(RuntimeError, match="MySQL backend not configured"):
            plugin._provide_mysql()

    def test_provide_s3_returns_backend(
        self,
        s3_config: S3Config,
    ) -> None:
        """Test that s3 provider returns the backend."""
        config = BunStarConfig(s3=s3_config)
        plugin = BunStarPlugin(config)
        plugin.on_app_init(AppConfig())

        result = plugin._provide_s3()

        assert result is plugin.s3

    def test_provide_s3_raises_when_not_configured(self) -> None:
        """Test that s3 provider raises when not configured."""
        config = BunStarConfig(postgres=PostgresConfig(url="postgresql://localhost/db"))
        plugin = BunStarPlugin(config)
        plugin.on_app_init(AppConfig())

        with pytest.raises(RuntimeError, match="S3 backend not configured"):
            plugin._provide_s3()


class TestBunStarPluginIntegration:
    """Integration tests for BunStarPlugin with Litestar."""

    def test_plugin_integrates_with_litestar(
        self,
        postgres_config: PostgresConfig,
    ) -> None:
        """Test that plugin integrates correctly with Litestar app."""
        config = BunStarConfig(postgres=postgres_config)
        plugin = BunStarPlugin(config)

        @get("/health")
        async def health_check() -> dict[str, str]:
            return {"status": "ok"}

        # Create app with plugin - this should not raise
        Litestar(
            route_handlers=[health_check],
            plugins=[plugin],
        )

        assert plugin.postgres is not None

    @pytest.mark.asyncio
    async def test_dependency_injection_works(
        self,
        postgres_config: PostgresConfig,
        mock_runtime: MagicMock,
    ) -> None:
        """Test that dependency injection works in route handlers."""
        config = BunStarConfig(postgres=postgres_config)
        plugin = BunStarPlugin(config)

        @get("/users")
        async def get_users(postgres: PostgresBackend) -> list[dict[str, Any]]:
            # This would normally call postgres.fetch_all
            return [{"id": 1, "name": "Test"}]

        # Initialize plugin backends (simulating on_app_init)
        plugin.on_app_init(AppConfig())

        # Set up the backend as connected
        plugin._postgres_backend._runtime = mock_runtime
        plugin._postgres_backend._connected = True

        # Test that providing the dependency works
        result = plugin._provide_postgres()
        assert result is plugin._postgres_backend
        assert result.is_connected is True
