# BunStar Component Architecture

## High-Level Architecture

```
+------------------------------------------------------------------+
|                        Litestar Application                       |
|  +-------------------------------------------------------------+  |
|  |                      Route Handlers                         |  |
|  |   @get("/users")      @post("/upload")     @get("/data")    |  |
|  |   async def ...       async def ...        async def ...    |  |
|  +-------------------------------------------------------------+  |
|                              |                                    |
|                    Dependency Injection                           |
|                              |                                    |
|  +-------------------------------------------------------------+  |
|  |                     BunStarPlugin                           |  |
|  |  +------------------+  +------------------+  +-------------+ |  |
|  |  | DatabasePlugin   |  | S3Plugin         |  | HealthCheck | |  |
|  |  +------------------+  +------------------+  +-------------+ |  |
|  +-------------------------------------------------------------+  |
+------------------------------------------------------------------+
                               |
        +----------------------+----------------------+
        |                      |                      |
        v                      v                      v
+---------------+      +---------------+      +---------------+
| MySQLClient   |      | PostgresClient|      | S3Client      |
|               |      |               |      |               |
| - query()     |      | - query()     |      | - get_object()|
| - execute()   |      | - execute()   |      | - put_object()|
| - transaction()|     | - transaction()|     | - delete()    |
+-------+-------+      +-------+-------+      +-------+-------+
        |                      |                      |
        +----------------------+----------------------+
                               |
                    +----------+-----------+
                    |   Connection Pool    |
                    |   (Python-side)      |
                    |   - acquire()        |
                    |   - release()        |
                    |   - health_check()   |
                    +----------+-----------+
                               |
                    +----------+-----------+
                    |    IPC Bridge        |
                    |    (MessagePack)     |
                    +----------+-----------+
                               |
              Unix Socket / Named Pipe
                               |
+------------------------------------------------------------------+
|                        Bun Runtime                                |
|  +-------------------------------------------------------------+  |
|  |                    Worker Process                           |  |
|  |  +------------------+  +------------------+  +-------------+ |  |
|  |  | MySQL Driver     |  | PostgreSQL Driver|  | S3 Client   | |  |
|  |  | (Bun native)     |  | (Bun native)     |  | (Bun native)| |  |
|  |  +------------------+  +------------------+  +-------------+ |  |
|  +-------------------------------------------------------------+  |
+------------------------------------------------------------------+
        |                      |                      |
        v                      v                      v
   +---------+            +---------+            +---------+
   |  MySQL  |            |PostgreSQL|           |   S3    |
   | Server  |            | Server  |            | Service |
   +---------+            +---------+            +---------+
```

---

## Package Module Structure

```
bunstar/
|
+-- __init__.py              # Public API exports
|
+-- core/                    # Core infrastructure
|   +-- __init__.py
|   +-- config.py            # Configuration dataclasses
|   +-- connection.py        # Connection protocols
|   +-- pool.py              # Connection pool implementation
|   +-- exceptions.py        # Exception hierarchy
|   +-- types.py             # Shared type definitions
|   +-- _bridge.py           # IPC bridge abstraction
|
+-- database/                # Database clients
|   +-- __init__.py
|   +-- base.py              # Abstract database client
|   +-- result.py            # QueryResult, Row types
|   +-- transaction.py       # Transaction management
|   |
|   +-- mysql/               # MySQL implementation
|   |   +-- __init__.py
|   |   +-- client.py        # MySQLClient
|   |   +-- config.py        # MySQLConfig
|   |   +-- types.py         # MySQL type mappings
|   |
|   +-- postgres/            # PostgreSQL implementation
|       +-- __init__.py
|       +-- client.py        # PostgresClient
|       +-- config.py        # PostgresConfig
|       +-- types.py         # PostgreSQL type mappings
|
+-- s3/                      # S3 client
|   +-- __init__.py
|   +-- client.py            # S3Client
|   +-- config.py            # S3Config
|   +-- types.py             # S3Object, PresignedURL, etc.
|   +-- operations.py        # High-level S3 operations
|
+-- plugins/                 # Litestar integration
|   +-- __init__.py
|   +-- base.py              # Plugin base class
|   +-- database.py          # DatabasePlugin
|   +-- s3.py                # S3Plugin
|   +-- combined.py          # BunStarPlugin
|
+-- contrib/                 # Optional components
|   +-- __init__.py
|   +-- health/              # Health check support
|   |   +-- __init__.py
|   |   +-- checks.py        # Health check implementations
|   |   +-- router.py        # Health endpoint router
|   |
|   +-- openapi/             # OpenAPI extensions
|   |   +-- __init__.py
|   |   +-- schemas.py       # OpenAPI schema components
|   |
|   +-- cli/                 # CLI commands
|       +-- __init__.py
|       +-- commands.py      # CLI command definitions
|
+-- testing/                 # Testing utilities
|   +-- __init__.py
|   +-- fixtures.py          # Pytest fixtures
|   +-- mocks.py             # Mock clients
|   +-- factories.py         # Test data factories
|
+-- _internal/               # Private implementation
    +-- __init__.py
    +-- bun_runtime.py       # Bun process management
    +-- ipc.py               # IPC implementation
    +-- serialization.py     # MessagePack serialization
    +-- worker.ts            # Bun worker script
```

