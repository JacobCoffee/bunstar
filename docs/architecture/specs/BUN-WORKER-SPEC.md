# Bun Worker Specification

**Version**: 1.0.0
**Status**: Draft
**Date**: 2025-12-28

---

## Overview

The Bun Worker is a TypeScript process that handles database and S3 operations using Bun's native high-performance drivers. It communicates with the Python process via Unix socket IPC.

---

## Worker Architecture

```typescript
// bunstar/_internal/worker.ts

import { Database as MySQLDatabase } from "bun:mysql";
import { sql as postgres } from "bun:postgres";
import { S3Client } from "bun:s3";

interface WorkerConfig {
  socketPath: string;
  mysql?: MySQLConfig[];
  postgres?: PostgresConfig[];
  s3?: S3Config[];
}

class BunStarWorker {
  private connections: Map<string, Connection>;
  private s3Clients: Map<string, S3Client>;

  async start(config: WorkerConfig): Promise<void> {
    // Initialize connections
    // Start IPC listener
  }

  async handleMessage(msg: IPCMessage): Promise<IPCResponse> {
    switch (msg.type) {
      case MessageType.QUERY:
        return this.handleQuery(msg);
      case MessageType.EXECUTE:
        return this.handleExecute(msg);
      case MessageType.S3_GET:
        return this.handleS3Get(msg);
      // ... etc
    }
  }
}
```

---

## IPC Protocol

### Message Frame Format

```
+----------+----------+------------------+
| Length   | Type     | MessagePack Body |
| (4 bytes)| (1 byte) | (variable)       |
| LE uint32| uint8    |                  |
+----------+----------+------------------+
```

### Message Types

```typescript
enum MessageType {
  // Database operations
  QUERY = 0x01,
  EXECUTE = 0x02,
  QUERY_STREAM = 0x03,
  EXECUTE_MANY = 0x04,

  // Transaction management
  TX_BEGIN = 0x10,
  TX_COMMIT = 0x11,
  TX_ROLLBACK = 0x12,
  TX_SAVEPOINT = 0x13,
  TX_RELEASE = 0x14,

  // S3 operations
  S3_GET = 0x20,
  S3_PUT = 0x21,
  S3_DELETE = 0x22,
  S3_HEAD = 0x23,
  S3_LIST = 0x24,
  S3_COPY = 0x25,
  S3_PRESIGN = 0x26,

  // Management
  PING = 0xFE,
  CLOSE = 0xFF,
}

enum StatusCode {
  OK = 0x00,
  ERROR = 0x01,
  NOT_FOUND = 0x02,
  TIMEOUT = 0x03,
  INVALID = 0x04,
  POOL_EXHAUSTED = 0x05,
}
```

### Request/Response Payloads

#### QUERY Request

```typescript
interface QueryRequest {
  connection_id: string;       // Connection identifier
  database: string;            // Database name (for routing)
  driver: "mysql" | "postgres";
  sql: string;                 // SQL query
  params?: any[];              // Positional parameters
  timeout_ms?: number;         // Query timeout
}
```

#### QUERY Response

```typescript
interface QueryResponse {
  columns: string[];           // Column names
  rows: any[][];               // Row data as arrays
  row_count: number;           // Number of rows
  affected_rows: number;       // For INSERT/UPDATE/DELETE
  last_insert_id?: number;     // For INSERT (MySQL)
  execution_time_ms: number;   // Query execution time
}
```

#### EXECUTE Request

```typescript
interface ExecuteRequest {
  connection_id: string;
  database: string;
  driver: "mysql" | "postgres";
  sql: string;
  params?: any[];
  timeout_ms?: number;
}
```

#### EXECUTE Response

```typescript
interface ExecuteResponse {
  affected_rows: number;
  last_insert_id?: number;
  execution_time_ms: number;
}
```

#### TX_BEGIN Request

```typescript
interface TxBeginRequest {
  connection_id: string;
  database: string;
  driver: "mysql" | "postgres";
  isolation?: "read_uncommitted" | "read_committed" | "repeatable_read" | "serializable";
  readonly?: boolean;
}
```

#### TX_BEGIN Response

```typescript
interface TxBeginResponse {
  tx_id: string;               // Transaction identifier
}
```

#### S3_GET Request

```typescript
interface S3GetRequest {
  client_id: string;           // S3 client identifier
  bucket: string;
  key: string;
  range_start?: number;        // For partial fetch
  range_end?: number;
}
```

#### S3_GET Response

```typescript
interface S3GetResponse {
  key: string;
  body: Uint8Array;            // Binary content
  content_type?: string;
  content_length: number;
  etag?: string;
  last_modified?: string;      // ISO 8601
  metadata: Record<string, string>;
}
```

