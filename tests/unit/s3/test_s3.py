"""Unit tests for S3 backend."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from bunstar.backends.s3 import S3Backend
from bunstar.config import S3Config


@pytest.fixture
def s3_config() -> S3Config:
    """Create an S3 config for testing."""
    return S3Config(
        endpoint_url="http://localhost:9000",
        access_key_id="minioadmin",
        secret_access_key="minioadmin",
        region="us-east-1",
        bucket="test-bucket",
    )


@pytest.fixture
def minimal_s3_config() -> S3Config:
    """Create a minimal S3 config."""
    return S3Config(
        bucket="test-bucket",
        region="us-west-2",
    )


@pytest.fixture
def mock_runtime() -> MagicMock:
    """Create a mock Bun runtime."""
    runtime = MagicMock()
    runtime.s3_list = AsyncMock(return_value={"objects": [], "truncated": False})
    runtime.s3_put = AsyncMock(return_value={"key": "test.txt"})
    runtime.s3_get = AsyncMock(return_value=b"test data")
    runtime.s3_delete = AsyncMock(return_value=None)
    runtime.s3_exists = AsyncMock(return_value=True)
    runtime.s3_presigned_url = AsyncMock(return_value="https://example.com/presigned")
    return runtime


class TestS3BackendInit:
    """Tests for S3Backend initialization."""

    def test_init_full_config(self, s3_config: S3Config) -> None:
        """Test backend initialization with full config."""
        backend = S3Backend(s3_config)
        assert backend._config == s3_config
        assert backend._runtime is None
        assert backend.is_connected is False
        assert backend.bucket == "test-bucket"

        # Verify S3 config dict is built correctly
        assert backend._s3_config["bucket"] == "test-bucket"
        assert backend._s3_config["region"] == "us-east-1"
        assert backend._s3_config["endpoint"] == "http://localhost:9000"
        assert backend._s3_config["accessKeyId"] == "minioadmin"
        assert backend._s3_config["secretAccessKey"] == "minioadmin"

    def test_init_minimal_config(self, minimal_s3_config: S3Config) -> None:
        """Test backend initialization with minimal config."""
        backend = S3Backend(minimal_s3_config)
        assert backend._s3_config["bucket"] == "test-bucket"
        assert backend._s3_config["region"] == "us-west-2"
        assert "endpoint" not in backend._s3_config
        assert "accessKeyId" not in backend._s3_config

    def test_config_property(self, s3_config: S3Config) -> None:
        """Test config property."""
        backend = S3Backend(s3_config)
        assert backend.config == s3_config

    def test_bucket_property(self, s3_config: S3Config) -> None:
        """Test bucket property."""
        backend = S3Backend(s3_config)
        assert backend.bucket == "test-bucket"


class TestS3BackendConnection:
    """Tests for S3Backend connection lifecycle."""

    @pytest.mark.asyncio
    async def test_connect_success(
        self,
        s3_config: S3Config,
        mock_runtime: MagicMock,
    ) -> None:
        """Test successful connection."""
        backend = S3Backend(s3_config)

        with patch(
            "bunstar.backends.s3.get_runtime",
            new=AsyncMock(return_value=mock_runtime),
        ):
            await backend.connect()

        assert backend.is_connected is True
        assert backend._runtime is mock_runtime

    @pytest.mark.asyncio
    async def test_disconnect(
        self,
        s3_config: S3Config,
        mock_runtime: MagicMock,
    ) -> None:
        """Test disconnection."""
        backend = S3Backend(s3_config)
        backend._runtime = mock_runtime
        backend._connected = True

        await backend.disconnect()

        assert backend.is_connected is False
        assert backend._runtime is None

    @pytest.mark.asyncio
    async def test_health_check_success(
        self,
        s3_config: S3Config,
        mock_runtime: MagicMock,
    ) -> None:
        """Test health check when connected."""
        backend = S3Backend(s3_config)
        backend._runtime = mock_runtime

        result = await backend.health_check()

        assert result is True
        mock_runtime.s3_list.assert_called_once()

    @pytest.mark.asyncio
    async def test_health_check_disconnected(
        self,
        s3_config: S3Config,
    ) -> None:
        """Test health check when disconnected."""
        backend = S3Backend(s3_config)

        result = await backend.health_check()

        assert result is False

    @pytest.mark.asyncio
    async def test_health_check_failure(
        self,
        s3_config: S3Config,
        mock_runtime: MagicMock,
    ) -> None:
        """Test health check returns False on error."""
        mock_runtime.s3_list = AsyncMock(side_effect=Exception("Connection failed"))
        backend = S3Backend(s3_config)
        backend._runtime = mock_runtime

        result = await backend.health_check()

        assert result is False


class TestS3BackendOperations:
    """Tests for S3Backend storage operations."""

    @pytest.fixture
    def connected_backend(
        self,
        s3_config: S3Config,
        mock_runtime: MagicMock,
    ) -> S3Backend:
        """Create a connected backend."""
        backend = S3Backend(s3_config)
        backend._runtime = mock_runtime
        backend._connected = True
        return backend

    @pytest.mark.asyncio
    async def test_put_success(
        self,
        connected_backend: S3Backend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test storing an object."""
        mock_runtime.s3_put = AsyncMock(return_value={"key": "test.txt"})

        result = await connected_backend.put("test.txt", b"Hello, World!")

        assert result == "test.txt"
        mock_runtime.s3_put.assert_called_once()

    @pytest.mark.asyncio
    async def test_put_with_content_type(
        self,
        connected_backend: S3Backend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test storing an object with content type."""
        await connected_backend.put(
            "test.json",
            b'{"key": "value"}',
            content_type="application/json",
        )

        call_kwargs = mock_runtime.s3_put.call_args
        assert call_kwargs.kwargs.get("content_type") == "application/json"

    @pytest.mark.asyncio
    async def test_put_with_metadata(
        self,
        connected_backend: S3Backend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test storing an object with metadata."""
        metadata = {"x-custom-header": "value"}
        await connected_backend.put(
            "test.txt",
            b"data",
            metadata=metadata,
        )

        call_kwargs = mock_runtime.s3_put.call_args
        assert call_kwargs.kwargs.get("metadata") == metadata

    @pytest.mark.asyncio
    async def test_put_not_connected(
        self,
        s3_config: S3Config,
    ) -> None:
        """Test put raises error when not connected."""
        backend = S3Backend(s3_config)

        with pytest.raises(RuntimeError, match="Not connected"):
            await backend.put("test.txt", b"data")

    @pytest.mark.asyncio
    async def test_get_success(
        self,
        connected_backend: S3Backend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test retrieving an object."""
        mock_runtime.s3_get = AsyncMock(return_value=b"Hello, World!")

        result = await connected_backend.get("test.txt")

        assert result == b"Hello, World!"

    @pytest.mark.asyncio
    async def test_get_not_connected(
        self,
        s3_config: S3Config,
    ) -> None:
        """Test get raises error when not connected."""
        backend = S3Backend(s3_config)

        with pytest.raises(RuntimeError, match="Not connected"):
            await backend.get("test.txt")

    @pytest.mark.asyncio
    async def test_delete_success(
        self,
        connected_backend: S3Backend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test deleting an object."""
        await connected_backend.delete("test.txt")

        mock_runtime.s3_delete.assert_called_once()

    @pytest.mark.asyncio
    async def test_exists_true(
        self,
        connected_backend: S3Backend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test checking if object exists (true)."""
        mock_runtime.s3_exists = AsyncMock(return_value=True)

        result = await connected_backend.exists("test.txt")

        assert result is True

    @pytest.mark.asyncio
    async def test_exists_false(
        self,
        connected_backend: S3Backend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test checking if object exists (false)."""
        mock_runtime.s3_exists = AsyncMock(return_value=False)

        result = await connected_backend.exists("nonexistent.txt")

        assert result is False

    @pytest.mark.asyncio
    async def test_list_objects(
        self,
        connected_backend: S3Backend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test listing objects."""
        expected = {
            "objects": [
                {"key": "file1.txt", "size": 100},
                {"key": "file2.txt", "size": 200},
            ],
            "truncated": False,
        }
        mock_runtime.s3_list = AsyncMock(return_value=expected)

        result = await connected_backend.list(prefix="files/", max_keys=100)

        assert result == expected
        mock_runtime.s3_list.assert_called_once()

    @pytest.mark.asyncio
    async def test_generate_presigned_url(
        self,
        connected_backend: S3Backend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test generating presigned URL."""
        mock_runtime.s3_presigned_url = AsyncMock(return_value="https://s3.example.com/bucket/key?signature=abc")

        result = await connected_backend.generate_presigned_url(
            "test.txt",
            expires_in=3600,
            method="GET",
        )

        assert "https://" in result
        mock_runtime.s3_presigned_url.assert_called_once()

    @pytest.mark.asyncio
    async def test_copy_object(
        self,
        connected_backend: S3Backend,
        mock_runtime: MagicMock,
    ) -> None:
        """Test copying an object."""
        mock_runtime.s3_get = AsyncMock(return_value=b"original data")
        mock_runtime.s3_put = AsyncMock(return_value={"key": "dest.txt"})

        result = await connected_backend.copy("source.txt", "dest.txt")

        assert result == "dest.txt"
        mock_runtime.s3_get.assert_called_once()
        mock_runtime.s3_put.assert_called_once()


class TestS3BackendContextManager:
    """Tests for S3Backend context manager support."""

    @pytest.mark.asyncio
    async def test_context_manager(
        self,
        s3_config: S3Config,
        mock_runtime: MagicMock,
    ) -> None:
        """Test async context manager."""
        with patch(
            "bunstar.backends.s3.get_runtime",
            new=AsyncMock(return_value=mock_runtime),
        ):
            async with S3Backend(s3_config) as backend:
                assert backend.is_connected is True

            assert backend.is_connected is False