---

## Request Flow Diagram

```
User Request
     |
     v
+--------------------+
| Litestar Router    |
+--------------------+
     |
     v
+--------------------+
| Route Handler      |
| (needs MySQLClient)|
+--------------------+
     |
     | DI Resolution
     v
+--------------------+
| BunStarPlugin      |
| .provide_mysql()   |
+--------------------+
     |
     v
+--------------------+
| Connection Pool    |
| .acquire()         |
+--------------------+
     |
     | If pool has available connection
     v
+--------------------+
| MySQLClient        |
| .query()           |
+--------------------+
     |
     | Serialize request
     v
+--------------------+
| IPC Bridge         |
| .send()            |
+--------------------+
     |
     | Unix Socket
     v
+--------------------+
| Bun Worker         |
| MySQL.query()      |
+--------------------+
     |
     | Network I/O
     v
+--------------------+
| MySQL Server       |
+--------------------+
     |
     | Response
     v
+--------------------+
| Bun Worker         |
| (serialize result) |
+--------------------+
     |
     | Unix Socket
     v
+--------------------+
| IPC Bridge         |
| .receive()         |
+--------------------+
     |
     | Deserialize
     v
+--------------------+
| QueryResult        |
| (Row objects)      |
+--------------------+
     |
     v
+--------------------+
| Route Handler      |
| return response    |
+--------------------+
     |
     v
+--------------------+
| Connection Pool    |
| .release()         |
+--------------------+
     |
     v
User Response
```

---

## Connection Pool State Machine

```
                      +---------------+
                      |    EMPTY      |
                      | (no connections)|
                      +-------+-------+
                              |
                      initialize()
                              |
                              v
        +-------------+-------+-------+-------------+
        |             |               |             |
        v             v               v             v
   +--------+    +--------+      +--------+    +--------+
   | IDLE   |    | IDLE   | ...  | IDLE   |    | IDLE   |
   | conn 1 |    | conn 2 |      | conn n |    | conn n+1|
   +---+----+    +---+----+      +---+----+    +---+----+
       |             |               |             |
       +-------------+-------+-------+-------------+
                             |
                      acquire()
                             |
                             v
                      +------+------+
                      | Connection  |
                      | (in use)    |
                      +------+------+
                             |
          +------------------+------------------+
          |                  |                  |
    success/error      transaction()      query timeout
          |                  |                  |
          v                  v                  v
    +-----------+      +-----------+      +-----------+
    | release() |      | TRANSACTION|      | close()  |
    +-----------+      | (locked)   |      | reconnect|
          |            +-----------+       +-----------+
          |                  |                  |
          +------------------+------------------+
                             |
                      release()
                             |
                             v
                      +------+------+
                      | Pool Check  |
                      +------+------+
                             |
          +------------------+------------------+
          |                  |                  |
    pool not full      pool at limit      connection bad
          |                  |                  |
          v                  v                  v
    +-----------+      +-----------+      +-----------+
    | Return to |      | Close     |      | Close and |
    | pool      |      | connection|      | discard   |
    +-----------+      +-----------+      +-----------+
```

---

## IPC Message Flow

