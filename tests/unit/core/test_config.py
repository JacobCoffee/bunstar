"""Unit tests for BunStar configuration classes."""

from __future__ import annotations

import pytest

from bunstar.config import BunStarConfig, MySQLConfig, PostgresConfig, S3Config


class TestPostgresConfig:
    """Tests for PostgresConfig dataclass."""

    def test_minimal_config(self) -> None:
        """Test creating config with only required fields."""
        config = PostgresConfig(url="postgresql://localhost/db")
        assert config.url == "postgresql://localhost/db"
        assert config.pool_size == 10
        assert config.pool_timeout == 30.0
        assert config.echo is False

    def test_full_config(self) -> None:
        """Test creating config with all fields."""
        config = PostgresConfig(
            url="postgresql://user:pass@localhost:5432/db",
            pool_size=20,
            pool_timeout=60.0,
            echo=True,
            extra={"ssl": "require"},
        )
        assert config.url == "postgresql://user:pass@localhost:5432/db"
        assert config.pool_size == 20
        assert config.pool_timeout == 60.0
        assert config.echo is True
        assert config.extra == {"ssl": "require"}

    def test_config_is_frozen(self) -> None:
        """Test that config is immutable."""
        config = PostgresConfig(url="postgresql://localhost/db")
        with pytest.raises(AttributeError):
            config.url = "postgresql://other/db"  # type: ignore[misc]

    def test_config_has_slots(self) -> None:
        """Test that config uses __slots__."""
        config = PostgresConfig(url="postgresql://localhost/db")
        # Frozen dataclasses with slots don't have __dict__
        assert not hasattr(config, "__dict__")


class TestMySQLConfig:
    """Tests for MySQLConfig dataclass."""

    def test_minimal_config(self) -> None:
        """Test creating config with only required fields."""
        config = MySQLConfig(url="mysql://localhost/db")
        assert config.url == "mysql://localhost/db"
        assert config.pool_size == 10
        assert config.pool_timeout == 30.0
        assert config.echo is False

    def test_full_config(self) -> None:
        """Test creating config with all fields."""
        config = MySQLConfig(
            url="mysql://user:pass@localhost:3306/db",
            pool_size=15,
            pool_timeout=45.0,
            echo=True,
            extra={"charset": "utf8mb4"},
        )
        assert config.url == "mysql://user:pass@localhost:3306/db"
        assert config.pool_size == 15
        assert config.pool_timeout == 45.0
        assert config.echo is True
        assert config.extra == {"charset": "utf8mb4"}


class TestS3Config:
    """Tests for S3Config dataclass."""

    def test_minimal_config(self) -> None:
        """Test creating config with defaults."""
        config = S3Config()
        assert config.endpoint_url is None
        assert config.access_key_id is None
        assert config.secret_access_key is None
        assert config.region == "us-east-1"
        assert config.bucket is None

    def test_full_config(self) -> None:
        """Test creating config with all fields."""
        config = S3Config(
            endpoint_url="http://localhost:9000",
            access_key_id="minioadmin",
            secret_access_key="minioadmin",
            region="us-west-2",
            bucket="my-bucket",
            extra={"signature_version": "s3v4"},
        )
        assert config.endpoint_url == "http://localhost:9000"
        assert config.access_key_id == "minioadmin"
        assert config.secret_access_key == "minioadmin"
        assert config.region == "us-west-2"
        assert config.bucket == "my-bucket"
        assert config.extra == {"signature_version": "s3v4"}

    def test_config_is_frozen(self) -> None:
        """Test that config is immutable."""
        config = S3Config(bucket="test")
        with pytest.raises(AttributeError):
            config.bucket = "other"  # type: ignore[misc]


class TestBunStarConfig:
    """Tests for BunStarConfig dataclass."""

    def test_postgres_only(self) -> None:
        """Test creating config with only PostgreSQL."""
        config = BunStarConfig(postgres=PostgresConfig(url="postgresql://localhost/db"))
        assert config.postgres is not None
        assert config.mysql is None
        assert config.s3 is None
        assert config.debug is False

    def test_mysql_only(self) -> None:
        """Test creating config with only MySQL."""
        config = BunStarConfig(mysql=MySQLConfig(url="mysql://localhost/db"))
        assert config.postgres is None
        assert config.mysql is not None
        assert config.s3 is None

    def test_s3_only(self) -> None:
        """Test creating config with only S3."""
        config = BunStarConfig(s3=S3Config(bucket="my-bucket"))
        assert config.postgres is None
        assert config.mysql is None
        assert config.s3 is not None

    def test_multiple_backends(self) -> None:
        """Test creating config with multiple backends."""
        config = BunStarConfig(
            postgres=PostgresConfig(url="postgresql://localhost/db"),
            mysql=MySQLConfig(url="mysql://localhost/db"),
            s3=S3Config(bucket="my-bucket"),
            debug=True,
        )
        assert config.postgres is not None
        assert config.mysql is not None
        assert config.s3 is not None
        assert config.debug is True

    def test_no_backends_raises_error(self) -> None:
        """Test that creating config with no backends raises ValueError."""
        with pytest.raises(ValueError, match="At least one backend"):
            BunStarConfig()

    def test_debug_mode(self) -> None:
        """Test debug mode flag."""
        config = BunStarConfig(
            postgres=PostgresConfig(url="postgresql://localhost/db"),
            debug=True,
        )
        assert config.debug is True
