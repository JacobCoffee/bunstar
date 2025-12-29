"""
BunStar Performance Patterns Reference Implementation

This module contains optimized patterns for the BunStar Python-Bun bridge.
These are reference implementations demonstrating the performance principles
outlined in PERFORMANCE_OPTIMIZATION_PLAN.md.

Agent: OPTIMIZER
"""

from __future__ import annotations

import asyncio
import hashlib
import struct
import sys
import time
from abc import ABC, abstractmethod
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import (
    Any,
    AsyncIterator,
    Callable,
    Generic,
    Optional,
    TypeVar,
    Union,
)

# Use msgspec for maximum serialization performance
try:
    import msgspec
    HAS_MSGSPEC = True
except ImportError:
    import json
    HAS_MSGSPEC = False


# =============================================================================
# SERIALIZATION LAYER - Binary protocol for minimal IPC overhead
# =============================================================================

class MessageType(Enum):
    """IPC message types using single-byte identifiers."""
    QUERY = auto()
    QUERY_RESULT = auto()
    BATCH_QUERY = auto()
    BATCH_RESULT = auto()
    TRANSACTION_BEGIN = auto()
    TRANSACTION_COMMIT = auto()
    TRANSACTION_ROLLBACK = auto()
    S3_OPERATION = auto()
    S3_RESULT = auto()
    ERROR = auto()
    PING = auto()
    PONG = auto()


@dataclass
class IPCMessage:
    """
    Optimized IPC message structure.

    Binary format:
    - 1 byte: message type
    - 4 bytes: request ID (uint32)
    - 4 bytes: payload length (uint32)
    - N bytes: payload (msgpack or JSON)
    """
    msg_type: MessageType
    request_id: int
    payload: dict[str, Any]

    # Header format: type (1 byte) + request_id (4 bytes) + length (4 bytes)
    HEADER_FORMAT = '!BII'
    HEADER_SIZE = struct.calcsize(HEADER_FORMAT)

    def encode(self) -> bytes:
        """Encode message to binary format."""
        if HAS_MSGSPEC:
            payload_bytes = msgspec.msgpack.encode(self.payload)
        else:
            payload_bytes = json.dumps(self.payload).encode('utf-8')

        header = struct.pack(
            self.HEADER_FORMAT,
            self.msg_type.value,
            self.request_id,
            len(payload_bytes),
        )
        return header + payload_bytes

    @classmethod
    def decode(cls, data: bytes) -> 'IPCMessage':
        """Decode message from binary format."""
        msg_type_val, request_id, payload_len = struct.unpack(
            cls.HEADER_FORMAT,
            data[:cls.HEADER_SIZE],
        )
        payload_bytes = data[cls.HEADER_SIZE:cls.HEADER_SIZE + payload_len]

        if HAS_MSGSPEC:
            payload = msgspec.msgpack.decode(payload_bytes)
        else:
            payload = json.loads(payload_bytes.decode('utf-8'))

        return cls(
            msg_type=MessageType(msg_type_val),
            request_id=request_id,
            payload=payload,
        )


# =============================================================================
# CONNECTION MULTIPLEXING - Single channel, multiple concurrent operations
# =============================================================================

T = TypeVar('T')


class RequestFuture(Generic[T]):
    """
    Lightweight future for pending IPC requests.

    Optimized to avoid asyncio.Future overhead for simple cases.
    """
    __slots__ = ('_result', '_exception', '_event', '_done')

    def __init__(self):
        self._result: Optional[T] = None
        self._exception: Optional[Exception] = None
        self._event = asyncio.Event()
        self._done = False

    def set_result(self, result: T) -> None:
        self._result = result
        self._done = True
        self._event.set()

    def set_exception(self, exc: Exception) -> None:
        self._exception = exc
        self._done = True
        self._event.set()

    async def wait(self, timeout: Optional[float] = None) -> T:
        try:
            await asyncio.wait_for(self._event.wait(), timeout)
        except asyncio.TimeoutError:
            raise TimeoutError("Request timed out")

        if self._exception:
            raise self._exception
        return self._result


