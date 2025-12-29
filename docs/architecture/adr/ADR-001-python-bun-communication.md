# ADR-001: Python-Bun Communication Strategy

**Status**: Proposed
**Date**: 2025-12-28
**Author**: Architect Agent
**Supersedes**: N/A

---

## Context

BunStar wraps Bun's native high-performance database (MySQL, PostgreSQL) and S3 clients for use in Python/Litestar applications. A critical architectural decision is how Python communicates with Bun runtime.

### Problem Statement

Bun runs as a JavaScript/TypeScript runtime, while our application is Python/Litestar. We need an efficient, reliable, and maintainable communication mechanism between these two processes.

### Constraints

1. Must support async operations (Python asyncio)
2. Must minimize latency overhead (target: < 2ms per operation)
3. Must be cross-platform (Linux, macOS, Windows)
4. Must support binary data transfer (for S3 operations)
5. Should not require complex native build toolchains

### Options Considered

#### Option A: Subprocess with Unix Socket IPC

```
Python Process <---> Unix Socket <---> Bun Process (long-running)
                     (MessagePack)
```

**Pros**:
- No native compilation required
- Cross-platform (Unix sockets on Linux/macOS, Named Pipes on Windows)
- Bun process persists, avoiding startup overhead
- MessagePack provides efficient binary serialization
- Easy to debug and test

**Cons**:
- Serialization overhead (~0.5-1ms per operation)
- Process management complexity
- Additional failure modes (process crashes)

#### Option B: Native FFI via PyO3/Rust Bridge

```
Python Process <---> PyO3 Extension <---> Bun FFI
```

**Pros**:
- Zero-copy potential for large data
- Minimal overhead (~0.1ms)
- Single process model

**Cons**:
- Requires Rust toolchain for building
- Complex cross-platform builds
- Harder to debug
- Bun FFI is still maturing

#### Option C: HTTP/REST Communication

```
Python Process <---> HTTP <---> Bun HTTP Server
```

**Pros**:
- Very simple to implement
- Standard protocols
- Easy debugging with existing tools

**Cons**:
- Highest latency (~5-10ms overhead)
- HTTP parsing overhead
- Not suitable for high-throughput

#### Option D: gRPC Communication

```
Python Process <---> gRPC <---> Bun gRPC Server
```

**Pros**:
- Efficient binary protocol
- Streaming support
- Code generation

**Cons**:
- Additional dependencies
- More complex setup
- Overkill for local IPC

---

## Decision

**We will use Option A: Subprocess with Unix Socket IPC using MessagePack serialization.**

### Rationale

1. **Performance is acceptable**: For database and S3 operations (IO-bound), the 1-2ms serialization overhead is negligible compared to network latency to actual services.

2. **Deployment simplicity**: Pure Python package with no native build requirements. Users only need Bun installed.

3. **Development velocity**: Easier to implement, test, and debug than native FFI.

4. **Stability**: Mature technologies (Unix sockets, MessagePack) with well-understood failure modes.

5. **Future migration path**: If performance becomes critical, we can migrate to FFI without changing the public API.

---

## Implementation Details

### IPC Protocol

```
Request Frame:
+----------+----------+------------------+
| Length   | MsgType  | MessagePack Body |
| (4 bytes)| (1 byte) | (variable)       |
+----------+----------+------------------+

Response Frame:
+----------+----------+------------------+
| Length   | Status   | MessagePack Body |
| (4 bytes)| (1 byte) | (variable)       |
+----------+----------+------------------+
```

### Message Types

| Type | Value | Description |
|------|-------|-------------|
| QUERY | 0x01 | Execute SQL query |
| EXECUTE | 0x02 | Execute SQL (no result) |
| TRANSACTION_BEGIN | 0x03 | Start transaction |
| TRANSACTION_COMMIT | 0x04 | Commit transaction |
| TRANSACTION_ROLLBACK | 0x05 | Rollback transaction |
| S3_GET | 0x10 | Get S3 object |
| S3_PUT | 0x11 | Put S3 object |
| S3_DELETE | 0x12 | Delete S3 object |
| S3_LIST | 0x13 | List S3 objects |
| S3_PRESIGN | 0x14 | Generate presigned URL |
| PING | 0xFE | Health check |
| CLOSE | 0xFF | Shutdown |

### Status Codes

| Status | Value | Description |
|--------|-------|-------------|
| OK | 0x00 | Success |
| ERROR | 0x01 | General error |
| NOT_FOUND | 0x02 | Resource not found |
| TIMEOUT | 0x03 | Operation timeout |
| INVALID | 0x04 | Invalid request |

### Bun Process Management

```python
class BunRuntime:
    """Manages the Bun subprocess lifecycle."""

    async def start(self) -> None:
        """Start the Bun process and establish IPC."""
        self._process = await asyncio.create_subprocess_exec(
            self._bun_executable,
            self._worker_script,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await self._connect_socket()

    async def send(self, msg_type: int, payload: dict) -> dict:
        """Send request and wait for response."""
        frame = self._encode_frame(msg_type, payload)
        await self._socket.send(frame)
        response = await self._socket.recv()
        return self._decode_frame(response)
```

---

## Consequences

### Positive

1. **Simple deployment**: `pip install bunstar` + Bun installation
2. **Easy debugging**: Can inspect IPC with standard tools
3. **Process isolation**: Bun crashes don't take down Python
4. **Hot restart**: Can restart Bun without restarting Python app

### Negative

1. **Latency overhead**: ~1-2ms per operation for serialization
2. **Process management**: Need to handle Bun process lifecycle
3. **Resource usage**: Two processes instead of one
4. **Failure modes**: Need to handle process crashes gracefully

### Mitigations

1. **Latency**: Batch operations where possible; pipeline requests
2. **Process management**: Implement robust health checks and auto-restart
3. **Failures**: Implement circuit breaker pattern with fallback

---

## Validation Criteria

- [ ] IPC latency < 2ms for simple operations
- [ ] Throughput > 5,000 operations/second
- [ ] Process recovery < 1 second
- [ ] Memory overhead < 50MB for Bun process
- [ ] Works on Linux, macOS, Windows

---

## References

- [Bun Documentation](https://bun.sh/docs)
- [MessagePack Specification](https://msgpack.org/)
- [Unix Socket Programming](https://docs.python.org/3/library/socket.html)
- [asyncio Subprocess](https://docs.python.org/3/library/asyncio-subprocess.html)
