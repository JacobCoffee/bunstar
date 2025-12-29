"""Bun Runtime Wrapper for BunStar.

This module provides the core IPC layer between Python and Bun runtime,
enabling Python to leverage Bun's native database and S3 drivers.
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

__all__ = ["BunConnectionError", "BunQueryError", "BunRuntime", "BunRuntimeError"]


class BunRuntimeError(Exception):
    """Base exception for Bun runtime errors."""


class BunConnectionError(BunRuntimeError):
    """Raised when connection to Bun runtime fails."""


class BunQueryError(BunRuntimeError):
    """Raised when a query execution fails."""


T = TypeVar("T")


@dataclass
class BunRuntimeConfig:
    """Configuration for the Bun runtime.

    Attributes:
        bun_path: Path to the Bun executable.
        timeout: Default timeout for operations in seconds.
        max_retries: Maximum number of retries for transient errors.
        env: Additional environment variables for the Bun process.
    """

    bun_path: str = "bun"
    timeout: float = 30.0
    max_retries: int = 3
    env: dict[str, str] = field(default_factory=dict)


class BunRuntime:
    """Manages communication with Bun runtime for database and S3 operations.

    This class handles the subprocess lifecycle, IPC communication,
    and result parsing for Bun-based operations.

    Example:
        >>> async with BunRuntime() as runtime:
        ...     result = await runtime.execute_sql(
        ...         "postgresql://localhost/db",
        ...         "SELECT * FROM users WHERE id = $1",
        ...         [1]
        ...     )
        ...     print(result)
    """

    __slots__ = ("_config", "_initialized", "_scripts_dir")

    def __init__(self, config: BunRuntimeConfig | None = None) -> None:
        """Initialize the Bun runtime wrapper.

        Args:
            config: Optional runtime configuration.
        """
        self._config = config or BunRuntimeConfig()
        self._scripts_dir: Path | None = None
        self._initialized = False

    async def initialize(self) -> None:
        """Initialize the runtime and prepare Bun scripts.

        This creates the necessary JavaScript files for database
        and S3 operations.
        """
        if self._initialized:
            return

        # Create temporary directory for Bun scripts
        self._scripts_dir = Path(tempfile.mkdtemp(prefix="bunstar_"))
        await self._create_scripts()
        self._initialized = True

    async def _create_scripts(self) -> None:
        """Create the Bun JavaScript scripts for database operations."""
        if self._scripts_dir is None:
            return

        # SQL operations script
        sql_script = self._scripts_dir / "sql.js"
        sql_script.write_text(self._get_sql_script())

        # S3 operations script
        s3_script = self._scripts_dir / "s3.js"
        s3_script.write_text(self._get_s3_script())

    def _get_sql_script(self) -> str:
        """Generate the SQL operations JavaScript code."""
        return """
// BunStar SQL Operations Script
// Handles PostgreSQL, MySQL, and SQLite operations via Bun.SQL

const args = process.argv.slice(2);
const input = JSON.parse(args[0] || "{}");

async function main() {
    const { operation, url, query, params, options } = input;

    try {
        const sql = new Bun.SQL(url);
        let result;

        switch (operation) {
            case "execute":
                if (params && params.length > 0) {
                    result = await sql.unsafe(query, params);
                } else {
                    result = await sql.unsafe(query);
                }
                break;

            case "fetch_one":
                if (params && params.length > 0) {
                    const rows = await sql.unsafe(query, params);
                    result = rows.length > 0 ? rows[0] : null;
                } else {
                    const rows = await sql.unsafe(query);
                    result = rows.length > 0 ? rows[0] : null;
                }
                break;

            case "fetch_all":
                if (params && params.length > 0) {
                    result = await sql.unsafe(query, params);
                } else {
                    result = await sql.unsafe(query);
                }
                break;

            case "health_check":
                await sql`SELECT 1`;
                result = { healthy: true };
                break;

            case "close":
                await sql.close();
                result = { closed: true };
                break;

            default:
                throw new Error(`Unknown operation: ${operation}`);
        }

        // Convert result to plain objects for JSON serialization
        const output = Array.isArray(result)
            ? result.map(row => Object.fromEntries(Object.entries(row)))
            : result;

        console.log(JSON.stringify({ success: true, data: output }));
        await sql.close();

    } catch (error) {
        console.log(JSON.stringify({
            success: false,
            error: error.message,
            code: error.code || "UNKNOWN"
        }));
        process.exit(1);
    }
}