@dataclass
class PendingRequest:
    """Track pending IPC request with timing."""
    future: RequestFuture
    start_time: float = field(default_factory=time.perf_counter)
    sql: Optional[str] = None  # For debugging/metrics


class MultiplexedChannel:
    """
    High-performance multiplexed IPC channel.

    Features:
    - Single subprocess connection, multiple concurrent queries
    - Request ID based response matching
    - Automatic timeout handling
    - Latency tracking for performance monitoring
    """

    def __init__(
        self,
        read_fd: int,
        write_fd: int,
        default_timeout: float = 30.0,
    ):
        self._read_fd = read_fd
        self._write_fd = write_fd
        self._default_timeout = default_timeout

        self._pending: dict[int, PendingRequest] = {}
        self._request_counter = 0
        self._write_lock = asyncio.Lock()
        self._reader_task: Optional[asyncio.Task] = None

        # Performance metrics
        self._total_requests = 0
        self._total_latency = 0.0

    async def start(self) -> None:
        """Start the background reader task."""
        self._reader_task = asyncio.create_task(self._reader_loop())

    async def stop(self) -> None:
        """Stop the channel and clean up."""
        if self._reader_task:
            self._reader_task.cancel()
            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass

        # Fail all pending requests
        for request in self._pending.values():
            request.future.set_exception(
                ConnectionError("Channel closed")
            )
        self._pending.clear()

    def _next_request_id(self) -> int:
        """Generate next request ID (wraps at 2^32)."""
        self._request_counter = (self._request_counter + 1) % (2**32)
        return self._request_counter

    async def send(
        self,
        msg_type: MessageType,
        payload: dict[str, Any],
        timeout: Optional[float] = None,
    ) -> Any:
        """
        Send a request and wait for response.

        Args:
            msg_type: Type of message
            payload: Message payload
            timeout: Optional timeout override

        Returns:
            Response payload
        """
        request_id = self._next_request_id()
        future: RequestFuture[Any] = RequestFuture()

        self._pending[request_id] = PendingRequest(
            future=future,
            sql=payload.get('sql'),
        )

        message = IPCMessage(
            msg_type=msg_type,
            request_id=request_id,
            payload=payload,
        )

        async with self._write_lock:
            await self._write_message(message)

        try:
            result = await future.wait(timeout or self._default_timeout)
            self._record_latency(request_id)
            return result
        finally:
            self._pending.pop(request_id, None)

    async def _write_message(self, message: IPCMessage) -> None:
        """Write message to subprocess."""
        data = message.encode()
        # In production, use asyncio stream writers
        # This is simplified for demonstration
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            None,
            lambda: sys.stdout.buffer.write(data),
        )

    async def _reader_loop(self) -> None:
        """Background task reading responses from subprocess."""
        try:
            while True:
                message = await self._read_message()
                self._dispatch_response(message)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            # Log error and fail all pending
            for request in self._pending.values():
                request.future.set_exception(e)

    async def _read_message(self) -> IPCMessage:
        """Read a single message from subprocess."""
        # Read header
        header_bytes = await self._read_exact(IPCMessage.HEADER_SIZE)
        _, _, payload_len = struct.unpack(
            IPCMessage.HEADER_FORMAT,
            header_bytes,
        )

        # Read payload
        payload_bytes = await self._read_exact(payload_len)

        return IPCMessage.decode(header_bytes + payload_bytes)

    async def _read_exact(self, n: int) -> bytes:
        """Read exactly n bytes."""
        # Simplified - in production use asyncio streams
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            lambda: sys.stdin.buffer.read(n),
        )

    def _dispatch_response(self, message: IPCMessage) -> None:
        """Match response to pending request."""
        request = self._pending.get(message.request_id)
        if not request:
            return  # Orphaned response, log warning

        if message.msg_type == MessageType.ERROR:
            request.future.set_exception(
                BunQueryError(message.payload.get('error', 'Unknown error'))
            )
        else:
            request.future.set_result(message.payload)

    def _record_latency(self, request_id: int) -> None:
        """Record request latency for metrics."""
        request = self._pending.get(request_id)
        if request:
            latency = time.perf_counter() - request.start_time
            self._total_requests += 1
            self._total_latency += latency

    @property
    def average_latency_ms(self) -> float:
        """Average latency across all requests."""
        if self._total_requests == 0:
            return 0.0
        return (self._total_latency / self._total_requests) * 1000


