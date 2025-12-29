# ADR-002: Connection Pooling Strategy

**Status**: Proposed
**Date**: 2025-12-28
**Author**: Architect Agent
**Supersedes**: N/A

---

## Context

BunStar needs to manage database connections efficiently. Since actual connections are maintained by the Bun process, we need to decide how to handle connection pooling on the Python side.

### Problem Statement

Database connections are expensive resources. Proper pooling is essential for:
- Performance (connection reuse)
- Resource management (limit concurrent connections)
- Reliability (health checks, automatic recovery)

### Architectural Consideration

The connection lifecycle is split across two processes:

```
Python Process:
  - Logical connection management
  - Pool acquisition/release
  - Backpressure handling

Bun Process:
  - Physical connection maintenance
  - Query execution
  - Connection health
```

---

## Decision

**Implement a two-tier connection pool with logical pooling in Python and physical pooling in Bun.**

### Python-side Pool

```python
class ConnectionPool:
    """Manages logical connection slots."""

    def __init__(self, config: PoolConfig):
        self.size = config.pool_size
        self.max_overflow = config.pool_max_overflow
        self.timeout = config.pool_timeout

    async def acquire(self) -> Connection:
        """Acquire a logical connection slot."""
        # Wait for available slot
        # Return connection wrapper
        pass

    async def release(self, conn: Connection) -> None:
        """Release connection slot back to pool."""
        pass
```

### Bun-side Pool

```typescript
// Bun maintains actual database connections
class ConnectionManager {
  private pool: Map<string, Connection>;

  async getConnection(id: string): Connection {
    // Return existing or create new physical connection
  }

  async releaseConnection(id: string): void {
    // Return to Bun's internal pool
  }
}
```

### Synchronization Protocol

1. Python requests connection slot
2. Bun assigns/creates physical connection
3. Operations execute on assigned connection
4. Python releases slot
5. Bun may keep connection alive or close

---

## Pool Configuration

```python
@dataclass
class PoolConfig:
    # Core pool settings
    pool_size: int = 10          # Base pool size
    pool_min_size: int = 1       # Minimum connections to maintain
    pool_max_overflow: int = 5   # Additional connections under load

    # Timing
    pool_timeout: float = 30.0   # Seconds to wait for connection
    pool_recycle: int = 3600     # Seconds before recycling connection

    # Health
    pool_pre_ping: bool = True   # Ping before returning connection
```

### Recommended Configurations

| Workload | pool_size | max_overflow | timeout |
|----------|-----------|--------------|---------|
| Low traffic web | 5 | 5 | 30s |
| Medium traffic | 10 | 10 | 30s |
| High traffic | 20 | 20 | 15s |
| Background worker | 3 | 2 | 60s |
| Batch processing | 5 | 0 | 120s |

---

## Implementation Details

### Pool States

```
                    +-------------+
                    |   EMPTY     |
                    +------+------+
                           |
                    initialize()
                           |
                           v
+-------------+     +------+------+     +-------------+
|   DRAINING  |<----|   RUNNING   |---->|  EXHAUSTED  |
+------+------+     +------+------+     +------+------+
       |                   ^                   |
       |                   |                   |
       v                   +-------------------+
+------+------+                 release()
|   CLOSED    |
+-------------+
```

### Connection Lifecycle

```python
async with pool.acquire() as conn:
    # Connection is checked out
    result = await conn.query("SELECT 1")
    # Connection is automatically released
# Even on exception, connection is released
```

### Health Checks

```python
class ConnectionPool:
    async def _health_check(self, conn: Connection) -> bool:
        """Verify connection is usable."""
        try:
            await asyncio.wait_for(
                conn.ping(),
                timeout=self._config.pool_pre_ping_timeout
            )
            return True
        except Exception:
            return False

    async def _maintain_pool(self) -> None:
        """Background task for pool maintenance."""
        while not self._closed:
            await asyncio.sleep(self._config.pool_recycle / 4)
            await self._recycle_stale_connections()
            await self._ensure_min_connections()
```

### Backpressure Handling

When pool is exhausted:

1. **Wait with timeout**: Queue requests, fail after timeout
2. **Circuit breaker**: After N failures, fast-fail new requests
3. **Shed load**: Reject requests based on priority

```python
class BackpressureHandler:
    def __init__(self, max_waiting: int = 100):
        self.max_waiting = max_waiting
        self._waiting = 0

    async def wait_for_slot(self) -> bool:
        if self._waiting >= self.max_waiting:
            raise PoolExhaustedError("Too many waiting requests")
        self._waiting += 1
        try:
            return await self._wait()
        finally:
            self._waiting -= 1
```

---

## Consequences

### Positive

1. **Resource control**: Limits database connections
2. **Performance**: Connection reuse reduces overhead
3. **Reliability**: Health checks prevent using dead connections
4. **Observability**: Pool metrics for monitoring

### Negative

1. **Complexity**: Two-tier pool adds complexity
2. **Coordination**: Python and Bun must stay synchronized
3. **Memory**: Pool tracking has overhead

### Mitigations

1. **Simplify**: Start with Python-only logical pool
2. **Stateless**: Each request gets fresh Bun connection ID
3. **Lean**: Use slots pattern, not full connection objects

---

## Metrics

```python
@dataclass
class PoolMetrics:
    # Counters
    connections_acquired: int
    connections_released: int
    connections_created: int
    connections_recycled: int
    connections_failed: int

    # Gauges
    pool_size: int
    pool_available: int
    pool_in_use: int
    pool_waiting: int

    # Histograms
    acquire_time_seconds: list[float]
    hold_time_seconds: list[float]
```

---

## Validation Criteria

- [ ] Pool maintains min_size connections
- [ ] Pool never exceeds size + max_overflow
- [ ] Acquire times < 100ms under normal load
- [ ] Health checks detect dead connections
- [ ] Graceful degradation under exhaustion
- [ ] Clean shutdown releases all connections

---

## References

- [SQLAlchemy Pool Documentation](https://docs.sqlalchemy.org/en/20/core/pooling.html)
- [asyncpg Pool Implementation](https://github.com/MagicStack/asyncpg/blob/master/asyncpg/pool.py)
- [Connection Pool Patterns](https://martinfowler.com/articles/connection-pool.html)
