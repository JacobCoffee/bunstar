"""BunStar Demo App - Web UI to interact with Bun-powered backends."""

from typing import Any

from litestar import Litestar, Router, get, post, delete
from litestar.response import Response, Template
from litestar.contrib.jinja import JinjaTemplateEngine
from litestar.template import TemplateConfig
from litestar.static_files import create_static_files_router

from bunstar import BunStarConfig, BunStarPlugin, PostgresConfig, S3Config
from bunstar.backends.postgres import PostgresBackend
from bunstar.backends.s3 import S3Backend


# =============================================================================
# HTML Templates (inline for simplicity)
# =============================================================================

INDEX_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>BunStar Demo</title>
    <script src="https://unpkg.com/htmx.org@1.9.10"></script>
    <script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-gray-900 text-gray-100 min-h-screen">
    <div class="container mx-auto px-4 py-8 max-w-4xl">
        <header class="mb-8">
            <h1 class="text-4xl font-bold text-yellow-400 mb-2">🍞 BunStar</h1>
            <p class="text-gray-400">Yes, the name is a joke. The performance is not.</p>
            <p class="text-sm text-gray-500 mt-2">
                PostgreSQL: <span class="text-green-400">50% faster</span> |
                MySQL: <span class="text-green-400">9x faster</span> |
                S3: <span class="text-green-400">5x faster</span>
            </p>
        </header>

        <!-- Health Status -->
        <section class="mb-8 p-4 bg-gray-800 rounded-lg">
            <h2 class="text-xl font-semibold mb-4">System Health</h2>
            <div hx-get="/api/health" hx-trigger="load, every 10s" hx-swap="innerHTML"
                 class="flex gap-4">
                <span class="text-gray-400">Loading...</span>
            </div>
        </section>

        <!-- Users Section (PostgreSQL) -->
        <section class="mb-8 p-4 bg-gray-800 rounded-lg">
            <h2 class="text-xl font-semibold mb-4 flex items-center gap-2">
                <span>🐘 Users</span>
                <span class="text-sm text-gray-500">(PostgreSQL via Bun)</span>
            </h2>

            <!-- Add User Form -->
            <form hx-post="/api/users" hx-target="#users-list" hx-swap="innerHTML"
                  hx-on::after-request="this.reset()"
                  class="flex gap-2 mb-4">
                <input type="text" name="name" placeholder="Name" required
                       class="px-3 py-2 bg-gray-700 rounded border border-gray-600 focus:border-yellow-400 focus:outline-none">
                <input type="email" name="email" placeholder="Email" required
                       class="px-3 py-2 bg-gray-700 rounded border border-gray-600 focus:border-yellow-400 focus:outline-none flex-1">
                <button type="submit"
                        class="px-4 py-2 bg-yellow-500 text-gray-900 rounded font-semibold hover:bg-yellow-400">
                    Add User
                </button>
            </form>

            <!-- Users List -->
            <div id="users-list" hx-get="/api/users" hx-trigger="load" hx-swap="innerHTML">
                <span class="text-gray-400">Loading users...</span>
            </div>
        </section>

        <!-- Files Section (S3) -->
        <section class="mb-8 p-4 bg-gray-800 rounded-lg">
            <h2 class="text-xl font-semibold mb-4 flex items-center gap-2">
                <span>📦 Files</span>
                <span class="text-sm text-gray-500">(S3 via Bun)</span>
            </h2>

            <!-- Upload Form -->
            <form hx-post="/api/files" hx-target="#files-list" hx-swap="innerHTML"
                  hx-encoding="multipart/form-data"
                  hx-on::after-request="this.reset()"
                  class="flex gap-2 mb-4">
                <input type="file" name="file" required
                       class="px-3 py-2 bg-gray-700 rounded border border-gray-600 flex-1">
                <button type="submit"
                        class="px-4 py-2 bg-yellow-500 text-gray-900 rounded font-semibold hover:bg-yellow-400">
                    Upload
                </button>
            </form>

            <!-- Files List -->
            <div id="files-list" hx-get="/api/files" hx-trigger="load" hx-swap="innerHTML">
                <span class="text-gray-400">Loading files...</span>
            </div>
        </section>

        <!-- SQL Console -->
        <section class="p-4 bg-gray-800 rounded-lg">
            <h2 class="text-xl font-semibold mb-4 flex items-center gap-2">
                <span>⚡ SQL Console</span>
                <span class="text-sm text-gray-500">(Raw queries via Bun)</span>
            </h2>

            <form hx-post="/api/query" hx-target="#query-result" hx-swap="innerHTML"
                  class="mb-4">
                <textarea name="query" rows="3" placeholder="SELECT * FROM users LIMIT 10;"
                          class="w-full px-3 py-2 bg-gray-700 rounded border border-gray-600 focus:border-yellow-400 focus:outline-none font-mono text-sm mb-2"></textarea>
                <button type="submit"
                        class="px-4 py-2 bg-green-600 text-white rounded font-semibold hover:bg-green-500">
                    Execute
                </button>
            </form>

            <div id="query-result" class="font-mono text-sm bg-gray-900 p-4 rounded overflow-auto max-h-64">
                <span class="text-gray-500">Results will appear here...</span>
            </div>
        </section>
    </div>