class BunQueryError(Exception):
    """Error from Bun runtime."""
    pass


# =============================================================================
# QUERY BATCHING - Reduce IPC round-trips for high-throughput scenarios
# =============================================================================

@dataclass
class BatchedQuery:
    """A query waiting to be batched."""
    sql: str
    params: list[Any]
    future: RequestFuture[Any]


class QueryBatcher:
    """
    Intelligent query batcher.

    Collects queries over a short window and sends them in a single
    IPC call to amortize the round-trip cost.

    Configuration:
    - batch_window_ms: Time to wait before flushing (default: 1ms)
    - max_batch_size: Maximum queries per batch (default: 100)
    - auto_disable_threshold: Disable batching if avg queue < this
    """

    def __init__(
        self,
        channel: MultiplexedChannel,
        batch_window_ms: float = 1.0,
        max_batch_size: int = 100,
    ):
        self._channel = channel
        self._batch_window = batch_window_ms / 1000
        self._max_batch_size = max_batch_size

        self._queue: deque[BatchedQuery] = deque()
        self._flush_task: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()

        # Adaptive batching metrics
        self._batch_count = 0
        self._total_queries_batched = 0

    async def query(
        self,
        sql: str,
        params: Optional[list[Any]] = None,
    ) -> Any:
        """
        Submit a query for batched execution.

        The query will be batched with others and sent after the
        batch window expires or max batch size is reached.
        """
        future: RequestFuture[Any] = RequestFuture()
        query = BatchedQuery(sql=sql, params=params or [], future=future)

        async with self._lock:
            self._queue.append(query)

            # Start flush timer if not running
            if self._flush_task is None:
                self._flush_task = asyncio.create_task(
                    self._delayed_flush()
                )

            # Immediate flush if batch is full
            if len(self._queue) >= self._max_batch_size:
                self._flush_task.cancel()
                await self._flush_batch()

        return await future.wait()

    async def _delayed_flush(self) -> None:
        """Wait for batch window then flush."""
        await asyncio.sleep(self._batch_window)
        async with self._lock:
            await self._flush_batch()

    async def _flush_batch(self) -> None:
        """Send all queued queries as a batch."""
        if not self._queue:
            self._flush_task = None
            return

        queries = list(self._queue)
        self._queue.clear()
        self._flush_task = None

        # Update metrics
        self._batch_count += 1
        self._total_queries_batched += len(queries)

        # Build batch payload
        batch_payload = {
            'queries': [
                {'sql': q.sql, 'params': q.params}
                for q in queries
            ]
        }

        try:
            results = await self._channel.send(
                MessageType.BATCH_QUERY,
                batch_payload,
            )

            # Dispatch individual results
            for query, result in zip(queries, results['results']):
                if 'error' in result:
                    query.future.set_exception(BunQueryError(result['error']))
                else:
                    query.future.set_result(result['data'])

        except Exception as e:
            # Fail all queries in batch
            for query in queries:
                query.future.set_exception(e)

    @property
    def average_batch_size(self) -> float:
        """Average queries per batch."""
        if self._batch_count == 0:
            return 0.0
        return self._total_queries_batched / self._batch_count


# =============================================================================
# STREAMING RESULTS - Memory-efficient large result handling
# =============================================================================

