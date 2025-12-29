# BunStar

> Yes, the name is a joke. The performance is not.

[![PyPI version](https://img.shields.io/pypi/v/bunstar.svg)](https://pypi.org/project/bunstar/)
[![Python versions](https://img.shields.io/pypi/pyversions/bunstar.svg)](https://pypi.org/project/bunstar/)
[![License](https://img.shields.io/github/license/JacobCoffee/bunstar.svg)](https://github.com/JacobCoffee/bunstar/blob/main/LICENSE)

A production-grade [Litestar](https://litestar.dev/) wrapper around Bun's native MySQL, PostgreSQL, and S3 support.
Because sometimes you look at your Python API and think, "What if this could go *brrrr*?"

![img.png](img.png)

## What is this?

BunStar combines the elegance of Litestar with high-performance async database drivers to give you:

- **PostgreSQL support** via asyncpg (the fastest Python PostgreSQL driver)
- **MySQL support** via aiomysql (because legacy databases deserve love too)
- **S3 support** via aiobotocore (object storage without the blocking)

All wrapped up in a clean, type-safe, dependency-injected package that integrates seamlessly with your Litestar application.

## Why "BunStar"?

Look, we're not going to pretend this name makes complete sense. It's a portmanteau that sounded good at 2 AM.
The *spirit* is there: Bun is fast, Litestar is fast, therefore BunStar must be *really* fast. That's just math.

(The actual performance gains come from proper async database drivers and connection pooling, but "AsyncPgPooledLitestarPlugin" doesn't have the same ring to it.)

## Installation

```bash
# Using uv (recommended)
uv add bunstar

# With specific backends
uv add "bunstar[postgres]"
uv add "bunstar[mysql]"
uv add "bunstar[s3]"
uv add "bunstar[all]"  # Go big or go home

# Using pip (we don't judge)
pip install bunstar
pip install "bunstar[all]"
```

## Quick Start

```python
from litestar import Litestar, get
from bunstar import BunStarPlugin, BunStarConfig
from bunstar.config import PostgresConfig
from bunstar.backends.postgres import PostgresBackend

# Configure your backends
config = BunStarConfig(
    postgres=PostgresConfig(
        url="postgresql://user:pass@localhost:5432/mydb",
        pool_size=20,
    ),
    debug=True,
)

@get("/users/{user_id:int}")
async def get_user(user_id: int, db: PostgresBackend) -> dict:
    """Fetch a user by ID. BunStar injects the database backend for you."""
    result = await db.fetch_one(
        "SELECT * FROM users WHERE id = $1",
        (user_id,),
    )
    return result or {"error": "User not found"}

app = Litestar(
    route_handlers=[get_user],
    plugins=[BunStarPlugin(config)],
)
```

## Features

### Type-Safe Configuration

```python
from bunstar.config import BunStarConfig, PostgresConfig, MySQLConfig, S3Config

config = BunStarConfig(
    postgres=PostgresConfig(
        url="postgresql://localhost/db",
        pool_size=10,
        pool_timeout=30.0,
        echo=True,  # Log all queries (development only!)
    ),
    mysql=MySQLConfig(
        url="mysql://localhost/legacy_db",
        pool_size=5,
    ),
    s3=S3Config(
        endpoint_url="http://localhost:9000",  # MinIO, anyone?
        access_key_id="minioadmin",
        secret_access_key="minioadmin",
        bucket="my-bucket",
    ),
)
```

### Multiple Database Support

Use PostgreSQL for your main database and MySQL for that legacy system nobody wants to migrate:

```python
@get("/data")
async def get_data(
    postgres: PostgresBackend,
    mysql: MySQLBackend,
) -> dict:
    modern_data = await postgres.fetch_all("SELECT * FROM modern_table")
    legacy_data = await mysql.fetch_all("SELECT * FROM legacy_table")
    return {"modern": modern_data, "legacy": legacy_data}
```

### S3 Object Storage

```python
from bunstar.backends.s3 import S3Backend

@post("/upload")
async def upload_file(
    data: bytes,
    storage: S3Backend,
) -> dict:
    key = await storage.put("uploads/file.txt", data, content_type="text/plain")
    url = await storage.generate_presigned_url(key, expires_in=3600)
    return {"url": url}
```

## Development

```bash
# Clone the repo
git clone https://github.com/JacobCoffee/bunstar.git
cd bunstar

# Install with dev dependencies
uv sync --all-extras

# Run tests
uv run pytest

# Type checking
uv run mypy src

# Linting
uv run ruff check src tests
uv run ruff format src tests
```

## Contributing

Contributions are welcome! Please read our contributing guidelines and submit a PR.
Bonus points if your commit messages are as punny as our project name.

## License

MIT License - see [LICENSE](LICENSE) for details.

## Acknowledgments

- [Litestar](https://litestar.dev/) - The ASGI framework that makes this all possible
- [asyncpg](https://github.com/MagicStack/asyncpg) - PostgreSQL driver that actually uses the binary protocol
- [aiomysql](https://github.com/aio-libs/aiomysql) - MySQL support for when you inherit "interesting" databases
- [aiobotocore](https://github.com/aio-libs/aiobotocore) - S3 without the threading nightmares
- Coffee - The real MVP

---

*Built with love, caffeine, and an unreasonable commitment to naming puns.*
