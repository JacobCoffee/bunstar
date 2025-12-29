"""BunStar Litestar plugin module.

This module provides the main Litestar plugin that integrates BunStar's
database and S3 backends with your Litestar application.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from litestar.di import Provide
from litestar.plugins import InitPluginProtocol

from bunstar.backends.mysql import MySQLBackend
from bunstar.backends.postgres import PostgresBackend
from bunstar.backends.s3 import S3Backend

if TYPE_CHECKING:
    from litestar import Litestar
    from litestar.config.app import AppConfig

    from bunstar.config import BunStarConfig

__all__ = ["BunStarPlugin"]

logger = logging.getLogger("bunstar.plugin")


class BunStarPlugin(InitPluginProtocol):
    """Litestar plugin for BunStar integration.

    This plugin manages the lifecycle of database connections and S3 clients,
    providing them as dependencies to your route handlers.

    Attributes:
        config: The BunStar configuration.

    Example:
        >>> from bunstar import BunStarPlugin, BunStarConfig
        >>> from bunstar.config import PostgresConfig
        >>> from litestar import Litestar
        >>>
        >>> config = BunStarConfig(
        ...     postgres=PostgresConfig(url="postgresql://localhost/db"),
        ... )
        >>> app = Litestar(
        ...     route_handlers=[...],
        ...     plugins=[BunStarPlugin(config)],
        ... )

    Using backends in route handlers:
        >>> from litestar import get
        >>> from bunstar.backends.postgres import PostgresBackend
        >>>
        >>> @get("/users")
        >>> async def get_users(postgres: PostgresBackend) -> list[dict]:
        ...     return await postgres.fetch_all("SELECT * FROM users")
    """

    __slots__ = (
        "_config",
        "_mysql_backend",
        "_postgres_backend",
        "_s3_backend",
    )

    def __init__(self, config: BunStarConfig) -> None:
        """Initialize the BunStar plugin.

        Args:
            config: The BunStar configuration object.
        """
        self._config = config
        self._postgres_backend: PostgresBackend | None = None
        self._mysql_backend: MySQLBackend | None = None
        self._s3_backend: S3Backend | None = None

    @property
    def config(self) -> BunStarConfig:
        """Get the plugin configuration.

        Returns:
            The BunStar configuration object.
        """
        return self._config

    @property
    def postgres(self) -> PostgresBackend | None:
        """Get the PostgreSQL backend instance.

        Returns:
            The PostgreSQL backend, or None if not configured.
        """
        return self._postgres_backend

    @property
    def mysql(self) -> MySQLBackend | None:
        """Get the MySQL backend instance.

        Returns:
            The MySQL backend, or None if not configured.
        """
        return self._mysql_backend

    @property
    def s3(self) -> S3Backend | None:
        """Get the S3 backend instance.

        Returns:
            The S3 backend, or None if not configured.
        """
        return self._s3_backend

    def _create_backends(self) -> None:
        """Create backend instances based on configuration."""
        if self._config.postgres is not None:
            self._postgres_backend = PostgresBackend(self._config.postgres)
            logger.debug("Created PostgreSQL backend")

        if self._config.mysql is not None:
            self._mysql_backend = MySQLBackend(self._config.mysql)
            logger.debug("Created MySQL backend")

        if self._config.s3 is not None:
            self._s3_backend = S3Backend(self._config.s3)
            logger.debug("Created S3 backend")

    async def _on_startup(self, app: Litestar) -> None:
        """Connect all configured backends on application startup.

        Args:
            app: The Litestar application instance.
        """
        logger.info("BunStar: Initializing backends...")

        if self._postgres_backend is not None:
            await self._postgres_backend.connect()
            logger.info("BunStar: PostgreSQL backend connected")

        if self._mysql_backend is not None:
            await self._mysql_backend.connect()
            logger.info("BunStar: MySQL backend connected")

        if self._s3_backend is not None:
            await self._s3_backend.connect()
            logger.info("BunStar: S3 backend connected")

        logger.info("BunStar: All backends initialized")

    async def _on_shutdown(self, app: Litestar) -> None:
        """Disconnect all configured backends on application shutdown.

        Args:
            app: The Litestar application instance.
        """
        logger.info("BunStar: Shutting down backends...")

        if self._postgres_backend is not None:
            await self._postgres_backend.disconnect()
            logger.debug("BunStar: PostgreSQL backend disconnected")

        if self._mysql_backend is not None:
            await self._mysql_backend.disconnect()
            logger.debug("BunStar: MySQL backend disconnected")

        if self._s3_backend is not None:
            await self._s3_backend.disconnect()
            logger.debug("BunStar: S3 backend disconnected")

        logger.info("BunStar: All backends shut down")

    def _provide_postgres(self) -> PostgresBackend:
        """Dependency provider for PostgreSQL backend.

        Returns:
            The PostgreSQL backend instance.

        Raises:
            RuntimeError: If PostgreSQL is not configured.
        """
        if self._postgres_backend is None:
            msg = "PostgreSQL backend not configured. Add postgres config to BunStarConfig."
            raise RuntimeError(msg)
        return self._postgres_backend

    def _provide_mysql(self) -> MySQLBackend:
        """Dependency provider for MySQL backend.

        Returns:
            The MySQL backend instance.

        Raises:
            RuntimeError: If MySQL is not configured.
        """
        if self._mysql_backend is None:
            msg = "MySQL backend not configured. Add mysql config to BunStarConfig."
            raise RuntimeError(msg)
        return self._mysql_backend

    def _provide_s3(self) -> S3Backend:
        """Dependency provider for S3 backend.

        Returns:
            The S3 backend instance.

        Raises:
            RuntimeError: If S3 is not configured.
        """
        if self._s3_backend is None:
            msg = "S3 backend not configured. Add s3 config to BunStarConfig."
            raise RuntimeError(msg)
        return self._s3_backend

    def on_app_init(self, app_config: AppConfig) -> AppConfig:
        """Initialize the plugin with the Litestar application.

        This method is called during application initialization and sets up
        the database connection pools and S3 clients based on the configuration.

        Args:
            app_config: The Litestar application configuration.

        Returns:
            The modified application configuration.
        """
        # Create backend instances
        self._create_backends()

        # Register lifecycle hooks
        on_startup = list(app_config.on_startup) if app_config.on_startup else []
        on_startup.append(self._on_startup)
        app_config.on_startup = on_startup

        on_shutdown = list(app_config.on_shutdown) if app_config.on_shutdown else []
        on_shutdown.append(self._on_shutdown)
        app_config.on_shutdown = on_shutdown

        # Register dependency providers
        dependencies: dict[str, Any] = dict(app_config.dependencies) if app_config.dependencies else {}

        if self._config.postgres is not None:
            dependencies["postgres"] = Provide(self._provide_postgres, sync_to_thread=False)

        if self._config.mysql is not None:
            dependencies["mysql"] = Provide(self._provide_mysql, sync_to_thread=False)

        if self._config.s3 is not None:
            dependencies["s3"] = Provide(self._provide_s3, sync_to_thread=False)

        app_config.dependencies = dependencies

        if self._config.debug:
            logging.getLogger("bunstar").setLevel(logging.DEBUG)

        logger.debug("BunStar plugin initialized with config: %s", self._config)

        return app_config