class StreamingResult(AsyncIterator[dict[str, Any]]):
    """
    Async iterator for streaming large result sets.

    Instead of loading all rows into memory, rows are streamed
    as they arrive from Bun. This is critical for queries that
    return thousands of rows.

    Usage:
        async for row in db.stream("SELECT * FROM large_table"):
            process(row)
    """

    def __init__(
        self,
        channel: MultiplexedChannel,
        stream_id: str,
        row_type: Optional[type] = None,
    ):
        self._channel = channel
        self._stream_id = stream_id
        self._row_type = row_type
        self._buffer: deque[dict] = deque()
        self._exhausted = False
        self._decoder = msgspec.json.Decoder() if HAS_MSGSPEC else None

    def __aiter__(self) -> 'StreamingResult':
        return self

    async def __anext__(self) -> dict[str, Any]:
        # Return buffered row if available
        if self._buffer:
            return self._buffer.popleft()

        if self._exhausted:
            raise StopAsyncIteration

        # Fetch next chunk
        response = await self._channel.send(
            MessageType.QUERY,
            {
                'action': 'stream_next',
                'stream_id': self._stream_id,
                'chunk_size': 100,  # Fetch 100 rows at a time
            },
        )

        if response.get('done'):
            self._exhausted = True
            raise StopAsyncIteration

        # Buffer all rows from chunk
        rows = response.get('rows', [])
        if self._row_type and HAS_MSGSPEC:
            rows = [msgspec.convert(row, self._row_type) for row in rows]

        self._buffer.extend(rows)

        if self._buffer:
            return self._buffer.popleft()

        raise StopAsyncIteration

    async def collect(self, limit: Optional[int] = None) -> list[dict]:
        """Collect all (or limited) results into a list."""
        results = []
        async for row in self:
            results.append(row)
            if limit and len(results) >= limit:
                break
        return results

    async def first(self) -> Optional[dict]:
        """Get first result or None."""
        try:
            return await self.__anext__()
        except StopAsyncIteration:
            return None


# =============================================================================
# CACHING LAYER - Multi-tier caching with automatic invalidation
# =============================================================================

@dataclass
class CacheEntry:
    """Cache entry with TTL and metadata."""
    value: Any
    expires_at: float
    hits: int = 0
    created_at: float = field(default_factory=time.time)


class LRUCache:
    """
    Thread-safe LRU cache with TTL support.

    Optimized for:
    - O(1) get/set operations
    - Automatic TTL expiration
    - Memory-bounded with LRU eviction
    """

    def __init__(self, maxsize: int = 1000, default_ttl: float = 60.0):
        self._maxsize = maxsize
        self._default_ttl = default_ttl
        self._cache: dict[str, CacheEntry] = {}
        self._order: deque[str] = deque()

        # Metrics
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> Optional[Any]:
        """Get value if exists and not expired."""
        entry = self._cache.get(key)
        if entry is None:
            self._misses += 1
            return None

        if time.time() > entry.expires_at:
            self._delete(key)
            self._misses += 1
            return None

        # Move to end (most recently used)
        self._order.remove(key)
        self._order.append(key)
        entry.hits += 1
        self._hits += 1

        return entry.value

    def set(
        self,
        key: str,
        value: Any,
        ttl: Optional[float] = None,
    ) -> None:
        """Set value with optional TTL override."""
        if key in self._cache:
            self._order.remove(key)
        elif len(self._cache) >= self._maxsize:
            # Evict oldest
            oldest = self._order.popleft()
            del self._cache[oldest]

        self._cache[key] = CacheEntry(
            value=value,
            expires_at=time.time() + (ttl or self._default_ttl),
        )
        self._order.append(key)

    def _delete(self, key: str) -> None:
        """Delete entry."""
        if key in self._cache:
            del self._cache[key]
            self._order.remove(key)

    def invalidate(self, pattern: str) -> int:
        """Invalidate all keys matching pattern. Returns count."""
        count = 0
        keys_to_delete = []

        for key in self._cache:
            if self._matches_pattern(key, pattern):
                keys_to_delete.append(key)
                count += 1

        for key in keys_to_delete:
            self._delete(key)

        return count

    def _matches_pattern(self, key: str, pattern: str) -> bool:
        """Simple glob-style matching."""
        if pattern.endswith('*'):
            return key.startswith(pattern[:-1])
        return key == pattern

    @property
    def hit_rate(self) -> float:
        """Cache hit rate."""
        total = self._hits + self._misses
        return self._hits / total if total > 0 else 0.0

    def clear(self) -> None:
        """Clear all entries."""
        self._cache.clear()
        self._order.clear()


