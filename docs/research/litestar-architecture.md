# Litestar Framework Architecture Research

**Research Date:** 2025-12-28
**Purpose:** Guide BunStar integration of Bun backends into Litestar

---

## Table of Contents

1. [Plugin Architecture](#plugin-architecture)
2. [Database Integration Patterns](#database-integration-patterns)
3. [Dependency Injection System](#dependency-injection-system)
4. [Lifecycle Hooks and Middleware](#lifecycle-hooks-and-middleware)
5. [Controller and Routing Patterns](#controller-and-routing-patterns)
6. [DTOs and Data Validation](#dtos-and-data-validation)
7. [Guards and Authorization](#guards-and-authorization)
8. [Production Best Practices](#production-best-practices)
9. [BunStar Integration Recommendations](#bunstar-integration-recommendations)

---

## Plugin Architecture

Litestar implements a **protocol-based plugin system** where any type satisfying a protocol can be included in the `plugins` argument of the app.

### Plugin Types

#### 1. InitPlugin

The most powerful plugin type for customizing application initialization.

**Core Method:**
```python
async def on_app_init(self, app_config: AppConfig) -> AppConfig
```

**Capabilities:**
- Define dependencies
- Add route handlers
- Configure middleware
- Modify application configuration

**Example Implementation:**
```python
from litestar.config.app import AppConfig
from litestar.plugins import InitPlugin
from litestar.di import Provide

def get_name() -> str:
    return "MyName"

async def route_handler() -> dict:
    return {"message": "Hello from plugin!"}

class MyPlugin(InitPlugin):
    async def on_app_init(self, app_config: AppConfig) -> AppConfig:
        app_config.dependencies["name"] = Provide(get_name)
        app_config.route_handlers.append(route_handler)
        return app_config
```

#### 2. DIPlugin (Dependency Injection Plugin)

Extends Litestar's dependency injection by providing type information for callables with unknown signatures.

**Required Methods:**
- `has_typed_init(self, type_: Any) -> bool` - Checks if the plugin handles a type
- `get_typed_init(self, type_: Any) -> tuple[Signature, dict[str, Any]]` - Returns signature and annotations

**Example:**
```python
from litestar.plugins import DIPlugin
from inspect import Signature, Parameter

class MyDIPlugin(DIPlugin):
    def create_signature_for_type(self, type_: type) -> Signature | None:
        if type_ is SomeCustomType:
            return Signature(
                parameters=[
                    Parameter("arg", Parameter.POSITIONAL_OR_KEYWORD, annotation=int)
                ]
            )
        return None
```

#### 3. SerializationPlugin

Enables serialization for unsupported data types.

**Required Methods:**
- `supports_type(self, field_definition: FieldDefinition) -> bool`
- `create_dto_for_type(self, field_definition: FieldDefinition) -> type[AbstractDTO]`

**Example (SQLAlchemy pattern):**
```python
from litestar.plugins import SerializationPlugin
from litestar.typing import FieldDefinition
from litestar.dto.base_dto import AbstractDTO

class SQLAlchemySerializationPlugin(SerializationPlugin):
    def __init__(self) -> None:
        self._type_dto_map: dict[type, type[AbstractDTO]] = {}

    def supports_type(self, field_definition: FieldDefinition) -> bool:
        # Check if field_definition is a SQLAlchemy model
        return True

    def create_dto_for_type(self, field_definition: FieldDefinition) -> type[AbstractDTO]:
        # Create and return appropriate DTO
        pass
```

#### 4. ReceiveRoutePlugin

Receives notifications as routes are registered during initialization.

**Core Method:**
```python
def receive_route(self, route: BaseRoute) -> None
```

**Example:**
```python
from litestar.plugins import ReceiveRoutePlugin
from litestar.routes import BaseRoute

class RouteLoggerPlugin(ReceiveRoutePlugin):
    def receive_route(self, route: BaseRoute) -> None:
        print(f"Route registered: {route.path} [{', '.join(route.methods)}]")
```

#### 5. CLIPlugin

Extends the Litestar CLI with custom commands.

**Example:**
```python
from litestar import Litestar
from litestar.plugins import CLIPlugin
from click import Group

class MyPlugin(CLIPlugin):
    def on_cli_init(self, cli: Group) -> None:
        @cli.command()
        def is_debug_mode(app: Litestar):
            print(app.debug)

app = Litestar(plugins=[MyPlugin()])
```

#### 6. OpenAPIRenderPlugin

Custom OpenAPI UI rendering.

**Example:**
```python
from litestar.openapi.plugins import OpenAPIRenderPlugin

class ScalarRenderPlugin(OpenAPIRenderPlugin):
    def __init__(self, *, path: str = "/docs", **kwargs) -> None:
        super().__init__(path=path, **kwargs)

    def render(self, openapi_schema: dict, request: Request) -> str:
        return f"<!DOCTYPE html><html>...</html>"

    def receive_router(self, router: Router) -> None:
        # Add additional routes for assets
        router.add_route("/custom-asset", handler=..., methods=["GET"])
```

### Plugin Registration

```python
app = Litestar(
    route_handlers=[...],
    plugins=[
        MyInitPlugin(),
        MySQLAlchemyPlugin(),
        MyCLIPlugin(),
    ]
)
```

**Important:** Plugins execute in the order provided. Document dependency order requirements.

---

## Database Integration Patterns

### Advanced Alchemy Integration

Litestar uses **Advanced Alchemy** as the official SQLAlchemy integration library.

**Installation:**
```bash
pip install litestar[sqlalchemy]
```

### SQLAlchemy Plugin Configuration

```python
from litestar import Litestar
from advanced_alchemy.extensions.litestar.plugins import SQLAlchemyInitPlugin
from advanced_alchemy.extensions.litestar.config import SQLAlchemyAsyncConfig, EngineConfig

app = Litestar(
    plugins=[
        SQLAlchemyInitPlugin(
            config=SQLAlchemyAsyncConfig(
                engine_config=EngineConfig(
                    echo=True,
                    url="postgresql+asyncpg://user:pass@localhost/db"
                )
            )
        )
    ]
)
```

### Repository Pattern

Advanced Alchemy provides repository classes for clean database operations:

**Async Repositories:**
- `SQLAlchemyAsyncRepository` - Basic CRUD with filtering/pagination
- `SQLAlchemyAsyncSlugRepository` - Slug-based lookups
- `SQLAlchemyAsyncQueryRepository` - Custom queries and aggregations

**Sync Repositories:**
- `SQLAlchemySyncRepository`
- `SQLAlchemySyncSlugRepository`
- `SQLAlchemySyncQueryRepository`

**Example:**
```python
from advanced_alchemy.repository import SQLAlchemyAsyncRepository

class PostRepository(SQLAlchemyAsyncRepository[Post]):
    model_type = Post

# Usage in handlers
async def get_posts(repo: PostRepository) -> list[Post]:
    return await repo.list()
```

### Service Layer Pattern

Services build upon repositories for business logic:

```python
from advanced_alchemy.extensions.litestar import repository, service

class AuthorService(service.SQLAlchemyAsyncRepositoryService[AuthorModel]):
    """Author service with business logic."""

    class Repo(repository.SQLAlchemyAsyncRepository[AuthorModel]):
        model_type = AuthorModel

    repository_type = Repo
```

### Transaction Management

**Explicit Method (Recommended):**
```python
def provide_transaction(db_session: AsyncSession) -> AsyncSession:
    try:
        yield db_session
        await db_session.commit()
    except Exception:
        await db_session.rollback()
        raise
```

**Custom Before-Send Handler:**
```python
async def custom_before_send_handler(
    request: Request,
    response: Response,
    session: AsyncSession
) -> None:
    if response.status_code < 400:
        await session.commit()
    else:
        await session.rollback()
```

---

## Dependency Injection System

### Basic Usage

```python
from litestar import Litestar, get
from litestar.di import Provide

async def my_dependency() -> str:
    return "injected_value"

@get("/", dependencies={"injected": Provide(my_dependency)})
async def handler(injected: str) -> str:
    return injected

# Or at app level
app = Litestar(
    route_handlers=[handler],
    dependencies={"injected": Provide(my_dependency)}
)
```

### Dependency Chaining

```python
def first_dependency() -> int:
    return randint(1, 10)

def second_dependency(injected_integer: int) -> bool:
    return injected_integer % 2 == 0

app = Litestar(
    route_handlers=[handler],
    dependencies={
        "injected_integer": Provide(first_dependency),
        "injected_bool": Provide(second_dependency),
    },
)
```

### Generator-Based Dependencies (Cleanup)

```python
async def get_db_session(state: State) -> AsyncSession:
    """Database session with automatic cleanup."""
    async_session = async_sessionmaker(state.engine, expire_on_commit=False)
    async with async_session() as session:
        yield session  # Cleanup happens after yield
```

### Caching Dependencies

```python
@get("/profile", dependencies={"config": Provide(get_config, use_cache=True)})
async def get_profile(config: dict) -> dict:
    return config
```

### Request Context Access

```python
async def get_current_user(request: Request, db_session: AsyncSession) -> dict:
    token = request.headers.get("Authorization", "")
    # Validate token and return user
    return {"id": 1, "name": "John Doe"}
```

---

## Lifecycle Hooks and Middleware

### Application Lifecycle

**Startup/Shutdown:**
```python
async def startup_handler(app: Litestar) -> None:
    app.state.db_engine = create_async_engine(...)
    app.state.redis = Redis.from_url(...)
    await app.state.redis.ping()

async def shutdown_handler(app: Litestar) -> None:
    await app.state.db_engine.dispose()
    await app.state.redis.aclose()

app = Litestar(
    route_handlers=[...],
    on_startup=[startup_handler],
    on_shutdown=[shutdown_handler],
    state={"initial_key": "initial_value"}
)
```

### Request Lifecycle Hooks

**before_request:**
```python
async def before_request_handler(request: Request) -> Optional[dict]:
    """Execute before route handler - can short-circuit request."""
    request.state.start_time = time.time()

    if request.app.state.get("maintenance_mode", False):
        return {"error": "Service is under maintenance"}

    return None  # Continue to handler

app = Litestar(
    route_handlers=[...],
    before_request=before_request_handler
)
```

**after_request:**
```python
async def after_request_handler(response: Response) -> Response:
    """Execute after handler, before response sent."""
    response.headers["X-API-Version"] = "1.0.0"
    return response
```

**after_response:**
```python
async def after_response_handler(request: Request) -> None:
    """Execute after response sent - for cleanup and logging."""
    duration = time.time() - request.state.start_time
    logger.info(f"{request.method} {request.url.path} completed in {duration:.3f}s")
```

### Layered Hooks

Hooks can be applied at different layers (app, router, controller, handler). Closer layers take precedence.

### Middleware

**ASGI Middleware Factory Pattern:**
```python
from litestar.types import ASGIApp, Scope, Receive, Send

def middleware_factory(app: ASGIApp) -> ASGIApp:
    async def my_middleware(scope: Scope, receive: Receive, send: Send) -> None:
        # Pre-processing
        await app(scope, receive, send)
        # Post-processing

    return my_middleware

app = Litestar(route_handlers=[...], middleware=[middleware_factory])
```

---

## Controller and Routing Patterns

### Class-Based Controllers

```python
from litestar import Controller, get, post, put, delete
from pydantic import BaseModel
from uuid import UUID

class User(BaseModel):
    id: UUID
    name: str
    email: str

class UserController(Controller):
    path = "/users"
    tags = ["users"]

    @get()
    async def list_users(self) -> list[User]:
        return []

    @post()
    async def create_user(self, data: User) -> User:
        return data

    @get(path="/{user_id:uuid}")
    async def get_user(self, user_id: UUID) -> User:
        return User(id=user_id, name="John", email="john@example.com")

    @put(path="/{user_id:uuid}")
    async def update_user(self, user_id: UUID, data: User) -> User:
        return data

    @delete(path="/{user_id:uuid}")
    async def delete_user(self, user_id: UUID) -> None:
        return None

app = Litestar(route_handlers=[UserController])
```

### Router Nesting

```python
from litestar import Router

order_router = Router(path="/orders", route_handlers=[order_handler])
base_router = Router(path="/base", route_handlers=[order_router])
app = Litestar(route_handlers=[base_router])
# Results in: /base/orders/{order_id}
```

### Mounting ASGI Applications

```python
from litestar import Litestar, asgi

@asgi(path="/my-asgi-app")
async def my_asgi_app(scope: Scope, receive: Receive, send: Send) -> None:
    if scope["type"] == "http" and scope["method"] == "GET":
        response = Response({"hello": "world"})
        await response(scope=scope, receive=receive, send=send)
```

### Reusing Controllers Across Routers

```python
class MyController(Controller):
    path = "/controller"

    @get()
    def handler(self) -> None: ...

internal_router = Router(path="/internal", route_handlers=[MyController])
partner_router = Router(path="/partner", route_handlers=[MyController])
consumer_router = Router(path="/consumer", route_handlers=[MyController])
```

---

## DTOs and Data Validation

### Basic DTO Usage

```python
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4
from litestar import post, get
from litestar.dto import DataclassDTO, DTOConfig, DTOData

@dataclass
class User:
    name: str
    email: str
    password: str
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=datetime.now)
    is_active: bool = True

class UserCreateDTO(DataclassDTO[User]):
    """DTO for creating users - excludes generated fields."""
    config = DTOConfig(exclude={"id", "created_at"})

class UserReturnDTO(DataclassDTO[User]):
    """DTO for returning users - excludes sensitive data."""
    config = DTOConfig(exclude={"password"})

class UserUpdateDTO(DataclassDTO[User]):
    """DTO for partial updates."""
    config = DTOConfig(partial=True, exclude={"id", "created_at"})

@post("/users", dto=UserCreateDTO, return_dto=UserReturnDTO)
async def create_user(data: DTOData[User]) -> User:
    user = data.create_instance()
    return user
```

### Controller-Level DTOs

```python
class UserController(Controller):
    path = "/users"
    dto = UserDTO
    return_dto = UserReturnDTO

    @post("/")
    def create_user(self, data: User) -> User:
        return data
```

### DTO Configuration Options

- `exclude` - Fields to exclude
- `include` - Fields to include (whitelist)
- `partial` - Make all fields optional
- `rename_strategy` - Field renaming (e.g., "camelize")
- Nested field exclusion with dot-notation (e.g., `"a.b"`)

---

## Guards and Authorization

### Basic Guard

```python
from litestar import get
from litestar.connection import ASGIConnection
from litestar.handlers.base import BaseRouteHandler
from litestar.exceptions import NotAuthorizedException

async def is_authorized(connection: ASGIConnection, handler: BaseRouteHandler) -> None:
    if not connection.user:
        raise NotAuthorizedException()

@get("/", guards=[is_authorized])
async def protected_route() -> dict:
    return {"message": "protected"}
```

### Role-Based Guards

```python
from enum import Enum

class UserRole(str, Enum):
    CONSUMER = "consumer"
    ADMIN = "admin"

def admin_guard(connection: ASGIConnection, _: BaseRouteHandler) -> None:
    if connection.user.role != UserRole.ADMIN:
        raise NotAuthorizedException("Admin access required")

@post("/users", guards=[authenticated_guard, admin_guard])
async def create_user(data: User) -> User:
    return data
```

### Permission-Based Guards

```python
def permission_guard(connection: ASGIConnection, handler: BaseRouteHandler) -> None:
    required_permission = handler.opt.get("permission")
    if required_permission and not connection.user.has_permission(required_permission):
        raise NotAuthorizedException(f"Permission '{required_permission}' required")

@get("/reports", guards=[permission_guard], opt={"permission": "view_reports"})
async def get_reports() -> dict:
    return {"reports": []}
```

### Layered Guards

```python
app = Litestar(routes=routes, guards=[app_guard])
router = Router(path='/users', guards=[router_guard], route_handlers=[...])
controller = Controller(guards=[controller_guard])

@get("/users", guards=[handler_guard])
def list_users(): pass
```

---

## Production Best Practices

### Reference Application: litestar-fullstack

The official production reference is [litestar-fullstack](https://github.com/litestar-org/litestar-fullstack), featuring:

- SQLAlchemy 2.0 integration
- VueJS/Vite frontend
- SAQ job queue
- Jinja2 templates with Vite HMR
- Multi-stage Docker builds
- Pre-configured user model with teams and RBAC

### Key Practices

1. **Layered Architecture** - Use Litestar's grouping constructs for coherent configuration
2. **Type Safety** - Litestar enforces typing; all handlers must have typed return values
3. **Data Validation** - Use DTOs for input/output validation
4. **Dependency Injection** - Leverage DI at all application layers
5. **Response Caching** - Enable with minimal configuration
6. **Session/JWT Auth** - Use built-in authentication utilities

---

## BunStar Integration Recommendations

Based on this research, here are recommendations for integrating Bun backends into Litestar:

### 1. Plugin Architecture

Create a `BunPlugin` implementing `InitPlugin`:

```python
class BunPlugin(InitPlugin):
    def __init__(self, config: BunConfig) -> None:
        self.config = config

    async def on_app_init(self, app_config: AppConfig) -> AppConfig:
        # Register Bun-related dependencies
        app_config.dependencies["bun_client"] = Provide(self._get_bun_client)

        # Add health check routes
        app_config.route_handlers.append(BunHealthController)

        return app_config
```

### 2. Dependency Injection

Provide Bun client/connection as injectable dependency:

```python
async def get_bun_client(state: State) -> BunClient:
    async with state.bun_pool.acquire() as conn:
        yield conn
```

### 3. Lifecycle Management

Use `on_startup`/`on_shutdown` for Bun connection management:

```python
async def startup_handler(app: Litestar) -> None:
    app.state.bun_pool = await create_bun_pool(app.state.bun_config)

async def shutdown_handler(app: Litestar) -> None:
    await app.state.bun_pool.close()
```

### 4. Repository Pattern

Create `BunRepository` following Advanced Alchemy patterns:

```python
class BunAsyncRepository(Generic[T]):
    model_type: type[T]

    async def get(self, id: Any) -> T: ...
    async def list(self, **filters) -> list[T]: ...
    async def create(self, data: T) -> T: ...
    async def update(self, id: Any, data: T) -> T: ...
    async def delete(self, id: Any) -> None: ...
```

### 5. Service Layer

Create `BunService` for business logic:

```python
class BunAsyncRepositoryService(Generic[T]):
    repository_type: type[BunAsyncRepository[T]]

    async def create(self, data: dict) -> T: ...
    async def to_schema(self, model: T, schema: type[S]) -> S: ...
```

### 6. Middleware Pattern

Use ASGI middleware for Bun-specific request handling:

```python
def bun_middleware_factory(app: ASGIApp) -> ASGIApp:
    async def middleware(scope: Scope, receive: Receive, send: Send) -> None:
        # Add Bun context to scope
        scope["bun_context"] = {...}
        await app(scope, receive, send)
    return middleware
```

### 7. CLI Extension

Add Bun management commands via `CLIPlugin`:

```python
class BunCLIPlugin(CLIPlugin):
    def on_cli_init(self, cli: Group) -> None:
        @cli.command()
        def bun_status(app: Litestar):
            # Check Bun backend status
            pass

        @cli.command()
        def bun_migrate(app: Litestar):
            # Run Bun migrations
            pass
```

---

## Sources

- [Litestar Documentation](https://docs.litestar.dev/latest/)
- [Litestar GitHub Repository](https://github.com/litestar-org/litestar)
- [Litestar Plugins Documentation](https://docs.litestar.dev/2/usage/plugins/index.html)
- [Advanced Alchemy Documentation](https://docs.advanced-alchemy.litestar.dev/latest/)
- [Advanced Alchemy Repositories](https://docs.advanced-alchemy.litestar.dev/latest/usage/repositories.html)
- [Advanced Alchemy Services](https://docs.advanced-alchemy.litestar.dev/latest/usage/services.html)
- [Litestar Fullstack Reference](https://github.com/litestar-org/litestar-fullstack)
- [Litestar SQLAlchemy Integration](https://docs.litestar.dev/2/usage/databases/sqlalchemy/index.html)
- [OpenAPI UI Plugins](https://docs.litestar.dev/2/usage/openapi/ui_plugins.html)