#### S3_PUT Request

```typescript
interface S3PutRequest {
  client_id: string;
  bucket: string;
  key: string;
  body: Uint8Array;
  content_type?: string;
  metadata?: Record<string, string>;
  cache_control?: string;
}
```

#### S3_PUT Response

```typescript
interface S3PutResponse {
  etag: string;
  version_id?: string;
}
```

#### S3_LIST Request

```typescript
interface S3ListRequest {
  client_id: string;
  bucket: string;
  prefix?: string;
  delimiter?: string;
  max_keys?: number;
  continuation_token?: string;
}
```

#### S3_LIST Response

```typescript
interface S3ListResponse {
  objects: Array<{
    key: string;
    size: number;
    etag?: string;
    last_modified?: string;
    storage_class?: string;
  }>;
  common_prefixes: string[];   // For hierarchical listing
  is_truncated: boolean;
  next_continuation_token?: string;
}
```

#### S3_PRESIGN Request

```typescript
interface S3PresignRequest {
  client_id: string;
  bucket: string;
  key: string;
  method: "GET" | "PUT";
  expires_in_seconds: number;
  content_type?: string;       // For PUT
}
```

#### S3_PRESIGN Response

```typescript
interface S3PresignResponse {
  url: string;
  expires_at: string;          // ISO 8601
  method: string;
}
```

#### ERROR Response

```typescript
interface ErrorResponse {
  error_type: string;          // Error class name
  message: string;             // Human-readable message
  code?: string;               // Database error code
  details?: Record<string, any>;
}
```

---

## Connection Management

### MySQL Connections

```typescript
import { Database } from "bun:mysql";

class MySQLConnectionManager {
  private connections: Map<string, Database> = new Map();
  private configs: Map<string, MySQLConfig> = new Map();

  async getConnection(database: string): Promise<Database> {
    const existing = this.connections.get(database);
    if (existing) {
      return existing;
    }

    const config = this.configs.get(database);
    if (!config) {
      throw new Error(`Unknown database: ${database}`);
    }

    const conn = new Database({
      host: config.host,
      port: config.port,
      user: config.user,
      password: config.password,
      database: config.database,
      // Bun-specific options
      bigint: true,
      timezone: config.timezone,
    });

    this.connections.set(database, conn);
    return conn;
  }

  async closeAll(): Promise<void> {
    for (const conn of this.connections.values()) {
      conn.close();
    }
    this.connections.clear();
  }
}
```

### PostgreSQL Connections

```typescript
import { sql } from "bun:postgres";

class PostgresConnectionManager {
  private pools: Map<string, ReturnType<typeof sql>> = new Map();
  private configs: Map<string, PostgresConfig> = new Map();

  async getPool(database: string): ReturnType<typeof sql> {
    const existing = this.pools.get(database);
    if (existing) {
      return existing;
    }

    const config = this.configs.get(database);
    if (!config) {
      throw new Error(`Unknown database: ${database}`);
    }

    const pool = sql({
      host: config.host,
      port: config.port,
      user: config.user,
      password: config.password,
      database: config.database,
      max: config.pool_size,
      idle_timeout: config.pool_recycle,
    });

    this.pools.set(database, pool);
    return pool;
  }

  async closeAll(): Promise<void> {
    for (const pool of this.pools.values()) {
      await pool.end();
    }
    this.pools.clear();
  }
}
```

### S3 Clients

```typescript
import { S3Client } from "bun:s3";

class S3ClientManager {
  private clients: Map<string, S3Client> = new Map();
  private configs: Map<string, S3Config> = new Map();

  getClient(bucket: string): S3Client {
    const existing = this.clients.get(bucket);
    if (existing) {
      return existing;
    }

    const config = this.configs.get(bucket);
    if (!config) {
      throw new Error(`Unknown bucket: ${bucket}`);
    }

    const client = new S3Client({
      endpoint: config.endpoint,
      region: config.region,
      credentials: {
        accessKeyId: config.access_key_id,
        secretAccessKey: config.secret_access_key,
        sessionToken: config.session_token,
      },
      forcePathStyle: config.path_style,
    });

    this.clients.set(bucket, client);
    return client;
  }
}
```

---

## Query Execution

### MySQL Query Handler

```typescript
async function handleMySQLQuery(
  conn: Database,
  request: QueryRequest
): Promise<QueryResponse> {
  const startTime = performance.now();

  try {
    const stmt = conn.prepare(request.sql);
    const result = request.params
      ? stmt.all(...request.params)
      : stmt.all();

    const columns = result.columns?.map((c) => c.name) ?? [];
    const rows = result.map((row) => Object.values(row));

    return {
      columns,
      rows,
      row_count: rows.length,
      affected_rows: 0,
      execution_time_ms: performance.now() - startTime,
    };
  } finally {
    // Prepared statements are automatically cached by Bun
  }
}
```

