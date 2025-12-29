"""S3 backend implementation for BunStar.

This module provides a high-performance S3 backend that leverages
Bun's native S3 client for optimal performance (5x faster than @aws-sdk/client-s3).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from bunstar._internal.runtime import BunRuntime, BunRuntimeConfig, get_runtime
from bunstar.backends import StorageBackend

if TYPE_CHECKING:
    from bunstar.config import S3Config

__all__ = ["S3Backend"]


class S3Backend(StorageBackend[BunRuntime]):
    """S3 storage backend using Bun's native S3 client.

    This backend provides high-performance S3 operations by leveraging
    Bun's native S3 implementation which is 5x faster than the traditional
    AWS SDK for JavaScript.

    Features:
        - Fast uploads and downloads
        - Streaming support
        - Presigned URL generation
        - S3-compatible endpoint support (MinIO, LocalStack, etc.)

    Attributes:
        config: The S3 configuration.

    Example:
        >>> from bunstar.backends.s3 import S3Backend
        >>> from bunstar.config import S3Config
        >>>
        >>> config = S3Config(bucket="my-bucket", region="us-east-1")
        >>> backend = S3Backend(config)
        >>> await backend.connect()
        >>> await backend.put("test.txt", b"Hello, World!")
        >>> data = await backend.get("test.txt")
    """

    __slots__ = ("_config", "_runtime", "_s3_config")

    def __init__(self, config: S3Config) -> None:
        """Initialize the S3 backend.

        Args:
            config: The S3 configuration.
        """
        super().__init__()
        self._config = config
        self._runtime: BunRuntime | None = None

        # Build S3 config for Bun runtime
        self._s3_config: dict[str, Any] = {
            "bucket": config.bucket,
            "region": config.region,
        }
        if config.endpoint_url:
            self._s3_config["endpoint"] = config.endpoint_url
        if config.access_key_id:
            self._s3_config["accessKeyId"] = config.access_key_id
        if config.secret_access_key:
            self._s3_config["secretAccessKey"] = config.secret_access_key

    @property
    def config(self) -> S3Config:
        """Get the backend configuration.

        Returns:
            The S3 configuration.
        """
        return self._config

    @property
    def bucket(self) -> str | None:
        """Get the bucket name.

        Returns:
            The bucket name, or None if not configured.
        """
        return self._config.bucket

    async def connect(self) -> None:
        """Initialize the S3 connection via Bun runtime.

        Raises:
            ConnectionError: If connection cannot be established.
        """
        runtime_config = BunRuntimeConfig()
        self._runtime = await get_runtime(runtime_config)
        self._connected = True

    async def disconnect(self) -> None:
        """Close the S3 connection."""
        self._runtime = None
        self._connected = False

    async def health_check(self) -> bool:
        """Check S3 connection health.

        Returns:
            True if healthy, False otherwise.
        """
        if self._runtime is None:
            return False

        try:
            # Try to list objects to verify connection
            await self._runtime.s3_list(
                self._s3_config,
                prefix="",
                max_keys=1,
            )
            return True
        except Exception:
            return False

    async def put(
        self,
        key: str,
        data: bytes,
        content_type: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> str:
        """Store an object in S3.

        Args:
            key: The object key.
            data: The object data.
            content_type: Optional MIME type.
            metadata: Optional metadata.

        Returns:
            The object key.

        Raises:
            RuntimeError: If not connected.
        """
        if self._runtime is None:
            msg = "Not connected. Call connect() first."
            raise RuntimeError(msg)

        result = await self._runtime.s3_put(
            self._s3_config,
            key,
            data,
            content_type=content_type,
            metadata=metadata,
        )
        return result.get("key", key)

    async def get(self, key: str) -> bytes:
        """Retrieve an object from S3.

        Args:
            key: The object key.

        Returns:
            The object data.

        Raises:
            RuntimeError: If not connected.
            KeyError: If the object does not exist.
        """
        if self._runtime is None:
            msg = "Not connected. Call connect() first."
            raise RuntimeError(msg)

        return await self._runtime.s3_get(self._s3_config, key)

    async def delete(self, key: str) -> None:
        """Delete an object from S3.

        Args:
            key: The object key.

        Raises:
            RuntimeError: If not connected.
        """
        if self._runtime is None:
            msg = "Not connected. Call connect() first."
            raise RuntimeError(msg)

        await self._runtime.s3_delete(self._s3_config, key)

    async def exists(self, key: str) -> bool:
        """Check if an object exists in S3.

        Args:
            key: The object key.

        Returns:
            True if the object exists, False otherwise.

        Raises:
            RuntimeError: If not connected.
        """
        if self._runtime is None:
            msg = "Not connected. Call connect() first."
            raise RuntimeError(msg)

        return await self._runtime.s3_exists(self._s3_config, key)

    async def list(
        self,
        prefix: str = "",
        max_keys: int = 1000,
        continuation_token: str | None = None,
    ) -> dict[str, Any]:
        """List objects in S3.

        Args:
            prefix: Object key prefix filter.
            max_keys: Maximum number of keys to return.
            continuation_token: Token for pagination.

        Returns:
            Dictionary containing objects, truncation info, and next token.

        Raises:
            RuntimeError: If not connected.
        """
        if self._runtime is None:
            msg = "Not connected. Call connect() first."
            raise RuntimeError(msg)

        return await self._runtime.s3_list(
            self._s3_config,
            prefix=prefix,
            max_keys=max_keys,
            continuation_token=continuation_token,
        )

    async def generate_presigned_url(
        self,
        key: str,
        expires_in: int = 3600,
        method: str = "GET",
    ) -> str:
        """Generate a presigned URL for an S3 object.

        Args:
            key: The object key.
            expires_in: URL expiration time in seconds (default: 1 hour).
            method: HTTP method - "GET" for download, "PUT" for upload.

        Returns:
            The presigned URL.

        Raises:
            RuntimeError: If not connected.
        """
        if self._runtime is None:
            msg = "Not connected. Call connect() first."
            raise RuntimeError(msg)

        return await self._runtime.s3_presigned_url(
            self._s3_config,
            key,
            expires_in=expires_in,
            method=method,
        )

    async def copy(
        self,
        source_key: str,
        dest_key: str,
    ) -> str:
        """Copy an object within S3.

        Args:
            source_key: The source object key.
            dest_key: The destination object key.

        Returns:
            The destination key.

        Raises:
            RuntimeError: If not connected.
        """
        # Download and re-upload (Bun S3 doesn't have native copy)
        data = await self.get(source_key)
        return await self.put(dest_key, data)

    async def __aenter__(self) -> S3Backend:
        """Async context manager entry."""
        await self.connect()
        return self

    async def __aexit__(self, *args: Any) -> None:
        """Async context manager exit."""
        await self.disconnect()