main();
"""

    def _get_s3_script(self) -> str:
        """Generate the S3 operations JavaScript code."""
        return """
// BunStar S3 Operations Script
// Handles S3 operations via Bun.s3

const args = process.argv.slice(2);
const input = JSON.parse(args[0] || "{}");

async function main() {
    const { operation, config, key, data, options } = input;

    try {
        // Configure S3 client via environment or explicit config
        const s3Config = {
            ...(config.endpoint && { endpoint: config.endpoint }),
            ...(config.accessKeyId && { accessKeyId: config.accessKeyId }),
            ...(config.secretAccessKey && { secretAccessKey: config.secretAccessKey }),
            ...(config.region && { region: config.region }),
        };

        // Create S3Client with config including bucket
        const s3 = new Bun.S3Client({
            ...s3Config,
            bucket: config.bucket
        });

        let result;

        switch (operation) {
            case "put":
                const file = s3.file(key);
                await file.write(Buffer.from(data, "base64"), {
                    type: options?.contentType || "application/octet-stream",
                    ...options?.metadata && { customMetadata: options.metadata }
                });
                result = {
                    key,
                    size: Buffer.from(data, "base64").length,
                    etag: file.etag
                };
                break;

            case "get":
                const getFile = s3.file(key);
                const exists = await getFile.exists();
                if (!exists) {
                    throw new Error(`Object not found: ${key}`);
                }
                const content = await getFile.arrayBuffer();
                result = {
                    data: Buffer.from(content).toString("base64"),
                    size: content.byteLength,
                    contentType: getFile.type
                };
                break;

            case "delete":
                await s3.file(key).delete();
                result = { deleted: true };
                break;

            case "exists":
                result = { exists: await s3.file(key).exists() };
                break;

            case "list":
                const listOptions = {
                    prefix: options?.prefix || "",
                    maxKeys: options?.maxKeys || 1000,
                    ...(options?.continuationToken && {
                        continuationToken: options.continuationToken
                    })
                };
                const listing = await s3.list(listOptions);
                const contents = listing.contents || [];
                result = {
                    objects: contents.map(obj => ({
                        key: obj.key,
                        size: obj.size,
                        lastModified: obj.lastModified?.toISOString?.() || obj.lastModified,
                        etag: obj.etag
                    })),
                    isTruncated: listing.isTruncated || false,
                    nextContinuationToken: listing.nextContinuationToken
                };
                break;

            case "presigned_url":
                const presignedFile = s3.file(key);
                const url = presignedFile.presign({
                    expiresIn: options?.expiresIn || 3600,
                    ...(options?.method && { method: options.method })
                });
                result = { url };
                break;

            default:
                throw new Error(`Unknown operation: ${operation}`);
        }

        console.log(JSON.stringify({ success: true, data: result }));

    } catch (error) {
        console.log(JSON.stringify({
            success: false,
            error: error.message,
            code: error.code || "UNKNOWN"
        }));
        process.exit(1);
    }
}