### PostgreSQL Query Handler

```typescript
async function handlePostgresQuery(
  pool: ReturnType<typeof sql>,
  request: QueryRequest
): Promise<QueryResponse> {
  const startTime = performance.now();

  // Convert ? placeholders to $1, $2, etc.
  const pgSql = convertPlaceholders(request.sql);

  const result = await pool.unsafe(pgSql, request.params ?? []);

  const columns = result.columns?.map((c) => c.name) ?? [];
  const rows = result.map((row) => Object.values(row));

  return {
    columns,
    rows,
    row_count: rows.length,
    affected_rows: result.count ?? 0,
    execution_time_ms: performance.now() - startTime,
  };
}

function convertPlaceholders(sql: string): string {
  let index = 0;
  return sql.replace(/\?/g, () => `$${++index}`);
}
```

---

## Transaction Management

```typescript
class TransactionManager {
  private transactions: Map<string, Transaction> = new Map();

  async begin(
    connManager: MySQLConnectionManager | PostgresConnectionManager,
    request: TxBeginRequest
  ): Promise<string> {
    const txId = crypto.randomUUID();

    if (request.driver === "mysql") {
      const conn = await (connManager as MySQLConnectionManager)
        .getConnection(request.database);
      conn.exec("START TRANSACTION");
      this.transactions.set(txId, { type: "mysql", conn, database: request.database });
    } else {
      const pool = await (connManager as PostgresConnectionManager)
        .getPool(request.database);
      const conn = await pool.reserve();
      await conn`BEGIN`;
      this.transactions.set(txId, { type: "postgres", conn, database: request.database });
    }

    return txId;
  }

  async commit(txId: string): Promise<void> {
    const tx = this.transactions.get(txId);
    if (!tx) throw new Error(`Transaction not found: ${txId}`);

    if (tx.type === "mysql") {
      tx.conn.exec("COMMIT");
    } else {
      await tx.conn`COMMIT`;
      tx.conn.release();
    }

    this.transactions.delete(txId);
  }

  async rollback(txId: string): Promise<void> {
    const tx = this.transactions.get(txId);
    if (!tx) throw new Error(`Transaction not found: ${txId}`);

    if (tx.type === "mysql") {
      tx.conn.exec("ROLLBACK");
    } else {
      await tx.conn`ROLLBACK`;
      tx.conn.release();
    }

    this.transactions.delete(txId);
  }
}
```

---

## S3 Operations

```typescript
async function handleS3Get(
  client: S3Client,
  request: S3GetRequest
): Promise<S3GetResponse> {
  const file = client.file(`${request.bucket}/${request.key}`);

  if (request.range_start !== undefined) {
    const slice = file.slice(request.range_start, request.range_end);
    const body = await slice.arrayBuffer();
    return {
      key: request.key,
      body: new Uint8Array(body),
      content_length: body.byteLength,
      metadata: {},
    };
  }

  const body = await file.arrayBuffer();
  const metadata = await file.stat();

  return {
    key: request.key,
    body: new Uint8Array(body),
    content_type: file.type,
    content_length: body.byteLength,
    etag: metadata?.etag,
    last_modified: metadata?.mtime?.toISOString(),
    metadata: {},
  };
}

async function handleS3Put(
  client: S3Client,
  request: S3PutRequest
): Promise<S3PutResponse> {
  const file = client.file(`${request.bucket}/${request.key}`);

  await file.write(request.body, {
    type: request.content_type,
    // Custom metadata via headers
  });

  const stat = await file.stat();

  return {
    etag: stat?.etag ?? "",
  };
}

async function handleS3List(
  client: S3Client,
  request: S3ListRequest
): Promise<S3ListResponse> {
  // Use underlying S3 list operation
  const objects: S3ListResponse["objects"] = [];

  // Bun's S3 client uses file-system-like API
  // May need to use lower-level AWS SDK calls for listing

  return {
    objects,
    common_prefixes: [],
    is_truncated: false,
    next_continuation_token: undefined,
  };
}

async function handleS3Presign(
  client: S3Client,
  request: S3PresignRequest
): Promise<S3PresignResponse> {
  const file = client.file(`${request.bucket}/${request.key}`);

  const url = file.presign({
    expiresIn: request.expires_in_seconds,
    method: request.method,
    type: request.content_type,
  });

  const expiresAt = new Date(Date.now() + request.expires_in_seconds * 1000);

  return {
    url,
    expires_at: expiresAt.toISOString(),
    method: request.method,
  };
}
```

