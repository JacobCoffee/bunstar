# BunStar Architecture Documentation Index

**Project**: BunStar - High-Performance Database and S3 for Litestar via Bun
**Version**: 1.0.0
**Date**: 2025-12-28
**Status**: Initial Architecture Complete

---

## Document Overview

This directory contains the complete architecture documentation for BunStar, a production-grade Litestar plugin that wraps Bun's native high-performance MySQL, PostgreSQL, and S3 clients.

---

## Documents

### Main Architecture Document

| Document | Description |
|----------|-------------|
| [ARCHITECTURE.md](./ARCHITECTURE.md) | Comprehensive architecture design including package structure, public API, type hierarchy, plugin design, connection pooling, and performance considerations |

### Architecture Decision Records (ADRs)

| ADR | Title | Status |
|-----|-------|--------|
| [ADR-001](./adr/ADR-001-python-bun-communication.md) | Python-Bun Communication Strategy | Proposed |
| [ADR-002](./adr/ADR-002-connection-pooling.md) | Connection Pooling Strategy | Proposed |

### Technical Specifications

| Spec | Description |
|------|-------------|
| [PUBLIC-API.md](./specs/PUBLIC-API.md) | Complete public API specification with types, classes, methods, and usage examples |
| [BUN-WORKER-SPEC.md](./specs/BUN-WORKER-SPEC.md) | Bun worker TypeScript implementation specification including IPC protocol |

### Diagrams

| Diagram | Description |
|---------|-------------|
| [COMPONENT-DIAGRAM.md](./diagrams/COMPONENT-DIAGRAM.md) | ASCII component diagrams, request flow, state machines, and type hierarchy |

---

## Key Architectural Decisions

### 1. Communication: Subprocess with IPC (ADR-001)

- Python process communicates with Bun via Unix socket
- MessagePack serialization for efficiency
- Trade-off: ~1-2ms overhead per operation, but simple deployment

### 2. Connection Pooling: Two-Tier Pool (ADR-002)

- Python manages logical connection slots
- Bun manages physical database connections
- Includes health checks, recycling, and backpressure handling

### 3. Plugin Architecture: Litestar-Native

- Implements `InitPlugin` for lifecycle management
- Provides dependency injection via Litestar's DI system
- Supports single and multi-database configurations

### 4. Type Safety: Protocol-Based

- Runtime-checkable protocols for connection, executable, transaction
- Frozen dataclasses with slots for data types
- Generic types for query results

---

## Package Structure Summary

```
bunstar/
+-- core/           # Configuration, pooling, exceptions, types
+-- database/       # MySQL and PostgreSQL clients
+-- s3/             # S3 client
+-- plugins/        # Litestar integration
+-- contrib/        # Health checks, CLI, OpenAPI
+-- testing/        # Test utilities
+-- _internal/      # Bun runtime management, IPC
```

---

## Public API Surface

### Configuration
- `MySQLConfig` - MySQL connection configuration
- `PostgresConfig` - PostgreSQL connection configuration
- `S3Config` - S3 client configuration
- `BunStarConfig` - Combined configuration

### Clients
- `MySQLClient` - Async MySQL client with query/execute/transaction
- `PostgresClient` - Async PostgreSQL client with same API
- `S3Client` - Async S3 client for object storage

### Plugins
- `BunStarPlugin` - All-in-one Litestar plugin
- `DatabasePlugin` - Database-only plugin
- `S3Plugin` - S3-only plugin

### Types
- `Row` - Immutable query result row
- `QueryResult` - Query result container with iteration
- `Transaction` - Transaction context manager
- `S3Object` - S3 object with body and metadata
- `PresignedURL` - Presigned URL for S3 operations

### Exceptions
- `BunStarError` - Base exception
- `ConnectionError` - Connection failures
- `PoolExhaustedError` - Pool exhausted
- `QueryError` - Query execution errors
- `S3Error` - S3 operation errors
- `ObjectNotFoundError` - S3 object not found

---

## Implementation Priority

| Priority | Component | Description |
|----------|-----------|-------------|
| P0 | Core Types & Config | Base types, protocols, configuration |
| P0 | IPC Bridge | Python-Bun communication |
| P0 | Bun Worker | TypeScript worker implementation |
| P0 | MySQL Client | Core MySQL functionality |
| P0 | Database Plugin | Litestar integration |
| P1 | PostgreSQL Client | PostgreSQL support |
| P1 | Connection Pool | Full pooling implementation |
| P1 | S3 Client | S3 operations |
| P2 | Health Checks | Production monitoring |
| P2 | CLI Commands | Development utilities |
| P3 | Testing Utilities | Mock clients, fixtures |

---

## Performance Targets

| Metric | Target |
|--------|--------|
| IPC Overhead | < 2ms per operation |
| Query Throughput | > 5,000 queries/sec |
| Connection Acquisition | < 100ms under normal load |
| Pool Recovery | < 1 second |
| Memory Overhead | < 50MB for Bun process |

---

## Next Steps

1. **Review**: Architecture review with stakeholders
2. **Prototype**: Build minimal working prototype with MySQL
3. **Validate**: Performance benchmarks vs. direct Bun access
4. **Iterate**: Refine based on prototype learnings
5. **Implement**: Full implementation following this architecture

---

## Related Documents

- Litestar Plugin Documentation: https://docs.litestar.dev/latest/plugins/
- Bun SQL Documentation: https://bun.sh/docs/api/sql
- Bun S3 Documentation: https://bun.sh/docs/api/s3
- Advanced Alchemy (reference): https://github.com/litestar-org/advanced-alchemy

---

*Generated by Architect Agent - BunStar Hive Mind Swarm*