```
Python Process                           Bun Process
     |                                        |
     | 1. Create request                      |
     v                                        |
+-------------+                               |
| Request:    |                               |
| - msg_type  |                               |
| - payload   |                               |
+-------------+                               |
     |                                        |
     | 2. Serialize (MessagePack)             |
     v                                        |
+-------------+                               |
| Frame:      |                               |
| [len][type] |                               |
| [payload]   |                               |
+-------------+                               |
     |                                        |
     | 3. Send via Unix Socket                |
     +--------------------------------------->|
                                              |
                                              | 4. Receive frame
                                              v
                                        +-------------+
                                        | Deserialize |
                                        +-------------+
                                              |
                                              | 5. Execute operation
                                              v
                                        +-------------+
                                        | Query MySQL/|
                                        | Postgres/S3 |
                                        +-------------+
                                              |
                                              | 6. Serialize result
                                              v
                                        +-------------+
                                        | Response:   |
                                        | [len][status]|
                                        | [payload]   |
                                        +-------------+
     |                                        |
     |<---------------------------------------+
     |                                        |
     | 7. Receive response                    |
     v                                        |
+-------------+                               |
| Deserialize |                               |
+-------------+                               |
     |                                        |
     | 8. Return QueryResult                  |
     v                                        |
+-------------+                               |
| QueryResult |                               |
| - rows      |                               |
| - columns   |                               |
+-------------+                               |
```

---

## Plugin Initialization Sequence

```
Application Start
       |
       v
+------------------+
| Litestar.__init__|
+------------------+
       |
       | plugins=[BunStarPlugin(...)]
       v
+------------------+
| BunStarPlugin    |
| .__init__()      |
+------------------+
       |
       | Store configs
       v
+------------------+
| on_app_init()    |
| called           |
+------------------+
       |
       +-- Register lifecycle hooks
       |     - on_startup -> self.startup
       |     - on_shutdown -> self.shutdown
       |
       +-- Register dependencies
       |     - "mysql" -> provide_mysql
       |     - "postgres" -> provide_postgres
       |     - "s3" -> provide_s3
       |
       +-- Register health route (optional)
             - GET /health/bunstar
       |
       v
+------------------+
| App configured   |
+------------------+


Application Startup
       |
       v
+------------------+
| startup() called |
+------------------+
       |
       +-- Start Bun runtime process
       |     - spawn Bun subprocess
       |     - establish IPC connection
       |
       +-- Initialize connection pools
       |     - create min_size connections
       |     - verify connectivity
       |
       +-- Store clients in app.state
             - app.state.bunstar_mysql
             - app.state.bunstar_postgres
             - app.state.bunstar_s3
       |
       v
+------------------+
| Ready to serve   |
+------------------+


Application Shutdown
       |
       v
+------------------+
| shutdown() called|
+------------------+
       |
       +-- Drain connection pools
       |     - wait for in-flight requests
       |     - close all connections
       |
       +-- Shutdown Bun runtime
       |     - send CLOSE message
       |     - terminate subprocess
       |
       +-- Clear app.state
       |
       v
+------------------+
| Shutdown complete|
+------------------+
```

---

## Type Hierarchy

```
Protocol Interfaces
+------------------+
| ConnectionProtocol |
+------------------+
| + is_connected   |
| + close()        |
| + ping()         |
+------------------+
         ^
         |
+------------------+
| ExecutableProtocol |
+------------------+
| + execute()      |
| + query()        |
| + query_one()    |
+------------------+
         ^
         |
+------------------+
| TransactionProtocol|
+------------------+
| + commit()       |
| + rollback()     |
+------------------+


Concrete Implementations
+------------------+     +------------------+
| MySQLClient      |     | PostgresClient   |
+------------------+     +------------------+
| implements:      |     | implements:      |
| - Connection     |     | - Connection     |
| - Executable     |     | - Executable     |
+------------------+     +------------------+
         |                       |
         +----------+------------+
                    |
                    v
          +------------------+
          | DatabaseClient   |
          | (ABC base class) |
          +------------------+


Data Types
+------------------+
| Row              |
| (frozen, slots)  |
+------------------+
| + __getitem__()  |
| + __getattr__()  |
| + to_dict()      |
| + keys()         |
+------------------+

+------------------+
| QueryResult[Row] |
| (generic)        |
+------------------+
| + rows           |
| + columns        |
| + row_count      |
| + first()        |
| + to_list()      |
+------------------+

+------------------+
| S3Object         |
| (frozen, slots)  |
+------------------+
| + key            |
| + body           |
| + content_type   |
| + metadata       |
+------------------+


Exception Hierarchy
+------------------+
| BunStarError     |
| (base exception) |
+------------------+
         ^
         |
    +----+----+----+----+
    |         |         |
+-------+ +-------+ +-------+
|Connect| |Query  | |S3Error|
|Error  | |Error  | |       |
+-------+ +-------+ +-------+
    ^                   ^
    |                   |
+-------+          +-------+
|PoolEx | |ObjectNot|
|hausted| |Found    |
+-------+ +-------+
```