---

## IPC Server

```typescript
import { $ } from "bun";

class IPCServer {
  private socket: ReturnType<typeof Bun.listen>;
  private worker: BunStarWorker;

  constructor(worker: BunStarWorker) {
    this.worker = worker;
  }

  async start(socketPath: string): Promise<void> {
    // Remove existing socket file
    await $`rm -f ${socketPath}`.quiet();

    this.socket = Bun.listen({
      unix: socketPath,
      socket: {
        data: async (socket, data) => {
          const response = await this.handleData(data);
          socket.write(response);
        },
        open: (socket) => {
          console.log("Python connected");
        },
        close: (socket) => {
          console.log("Python disconnected");
        },
        error: (socket, error) => {
          console.error("Socket error:", error);
        },
      },
    });

    console.log(`IPC server listening on ${socketPath}`);
  }

  private async handleData(data: Buffer): Promise<Buffer> {
    // Read frame
    const length = data.readUInt32LE(0);
    const msgType = data.readUInt8(4);
    const payload = data.subarray(5, 5 + length - 1);

    // Decode MessagePack
    const request = decode(payload);

    // Handle message
    let response: any;
    let status: StatusCode;

    try {
      response = await this.worker.handleMessage({
        type: msgType,
        ...request,
      });
      status = StatusCode.OK;
    } catch (error) {
      response = {
        error_type: error.constructor.name,
        message: error.message,
      };
      status = StatusCode.ERROR;
    }

    // Encode response
    const responsePayload = encode(response);
    const responseFrame = Buffer.alloc(5 + responsePayload.length);
    responseFrame.writeUInt32LE(responsePayload.length + 1, 0);
    responseFrame.writeUInt8(status, 4);
    responsePayload.copy(responseFrame, 5);

    return responseFrame;
  }

  async stop(): Promise<void> {
    this.socket?.stop();
  }
}
```

---

## Worker Entry Point

```typescript
// bunstar/_internal/worker.ts

import { encode, decode } from "@msgpack/msgpack";

async function main() {
  // Parse configuration from stdin or environment
  const configJson = await Bun.stdin.text();
  const config: WorkerConfig = JSON.parse(configJson);

  // Initialize worker
  const worker = new BunStarWorker();

  // Initialize managers
  const mysqlManager = new MySQLConnectionManager();
  const postgresManager = new PostgresConnectionManager();
  const s3Manager = new S3ClientManager();
  const txManager = new TransactionManager();

  // Configure from provided configs
  for (const cfg of config.mysql ?? []) {
    mysqlManager.addConfig(cfg.database, cfg);
  }
  for (const cfg of config.postgres ?? []) {
    postgresManager.addConfig(cfg.database, cfg);
  }
  for (const cfg of config.s3 ?? []) {
    s3Manager.addConfig(cfg.bucket, cfg);
  }

  // Start IPC server
  const server = new IPCServer(worker);
  await server.start(config.socketPath);

  // Handle shutdown
  process.on("SIGTERM", async () => {
    await server.stop();
    await mysqlManager.closeAll();
    await postgresManager.closeAll();
    process.exit(0);
  });

  // Keep process alive
  await new Promise(() => {});
}

main().catch((error) => {
  console.error("Worker error:", error);
  process.exit(1);
});
```

---

## Performance Considerations

### Prepared Statement Caching

Bun's MySQL driver automatically caches prepared statements. For PostgreSQL, we use tagged template literals which are also cached.

### Connection Reuse

Connections are maintained across requests. The Python pool manages logical connection slots while Bun manages physical connections.

### Binary Protocol

Using MessagePack instead of JSON reduces serialization overhead by ~40%.

### Zero-Copy Where Possible

For S3 operations, we use Uint8Array directly without string conversion.

### Batch Operations

For bulk inserts, we support EXECUTE_MANY which batches multiple parameter sets in a single IPC round-trip.

---

## Error Handling

```typescript
class BunStarError extends Error {
  constructor(
    message: string,
    public code?: string,
    public details?: Record<string, any>
  ) {
    super(message);
    this.name = "BunStarError";
  }

  toResponse(): ErrorResponse {
    return {
      error_type: this.name,
      message: this.message,
      code: this.code,
      details: this.details,
    };
  }
}

class QueryError extends BunStarError {
  constructor(message: string, public sql?: string, code?: string) {
    super(message, code, { sql });
    this.name = "QueryError";
  }
}

class S3Error extends BunStarError {
  constructor(message: string, public key?: string, public bucket?: string) {
    super(message, undefined, { key, bucket });
    this.name = "S3Error";
  }
}
```
