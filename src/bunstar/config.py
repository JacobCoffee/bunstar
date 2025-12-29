"""Configuration module for BunStar.

This module provides the configuration dataclass for BunStar, allowing users
to configure database connections and S3 settings in a type-safe manner.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["BunStarConfig", "MySQLConfig", "PostgresConfig", "S3Config"]


@dataclass(frozen=True, slots=True)
class PostgresConfig:
    """PostgreSQL connection configuration.

    Attributes:
        url: The PostgreSQL connection URL.
        pool_size: Maximum number of connections in the pool.
        pool_timeout: Timeout for acquiring a connection from the pool.
        echo: Whether to echo SQL statements (for debugging).
        extra: Additional connection parameters.
    """

    url: str
    pool_size: int = 10
    pool_timeout: float = 30.0
    echo: bool = False
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class MySQLConfig:
    """MySQL connection configuration.

    Attributes:
        url: The MySQL connection URL.
        pool_size: Maximum number of connections in the pool.
        pool_timeout: Timeout for acquiring a connection from the pool.
        echo: Whether to echo SQL statements (for debugging).
        extra: Additional connection parameters.
    """

    url: str
    pool_size: int = 10
    pool_timeout: float = 30.0
    echo: bool = False
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class S3Config:
    """S3 connection configuration.

    Attributes:
        endpoint_url: The S3 endpoint URL (for S3-compatible services).
        access_key_id: AWS access key ID.
        secret_access_key: AWS secret access key.
        region: AWS region name.
        bucket: Default bucket name.
        extra: Additional S3 client parameters.
    """

    endpoint_url: str | None = None
    access_key_id: str | None = None
    secret_access_key: str | None = None
    region: str = "us-east-1"
    bucket: str | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class BunStarConfig:
    """Main configuration for BunStar.

    This is the primary configuration class that combines all backend
    configurations into a single, type-safe configuration object.

    Attributes:
        postgres: PostgreSQL configuration.
        mysql: MySQL configuration.
        s3: S3 configuration.
        debug: Enable debug mode for verbose logging.

    Example:
        >>> config = BunStarConfig(
        ...     postgres=PostgresConfig(url="postgresql://localhost/db"),
        ...     s3=S3Config(bucket="my-bucket"),
        ...     debug=True,
        ... )
    """

    postgres: PostgresConfig | None = None
    mysql: MySQLConfig | None = None
    s3: S3Config | None = None
    debug: bool = False

    def __post_init__(self) -> None:
        """Validate configuration after initialization."""
        if self.postgres is None and self.mysql is None and self.s3 is None:
            msg = "At least one backend (postgres, mysql, or s3) must be configured"
            raise ValueError(msg)