main();
"""

    async def _run_script(
        self,
        script_name: str,
        input_data: dict[str, Any],
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Execute a Bun script and return the result.

        Args:
            script_name: Name of the script to run (sql.js or s3.js).
            input_data: Input data to pass to the script.
            timeout: Optional timeout override.

        Returns:
            The parsed JSON result from the script.

        Raises:
            BunRuntimeError: If script execution fails.
        """
        if not self._initialized or self._scripts_dir is None:
            await self.initialize()

        script_path = self._scripts_dir / script_name
        if not script_path.exists():
            msg = f"Script not found: {script_path}"
            raise BunRuntimeError(msg)

        # Prepare environment
        env = os.environ.copy()
        env.update(self._config.env)

        # Serialize input as JSON argument
        input_json = json.dumps(input_data)

        try:
            process = await asyncio.create_subprocess_exec(
                self._config.bun_path,
                "run",
                str(script_path),
                input_json,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )

            effective_timeout = timeout or self._config.timeout
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=effective_timeout,
            )

        except TimeoutError:
            process.kill()
            msg = f"Bun script timed out after {effective_timeout}s"
            raise BunRuntimeError(msg) from None
        except FileNotFoundError:
            msg = f"Bun executable not found at: {self._config.bun_path}"
            raise BunRuntimeError(msg) from None

        if not stdout:
            error_msg = stderr.decode() if stderr else "Unknown error"
            msg = f"Bun script failed: {error_msg}"
            raise BunRuntimeError(msg)

        try:
            result = json.loads(stdout.decode())
        except json.JSONDecodeError as e:
            msg = f"Failed to parse Bun output: {stdout.decode()}"
            raise BunRuntimeError(msg) from e

        if not result.get("success"):
            error = result.get("error", "Unknown error")
            code = result.get("code", "UNKNOWN")
            if "connection" in error.lower():
                raise BunConnectionError(f"[{code}] {error}")
            raise BunQueryError(f"[{code}] {error}")

        return result.get("data")

    # =========================================================================
    # SQL Operations
    # =========================================================================

    async def execute_sql(
        self,
        url: str,
        query: str,
        params: list[Any] | None = None,
        timeout: float | None = None,
    ) -> list[dict[str, Any]]:
        """Execute a SQL query and return results.

        Args:
            url: Database connection URL.
            query: SQL query to execute.
            params: Optional query parameters.
            timeout: Optional timeout override.

        Returns:
            List of result rows as dictionaries.
        """
        return await self._run_script(
            "sql.js",
            {
                "operation": "execute",
                "url": url,
                "query": query,
                "params": params or [],
            },
            timeout=timeout,
        )

    async def fetch_one(
        self,
        url: str,
        query: str,
        params: list[Any] | None = None,
        timeout: float | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a single row from a SQL query.

        Args:
            url: Database connection URL.
            query: SQL query to execute.
            params: Optional query parameters.
            timeout: Optional timeout override.

        Returns:
            A single row as a dictionary, or None.
        """
        return await self._run_script(
            "sql.js",
            {
                "operation": "fetch_one",
                "url": url,
                "query": query,
                "params": params or [],
            },
            timeout=timeout,
        )

    async def fetch_all(
        self,
        url: str,
        query: str,
        params: list[Any] | None = None,
        timeout: float | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch all rows from a SQL query.

        Args:
            url: Database connection URL.
            query: SQL query to execute.
            params: Optional query parameters.
            timeout: Optional timeout override.

        Returns:
            List of rows as dictionaries.
        """
        return await self._run_script(
            "sql.js",
            {
                "operation": "fetch_all",
                "url": url,
                "query": query,
                "params": params or [],
            },
            timeout=timeout,
        )

    async def sql_health_check(self, url: str) -> bool:
        """Check database connection health.

        Args:
            url: Database connection URL.

        Returns:
            True if healthy, False otherwise.
        """
        try:
            result = await self._run_script(
                "sql.js",
                {"operation": "health_check", "url": url},
                timeout=5.0,
            )
            return result.get("healthy", False)
        except BunRuntimeError:
            return False

    # =========================================================================
    # S3 Operations
    # =========================================================================

    async def s3_put(
        self,
        config: dict[str, Any],
        key: str,
        data: bytes,
        content_type: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Upload an object to S3.

        Args:
            config: S3 configuration (bucket, credentials, etc.).
            key: Object key.
            data: Object data as bytes.
            content_type: Optional MIME type.
            metadata: Optional metadata.

        Returns:
            Upload result with key, size, and etag.
        """
        import base64

        return await self._run_script(
            "s3.js",
            {
                "operation": "put",
                "config": config,
                "key": key,
                "data": base64.b64encode(data).decode(),
                "options": {
                    "contentType": content_type,
                    "metadata": metadata,
                },
            },
        )

    async def s3_get(
        self,
        config: dict[str, Any],
        key: str,
    ) -> bytes:
        """Download an object from S3.

        Args:
            config: S3 configuration.
            key: Object key.

        Returns:
            Object data as bytes.
        """
        import base64

        result = await self._run_script(
            "s3.js",
            {
                "operation": "get",
                "config": config,
                "key": key,
            },
        )
        return base64.b64decode(result["data"])

    async def s3_delete(
        self,
        config: dict[str, Any],
        key: str,
    ) -> None:
        """Delete an object from S3.

        Args:
            config: S3 configuration.
            key: Object key.
        """
        await self._run_script(
            "s3.js",
            {
                "operation": "delete",
                "config": config,
                "key": key,
            },
        )

    async def s3_exists(
        self,
        config: dict[str, Any],
        key: str,
    ) -> bool:
        """Check if an object exists in S3.

        Args:
            config: S3 configuration.
            key: Object key.

        Returns:
            True if exists, False otherwise.
        """
        result = await self._run_script(
            "s3.js",
            {
                "operation": "exists",
                "config": config,
                "key": key,
            },
        )
        return result.get("exists", False)

    async def s3_list(
        self,
        config: dict[str, Any],
        prefix: str = "",
        max_keys: int = 1000,
        continuation_token: str | None = None,
    ) -> dict[str, Any]:
        """List objects in S3.

        Args:
            config: S3 configuration.
            prefix: Object key prefix filter.
            max_keys: Maximum number of keys to return.
            continuation_token: Token for pagination.

        Returns:
            List result with objects, truncation info, and next token.
        """
        return await self._run_script(
            "s3.js",
            {
                "operation": "list",
                "config": config,
                "options": {
                    "prefix": prefix,
                    "maxKeys": max_keys,
                    "continuationToken": continuation_token,
                },
            },
        )

    async def s3_presigned_url(
        self,
        config: dict[str, Any],
        key: str,
        expires_in: int = 3600,
        method: str = "GET",
    ) -> str:
        """Generate a presigned URL for an S3 object.

        Args:
            config: S3 configuration.
            key: Object key.
            expires_in: URL expiration time in seconds.
            method: HTTP method (GET or PUT).

        Returns:
            The presigned URL.
        """
        result = await self._run_script(
            "s3.js",
            {
                "operation": "presigned_url",
                "config": config,
                "key": key,
                "options": {
                    "expiresIn": expires_in,
                    "method": method,
                },
            },
        )
        return result["url"]

    # =========================================================================
    # Lifecycle Management
    # =========================================================================

    async def cleanup(self) -> None:
        """Clean up temporary files and resources."""
        if self._scripts_dir and self._scripts_dir.exists():
            import shutil

            shutil.rmtree(self._scripts_dir, ignore_errors=True)
        self._scripts_dir = None
        self._initialized = False

    async def __aenter__(self) -> BunRuntime:
        """Async context manager entry."""
        await self.initialize()
        return self

    async def __aexit__(self, *args: Any) -> None:
        """Async context manager exit."""
        await self.cleanup()


# Global runtime instance (lazy initialized)
_runtime: BunRuntime | None = None


async def get_runtime(config: BunRuntimeConfig | None = None) -> BunRuntime:
    """Get or create the global Bun runtime instance.

    Args:
        config: Optional configuration for new runtime.

    Returns:
        The global BunRuntime instance.
    """
    global _runtime
    if _runtime is None:
        _runtime = BunRuntime(config)
        await _runtime.initialize()
    return _runtime
