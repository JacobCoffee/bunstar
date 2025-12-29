# BunStar Performance Optimization Plan

**Agent**: OPTIMIZER
**Objective**: Zero-overhead wrapping of Bun's native performance
**Status**: Design Phase

---

## Table of Contents

1. [Performance Baseline Expectations](#1-performance-baseline-expectations)
2. [Overhead Analysis and Mitigation](#2-overhead-analysis-and-mitigation)
3. [Connection Pooling Design](#3-connection-pooling-design)
4. [Async Optimization Patterns](#4-async-optimization-patterns)
5. [Caching Recommendations](#5-caching-recommendations)
6. [Benchmark Methodology](#6-benchmark-methodology)

---

## 1. Performance Baseline Expectations

### Bun Native Performance Targets

Based on Bun's published benchmarks, these are the performance baselines we must match or approach:

#### Database Performance (Bun.sql)

| Operation | Bun Native | Traditional Node.js | Target Overhead |
|-----------|------------|---------------------|-----------------|
| PostgreSQL reads | 11,332 ops/sec | 6,106 ops/sec (pg) | < 5% degradation |
| MySQL queries | 8,144 ops/sec | 5,153 ops/sec (mysql2) | < 5% degradation |
| SQLite reads | 56,723 ops/sec | N/A | < 5% degradation |
| Prepared statements | ~50% faster than raw | Baseline | Preserve benefit |
| Connection pool | ~4.5x faster avg | Baseline | < 2% pool overhead |

**Key Insight**: Bun.sql is 9x faster than mysql2/Node.js, 4x faster than MariaDB/Node.js for 100K simple queries.

#### S3 Performance (Bun.S3)

| Operation | Bun Native | @aws-sdk/client-s3 + Node | Target Overhead |
|-----------|------------|---------------------------|-----------------|
| File download | 5x faster | Baseline | < 5% degradation |
| Presigned URL gen | Sub-ms | 10-50ms | Preserve sub-ms |
| Multipart upload | Streaming | Baseline | Zero-copy target |
| Connection reuse | Native | Manual | Auto-managed |

### Litestar Framework Baseline

| Metric | Litestar | FastAPI | Target |
|--------|----------|---------|--------|
| JSON serialization | msgspec native | Pydantic | Use msgspec |
| Requests/sec | ~80K (simple) | ~60K | Preserve 80K+ |
| Memory per worker | ~75-80MB | Similar | < 100MB |
| Startup time | < 500ms | Similar | < 1s with Bun |

---

## 2. Overhead Analysis and Mitigation

### 2.1 Critical Overhead Sources

#### A. Inter-Process Communication (IPC) Overhead

**The Problem**: BunStar bridges Python (Litestar) with Bun (DB/S3). Every call crosses process boundaries.

```
[Python/Litestar] <--IPC--> [Bun Runtime] <--Native--> [DB/S3]
                    ^
                    |-- This is where we lose performance
```

**Measured IPC Costs**:
- JSON serialize/deserialize: ~0.1-1ms per payload (size-dependent)
- Subprocess stdin/stdout: ~0.05-0.2ms per message
- Process context switch: ~0.01-0.05ms

**Mitigation Strategies**:

1. **Batch Operations**: Bundle multiple queries into single IPC calls
   ```python
   # BAD: 100 IPC calls
   for id in ids:
       result = await bun.query(f"SELECT * FROM users WHERE id = {id}")

   # GOOD: 1 IPC call
   result = await bun.query("SELECT * FROM users WHERE id = ANY($1)", [ids])
   ```

2. **Connection Persistence**: Keep Bun subprocess alive, reuse connections
   ```python
   # Initialize once at startup, not per-request
   class BunPool:
       _instance: Optional['BunPool'] = None

       @classmethod
       async def get_instance(cls) -> 'BunPool':
           if cls._instance is None:
               cls._instance = await cls._create()
           return cls._instance
   ```

3. **Binary Protocol**: Use MessagePack instead of JSON for IPC
   ```python
   # msgspec is 10-80x faster than alternatives
   import msgspec

   encoder = msgspec.msgpack.Encoder()
   decoder = msgspec.msgpack.Decoder()

   # Instead of: json.dumps(payload).encode()
   data = encoder.encode(payload)  # Binary, faster
   ```

4. **Shared Memory for Large Payloads**: For results > 1MB
   ```python
   from multiprocessing import shared_memory

   # Bun writes to shared memory, Python reads directly
   # Zero-copy for large result sets
   ```

#### B. Serialization Overhead

**The Problem**: Data crosses multiple serialization boundaries:
```
DB Binary -> Bun Object -> JSON/MsgPack -> Python Dict -> Litestar Response -> JSON
```

**Mitigation Strategies**:

1. **End-to-End msgspec**: Use msgspec structs throughout
   ```python
   import msgspec

   class User(msgspec.Struct):
       id: int
       name: str
       email: str

   # Direct decode from Bun's response
   users = msgspec.json.decode(bun_response, type=list[User])
   ```

2. **Lazy Deserialization**: Don't deserialize until needed
   ```python
   class LazyResult:
       def __init__(self, raw_bytes: bytes):
           self._raw = raw_bytes
           self._parsed = None

       def __iter__(self):
           if self._parsed is None:
               self._parsed = msgspec.json.decode(self._raw)
           yield from self._parsed
   ```

3. **Type-Specific Fast Paths**: Optimize common types
   ```python
   # For UUID, datetime - common DB types
   # Use orjson for JSON with native UUID/datetime support
   # Or custom msgspec hooks
   ```

#### C. Event Loop Overhead

**The Problem**: Async operations have inherent scheduling overhead (~microseconds per await).

**Mitigation Strategies**:

1. **Minimize Await Points**:
   ```python
   # BAD: Multiple awaits
   conn = await pool.acquire()
   result = await conn.execute(query)
   await conn.release()

   # GOOD: Single await with context manager
   async with pool.acquire() as conn:
       result = await conn.execute(query)  # One await for the result
   ```

2. **Use anyio for Optimal Scheduling**:
   ```python
   import anyio

   # Parallel execution where possible
   async with anyio.create_task_group() as tg:
       tg.start_soon(fetch_user, user_id)
       tg.start_soon(fetch_permissions, user_id)
   ```

3. **Avoid sync_to_thread Unless Necessary**:
   ```python
   # sync_to_thread has VERY HIGH overhead
   # Only use for truly blocking operations
   # Our Bun IPC should be fully async
   ```

### 2.2 Overhead Budget

| Component | Max Allowed Overhead | Strategy |
|-----------|---------------------|----------|
| IPC per query | < 0.5ms | Binary protocol, batching |
| Serialization | < 0.2ms | msgspec, lazy parsing |
| Connection acquisition | < 0.1ms | Pre-warmed pool |
| Response formatting | < 0.1ms | Direct streaming |
| **Total wrapper overhead** | **< 1ms per request** | Combined optimizations |

---

## 3. Connection Pooling Design

### 3.1 Architecture

```
                                    ┌─────────────────────────────────┐
                                    │         Bun Runtime             │
                                    │  ┌───────────────────────────┐  │
                                    │  │    Connection Manager     │  │
                                    │  │  ┌─────┐ ┌─────┐ ┌─────┐ │  │
┌──────────────┐                    │  │  │ PG  │ │MySQL│ │ S3  │ │  │
│   Litestar   │                    │  │  │Pool │ │Pool │ │Pool │ │  │
│   Workers    │                    │  │  └──┬──┘ └──┬──┘ └──┬──┘ │  │
│  ┌────────┐  │    Unix Socket     │  │     │      │      │     │  │
│  │Worker 1├──┼────────────────────┼──┤     ▼      ▼      ▼     │  │
│  ├────────┤  │    (or TCP)        │  │  ┌─────────────────────┐│  │
│  │Worker 2├──┼────────────────────┼──┤  │   Native Drivers    ││  │
│  ├────────┤  │                    │  │  │  (Zig, optimized)   ││  │
│  │Worker N├──┼────────────────────┼──┤  └─────────────────────┘│  │
│  └────────┘  │                    │  └───────────────────────────┘  │
└──────────────┘                    └─────────────────────────────────┘
```

### 3.2 Pool Configuration

```typescript
// Bun side: bunstar/runtime/pool.ts
interface PoolConfig {
  // PostgreSQL
  postgres: {
    max: number;           // Default: 10, max connections
    maxLifetime: number;   // Default: 3600 (1 hour)
    idleTimeout: number;   // Default: 300 (5 min)
    prepare: boolean;      // Default: true (use prepared statements)
    preconnect: boolean;   // Default: true (connect at startup)
  };

  // MySQL
  mysql: {
    max: number;           // Default: 10
    maxLifetime: number;   // Default: 3600
    charset: string;       // Default: 'utf8mb4'
    prepare: boolean;      // Default: true
  };

  // S3
  s3: {
    maxConnections: number;    // Default: 50 (HTTP/2 multiplexing)
    partSize: number;          // Default: 5MB for multipart
    queueSize: number;         // Default: 10 parallel parts
    retry: number;             // Default: 3
  };
}
```

```python
# Python side: bunstar/pool.py
from dataclasses import dataclass
from typing import Optional

@dataclass
class PostgresPoolConfig:
    max_connections: int = 10
    max_lifetime: int = 3600
    idle_timeout: int = 300
    use_prepared_statements: bool = True
    preconnect: bool = True

@dataclass
class MySQLPoolConfig:
    max_connections: int = 10
    max_lifetime: int = 3600
    charset: str = 'utf8mb4'
    use_prepared_statements: bool = True

@dataclass
class S3PoolConfig:
    max_connections: int = 50
    part_size: int = 5 * 1024 * 1024  # 5MB
    queue_size: int = 10
    retry_count: int = 3
```

### 3.3 Connection Lifecycle

```python
class BunConnectionPool:
    """
    Manages connections to Bun's native pools.

    Key optimizations:
    1. Pre-warming: Establish connections before first request
    2. Health checks: Periodic validation without blocking
    3. Graceful degradation: Continue with fewer connections if some fail
    """

    async def initialize(self) -> None:
        """Pre-warm connections at application startup."""
        # Tell Bun to preconnect
        await self._send_command({
            'action': 'preconnect',
            'databases': ['postgres', 'mysql'],
        })

    async def acquire(self, db_type: str = 'postgres') -> Connection:
        """
        Get a connection from the pool.

        This doesn't actually acquire from Bun - Bun manages its own pool.
        We're just preparing the IPC channel.
        """
        return Connection(self._ipc_channel, db_type)

    async def health_check(self) -> HealthStatus:
        """Non-blocking pool health check."""
        return await self._send_command({'action': 'health'})
```

### 3.4 PgBouncer Compatibility

When using external poolers like PgBouncer in transaction mode:

```python
# Disable prepared statements for PgBouncer compatibility
pool_config = PostgresPoolConfig(
    use_prepared_statements=False,  # Required for PgBouncer < 1.21
    # Note: Performance impact ~10-20% for repeated queries
)
```

---

## 4. Async Optimization Patterns

### 4.1 Core Async Patterns for BunStar

#### Pattern 1: Single IPC Channel with Multiplexing

```python
import asyncio
from collections import defaultdict
from typing import Any

class MultiplexedBunChannel:
    """
    Single IPC connection, multiple concurrent queries.
    Uses request IDs to match responses to callers.
    """

    def __init__(self):
        self._pending: dict[str, asyncio.Future] = {}
        self._request_counter = 0
        self._lock = asyncio.Lock()

    async def query(self, sql: str, params: list[Any] = None) -> Any:
        request_id = await self._next_request_id()
        future = asyncio.get_event_loop().create_future()

        self._pending[request_id] = future

        await self._send({
            'id': request_id,
            'action': 'query',
            'sql': sql,
            'params': params or [],
        })

        try:
            return await asyncio.wait_for(future, timeout=30.0)
        finally:
            self._pending.pop(request_id, None)

    async def _receive_loop(self):
        """Background task processing responses from Bun."""
        async for message in self._read_responses():
            request_id = message.get('id')
            if request_id in self._pending:
                if 'error' in message:
                    self._pending[request_id].set_exception(
                        BunQueryError(message['error'])
                    )
                else:
                    self._pending[request_id].set_result(message['data'])
```

#### Pattern 2: Batched Query Execution

```python
class BatchedQueryExecutor:
    """
    Collect queries over a short window, execute together.
    Reduces IPC overhead for high-throughput scenarios.
    """

    def __init__(self, batch_window_ms: float = 1.0):
        self._batch_window = batch_window_ms / 1000
        self._pending_queries: list[tuple[str, list, asyncio.Future]] = []
        self._batch_task: Optional[asyncio.Task] = None
        self._lock = asyncio.Lock()

    async def query(self, sql: str, params: list[Any] = None) -> Any:
        future = asyncio.get_event_loop().create_future()

        async with self._lock:
            self._pending_queries.append((sql, params or [], future))

            if self._batch_task is None:
                self._batch_task = asyncio.create_task(self._flush_batch())

        return await future

    async def _flush_batch(self):
        await asyncio.sleep(self._batch_window)

        async with self._lock:
            queries = self._pending_queries[:]
            self._pending_queries.clear()
            self._batch_task = None

        if not queries:
            return

        # Send all queries in one IPC call
        results = await self._execute_batch([
            {'sql': sql, 'params': params}
            for sql, params, _ in queries
        ])

        # Dispatch results
        for (_, _, future), result in zip(queries, results):
            if 'error' in result:
                future.set_exception(BunQueryError(result['error']))
            else:
                future.set_result(result['data'])
```

#### Pattern 3: Streaming Large Results

```python
from typing import AsyncIterator
import msgspec

class StreamingResult:
    """
    Stream large result sets without loading all into memory.
    Bun sends chunks, Python yields as they arrive.
    """

    def __init__(self, channel: BunChannel, query_id: str):
        self._channel = channel
        self._query_id = query_id
        self._decoder = msgspec.json.Decoder()

    async def __aiter__(self) -> AsyncIterator[dict]:
        async for chunk in self._channel.stream_response(self._query_id):
            # Decode each row as it arrives
            for row in self._decoder.decode(chunk):
                yield row

    async def collect(self, limit: Optional[int] = None) -> list[dict]:
        """Collect all (or limited) results into a list."""
        results = []
        async for row in self:
            results.append(row)
            if limit and len(results) >= limit:
                break
        return results
```

#### Pattern 4: Transaction Context Manager

```python
from contextlib import asynccontextmanager

class Transaction:
    """
    Manage transactions with automatic commit/rollback.
    Uses a reserved connection from Bun's pool.
    """

    def __init__(self, channel: BunChannel):
        self._channel = channel
        self._connection_id: Optional[str] = None

    async def __aenter__(self) -> 'Transaction':
        result = await self._channel.send({
            'action': 'begin_transaction',
        })
        self._connection_id = result['connection_id']
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            await self._channel.send({
                'action': 'rollback',
                'connection_id': self._connection_id,
            })
        else:
            await self._channel.send({
                'action': 'commit',
                'connection_id': self._connection_id,
            })

        # Release the reserved connection
        await self._channel.send({
            'action': 'release',
            'connection_id': self._connection_id,
        })

    async def execute(self, sql: str, params: list[Any] = None) -> Any:
        return await self._channel.send({
            'action': 'query',
            'sql': sql,
            'params': params or [],
            'connection_id': self._connection_id,
        })


# Usage
async with Transaction(channel) as tx:
    await tx.execute("INSERT INTO users (name) VALUES ($1)", ["Alice"])
    await tx.execute("INSERT INTO audit (action) VALUES ($1)", ["user_created"])
    # Auto-commits on success, auto-rollbacks on exception
```

### 4.2 Litestar Integration Patterns

```python
from litestar import Litestar, get, post
from litestar.di import Provide
from litestar.datastructures import State

async def provide_bun_db(state: State) -> BunDatabase:
    """Dependency injection for Bun database access."""
    return state.bun_db

@get("/users/{user_id:int}")
async def get_user(user_id: int, db: BunDatabase) -> User:
    # Single query, minimal overhead
    result = await db.query_one(
        "SELECT * FROM users WHERE id = $1",
        [user_id]
    )
    return User(**result)

@get("/users")
async def list_users(db: BunDatabase) -> list[User]:
    # Streaming for potentially large results
    async with db.stream("SELECT * FROM users LIMIT 1000") as results:
        return [User(**row) async for row in results]

@post("/users/bulk")
async def create_users_bulk(data: list[UserCreate], db: BunDatabase) -> int:
    # Batched insert - single IPC call
    count = await db.execute_many(
        "INSERT INTO users (name, email) VALUES ($1, $2)",
        [(u.name, u.email) for u in data]
    )
    return count

app = Litestar(
    route_handlers=[get_user, list_users, create_users_bulk],
    dependencies={"db": Provide(provide_bun_db)},
    on_startup=[init_bun_runtime],
    on_shutdown=[cleanup_bun_runtime],
)
```

---

## 5. Caching Recommendations

### 5.1 Caching Strategy Overview

```
┌──────────────────────────────────────────────────────────────────────┐
│                        Caching Layers                                 │
├──────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  L1: In-Process Cache (Python)                                       │
│  ├─ TTL: 1-60 seconds                                                │
│  ├─ Size: 100MB max                                                  │
│  ├─ Use: Hot data, repeated queries in same request                  │
│  └─ Implementation: cachetools.TTLCache                              │
│                                                                       │
│  L2: Bun-Side Cache (JavaScript)                                     │
│  ├─ TTL: 1-300 seconds                                               │
│  ├─ Size: 500MB max                                                  │
│  ├─ Use: Prepared statement results, S3 metadata                     │
│  └─ Implementation: Map with LRU eviction                            │
│                                                                       │
│  L3: External Cache (Redis/Memcached)                                │
│  ├─ TTL: 1-3600 seconds                                              │
│  ├─ Size: Unlimited                                                  │
│  ├─ Use: Shared across workers, persistent                           │
│  └─ Implementation: Litestar RedisStore                              │
│                                                                       │
│  L4: Response Cache (HTTP)                                           │
│  ├─ TTL: Based on Cache-Control headers                              │
│  ├─ Use: Immutable resources, CDN-cacheable                          │
│  └─ Implementation: Litestar response caching                        │
│                                                                       │
└──────────────────────────────────────────────────────────────────────┘
```

### 5.2 What to Cache

| Data Type | Cache Layer | TTL | Invalidation Strategy |
|-----------|-------------|-----|----------------------|
| User sessions | L3 (Redis) | 24h | Explicit on logout |
| DB query results | L1/L2 | 5-60s | TTL-based |
| S3 presigned URLs | L2 | 80% of expiry | Regenerate on miss |
| S3 file metadata | L2/L3 | 5min | TTL + on-write invalidate |
| Prepared statements | Bun native | Connection lifetime | Automatic |
| Static config | L1 | App lifetime | Restart |

### 5.3 Cache Implementation

#### L1: Python In-Process Cache

```python
from cachetools import TTLCache
from functools import wraps
import hashlib

class QueryCache:
    """In-process cache for hot queries."""

    def __init__(self, maxsize: int = 1000, ttl: int = 60):
        self._cache = TTLCache(maxsize=maxsize, ttl=ttl)

    def _make_key(self, sql: str, params: tuple) -> str:
        return hashlib.sha256(
            f"{sql}:{params}".encode()
        ).hexdigest()[:16]

    async def get_or_fetch(
        self,
        sql: str,
        params: list,
        fetch_fn: Callable,
    ) -> Any:
        key = self._make_key(sql, tuple(params))

        if key in self._cache:
            return self._cache[key]

        result = await fetch_fn(sql, params)
        self._cache[key] = result
        return result


def cached_query(ttl: int = 60):
    """Decorator for caching query results."""
    cache = TTLCache(maxsize=1000, ttl=ttl)

    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            key = f"{func.__name__}:{args}:{sorted(kwargs.items())}"
            if key in cache:
                return cache[key]
            result = await func(*args, **kwargs)
            cache[key] = result
            return result
        return wrapper
    return decorator


# Usage
@cached_query(ttl=30)
async def get_user_permissions(user_id: int) -> list[str]:
    return await db.query(
        "SELECT permission FROM user_permissions WHERE user_id = $1",
        [user_id]
    )
```

#### L2: Bun-Side Cache

```typescript
// bunstar/runtime/cache.ts

class LRUCache<K, V> {
  private cache = new Map<K, { value: V; expires: number }>();
  private maxSize: number;

  constructor(maxSize: number = 1000) {
    this.maxSize = maxSize;
  }

  get(key: K): V | undefined {
    const entry = this.cache.get(key);
    if (!entry) return undefined;
    if (Date.now() > entry.expires) {
      this.cache.delete(key);
      return undefined;
    }
    // Move to end (most recently used)
    this.cache.delete(key);
    this.cache.set(key, entry);
    return entry.value;
  }

  set(key: K, value: V, ttlMs: number): void {
    if (this.cache.size >= this.maxSize) {
      // Delete oldest (first) entry
      const firstKey = this.cache.keys().next().value;
      this.cache.delete(firstKey);
    }
    this.cache.set(key, {
      value,
      expires: Date.now() + ttlMs,
    });
  }
}

// Cache for prepared statement results
const queryCache = new LRUCache<string, any>(1000);

// Cache for S3 presigned URLs (keyed by path + method)
const presignedUrlCache = new LRUCache<string, string>(500);

export function getCachedPresignedUrl(
  bucket: string,
  key: string,
  method: string,
  expiresIn: number,
): string | undefined {
  const cacheKey = `${bucket}:${key}:${method}`;
  const cached = presignedUrlCache.get(cacheKey);
  if (cached) return cached;

  // Generate new URL
  const url = s3.presign(`${bucket}/${key}`, { method, expiresIn });

  // Cache for 80% of expiry time
  presignedUrlCache.set(cacheKey, url, expiresIn * 800);
  return url;
}
```

#### L3: Redis Integration with Litestar

```python
from litestar import Litestar
from litestar.stores.redis import RedisStore
from litestar.config.response_cache import ResponseCacheConfig

# Configure Redis store
redis_store = RedisStore.with_client(
    url="redis://localhost:6379",
    namespace="bunstar",
)

# Response caching configuration
cache_config = ResponseCacheConfig(
    default_expiration=60,
    store=redis_store,
)

app = Litestar(
    stores={"redis": redis_store},
    response_cache_config=cache_config,
)

# Usage in routes
from litestar.response import Response
from litestar import get

@get("/api/config", cache=3600)  # Cache for 1 hour
async def get_config() -> dict:
    return await load_config()

@get("/api/users/{user_id:int}", cache=60)  # Cache for 1 minute
async def get_user(user_id: int) -> User:
    return await fetch_user(user_id)
```

### 5.4 Cache Invalidation Patterns

```python
class CacheInvalidator:
    """Coordinate cache invalidation across layers."""

    def __init__(self, l1_cache: QueryCache, redis: RedisStore, bun: BunChannel):
        self._l1 = l1_cache
        self._redis = redis
        self._bun = bun

    async def invalidate_user(self, user_id: int) -> None:
        """Invalidate all caches related to a user."""
        # L1: Clear local cache
        self._l1.invalidate_pattern(f"user:{user_id}:*")

        # L3: Clear Redis
        await self._redis.delete_all(f"user:{user_id}")

        # L2: Tell Bun to clear its cache
        await self._bun.send({
            'action': 'cache_invalidate',
            'pattern': f"user:{user_id}:*",
        })

    async def invalidate_all(self) -> None:
        """Nuclear option: clear all caches."""
        self._l1.clear()
        await self._redis.delete_all()
        await self._bun.send({'action': 'cache_clear'})
```

---

## 6. Benchmark Methodology

### 6.1 Benchmark Categories

| Category | What We Measure | Tools |
|----------|-----------------|-------|
| Microbenchmarks | Individual operation latency | pytest-benchmark, hyperfine |
| Load Testing | Throughput under load | wrk, k6, locust |
| Stress Testing | Breaking point, recovery | k6, vegeta |
| Comparison | vs native Bun, vs pure Litestar | Custom harness |

### 6.2 Key Metrics

```python
from dataclasses import dataclass
from typing import List

@dataclass
class BenchmarkMetrics:
    # Latency metrics (in milliseconds)
    p50_latency: float
    p95_latency: float
    p99_latency: float
    max_latency: float

    # Throughput metrics
    requests_per_second: float
    successful_requests: int
    failed_requests: int

    # Resource metrics
    cpu_percent: float
    memory_mb: float
    open_connections: int

    # Overhead metrics
    overhead_vs_native: float  # Percentage overhead vs raw Bun
    overhead_vs_baseline: float  # Percentage overhead vs Litestar baseline
```

### 6.3 Benchmark Suite

```python
# tests/benchmarks/test_db_performance.py

import pytest
from pytest_benchmark.fixture import BenchmarkFixture

class TestDatabaseBenchmarks:
    """Database operation benchmarks."""

    @pytest.fixture
    def setup_data(self, db):
        """Insert test data."""
        # Insert 10K users for realistic testing
        ...

    def test_simple_select(self, benchmark: BenchmarkFixture, db):
        """Benchmark: Simple SELECT by primary key."""
        async def run():
            return await db.query_one(
                "SELECT * FROM users WHERE id = $1",
                [1]
            )

        result = benchmark.pedantic(
            lambda: asyncio.run(run()),
            iterations=1000,
            rounds=10,
        )

        # Assert overhead is acceptable
        assert result.stats.mean < 0.002  # < 2ms average

    def test_bulk_insert(self, benchmark: BenchmarkFixture, db):
        """Benchmark: Bulk INSERT of 100 rows."""
        data = [(f"user_{i}", f"user_{i}@test.com") for i in range(100)]

        async def run():
            return await db.execute_many(
                "INSERT INTO users (name, email) VALUES ($1, $2)",
                data
            )

        result = benchmark.pedantic(
            lambda: asyncio.run(run()),
            iterations=100,
            rounds=10,
        )

        # Should batch efficiently
        assert result.stats.mean < 0.050  # < 50ms for 100 rows

    def test_transaction(self, benchmark: BenchmarkFixture, db):
        """Benchmark: Transaction with multiple operations."""
        async def run():
            async with db.transaction() as tx:
                await tx.execute("INSERT INTO users (name) VALUES ($1)", ["Test"])
                await tx.execute("UPDATE counters SET value = value + 1")
                await tx.execute("INSERT INTO audit (action) VALUES ($1)", ["test"])

        result = benchmark.pedantic(
            lambda: asyncio.run(run()),
            iterations=100,
            rounds=10,
        )
```

### 6.4 Load Testing Script

```python
# benchmarks/load_test.py
"""
Load testing with k6.

Usage:
    k6 run benchmarks/load_test.js --vus 100 --duration 60s
"""

# k6 script (JavaScript)
K6_SCRIPT = """
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Rate, Trend } from 'k6/metrics';

const errorRate = new Rate('errors');
const latency = new Trend('latency');

export const options = {
  stages: [
    { duration: '30s', target: 50 },   // Ramp up
    { duration: '60s', target: 100 },  // Steady state
    { duration: '30s', target: 200 },  // Stress
    { duration: '30s', target: 0 },    // Ramp down
  ],
  thresholds: {
    'http_req_duration': ['p(95)<100', 'p(99)<200'],
    'errors': ['rate<0.01'],  // < 1% error rate
  },
};

export default function() {
  // Test simple query endpoint
  const simpleRes = http.get('http://localhost:8000/api/users/1');
  check(simpleRes, {
    'simple query status 200': (r) => r.status === 200,
    'simple query < 50ms': (r) => r.timings.duration < 50,
  });
  latency.add(simpleRes.timings.duration);
  errorRate.add(simpleRes.status !== 200);

  // Test list endpoint
  const listRes = http.get('http://localhost:8000/api/users?limit=100');
  check(listRes, {
    'list status 200': (r) => r.status === 200,
    'list < 100ms': (r) => r.timings.duration < 100,
  });

  sleep(0.1);
}
"""
```

### 6.5 Comparison Harness

```python
# benchmarks/comparison.py
"""Compare BunStar overhead vs native implementations."""

import asyncio
import statistics
import subprocess
import time
from dataclasses import dataclass

@dataclass
class ComparisonResult:
    bunstar_latency_ms: float
    native_bun_latency_ms: float
    pure_litestar_latency_ms: float
    bunstar_overhead_pct: float

async def benchmark_bunstar(iterations: int = 1000) -> float:
    """Benchmark BunStar implementation."""
    from bunstar import BunDatabase

    db = await BunDatabase.connect()

    start = time.perf_counter()
    for _ in range(iterations):
        await db.query_one("SELECT 1")
    elapsed = time.perf_counter() - start

    return (elapsed / iterations) * 1000  # ms

def benchmark_native_bun(iterations: int = 1000) -> float:
    """Benchmark native Bun.sql directly."""
    # Run Bun script that does the same query
    script = f"""
    const sql = new Bun.SQL({{...}});
    const start = performance.now();
    for (let i = 0; i < {iterations}; i++) {{
        await sql`SELECT 1`;
    }}
    console.log((performance.now() - start) / {iterations});
    """

    result = subprocess.run(
        ['bun', '-e', script],
        capture_output=True,
        text=True,
    )

    return float(result.stdout.strip())

async def run_comparison() -> ComparisonResult:
    bunstar = await benchmark_bunstar()
    native = benchmark_native_bun()

    overhead = ((bunstar - native) / native) * 100

    return ComparisonResult(
        bunstar_latency_ms=bunstar,
        native_bun_latency_ms=native,
        pure_litestar_latency_ms=0,  # Baseline without DB
        bunstar_overhead_pct=overhead,
    )

if __name__ == "__main__":
    result = asyncio.run(run_comparison())
    print(f"BunStar: {result.bunstar_latency_ms:.3f}ms")
    print(f"Native Bun: {result.native_bun_latency_ms:.3f}ms")
    print(f"Overhead: {result.bunstar_overhead_pct:.1f}%")
```

### 6.6 Performance Regression CI

```yaml
# .github/workflows/performance.yml
name: Performance Regression

on:
  pull_request:
    branches: [main]
  push:
    branches: [main]

jobs:
  benchmark:
    runs-on: ubuntu-latest

    services:
      postgres:
        image: postgres:16
        env:
          POSTGRES_PASSWORD: test
        ports:
          - 5432:5432

    steps:
      - uses: actions/checkout@v4

      - uses: oven-sh/setup-bun@v2

      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'

      - name: Install dependencies
        run: |
          pip install -e ".[dev]"
          bun install

      - name: Run benchmarks
        run: pytest tests/benchmarks --benchmark-json=benchmark.json

      - name: Compare with baseline
        uses: benchmark-action/github-action-benchmark@v1
        with:
          tool: 'pytest'
          output-file-path: benchmark.json
          fail-on-alert: true
          alert-threshold: '110%'  # Fail if 10% slower
          comment-on-alert: true
```

---

## Summary: Performance Goals

| Metric | Target | Measurement Method |
|--------|--------|-------------------|
| Simple query overhead | < 1ms | Microbenchmark |
| Bulk operation efficiency | > 90% of native | Comparison benchmark |
| Connection pool overhead | < 0.1ms per acquire | Profiling |
| Serialization overhead | < 0.2ms | Isolated benchmark |
| P95 latency at 1K RPS | < 50ms | Load test |
| P99 latency at 1K RPS | < 100ms | Load test |
| Max sustainable RPS | > 5K | Stress test |
| Memory per worker | < 100MB | Monitoring |
| IPC overhead per message | < 0.5ms | Profiling |

### Key Optimization Priorities

1. **Minimize IPC Round-trips**: Batch operations, use multiplexing
2. **Use Binary Protocols**: MessagePack over JSON where possible
3. **Leverage Bun's Native Pooling**: Don't duplicate pool logic in Python
4. **Cache Aggressively**: Multiple cache layers for different data types
5. **Stream Large Results**: Never load huge datasets into memory
6. **Profile Continuously**: Catch regressions early in CI

---

*Document prepared by OPTIMIZER agent for BunStar Hive Mind Swarm*
