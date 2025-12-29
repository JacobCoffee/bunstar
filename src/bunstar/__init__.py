"""BunStar - A production-grade Litestar wrapper for Bun's native database and S3 support.

Yes, the name is a joke. The performance is not.

BunStar provides seamless integration between Litestar and Bun's blazingly fast
native drivers for MySQL, PostgreSQL, and S3. Because sometimes you want your
Python API to go brrrr.

Example:
    >>> from bunstar import BunStarPlugin, BunStarConfig, PostgresConfig
    >>> from litestar import Litestar, get
    >>> from bunstar.backends.postgres import PostgresBackend
    >>>
    >>> config = BunStarConfig(
    ...     postgres=PostgresConfig(url="postgresql://user:pass@localhost/db"),
    ... )
    >>>
    >>> @get("/users")
    >>> async def get_users(postgres: PostgresBackend) -> list[dict]:
    ...     return await postgres.fetch_all("SELECT * FROM users")
    >>>
    >>> app = Litestar(route_handlers=[get_users], plugins=[BunStarPlugin(config)])

"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bunstar.config import BunStarConfig, MySQLConfig, PostgresConfig, S3Config
    from bunstar.plugins import BunStarPlugin

__all__ = [
    "BunStarConfig",
    "BunStarPlugin",
    "MySQLConfig",
    "PostgresConfig",
    "S3Config",
    "__version__",
]

__version__ = "0.1.0"


def __getattr__(name: str) -> object:
    """Lazy import for top-level exports.

    Args:
        name: The attribute name to import.

    Returns:
        The imported attribute.

    Raises:
        AttributeError: If the attribute is not found.
    """
    if name == "BunStarConfig":
        from bunstar.config import BunStarConfig

        return BunStarConfig
    if name == "BunStarPlugin":
        from bunstar.plugins import BunStarPlugin

        return BunStarPlugin
    if name == "PostgresConfig":
        from bunstar.config import PostgresConfig

        return PostgresConfig
    if name == "MySQLConfig":
        from bunstar.config import MySQLConfig

        return MySQLConfig
    if name == "S3Config":
        from bunstar.config import S3Config

        return S3Config
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)