</body>
</html>
"""


# =============================================================================
# Web Routes
# =============================================================================


@get("/")
async def index() -> Response:
    """Serve the main page."""
    return Response(content=INDEX_HTML, media_type="text/html")


# =============================================================================
# API Routes - Health
# =============================================================================


@get("/api/health")
async def api_health(postgres: PostgresBackend, s3: S3Backend) -> Response:
    """Health check for all backends."""
    pg_healthy = await postgres.health_check()
    s3_healthy = await s3.health_check()

    html = f"""
    <span class="px-3 py-1 rounded {'bg-green-600' if pg_healthy else 'bg-red-600'}">
        PostgreSQL: {'✓' if pg_healthy else '✗'}
    </span>
    <span class="px-3 py-1 rounded {'bg-green-600' if s3_healthy else 'bg-red-600'}">
        S3: {'✓' if s3_healthy else '✗'}
    </span>
    """
    return Response(content=html, media_type="text/html")


# =============================================================================
# API Routes - Users (PostgreSQL)
# =============================================================================


@get("/api/users")
async def list_users(postgres: PostgresBackend) -> Response:
    """List all users as HTML."""
    try:
        users = await postgres.fetch_all("SELECT * FROM users ORDER BY id")
        if not users:
            return Response(
                content='<p class="text-gray-500">No users yet. Add one above!</p>',
                media_type="text/html"
            )

        rows = ""
        for user in users:
            rows += f"""
            <tr class="border-b border-gray-700">
                <td class="py-2 px-3">{user.get('id', 'N/A')}</td>
                <td class="py-2 px-3">{user.get('name', 'N/A')}</td>
                <td class="py-2 px-3">{user.get('email', 'N/A')}</td>
                <td class="py-2 px-3">
                    <button hx-delete="/api/users/{user.get('id')}"
                            hx-target="#users-list" hx-swap="innerHTML"
                            class="text-red-400 hover:text-red-300">Delete</button>
                </td>
            </tr>
            """

        html = f"""
        <table class="w-full">
            <thead>
                <tr class="text-left text-gray-400 border-b border-gray-600">
                    <th class="py-2 px-3">ID</th>
                    <th class="py-2 px-3">Name</th>
                    <th class="py-2 px-3">Email</th>
                    <th class="py-2 px-3">Actions</th>
                </tr>
            </thead>
            <tbody>{rows}</tbody>
        </table>
        """
        return Response(content=html, media_type="text/html")
    except Exception as e:
        return Response(
            content=f'<p class="text-red-400">Error: {e}</p>',
            media_type="text/html"
        )


@post("/api/users")
async def create_user(postgres: PostgresBackend, data: dict[str, Any]) -> Response:
    """Create a user and return updated list."""
    try:
        await postgres.execute(
            "INSERT INTO users (name, email) VALUES ($1, $2)",
            (data["name"], data["email"]),
        )
    except Exception as e:
        return Response(
            content=f'<p class="text-red-400">Error: {e}</p>',
            media_type="text/html"
        )
    return await list_users(postgres)


@delete("/api/users/{user_id:int}", status_code=200)
async def delete_user(postgres: PostgresBackend, user_id: int) -> Response:
    """Delete a user and return updated list."""
    await postgres.execute("DELETE FROM users WHERE id = $1", (user_id,))
    return await list_users(postgres)


# =============================================================================
# API Routes - Files (S3)
# =============================================================================


@get("/api/files")
async def list_files(s3: S3Backend) -> Response:
    """List all files as HTML."""
    try:
        result = await s3.list(prefix="", max_keys=100)
        objects = result.get("objects", [])

        if not objects:
            return Response(
                content='<p class="text-gray-500">No files yet. Upload one above!</p>',
                media_type="text/html"
            )

        rows = ""
        for obj in objects:
            key = obj.get("key", "unknown")
            size = obj.get("size", 0)
            rows += f"""
            <tr class="border-b border-gray-700">
                <td class="py-2 px-3">{key}</td>
                <td class="py-2 px-3">{size} bytes</td>
                <td class="py-2 px-3">
                    <a href="/api/files/{key}/download" class="text-blue-400 hover:text-blue-300 mr-2">Download</a>
                    <button hx-delete="/api/files/{key}"
                            hx-target="#files-list" hx-swap="innerHTML"
                            class="text-red-400 hover:text-red-300">Delete</button>
                </td>
            </tr>
            """

        html = f"""
        <table class="w-full">
            <thead>
                <tr class="text-left text-gray-400 border-b border-gray-600">
                    <th class="py-2 px-3">Key</th>
                    <th class="py-2 px-3">Size</th>
                    <th class="py-2 px-3">Actions</th>
                </tr>
            </thead>
            <tbody>{rows}</tbody>
        </table>
        """
        return Response(content=html, media_type="text/html")
    except Exception as e:
        return Response(
            content=f'<p class="text-red-400">Error: {e}</p>',
            media_type="text/html"
        )


@post("/api/files")
async def upload_file(s3: S3Backend, data: dict[str, Any]) -> Response:
    """Upload a file."""
    try:
        file = data.get("file")
        if file:
            filename = getattr(file, "filename", "upload.bin")
            content = file.read() if hasattr(file, "read") else bytes(file)
            await s3.put(filename, content)
    except Exception as e:
        return Response(
            content=f'<p class="text-red-400">Error: {e}</p>',
            media_type="text/html"
        )
    return await list_files(s3)


@delete("/api/files/{key:path}", status_code=200)
async def delete_file(s3: S3Backend, key: str) -> Response:
    """Delete a file."""
    await s3.delete(key)
    return await list_files(s3)


@get("/api/files/{key:path}/download")
async def download_file(s3: S3Backend, key: str) -> Response:
    """Download a file."""
    data = await s3.get(key)
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{key}"'}
    )


# =============================================================================
# API Routes - SQL Console
# =============================================================================


@post("/api/query")
async def execute_query(postgres: PostgresBackend, data: dict[str, Any]) -> Response:
    """Execute raw SQL query."""
    query = data.get("query", "").strip()
    if not query:
        return Response(
            content='<span class="text-yellow-400">Enter a query first.</span>',
            media_type="text/html"
        )

    try:
        result = await postgres.fetch_all(query)
        if not result:
            return Response(
                content='<span class="text-green-400">Query executed. No results.</span>',
                media_type="text/html"
            )

        # Build table
        headers = result[0].keys()
        header_row = "".join(f'<th class="py-1 px-2 text-left text-yellow-400">{h}</th>' for h in headers)

        body_rows = ""
        for row in result[:50]:  # Limit to 50 rows
            cells = "".join(f'<td class="py-1 px-2">{v}</td>' for v in row.values())
            body_rows += f"<tr class='border-b border-gray-800'>{cells}</tr>"

        html = f"""
        <table class="w-full text-sm">
            <thead><tr class="border-b border-gray-600">{header_row}</tr></thead>
            <tbody>{body_rows}</tbody>
        </table>
        <p class="mt-2 text-gray-500">{len(result)} row(s) returned</p>
        """
        return Response(content=html, media_type="text/html")
    except Exception as e:
        return Response(
            content=f'<span class="text-red-400">Error: {e}</span>',
            media_type="text/html"
        )


# =============================================================================
# App Configuration
# =============================================================================

config = BunStarConfig(
    postgres=PostgresConfig(
        url="postgresql://postgres:postgres@localhost:5434/bunstar",
        echo=True,
    ),
    s3=S3Config(
        endpoint_url="http://localhost:9000",
        access_key_id="minioadmin",
        secret_access_key="minioadmin",
        bucket="bunstar-files",
        region="us-east-1",
    ),
    debug=True,
)

app = Litestar(
    route_handlers=[
        index,
        api_health,
        list_users, create_user, delete_user,
        list_files, upload_file, delete_file, download_file,
        execute_query,
    ],
    plugins=[BunStarPlugin(config)],
    debug=True,
)