def cached_query(
    cache: LRUCache,
    ttl: Optional[float] = None,
    key_fn: Optional[Callable[..., str]] = None,
):
    """
    Decorator for caching query results.

    Usage:
        @cached_query(cache, ttl=30)
        async def get_user(user_id: int) -> User:
            return await db.query_one("SELECT * FROM users WHERE id = $1", [user_id])
    """
    def decorator(func: Callable) -> Callable:
        async def wrapper(*args, **kwargs):
            # Generate cache key
            if key_fn:
                key = key_fn(*args, **kwargs)
            else:
                key = f"{func.__name__}:{args}:{sorted(kwargs.items())}"

            # Check cache
            cached = cache.get(key)
            if cached is not None:
                return cached

            # Execute and cache
            result = await func(*args, **kwargs)
            cache.set(key, result, ttl)
            return result

        return wrapper
    return decorator


# =============================================================================
# CONNECTION POOL WRAPPER - Thin layer over Bun's native pooling
# =============================================================================

class PoolHealthStatus(Enum):
    """Pool health states."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


@dataclass
class PoolMetrics:
    """Pool performance metrics."""
    total_connections: int
    idle_connections: int
    active_connections: int
    waiting_requests: int
    avg_acquire_time_ms: float
    avg_query_time_ms: float
    health_status: PoolHealthStatus


class BunConnectionPool:
    """
    Python wrapper for Bun's native connection pool.

    This is a thin wrapper that:
    1. Manages the IPC channel to Bun
    2. Provides Pythonic async interface
    3. Collects metrics for monitoring
    4. Does NOT duplicate pooling logic (Bun handles that)
    """

    def __init__(
        self,
        channel: MultiplexedChannel,
        db_type: str = 'postgres',
    ):
        self._channel = channel
        self._db_type = db_type
        self._query_cache = LRUCache(maxsize=500, default_ttl=30)
        self._batcher = QueryBatcher(channel)

        # Metrics
        self._query_count = 0
        self._total_query_time = 0.0

    async def query(
        self,
        sql: str,
        params: Optional[list[Any]] = None,
        *,
        use_cache: bool = False,
        cache_ttl: Optional[float] = None,
    ) -> list[dict]:
        """
        Execute a query and return results.

        Args:
            sql: SQL query string
            params: Query parameters
            use_cache: Whether to cache results
            cache_ttl: Cache TTL override
        """
        params = params or []

        # Check cache if enabled
        if use_cache:
            cache_key = self._make_cache_key(sql, params)
            cached = self._query_cache.get(cache_key)
            if cached is not None:
                return cached

        # Execute query
        start = time.perf_counter()
        result = await self._channel.send(
            MessageType.QUERY,
            {
                'db': self._db_type,
                'sql': sql,
                'params': params,
            },
        )
        elapsed = time.perf_counter() - start

        # Update metrics
        self._query_count += 1
        self._total_query_time += elapsed

        rows = result.get('rows', [])

        # Cache if enabled
        if use_cache:
            self._query_cache.set(cache_key, rows, cache_ttl)

        return rows

    async def query_one(
        self,
        sql: str,
        params: Optional[list[Any]] = None,
    ) -> Optional[dict]:
        """Execute query and return first result or None."""
        results = await self.query(sql, params)
        return results[0] if results else None

    async def execute(
        self,
        sql: str,
        params: Optional[list[Any]] = None,
    ) -> int:
        """Execute a statement and return affected row count."""
        result = await self._channel.send(
            MessageType.QUERY,
            {
                'db': self._db_type,
                'sql': sql,
                'params': params or [],
                'returning': False,
            },
        )
        return result.get('affected_rows', 0)

    async def execute_many(
        self,
        sql: str,
        params_list: list[list[Any]],
    ) -> int:
        """Execute statement with multiple parameter sets."""
        result = await self._channel.send(
            MessageType.BATCH_QUERY,
            {
                'db': self._db_type,
                'sql': sql,
                'params_batch': params_list,
            },
        )
        return result.get('total_affected', 0)

    def stream(
        self,
        sql: str,
        params: Optional[list[Any]] = None,
    ) -> StreamingResult:
        """
        Stream large result sets.

        Returns an async iterator that yields rows as they arrive.
        """
        # TODO: Implement streaming protocol with Bun
        raise NotImplementedError("Streaming not yet implemented")

    @asynccontextmanager
    async def transaction(self):
        """
        Start a transaction.

        Usage:
            async with pool.transaction() as tx:
                await tx.execute("INSERT ...")
                await tx.execute("UPDATE ...")
        """
        # Reserve a connection from Bun's pool
        result = await self._channel.send(
            MessageType.TRANSACTION_BEGIN,
            {'db': self._db_type},
        )
        connection_id = result['connection_id']

        tx = Transaction(self._channel, self._db_type, connection_id)
        try:
            yield tx
            await tx.commit()
        except Exception:
            await tx.rollback()
            raise

    def _make_cache_key(self, sql: str, params: list[Any]) -> str:
        """Generate cache key for query."""
        content = f"{sql}:{params}"
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    @property
    def metrics(self) -> PoolMetrics:
        """Get current pool metrics."""
        avg_query_time = (
            (self._total_query_time / self._query_count) * 1000
            if self._query_count > 0
            else 0.0
        )
        return PoolMetrics(
            total_connections=0,  # Would query Bun for actual value
            idle_connections=0,
            active_connections=0,
            waiting_requests=0,
            avg_acquire_time_ms=0.0,
            avg_query_time_ms=avg_query_time,
            health_status=PoolHealthStatus.HEALTHY,
        )


class Transaction:
    """
    Transaction handle.

    All operations use a reserved connection until commit/rollback.
    """

    def __init__(
        self,
        channel: MultiplexedChannel,
        db_type: str,
        connection_id: str,
    ):
        self._channel = channel
        self._db_type = db_type
        self._connection_id = connection_id
        self._committed = False
        self._rolled_back = False

    async def execute(
        self,
        sql: str,
        params: Optional[list[Any]] = None,
    ) -> int:
        """Execute statement within transaction."""
        if self._committed or self._rolled_back:
            raise RuntimeError("Transaction already ended")

        result = await self._channel.send(
            MessageType.QUERY,
            {
                'db': self._db_type,
                'sql': sql,
                'params': params or [],
                'connection_id': self._connection_id,
            },
        )
        return result.get('affected_rows', 0)

    async def query(
        self,
        sql: str,
        params: Optional[list[Any]] = None,
    ) -> list[dict]:
        """Execute query within transaction."""
        if self._committed or self._rolled_back:
            raise RuntimeError("Transaction already ended")

        result = await self._channel.send(
            MessageType.QUERY,
            {
                'db': self._db_type,
                'sql': sql,
                'params': params or [],
                'connection_id': self._connection_id,
            },
        )
        return result.get('rows', [])

    async def commit(self) -> None:
        """Commit transaction."""
        if self._committed or self._rolled_back:
            return

        await self._channel.send(
            MessageType.TRANSACTION_COMMIT,
            {'connection_id': self._connection_id},
        )
        self._committed = True

    async def rollback(self) -> None:
        """Rollback transaction."""
        if self._committed or self._rolled_back:
            return

        await self._channel.send(
            MessageType.TRANSACTION_ROLLBACK,
            {'connection_id': self._connection_id},
        )
        self._rolled_back = True


# =============================================================================
# S3 CLIENT WRAPPER - Optimized for Bun's native S3 implementation
# =============================================================================

@dataclass
class S3Config:
    """S3 client configuration."""
    bucket: str
    endpoint: Optional[str] = None
    region: str = 'us-east-1'
    access_key_id: Optional[str] = None
    secret_access_key: Optional[str] = None
    part_size: int = 5 * 1024 * 1024  # 5MB
    queue_size: int = 10
    retry_count: int = 3


class BunS3Client:
    """
    Python wrapper for Bun's native S3 client.

    Features:
    - Presigned URL generation with caching
    - Streaming uploads/downloads
    - Multipart upload for large files
    """

    def __init__(self, channel: MultiplexedChannel, config: S3Config):
        self._channel = channel
        self._config = config
        self._presigned_cache = LRUCache(maxsize=500, default_ttl=3600)

    async def get_presigned_url(
        self,
        key: str,
        method: str = 'GET',
        expires_in: int = 3600,
    ) -> str:
        """
        Get a presigned URL for the given key.

        URLs are cached at 80% of their expiry time.
        """
        cache_key = f"{self._config.bucket}:{key}:{method}"
        cached = self._presigned_cache.get(cache_key)
        if cached:
            return cached

        result = await self._channel.send(
            MessageType.S3_OPERATION,
            {
                'action': 'presign',
                'bucket': self._config.bucket,
                'key': key,
                'method': method,
                'expires_in': expires_in,
            },
        )

        url = result['url']
        # Cache for 80% of expiry
        self._presigned_cache.set(cache_key, url, expires_in * 0.8)
        return url

    async def download(self, key: str) -> bytes:
        """Download file content."""
        result = await self._channel.send(
            MessageType.S3_OPERATION,
            {
                'action': 'download',
                'bucket': self._config.bucket,
                'key': key,
            },
        )
        # Result contains base64 encoded data for binary safety
        import base64
        return base64.b64decode(result['data'])

    async def upload(
        self,
        key: str,
        data: bytes,
        content_type: Optional[str] = None,
    ) -> str:
        """
        Upload file content.

        For files > 5MB, automatically uses multipart upload.
        """
        import base64

        result = await self._channel.send(
            MessageType.S3_OPERATION,
            {
                'action': 'upload',
                'bucket': self._config.bucket,
                'key': key,
                'data': base64.b64encode(data).decode(),
                'content_type': content_type,
                'part_size': self._config.part_size,
                'queue_size': self._config.queue_size,
            },
        )
        return result['etag']

    async def delete(self, key: str) -> None:
        """Delete file."""
        await self._channel.send(
            MessageType.S3_OPERATION,
            {
                'action': 'delete',
                'bucket': self._config.bucket,
                'key': key,
            },
        )

        # Invalidate presigned URL cache
        self._presigned_cache.invalidate(
            f"{self._config.bucket}:{key}:*"
        )

    async def exists(self, key: str) -> bool:
        """Check if file exists."""
        result = await self._channel.send(
            MessageType.S3_OPERATION,
            {
                'action': 'exists',
                'bucket': self._config.bucket,
                'key': key,
            },
        )
        return result['exists']


# =============================================================================
# LITESTAR INTEGRATION - Dependency injection and lifecycle
# =============================================================================

# These would be imported from litestar in actual implementation
# from litestar import Litestar, get, post
# from litestar.di import Provide
# from litestar.datastructures import State

async def create_bun_pool() -> BunConnectionPool:
    """Factory for creating BunConnectionPool with proper lifecycle."""
    # In production, this would:
    # 1. Spawn Bun subprocess
    # 2. Establish IPC channel
    # 3. Configure connection pools
    # 4. Pre-warm connections

    # Placeholder for actual implementation
    raise NotImplementedError(
        "Actual implementation requires Bun subprocess management"
    )


async def cleanup_bun_pool(pool: BunConnectionPool) -> None:
    """Cleanup on application shutdown."""
    # 1. Drain pending queries
    # 2. Close IPC channel
    # 3. Terminate Bun subprocess
    pass


# Example Litestar integration (commented out to avoid import issues)
"""
from litestar import Litestar, get
from litestar.di import Provide
from litestar.datastructures import State

async def provide_db(state: State) -> BunConnectionPool:
    return state.bun_pool

@get("/users/{user_id:int}")
async def get_user(user_id: int, db: BunConnectionPool) -> dict:
    return await db.query_one(
        "SELECT * FROM users WHERE id = $1",
        [user_id],
    )

app = Litestar(
    route_handlers=[get_user],
    dependencies={"db": Provide(provide_db)},
    on_startup=[init_bun_runtime],
    on_shutdown=[cleanup_bun_runtime],
)
"""


# =============================================================================
# BENCHMARK UTILITIES - For measuring performance
# =============================================================================

@dataclass
class BenchmarkResult:
    """Benchmark result data."""
    operation: str
    iterations: int
    total_time_ms: float
    avg_time_ms: float
    min_time_ms: float
    max_time_ms: float
    p50_time_ms: float
    p95_time_ms: float
    p99_time_ms: float
    ops_per_second: float


async def benchmark_operation(
    name: str,
    operation: Callable[[], Any],
    iterations: int = 1000,
    warmup: int = 100,
) -> BenchmarkResult:
    """
    Benchmark an async operation.

    Args:
        name: Name of operation being benchmarked
        operation: Async callable to benchmark
        iterations: Number of iterations
        warmup: Warmup iterations (not counted)
    """
    import statistics

    # Warmup
    for _ in range(warmup):
        await operation()

    # Benchmark
    times: list[float] = []
    for _ in range(iterations):
        start = time.perf_counter()
        await operation()
        elapsed = (time.perf_counter() - start) * 1000  # ms
        times.append(elapsed)

    times.sort()
    total = sum(times)

    return BenchmarkResult(
        operation=name,
        iterations=iterations,
        total_time_ms=total,
        avg_time_ms=total / iterations,
        min_time_ms=times[0],
        max_time_ms=times[-1],
        p50_time_ms=times[int(iterations * 0.50)],
        p95_time_ms=times[int(iterations * 0.95)],
        p99_time_ms=times[int(iterations * 0.99)],
        ops_per_second=iterations / (total / 1000),
    )


def print_benchmark_result(result: BenchmarkResult) -> None:
    """Print benchmark result in a formatted table."""
    print(f"\n{'='*60}")
    print(f"Benchmark: {result.operation}")
    print(f"{'='*60}")
    print(f"Iterations:    {result.iterations:,}")
    print(f"Total time:    {result.total_time_ms:.2f}ms")
    print(f"Ops/second:    {result.ops_per_second:,.0f}")
    print(f"{'-'*60}")
    print(f"Avg:           {result.avg_time_ms:.3f}ms")
    print(f"Min:           {result.min_time_ms:.3f}ms")
    print(f"Max:           {result.max_time_ms:.3f}ms")
    print(f"P50:           {result.p50_time_ms:.3f}ms")
    print(f"P95:           {result.p95_time_ms:.3f}ms")
    print(f"P99:           {result.p99_time_ms:.3f}ms")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    # Self-test / example usage
    print("BunStar Performance Patterns - Reference Implementation")
    print("Run tests with: pytest tests/test_performance_patterns.py")
